#!/usr/bin/env python3
"""
QuantClaw Strategy Evolution Engine
策略级进化引擎 - 对齐 EvoMap 协议

旧逻辑 (已删除): 公式交叉/变异/Sharpe适应度 (遗传算法)
新逻辑 (EvoMap):
  1. 触发: Agent 运行 Skill → 产生信号
  2. 匹配: signals_match 找到对应 Gene
  3. 应用: 按 Gene 的 strategy 步骤执行
  4. 验证: 运行 Gene 的 validation 命令
  5. 发布: 成功则打包 Gene + Capsule 为 Bundle
"""

import sys
import os
import json
import subprocess
import hashlib
import sqlite3
from datetime import datetime
from typing import List, Dict, Optional, Tuple

sys.path.insert(0, '/Users/oneday/.openclaw/workspace/quantclaw')

from evolution_ecosystem import (
    QuantClawEvolutionHub, Gene, Capsule, EvolutionEvent,
    StrategyBundle, GeneCategory
)
from signal_emitter import SignalScanner


class StrategyEvolutionEngine:
    """
    策略级进化引擎 - 对齐 EvoMap 协议

    核心流程:
    signals → match Gene → apply strategy → validate → publish Capsule
    """

    def __init__(self, db_path: str = "evolution_hub.db",
                 genes_json: str = None):
        self.hub = QuantClawEvolutionHub(db_path)
        self.genes_json = genes_json or os.path.join(
            os.path.dirname(__file__), '..', 'quantmap', 'assets', 'qep', 'genes.json'
        )
        self._load_genes_from_file()

    def _load_genes_from_file(self):
        """从 genes.json 加载 Gene 到 Hub"""
        if not os.path.exists(self.genes_json):
            print(f"Warning: {self.genes_json} not found")
            return

        with open(self.genes_json, 'r') as f:
            data = json.load(f)

        genes_data = data.get("genes", data) if isinstance(data, dict) else data
        for gd in genes_data:
            gene = Gene.from_gep(gd)
            self.hub.publish_gene(gene)

        print(f"Loaded {len(genes_data)} genes from {self.genes_json}")

    def scan_skill_signals(self, skill_dir: str = None) -> List[str]:
        """
        扫描 skill_signals/*/latest.json，提取信号。

        新逻辑 (Gap 2): SkillRunner 执行后写入 skill_signals/{skill}/latest.json,
        这里用 SignalScanner 统一扫描，取代旧的 config.json 检查方式。
        """
        scanner = SignalScanner()
        signals = scanner.collect_unique_signals()

        # Fallback: 如果没有 skill_signals 数据，扫描旧 config.json (兼容)
        if not signals:
            skill_dir = skill_dir or os.path.join(
                os.path.dirname(__file__), '..', 'skills'
            )
            if os.path.exists(skill_dir):
                for skill_name in os.listdir(skill_dir):
                    skill_path = os.path.join(skill_dir, skill_name)
                    if not os.path.isdir(skill_path):
                        continue
                    config_path = os.path.join(skill_path, 'config.json')
                    if os.path.exists(config_path):
                        try:
                            with open(config_path, 'r') as f:
                                config = json.load(f)
                            if config.get("status") == "error":
                                signals.append("skill_crash")
                            if config.get("last_error"):
                                error = config["last_error"].lower()
                                if "timeout" in error:
                                    signals.append("api_timeout")
                                if "parse" in error or "json" in error:
                                    signals.append("parse_error")
                        except (json.JSONDecodeError, KeyError):
                            pass

        return list(set(signals))

    def match_gene(self, signals: List[str]) -> Optional[Gene]:
        """信号 → Gene 匹配 (EvoMap 核心)"""
        matched = self.hub.match_genes(signals)
        if matched:
            return matched[0]  # 返回最佳匹配
        return None

    def apply_gene(self, gene: Gene, signals: List[str]) -> Tuple[bool, str]:
        """
        应用 Gene 的 strategy 步骤

        返回 (success, outcome_description)
        """
        print(f"\n  Applying Gene: {gene.gene_id} ({gene.category})")
        print(f"  Strategy steps:")

        for i, step in enumerate(gene.strategy, 1):
            print(f"    {i}. {step}")

        # 运行 validation 命令
        print(f"\n  Running validation:")
        all_passed = True
        for cmd in gene.validation_commands:
            print(f"    $ {cmd}")
            try:
                result = subprocess.run(
                    cmd, shell=True, capture_output=True, text=True, timeout=30
                )
                if result.returncode == 0:
                    print(f"      -> OK: {result.stdout.strip()}")
                else:
                    print(f"      -> FAIL: {result.stderr.strip()}")
                    all_passed = False
            except subprocess.TimeoutExpired:
                print(f"      -> TIMEOUT")
                all_passed = False
            except Exception as e:
                print(f"      -> ERROR: {e}")
                all_passed = False

        outcome = f"Gene {gene.gene_id} applied for signals {signals}"
        if all_passed:
            outcome += " - validation passed"
        else:
            outcome += " - validation failed"

        return all_passed, outcome

    def publish_bundle(self, gene: Gene, signals: List[str],
                       success: bool, outcome: str) -> Optional[StrategyBundle]:
        """发布 Gene + Capsule Bundle"""
        # 创建 Capsule
        capsule = Capsule(
            capsule_id="",
            gene_id=gene.gene_id,
            gene_asset_id=gene.compute_id(),
            trigger=", ".join(signals),
            outcome=outcome,
            confidence=0.9 if success else 0.3,
            blast_radius=gene.constraints.get("max_files", 10),
            success=success,
            success_streak=1 if success else 0,
            env_fingerprint={
                "os": sys.platform,
                "python": sys.version.split()[0],
            },
            author="evolution_engine",
        )
        capsule.capsule_id = capsule.compute_id()
        self.hub.publish_capsule(capsule)

        # 创建 EvolutionEvent
        event = EvolutionEvent(
            event_id="",
            gene_id=gene.gene_id,
            capsule_id=capsule.capsule_id,
            event_type="gene_applied",
            trigger=", ".join(signals),
            details={"outcome": outcome, "success": success},
            author="evolution_engine",
        )
        event.event_id = event.compute_id()

        # 组装 Bundle
        bundle = StrategyBundle(
            bundle_id="",
            gene=gene,
            capsule=capsule,
            event=event,
            overall_score=0.9 if success else 0.3,
        )
        bundle.bundle_id = bundle.compute_id()

        # Gap 4: Persist Bundle to database
        try:
            conn = sqlite3.connect(self.hub.db_path)
            conn.execute(
                'INSERT OR REPLACE INTO bundles VALUES (?,?,?,?,?,?,?)',
                (
                    bundle.bundle_id,
                    gene.gene_id,
                    capsule.capsule_id,
                    event.event_id,
                    bundle.overall_score,
                    False,
                    None,
                )
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"  Warning: Bundle persistence failed: {e}")

        # Record EvolutionEvent to events table
        try:
            conn = sqlite3.connect(self.hub.db_path)
            conn.execute(
                'INSERT OR REPLACE INTO events VALUES (?,?,?,?,?,?,?,?,?)',
                (
                    event.event_id,
                    event.gene_id,
                    event.capsule_id,
                    event.event_type,
                    event.trigger,
                    json.dumps(event.details, ensure_ascii=True),
                    event.gdi_score,
                    event.author,
                    event.timestamp.isoformat(),
                )
            )
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"  Warning: Event persistence failed: {e}")

        print(f"\n  Published Bundle: {bundle.bundle_id}")
        print(f"    Gene: {gene.gene_id} ({gene.category})")
        print(f"    Capsule: {capsule.capsule_id[:24]}...")
        print(f"    Success: {success}")
        print(f"    Persisted to DB: bundles + events")

        return bundle

    def evolve_cycle(self, signals: Optional[List[str]] = None) -> Optional[StrategyBundle]:
        """
        运行一次进化循环

        1. 扫描信号 (或使用传入的信号)
        2. 匹配 Gene
        3. 应用 Gene strategy
        4. 验证
        5. 发布 Bundle
        """
        print("=" * 60)
        print("EvoMap Strategy Evolution Cycle")
        print("=" * 60)
        print(f"Timestamp: {datetime.now().isoformat()}")

        # 1. 扫描信号
        if signals is None:
            signals = self.scan_skill_signals()

        print(f"\nSignals detected: {signals}")

        if not signals:
            print("No signals detected. Skipping evolution cycle.")
            return None

        # 2. 匹配 Gene
        gene = self.match_gene(signals)
        if gene is None:
            print(f"No Gene matched for signals: {signals}")
            return None

        print(f"\nMatched Gene: {gene.gene_id}")
        print(f"  Category: {gene.category}")
        print(f"  Summary: {gene.summary}")

        # 3. 应用 Gene
        success, outcome = self.apply_gene(gene, signals)

        # 4. 发布 Bundle
        bundle = self.publish_bundle(gene, signals, success, outcome)

        print("\n" + "=" * 60)
        print(f"Evolution cycle {'SUCCESS' if success else 'FAILED'}")
        print("=" * 60)

        return bundle

    def run_evolution(self, cycles: int = 1):
        """运行多次进化循环"""
        print("=" * 80)
        print("QuantClaw Strategy Evolution Engine (EvoMap Protocol)")
        print("=" * 80)
        print(f"Target: {cycles} cycle(s)")
        print()

        results = []
        for i in range(cycles):
            print(f"\n--- Cycle {i + 1}/{cycles} ---")
            bundle = self.evolve_cycle()
            if bundle:
                results.append(bundle)

        print("\n" + "=" * 80)
        print(f"Evolution Complete!")
        print(f"  Cycles run: {cycles}")
        print(f"  Bundles published: {len(results)}")
        print("=" * 80)

        return results


