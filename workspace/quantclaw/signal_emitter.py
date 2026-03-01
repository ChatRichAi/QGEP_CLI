#!/usr/bin/env python3
"""
QuantClaw Signal Emitter — Gap 2: Standardize and scan skill execution signals.

Provides:
1. SignalEmitter — write standardized signals after Skill execution
2. SignalScanner — scan skill_signals/ directory for evolution triggers
"""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional


WORKSPACE = Path(__file__).resolve().parent.parent
SKILL_SIGNALS_DIR = WORKSPACE / "skill_signals"

# Recognized signal types and their Gene category mapping
SIGNAL_GENE_MAP = {
    # Repair signals
    "api_timeout": "repair",
    "auth_error": "repair",
    "rate_limit": "repair",
    "llm_error": "repair",
    "skill_not_found": "repair",
    "parse_error": "repair",
    "data_stale": "repair",
    "skill_crash": "repair",
    # Optimize signals
    "low_confidence": "optimize",
    "unstructured_output": "optimize",
    "low_accuracy": "optimize",
    "false_signal": "optimize",
    # Innovate / opportunity signals
    "output_ready": "innovate",
    "bullish": "innovate",
    "bearish": "innovate",
    "high_volatility": "innovate",
    "market_gap": "innovate",
    "capability_gap": "innovate",
}


class SignalEmitter:
    """Write standardized signals after Skill execution."""

    def __init__(self, signals_dir: Path = SKILL_SIGNALS_DIR):
        self.signals_dir = signals_dir

    def emit(
        self,
        skill_name: str,
        signals: List[str],
        success: bool,
        timestamp: Optional[str] = None,
        details: Optional[Dict[str, Any]] = None,
    ) -> Path:
        """Write a signal file for a skill execution."""
        sig_dir = self.signals_dir / skill_name
        sig_dir.mkdir(parents=True, exist_ok=True)

        payload = {
            "skill": skill_name,
            "signals": signals,
            "success": success,
            "timestamp": timestamp or datetime.utcnow().isoformat() + "Z",
            "details": details or {},
        }

        path = sig_dir / "latest.json"
        path.write_text(json.dumps(payload, indent=2, ensure_ascii=False))
        return path


class SignalScanner:
    """
    Scan skill_signals/*/latest.json to collect evolution signals.

    Used by factor_evolution_engine.scan_skill_signals() as its new backend.
    """

    def __init__(self, signals_dir: Path = SKILL_SIGNALS_DIR, max_age_hours: float = 24):
        self.signals_dir = signals_dir
        self.max_age_hours = max_age_hours

    def scan(self) -> List[Dict[str, Any]]:
        """
        Scan all skill signal files and return aggregated signal records.

        Returns list of:
        {
            "skill": str,
            "signals": [str],
            "success": bool,
            "timestamp": str,
            "age_hours": float,
        }
        """
        results: List[Dict[str, Any]] = []

        if not self.signals_dir.exists():
            return results

        now = datetime.utcnow()
        cutoff = now - timedelta(hours=self.max_age_hours)

        for skill_dir in sorted(self.signals_dir.iterdir()):
            if not skill_dir.is_dir():
                continue
            latest = skill_dir / "latest.json"
            if not latest.exists():
                continue
            try:
                data = json.loads(latest.read_text())
                ts_str = data.get("timestamp", "")
                # Parse timestamp (handles both with and without Z suffix)
                ts_str_clean = ts_str.rstrip("Z")
                try:
                    ts = datetime.fromisoformat(ts_str_clean)
                except ValueError:
                    continue

                if ts < cutoff:
                    continue  # skip stale signals

                age_hours = (now - ts).total_seconds() / 3600.0
                results.append({
                    "skill": data.get("skill", skill_dir.name),
                    "signals": data.get("signals", []),
                    "success": data.get("success", False),
                    "timestamp": ts_str,
                    "age_hours": round(age_hours, 2),
                })
            except (json.JSONDecodeError, KeyError):
                continue

        return results

    def collect_unique_signals(self) -> List[str]:
        """Collect unique signal strings from all recent skill executions."""
        records = self.scan()
        all_signals: set = set()
        for rec in records:
            all_signals.update(rec.get("signals", []))
        # Remove non-actionable signals
        all_signals.discard("dry_run")
        all_signals.discard("mock_data")
        return sorted(all_signals)

    def collect_error_signals(self) -> List[str]:
        """Collect only error/repair/optimize signals (exclude success-only signals)."""
        records = self.scan()
        error_signals: set = set()
        for rec in records:
            if not rec["success"]:
                error_signals.update(rec.get("signals", []))
            else:
                # Even on success, include quality warnings
                for sig in rec.get("signals", []):
                    if sig in ("low_confidence", "unstructured_output", "low_accuracy", "data_stale"):
                        error_signals.add(sig)
        return sorted(error_signals)
