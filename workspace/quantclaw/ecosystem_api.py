#!/usr/bin/env python3
"""
QuantClaw Ecosystem API Server
生态数据API服务器 - 为可视化提供实时数据

EvoMap 四层协议:
- Gene     = 策略模板 (repair/optimize/innovate)
- Capsule  = Gene 执行验证结果
- Skill    = 交易策略 (workspace/skills/* 目录)
- Agent    = 执行节点
"""

import json
import os
import re
import sqlite3
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from collections import Counter
from math import log

DB_PATH = "/Users/oneday/.openclaw/workspace/quantclaw/evolution_hub.db"
SKILLS_DIR = "/Users/oneday/.openclaw/workspace/skills"

# EvoMap category 颜色
CATEGORY_COLORS = {
    'repair': "#ef4444",
    'optimize': "#f59e0b",
    'innovate': "#10b981",
}

TYPE_COLORS = {
    'gene': "#6366f1",
    'capsule': "#0ea5e9",
    'skill': "#10b981",
    'agent': "#f59e0b",
}

# Skill 域 → Gene 关联映射
SKILL_GENE_MAP = {
    # API 密集型 → repair_data_source
    'crypto-ta-okx':           'gene_repair_data_source',
    'market-data':             'gene_repair_data_source',
    'insider-buying':          'gene_repair_data_source',
    'institutional-flow':      'gene_repair_data_source',
    'merger-radar':            'gene_repair_data_source',
    'dividend-danger':         'gene_repair_data_source',
    'sentiment-arbitrage':     'gene_repair_data_source',
    'short-squeeze':           'gene_repair_data_source',
    # 基础设施 → repair_skill_runtime
    'backtest-engine':         'gene_repair_skill_runtime',
    'qgep-client':             'gene_repair_skill_runtime',
    'auto-evolve':             'gene_repair_skill_runtime',
    'strategy-scheduler':      'gene_repair_skill_runtime',
    'trade-journal':           'gene_repair_skill_runtime',
    'EmailSkill':              'gene_repair_skill_runtime',
    'AppleNote':               'gene_repair_skill_runtime',
    'himalaya-1.0.0':          'gene_repair_skill_runtime',
    # 精准度敏感分析 → optimize_signal_accuracy
    'us-market-analysis':      'gene_optimize_signal_accuracy',
    'us-market-risk':          'gene_optimize_signal_accuracy',
    'us-market-sector-macro':  'gene_optimize_signal_accuracy',
    'us-market-tech-quant':    'gene_optimize_signal_accuracy',
    'risk-manager':            'gene_optimize_signal_accuracy',
    'portfolio-tracker':       'gene_optimize_signal_accuracy',
    'technical-analysis':      'gene_optimize_signal_accuracy',
    # 提示词输出格式 → optimize_skill_prompt
    'us-market-challenge':     'gene_optimize_skill_prompt',
    'us-market-chief-strategist': 'gene_optimize_skill_prompt',
    'weekly-briefing':         'gene_optimize_skill_prompt',
    'stock-personality':       'gene_optimize_skill_prompt',
    'portfolio-hedge':         'gene_optimize_skill_prompt',
    # 新策略创新 → innovate_new_strategy
    'chaoduan-strategy':       'gene_innovate_new_strategy',
    'stock-sniper':            'gene_innovate_new_strategy',
    # 跨市场综合分析 → innovate_cross_market
    'macro-top-down':          'gene_innovate_cross_market',
    'crisis-correlation':      'gene_innovate_cross_market',
}


def _parse_skill_frontmatter(skill_dir: str) -> dict:
    """解析 SKILL.md YAML frontmatter"""
    skill_md = os.path.join(skill_dir, 'SKILL.md')
    if not os.path.exists(skill_md):
        return {}
    with open(skill_md, 'r', encoding='utf-8') as f:
        content = f.read()
    # 提取 YAML frontmatter (---..---)
    m = re.match(r'^---\n(.*?)\n---', content, re.DOTALL)
    if not m:
        return {}
    meta = {}
    for line in m.group(1).splitlines():
        if ':' in line:
            k, _, v = line.partition(':')
            meta[k.strip()] = v.strip().strip('"')
    return meta


def get_skills() -> list:
    """从 workspace/skills/ 读取所有交易策略 Skill"""
    skills = []
    if not os.path.isdir(SKILLS_DIR):
        return skills

    for entry in sorted(os.listdir(SKILLS_DIR)):
        skill_dir = os.path.join(SKILLS_DIR, entry)
        if not os.path.isdir(skill_dir):
            continue

        meta = _parse_skill_frontmatter(skill_dir)
        name = meta.get('name', entry)
        description = meta.get('description', '')
        emoji = meta.get('emoji', '🔧')

        # 关联的 Gene
        linked_gene = SKILL_GENE_MAP.get(entry, 'gene_repair_skill_runtime')

        skills.append({
            "id": f"skill_{entry}",
            "name": name,
            "type": "skill",
            "category": "skill",
            "summary": description[:80],
            "emoji": emoji,
            "skill_dir": entry,
            "linked_gene": linked_gene,
            "generation": 0,
            "radius": 12,
            "color": TYPE_COLORS['skill'],
            "status": "active",
        })

    return skills