def main():
    """主函数 - 运行策略级进化"""
    import argparse

    parser = argparse.ArgumentParser(description="QuantClaw Strategy Evolution Engine")
    parser.add_argument("--once", action="store_true", help="Run one evolution cycle using live signals")
    parser.add_argument("--demo", action="store_true", help="Run demo with mock signals")
    parser.add_argument("--db", default=None, help="Database path (default: evolution_hub.db)")
    parser.add_argument("--signals", nargs="*", help="Manual signals to inject")
    args = parser.parse_args()

    db_path = args.db or os.path.join(
        os.path.dirname(__file__), "evolution_hub.db"
    )

    engine = StrategyEvolutionEngine(db_path=db_path)

    if args.once:
        # Run one cycle: scan real signals → match Gene → apply → publish
        print("Running one evolution cycle with live signals...\n")
        signals = args.signals if args.signals else None
        bundle = engine.evolve_cycle(signals=signals)
        if bundle:
            print(f"\nBundle ID: {bundle.bundle_id}")
            print(f"Gene: {bundle.gene.to_gep()['id']}")
            print(f"Capsule success: {bundle.capsule.success}")
        else:
            print("\nNo bundle produced (no signals or no matching Gene).")
    elif args.demo:
        demo_signals = ["api_timeout", "data_stale"]
        print(f"Demo: triggering evolution with signals {demo_signals}\n")
        bundle = engine.evolve_cycle(signals=demo_signals)
        if bundle:
            print(f"\nBundle ID: {bundle.bundle_id}")
            print(f"Gene: {bundle.gene.to_gep()['id']}")
            print(f"Capsule success: {bundle.capsule.success}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