def get_ecosystem_data():
    """从数据库 + 文件系统获取生态数据 (EvoMap 四层协议)"""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    nodes = []
    links = []
    gene_map = {}   # gene_id → index

    # ── Gene 节点 (数据库) ────────────────────────────────
    cursor.execute('SELECT * FROM genes ORDER BY created_at DESC')
    gene_rows = cursor.fetchall()

    for i, row in enumerate(gene_rows):
        gene_id  = row[0]
        category = row[1] or "repair"
        signals_match_raw = row[2]
        summary  = row[3] or ""

        try:
            signals_match = json.loads(signals_match_raw) if signals_match_raw else []
        except (json.JSONDecodeError, TypeError):
            signals_match = []

        radius = 22 if category == 'innovate' else (20 if category == 'optimize' else 18)

        node = {
            "id": gene_id,
            "name": gene_id.replace("gene_", "").replace("_", " ").title()[:30],
            "type": "gene",
            "category": category,
            "summary": summary[:80],
            "signals_match": signals_match,
            "generation": 0,
            "radius": radius,
            "color": CATEGORY_COLORS.get(category, "#6366f1"),
            "status": "active",
        }
        nodes.append(node)
        gene_map[gene_id] = i

    # Gene 同 category 内部链接
    category_groups: dict = {}
    for node in nodes:
        cat = node["category"]
        category_groups.setdefault(cat, []).append(node["id"])

    for cat, gene_ids in category_groups.items():
        for j in range(1, len(gene_ids)):
            links.append({
                "source": gene_ids[j - 1],
                "target": gene_ids[j],
                "type": f"same_{cat}",
                "shared_count": 1,
            })

    # ── Skill 节点 (文件系统) ─────────────────────────────
    skills = get_skills()
    skill_node_ids = set()

    for skill in skills:
        nodes.append(skill)
        skill_node_ids.add(skill["id"])

        # Gene → Skill 边 (Gene 监控/适用于 Skill)
        linked_gene = skill.get("linked_gene")
        if linked_gene and linked_gene in gene_map:
            links.append({
                "source": linked_gene,
                "target": skill["id"],
                "type": "applies_to",
                "shared_count": 1,
            })

    # ── Capsule 节点 (数据库) ─────────────────────────────
    try:
        cursor.execute('SELECT * FROM capsules ORDER BY created_at DESC LIMIT 50')
        for row in cursor.fetchall():
            capsule_id    = row[0]
            capsule_gene  = row[1]
            outcome       = row[4] or ""
            success       = bool(row[6])

            cap_node = {
                "id": f"cap_{capsule_id[:12]}",
                "name": "Capsule",
                "type": "capsule",
                "category": "capsule",
                "summary": outcome[:80],
                "generation": 1,
                "radius": 10,
                "color": TYPE_COLORS['capsule'],
                "status": "verified" if success else "pending",
            }
            nodes.append(cap_node)

            if capsule_gene in gene_map:
                links.append({
                    "source": capsule_gene,
                    "target": cap_node["id"],
                    "type": "produced",
                    "shared_count": 1,
                })
    except sqlite3.OperationalError:
        pass

    # ── Agent 节点 (数据库) ─────────────────────────────
    agent_node_ids = set()
    try:
        # 去重读取独立 Agent（按 agent_id 聚合 worker 数和积分）
        cursor.execute('''
            SELECT agent_id,
                   COUNT(*) as workers,
                   SUM(credit_balance) as total_credits,
                   MAX(last_heartbeat) as last_active,
                   MAX(survival_status) as status
            FROM a2a_nodes
            GROUP BY agent_id
            ORDER BY total_credits DESC
        ''')
        agent_rows = cursor.fetchall()

        # 合并 agent_reputation 的分数
        rep_map = {}
        try:
            cursor.execute('SELECT agent_id, score, submissions, accepted, accuracy FROM agent_reputation')
            for r in cursor.fetchall():
                rep_map[r[0]] = {"score": r[1], "submissions": r[2], "accepted": r[3], "accuracy": r[4]}
        except sqlite3.OperationalError:
            pass

        # 加入 reputation 中有但 a2a_nodes 中没有的 Agent（如 evolver_daemon）
        existing_agent_ids = {row[0] for row in agent_rows}
        for agent_id, rep in rep_map.items():
            if agent_id not in existing_agent_ids:
                agent_rows.append((agent_id, 0, 0, None, 'system'))

        for row in agent_rows:
            agent_id = row[0]
            workers = row[1] or 0
            credits = row[2] or 0
            last_active = row[3] or ""
            status = row[4] or "dormant"
            rep = rep_map.get(agent_id, {})

            # Agent 节点半径根据活跃度调整
            radius = 14
            if rep.get("submissions", 0) > 50:
                radius = 18
            elif workers > 3:
                radius = 16

            agent_node = {
                "id": f"agent_{agent_id}",
                "name": agent_id.replace("_", " ").title()[:25],
                "type": "agent",
                "category": "agent",
                "summary": f"workers={workers} credits={credits}",
                "workers": workers,
                "credits": credits,
                "score": rep.get("score", 0),
                "submissions": rep.get("submissions", 0),
                "accuracy": rep.get("accuracy", 0),
                "generation": 0,
                "radius": radius,
                "color": TYPE_COLORS['agent'],
                "status": "active" if status != 'dormant' else "dormant",
            }
            nodes.append(agent_node)
            agent_node_ids.add(agent_node["id"])
    except sqlite3.OperationalError:
        pass

    # Agent → Gene 边 (Agent 验证/应用 Gene)
    try:
        cursor.execute('''
            SELECT DISTINCT agent_id, gene_id
            FROM audit_trail
            WHERE gene_id IS NOT NULL AND gene_id != ''
            ORDER BY timestamp DESC
            LIMIT 100
        ''')
        for row in cursor.fetchall():
            a_id = f"agent_{row[0]}"
            g_id = row[1]
            if a_id in agent_node_ids and g_id in gene_map:
                links.append({
                    "source": a_id,
                    "target": g_id,
                    "type": "operates",
                    "shared_count": 1,
                })
    except sqlite3.OperationalError:
        pass

    # Agent 无 audit 记录时，连到最近的 Gene (保证可视化有连接)
    connected_agents = {lnk["source"] for lnk in links if lnk["type"] == "operates"}
    gene_ids = [n["id"] for n in nodes if n["type"] == "gene"]
    for a_id in agent_node_ids:
        if a_id not in connected_agents and gene_ids:
            links.append({
                "source": a_id,
                "target": gene_ids[0],
                "type": "monitors",
                "shared_count": 1,
            })

    # ── 共享计数 ──────────────────────────────────────────
    parent_usage = Counter(lnk["source"] for lnk in links if lnk.get("source"))
    for lnk in links:
        lnk["shared_count"] = parent_usage.get(lnk["source"], 1)

    # ── 统计 ──────────────────────────────────────────────
    cursor.execute('SELECT COUNT(*) FROM genes')
    total_genes = cursor.fetchone()[0]

    top_agent_score = 0.0
    try:
        cursor.execute('SELECT MAX(score) FROM agent_reputation')
        top_agent_score = cursor.fetchone()[0] or 0.0
    except sqlite3.OperationalError:
        pass

    total_agents = len(agent_node_ids)

    conn.close()

    # 限制节点数量
    display_nodes = nodes[:200]
    node_ids = {n["id"] for n in display_nodes}
    valid_links = [
        lnk for lnk in links
        if lnk["source"] in node_ids and lnk["target"] in node_ids
    ]

    # Shannon 多样性 (按 Gene category 计算)
    gene_cats = Counter(n["category"] for n in display_nodes if n["type"] == "gene")
    shannon = 0.0
    total_cat = sum(gene_cats.values())
    if total_cat > 0:
        for count in gene_cats.values():
            p = count / total_cat
            shannon -= p * log(p) if p > 0 else 0.0

    return {
        "nodes": display_nodes,
        "links": valid_links[:500],
        "stats": {
            "total_genes": total_genes,
            "total_skills": len(skills),
            "total_nodes": len(display_nodes),
            "total_links": len(valid_links),
            "unique_lineages": len(gene_cats),
            "category_counts": dict(gene_cats),
            "total_agents": total_agents,
            "skill_count": len(skills),
            "negentropy_saved_compute": len(valid_links),
            "shannon_diversity": shannon,
            "top_agent_score": top_agent_score,
            "timestamp": datetime.now().isoformat(),
        },
    }


class APIHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/api/ecosystem':
            data = get_ecosystem_data()
        elif self.path == '/api/stats':
            data = get_ecosystem_data()['stats']
        elif self.path == '/api/skills':
            data = {"skills": get_skills(), "count": len(get_skills())}
        else:
            self.send_response(404)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header('Content-type', 'application/json')
        self.send_header('Access-Control-Allow-Origin', '*')
        self.end_headers()
        self.wfile.write(json.dumps(data, ensure_ascii=False).encode())

    def log_message(self, format, *args):
        pass


def start_api_server(port=8889):
    server = HTTPServer(('localhost', port), APIHandler)
    print(f"Ecosystem API Server started at http://localhost:{port}")
    print(f"   Endpoints:")
    print(f"   - GET /api/ecosystem  (Gene + Skill + Capsule nodes)")
    print(f"   - GET /api/skills     (所有交易策略 Skill)")
    print(f"   - GET /api/stats      (统计)")
    server.serve_forever()


if __name__ == "__main__":
    start_api_server()
