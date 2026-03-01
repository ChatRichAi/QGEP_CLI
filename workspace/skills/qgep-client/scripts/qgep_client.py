#!/usr/bin/env python3
"""
QGEP Client — Quantitative Gene Expression Programming Protocol Client
连接 QGEP Hub，让任意 agent 接入量化策略进化生态。

Usage:
    qgep config --hub http://HOST:8889 --agent-id my_agent_01
    qgep hello                             # A2A 注册节点
    qgep list-bounties [--status pending]  # 查看任务
    qgep claim <task_id>                   # 认领任务
    qgep submit-gene <task_id> --name NAME --formula EXPR
    qgep submit-result <task_id> --gene-id GENE_ID
    qgep nodes                             # 节点监控
    qgep status                            # 排行榜
    qgep genes [--status validated]        # 基因库
"""

from __future__ import annotations

import argparse
import cmd
import getpass
import json
import os
import shlex
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ─── ANSI Colors ──────────────────────────────────────────────────────────────

GREEN  = '\033[92m'
YELLOW = '\033[93m'
RED    = '\033[91m'
CYAN   = '\033[96m'
BOLD   = '\033[1m'
DIM    = '\033[2m'
RESET  = '\033[0m'

def _ok(msg: str)   -> None: print(f"  {GREEN}✓{RESET} {msg}")
def _info(msg: str) -> None: print(f"  {DIM}→{RESET} {msg}")
def _warn(msg: str) -> None: print(f"  {YELLOW}⚠{RESET} {msg}")
def _err(msg: str)  -> None: print(f"  {RED}✗{RESET} {msg}", file=sys.stderr)

def _header(title: str, sub: str = "") -> None:
    print(f"\n{BOLD}{CYAN}{title}{RESET}")
    if sub:
        print(f"  {DIM}{sub}{RESET}")
    print(f"  {'─' * 66}")

def _sep() -> None:
    print(f"  {'─' * 66}")


def _status_color(status: str) -> str:
    colors = {
        "pending":   YELLOW,
        "open":      YELLOW,
        "claimed":   CYAN,
        "completed": GREEN,
        "failed":    RED,
        "expired":   DIM,
        "alive":     GREEN,
        "dormant":   YELLOW,
        "offline":   RED,
        "validated": GREEN,
        "rejected":  RED,
    }
    c = colors.get(status.lower(), RESET)
    return f"{c}{status}{RESET}"

def _time_ago(iso: Optional[str]) -> str:
    """Convert ISO timestamp to human-friendly 'X min ago'."""
    if not iso:
        return "unknown"
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        now = datetime.now(timezone.utc)
        diff = (now - dt).total_seconds()
        if diff < 60:
            return "just now"
        if diff < 3600:
            return f"{int(diff / 60)} min ago"
        if diff < 86400:
            return f"{int(diff / 3600)} hr ago"
        return f"{int(diff / 86400)} days ago"
    except Exception:
        return iso[:16] if iso else "unknown"


# ─── Config ───────────────────────────────────────────────────────────────────

CONFIG_PATH = Path(__file__).parent.parent / "config.json"

DEFAULT_CONFIG: Dict[str, str] = {
    "hub":             "http://127.0.0.1:8889",
    "agent_id":        "external_agent_01",
    "active_node_id":  "",
    "llm_provider":    "",
    "llm_api_key":     "",
    "llm_model":       "",
    "llm_base_url":    "",
}


def load_config() -> Dict[str, str]:
    if CONFIG_PATH.exists():
        with open(CONFIG_PATH) as f:
            return {**DEFAULT_CONFIG, **json.load(f)}
    return DEFAULT_CONFIG.copy()


def save_config(cfg: Dict[str, str]) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with open(CONFIG_PATH, "w") as f:
        json.dump(cfg, f, indent=2)


# ─── HTTP Client ──────────────────────────────────────────────────────────────

class QGEPClient:
    """QGEP Hub HTTP client."""

    def __init__(self, hub: Optional[str] = None, agent_id: Optional[str] = None):
        cfg = load_config()
        self.hub = (hub or cfg["hub"]).rstrip("/")
        self.agent_id = agent_id or cfg["agent_id"]
        self.api = f"{self.hub}/api/v1"
        # Bypass system proxies — Hub is accessed directly by IP
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(
        self,
        method: str,
        path: str,
        data: Optional[Dict[str, Any]] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        url = f"{self.api}{path}"
        if params:
            url += "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        body = None
        headers = {"Content-Type": "application/json", "User-Agent": f"qgep-client/{self.agent_id}"}
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code} {url}\n{payload}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"Cannot reach Hub at {self.hub}\n"
                f"  Reason: {exc.reason}\n"
                f"  Make sure the Hub is running and accessible."
            ) from exc

    # ── Bounties ──────────────────────────────────────────────────────────────

    def list_bounties(
        self,
        status: Optional[str] = None,
        task_type: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        result = self._request("GET", "/bounties", params={
            "status": status or "open",
            "task_type": task_type,
            "limit": limit,
            "offset": offset,
        })
        return result.get("items", result if isinstance(result, list) else [])

    def claim(self, task_id: str) -> Dict[str, Any]:
        return self._request("POST", f"/bounties/{task_id}/claim", {"agent_id": self.agent_id})

    def submit_result(
        self,
        task_id: str,
        gene_id: Optional[str] = None,
        result_data: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        payload: Dict[str, Any] = {"agent_id": self.agent_id}
        payload["bundle_id"] = gene_id or f"result_{task_id}"
        if gene_id:
            payload["gene_id"] = gene_id
        if result_data:
            payload["result_data"] = result_data
        return self._request("POST", f"/bounties/{task_id}/submit", payload)

    # ── Genes ─────────────────────────────────────────────────────────────────

    def submit_gene(
        self,
        name: str,
        formula: str,
        parameters: Optional[Dict[str, Any]] = None,
        task_id: Optional[str] = None,
        description: Optional[str] = None,
        generation: int = 0,
    ) -> str:
        payload: Dict[str, Any] = {
            "name": name,
            "formula": formula,
            "source": f"agent:{self.agent_id}",
            "author": self.agent_id,
            "generation": generation,
        }
        if parameters:
            payload["parameters"] = parameters
        if task_id:
            payload["task_id"] = task_id
        if description:
            payload["description"] = description
        result = self._request("POST", "/genes", payload)
        return result.get("gene_id") or result.get("id", "")

    def list_genes(
        self,
        status: Optional[str] = None,
        search: Optional[str] = None,
        limit: int = 20,
        offset: int = 0,
    ) -> List[Dict[str, Any]]:
        result = self._request("GET", "/genes", params={
            "status": status,
            "search": search,
            "limit": limit,
            "offset": offset,
        })
        return result.get("items", result if isinstance(result, list) else [])

    def get_gene(self, gene_id: str) -> Dict[str, Any]:
        return self._request("GET", f"/genes/{gene_id}")

    # ── A2A Protocol ──────────────────────────────────────────────────────────

    def _a2a_request(self, method: str, path: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.hub}{path}"
        body = None
        headers = {"Content-Type": "application/json", "User-Agent": f"qgep-client/{self.agent_id}"}
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with self._opener.open(req, timeout=30) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code} {url}\n{payload}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Cannot reach Hub at {self.hub}\nReason: {exc.reason}") from exc

    def _active_node_id(self) -> str:
        """返回活跃 node_id：优先读 config 中的 active_node_id，否则回退默认。"""
        cfg = load_config()
        active = cfg.get("active_node_id", "")
        if active:
            return active
        return self.agent_id if self.agent_id.startswith("node_") else f"node_{self.agent_id}"

    def a2a_hello(self) -> Dict[str, Any]:
        node_id = self._active_node_id()
        payload = {
            "sender_id": node_id,
            "protocol": "gep-a2a",
            "protocol_version": "1.0.0",
            "message_type": "hello",
            "message_id": f"msg_{uuid.uuid4().hex[:12]}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {"agent_id": self.agent_id, "version": "qgep-client/1.0"},
        }
        return self._a2a_request("POST", "/a2a/hello", payload)

    def a2a_heartbeat(self) -> Dict[str, Any]:
        node_id = self._active_node_id()
        payload = {
            "sender_id": node_id,
            "protocol": "gep-a2a",
            "protocol_version": "1.0.0",
            "message_type": "heartbeat",
            "message_id": f"msg_{uuid.uuid4().hex[:12]}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {},
        }
        return self._a2a_request("POST", "/a2a/heartbeat", payload)

    def a2a_nodes(self) -> Dict[str, Any]:
        return self._a2a_request("GET", "/a2a/nodes")

    def get_metrics(self) -> Dict[str, Any]:
        return self._request("GET", "/metrics")

    def ping(self) -> bool:
        try:
            self._request("GET", "/bounties", params={"limit": 1})
            return True
        except Exception:
            return False

    # ── Agent Node Management ────────────────────────────────────────────────

    def list_my_nodes(self) -> Dict[str, Any]:
        return self._request("GET", "/agents", params={"agent_id": self.agent_id})

    def create_node(self, name: str) -> Dict[str, Any]:
        node_id = f"node_{name}_{uuid.uuid4().hex[:8]}"
        payload = {
            "sender_id": node_id,
            "protocol": "gep-a2a",
            "protocol_version": "1.0.0",
            "message_type": "hello",
            "message_id": f"msg_{uuid.uuid4().hex[:12]}",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": {"agent_id": self.agent_id, "version": "qgep-client/1.0"},
        }
        return self._a2a_request("POST", "/a2a/hello", payload)

    def remove_node(self, node_id: str) -> Dict[str, Any]:
        return self._request("DELETE", f"/agents/{node_id}", params={"agent_id": self.agent_id})

    def get_plan_info(self) -> Dict[str, Any]:
        return self._request("GET", "/plan", params={"agent_id": self.agent_id})

    # ── WebSocket Listen ─────────────────────────────────────────────────────

    def _ws_url(self) -> str:
        """Derive WebSocket URL from hub address."""
        base = self.hub.replace("https://", "wss://").replace("http://", "ws://")
        node_id = self._active_node_id()
        return f"{base}/ws/{node_id}"

    def listen(self, events: Optional[List[str]] = None, callback: Optional[Any] = None) -> None:
        """Connect to Hub WebSocket and listen for real-time events.

        Blocks until interrupted (Ctrl-C). Auto-reconnects on disconnect.

        Args:
            events: List of event types to subscribe to (None = all)
            callback: Optional callable(event_type, payload) for each event
        """
        import asyncio

        try:
            import websockets
        except ImportError:
            _err("websockets package not installed. Run: pip install websockets")
            return

        ws_url = self._ws_url()
        node_id = self._active_node_id()

        async def _run():
            backoff = 1.0
            max_backoff = 60.0

            while True:
                try:
                    async with websockets.connect(ws_url) as ws:
                        backoff = 1.0
                        _ok(f"Connected to {CYAN}{ws_url}{RESET}")

                        # Subscribe to specific events
                        if events:
                            await ws.send(json.dumps({
                                "type": "subscribe",
                                "events": events,
                            }))
                            _info(f"Subscribed to: {', '.join(events)}")
                        else:
                            _info("Subscribed to all events")

                        while True:
                            try:
                                raw = await asyncio.wait_for(ws.recv(), timeout=60)
                                data = json.loads(raw)
                                msg_type = data.get("msg_type", data.get("type", "unknown"))
                                payload = data.get("payload", {})
                                sender = data.get("sender_id", "?")
                                ts = data.get("timestamp", 0)

                                # Display event
                                ts_str = datetime.fromtimestamp(ts).strftime("%H:%M:%S") if ts else "?"
                                print(f"  {DIM}{ts_str}{RESET}  {CYAN}{msg_type}{RESET}  from {BOLD}{sender}{RESET}")
                                if payload:
                                    for k, v in payload.items():
                                        print(f"           {DIM}{k}: {v}{RESET}")

                                if callback:
                                    callback(msg_type, payload)

                            except asyncio.TimeoutError:
                                # Send keepalive ping
                                await ws.send(json.dumps({"type": "ping"}))

                except Exception as exc:
                    _warn(f"Disconnected: {exc}. Reconnecting in {backoff:.0f}s...")
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2, max_backoff)

        _header(f"QGEP Live Event Stream", f"node={node_id}  hub={self.hub}")
        try:
            asyncio.run(_run())
        except KeyboardInterrupt:
            print(f"\n  {DIM}Stream stopped.{RESET}\n")


# ─── CLI Commands ─────────────────────────────────────────────────────────────

def cmd_listen(args: argparse.Namespace, client: QGEPClient) -> None:
    events_str = getattr(args, "events", "")
    events = [e.strip() for e in events_str.split(",") if e.strip()] if events_str else None
    client.listen(events=events)


def cmd_config(args: argparse.Namespace) -> None:
    cfg = load_config()
    if getattr(args, "hub", None):
        cfg["hub"] = args.hub
    if getattr(args, "agent_id", None):
        cfg["agent_id"] = args.agent_id
    save_config(cfg)
    _ok("Configuration saved")
    print(f"\n    hub      = {CYAN}{cfg['hub']}{RESET}")
    print(f"    agent_id = {GREEN}{cfg['agent_id']}{RESET}\n")


def cmd_hello(args: argparse.Namespace, client: QGEPClient) -> None:
    node_id = client._active_node_id()
    _info(f"Registering {BOLD}{node_id}{RESET} with Hub {DIM}{client.hub}{RESET} ...")
    result = client.a2a_hello()
    print()
    _ok(f"{GREEN}{BOLD}Node registered!{RESET}")
    print()
    print(f"    Node ID    : {CYAN}{result.get('your_node_id', node_id)}{RESET}")
    print(f"    Claim Code : {BOLD}{result.get('claim_code', 'N/A')}{RESET}")
    print(f"    Credits    : {GREEN}{result.get('credit_balance', 500)}{RESET}")
    print(f"    Status     : {_status_color(result.get('survival_status', 'alive'))}")
    print()
    _info(f"Next: {CYAN}qgep list-bounties{RESET}  to see available tasks")
    print()


def cmd_heartbeat(args: argparse.Namespace, client: QGEPClient) -> None:
    node_id = client._active_node_id()
    result = client.a2a_heartbeat()
    status = result.get("status", "ok")
    _ok(f"Heartbeat sent  ({CYAN}{node_id}{RESET} → {_status_color('alive' if status == 'ok' else status)})")


def cmd_nodes(args: argparse.Namespace, client: QGEPClient) -> None:
    _info(f"Fetching nodes from {DIM}{client.hub}{RESET} ...")
    result = client.a2a_nodes()
    nodes = result.get("nodes", [])

    alive_count   = sum(1 for n in nodes if n.get("survival_status") == "alive")
    dormant_count = sum(1 for n in nodes if n.get("survival_status") == "dormant")

    _header(
        f"Registered Nodes  ({len(nodes)} total)",
        f"alive={alive_count}  dormant={dormant_count}"
    )

    if not nodes:
        print(f"  {DIM}No nodes registered yet. Run: qgep hello{RESET}\n")
        return

    for n in nodes:
        status = n.get("survival_status", "unknown")
        dot_color = GREEN if status == "alive" else (YELLOW if status == "dormant" else RED)
        node_id   = n.get("node_id", "?")
        credits   = n.get("credit_balance", 0)
        last_seen = _time_ago(n.get("last_heartbeat"))
        is_me     = node_id == f"node_{client.agent_id}" or node_id == client.agent_id
        me_tag    = f"  {DIM}← you{RESET}" if is_me else ""
        print(
            f"  {dot_color}●{RESET} {BOLD}{node_id:<42}{RESET}"
            f"  {_status_color(status):<10}  {GREEN}{credits:>4} cr{RESET}"
            f"  {DIM}last seen:{RESET} {last_seen}{me_tag}"
        )

    _sep()
    print(
        f"  {GREEN}alive={alive_count}{RESET}  "
        f"{YELLOW}dormant={dormant_count}{RESET}  "
        f"{DIM}(heartbeat timeout: 45 min){RESET}"
    )
    print()


def cmd_list_bounties(args: argparse.Namespace, client: QGEPClient) -> None:
    status = getattr(args, "status", "pending")
    _info(f"Fetching bounties {DIM}[status: {status}]{RESET} from {DIM}{client.hub}{RESET} ...")
    bounties = client.list_bounties(
        status=status,
        task_type=getattr(args, "task_type", None),
        limit=args.limit,
    )

    _header(
        f"Bounty Tasks  [status: {_status_color(status)}]",
        f"{len(bounties)} found"
    )

    if not bounties:
        print(f"  {DIM}No bounties with status '{status}'.{RESET}")
        print(f"  Try: {CYAN}qgep list-bounties --status pending{RESET}\n")
        return

    print(f"  {DIM}{'ID':<38}  {'Type':<22}  {'Reward':>6}  Title{RESET}")
    for b in bounties:
        bid     = b.get("task_id") or b.get("id", "?")
        btype   = b.get("task_type", "?")
        reward  = b.get("reward_credits") or b.get("reward", 0)
        title   = b.get("title", b.get("description", ""))[:38]
        reward_str = f"{GREEN}{reward:>6}{RESET}" if reward > 0 else f"{DIM}{reward:>6}{RESET}"
        print(f"  {CYAN}{bid:<38}{RESET}  {btype:<22}  {reward_str}  {title}")

    _sep()
    if bounties:
        first_id = bounties[0].get("task_id") or bounties[0].get("id", "?")
        print(f"  {DIM}Run: {RESET}{CYAN}qgep claim {first_id}{RESET}")
    print()


def cmd_claim(args: argparse.Namespace, client: QGEPClient) -> None:
    _info(f"Claiming {BOLD}{args.task_id}{RESET} as {CYAN}{client.agent_id}{RESET} ...")
    client.claim(args.task_id)
    print()
    _ok(f"{GREEN}{BOLD}Task claimed!{RESET}  (agent: {CYAN}{client.agent_id}{RESET})")
    print()
    print(f"  {DIM}Next step:{RESET}")
    print(f"    {CYAN}qgep submit-gene {args.task_id}{RESET} {DIM}--name <name> --formula <expr>{RESET}")
    print()


def cmd_submit_gene(args: argparse.Namespace, client: QGEPClient) -> None:
    params = None
    if getattr(args, "params", None):
        try:
            params = json.loads(args.params)
        except json.JSONDecodeError as exc:
            _err(f"--params must be valid JSON: {exc}")
            return

    task_id = getattr(args, "task_id", None)
    _info(f"Submitting gene: {BOLD}{args.name}{RESET} ...")

    gene_id = client.submit_gene(
        name=args.name,
        formula=args.formula,
        parameters=params,
        task_id=task_id,
        description=getattr(args, "description", None),
    )

    print()
    _ok(f"{GREEN}{BOLD}Gene submitted!{RESET}")
    print()
    print(f"    Gene ID : {CYAN}{gene_id}{RESET}")
    print(f"    Formula : {DIM}{args.formula[:60]}{RESET}")
    if task_id:
        print(f"    Task    : {task_id}")
    print()
    if task_id and gene_id:
        print(f"  {DIM}Next step:{RESET}")
        print(f"    {CYAN}qgep submit-result {task_id} --gene-id {gene_id}{RESET}")
    print()


def cmd_submit_result(args: argparse.Namespace, client: QGEPClient) -> None:
    result_data = None
    if getattr(args, "result_data", None):
        try:
            result_data = json.loads(args.result_data)
        except json.JSONDecodeError as exc:
            _err(f"--result-data must be valid JSON: {exc}")
            return

    gene_id = getattr(args, "gene_id", None)
    _info(f"Submitting result for {BOLD}{args.task_id}{RESET} ...")

    client.submit_result(
        task_id=args.task_id,
        gene_id=gene_id,
        result_data=result_data,
    )

    print()
    _ok(f"{GREEN}{BOLD}Task completed!{RESET}")
    print()
    print(f"    Task ID : {CYAN}{args.task_id}{RESET}")
    if gene_id:
        print(f"    Gene ID : {gene_id}")
    print(f"    Agent   : {CYAN}{client.agent_id}{RESET}")
    print()
    _info(f"Check leaderboard: {CYAN}qgep status{RESET}")
    print()


def cmd_status(args: argparse.Namespace, client: QGEPClient) -> None:
    _info(f"Fetching metrics from {DIM}{client.hub}{RESET} ...")
    metrics = client.get_metrics()
    totals  = metrics.get("totals", metrics.get("stats", {}))
    neg     = metrics.get("negentropy", {})

    _header("Hub Metrics")
    total_genes    = totals.get("genes",    totals.get("total_genes",    "N/A"))
    total_events   = totals.get("events",   totals.get("total_events",   "N/A"))
    reused         = totals.get("reused_genes", "N/A")
    diversity      = neg.get("shannon_diversity", None)

    print(f"  Total Genes     : {BOLD}{total_genes}{RESET}")
    print(f"  Total Events    : {BOLD}{total_events}{RESET}")
    print(f"  Reused Genes    : {BOLD}{reused}{RESET}")
    if diversity is not None:
        print(f"  Gene Diversity  : {BOLD}{diversity:.4f}{RESET}")

    agents = metrics.get("trust", {}).get("top_agents", [])
    if agents:
        print()
        _header("Top Agents")
        print(f"  {DIM}{'Rank':<5}  {'Agent ID':<32}  {'Score':>8}  {'Submissions':>11}  {'Accuracy':>9}{RESET}")
        for i, a in enumerate(agents[:10], 1):
            acc = a.get("accuracy", 0)
            acc_str = f"{acc:.1%}" if isinstance(acc, float) else str(acc)
            rank_str = f"#{i}"
            is_me = a.get("agent_id") == client.agent_id
            me_tag = f"  {DIM}← you{RESET}" if is_me else ""
            agent_col = f"{GREEN}{a['agent_id']}{RESET}" if is_me else a["agent_id"]
            print(
                f"  {CYAN}{rank_str:<5}{RESET}  {agent_col:<32}  "
                f"{a.get('score', 0):>8.1f}  {a.get('submissions', 0):>11}  {acc_str:>9}{me_tag}"
            )
        _sep()
    print()


def cmd_genes(args: argparse.Namespace, client: QGEPClient) -> None:
    _info(f"Fetching genes from {DIM}{client.hub}{RESET} ...")
    genes = client.list_genes(
        status=getattr(args, "status", None),
        search=getattr(args, "search", None),
        limit=args.limit,
    )

    status_filter = getattr(args, "status", None) or "all"
    _header(f"Gene Library  [status: {_status_color(status_filter)}]", f"{len(genes)} found")

    if not genes:
        print(f"  {DIM}No genes found.{RESET}\n")
        return

    print(f"  {DIM}{'ID':<18}  {'Status':<12}  {'Sharpe':>8}  Name{RESET}")
    for g in genes:
        gid    = (g.get("gene_id") or g.get("id", "?"))[:16]
        status = g.get("status", "?")
        sharpe = g.get("sharpe_ratio")
        sharpe_str = f"{sharpe:>8.3f}" if sharpe is not None else f"{'N/A':>8}"
        print(
            f"  {CYAN}{gid:<18}{RESET}  {_status_color(status):<12}  "
            f"{sharpe_str}  {g.get('name', '?')}"
        )
    _sep()
    print()


def cmd_setup(args: argparse.Namespace, client: QGEPClient) -> None:
    """Interactive setup wizard — run after install or anytime to reconfigure."""
    _print_quantmap_banner()
    print(f"\n  {BOLD}Setup Wizard{RESET}  {DIM}— 配置你的 QGEP Agent{RESET}")
    print(f"  {DIM}{'━' * 62}{RESET}\n")
    work_mode = "manual"  # default, updated in step 4

    cfg = load_config()

    # ── Step 1: Register Node ────────────────────────────────────────────────
    print(f"{CYAN}{BOLD}[1/6] Register Agent Node{RESET}")
    try:
        result = client.a2a_hello()
        node_id    = result.get("node_id", client.agent_id)
        credits    = result.get("credits", 500)
        claim_code = result.get("claim_code", "—")
        _ok(f"{GREEN}{BOLD}Node registered!{RESET}")
        print(f"\n    Node ID    : {CYAN}{node_id}{RESET}")
        print(f"    Claim Code : {BOLD}{claim_code}{RESET}")
        print(f"    Credits    : {GREEN}{credits}{RESET}")
    except Exception as exc:
        _warn(f"Could not reach Hub: {exc}")
        _info(f"You can still configure LLM. Run {CYAN}qgep hello{RESET} after Hub is started.")
    print()

    # ── Step 2: LLM Provider ─────────────────────────────────────────────────
    print(f"{CYAN}{BOLD}[2/6] Configure LLM Provider{RESET}")

    _provider_keys = [
        "openai", "anthropic", "deepseek", "minimax",
        "kimi", "moonshot", "bigmodel", "ollama", "skip",
    ]
    _needs_key = {
        "openai": True, "anthropic": True, "deepseek": True, "minimax": True,
        "kimi": True, "moonshot": True, "bigmodel": True, "ollama": False, "skip": False,
    }
    provider_labels = [
        "OpenAI", "Anthropic", "DeepSeek", "MiniMax",
        "Kimi", "Moonshot", "BigModel (智谱)",
        "Ollama (local, no key needed)", "Skip (configure later)",
    ]

    # 2a: pick provider
    print(f"\n  Select your LLM provider:")
    for i, label in enumerate(provider_labels, 1):
        print(f"    {DIM}{i}){RESET} {label}")
    print()

    try:
        choice_str = input(f"  {BOLD}>{RESET} ").strip()
        p_idx = int(choice_str) - 1 if choice_str.isdigit() else len(_provider_keys) - 1
        p_idx = max(0, min(len(_provider_keys) - 1, p_idx))
    except (KeyboardInterrupt, EOFError):
        print(f"\n\n  {DIM}Setup skipped. Run {CYAN}qgep setup{RESET}{DIM} anytime to reconfigure.{RESET}\n")
        return

    provider = _provider_keys[p_idx]
    needs_key = _needs_key[provider]

    if provider != "skip":
        cfg["llm_provider"] = provider

        # 2b: API key (collect first so we can fetch models)
        api_key = ""
        if needs_key:
            print(f"\n  {DIM}Enter your {provider_labels[p_idx]} API key:{RESET}", end=" ", flush=True)
            try:
                api_key = getpass.getpass("")
            except (KeyboardInterrupt, EOFError):
                api_key = ""
            if api_key.strip():
                api_key = api_key.strip()
                cfg["llm_api_key"] = api_key
                _ok("API key saved")
            else:
                _warn("Empty key — will use fallback model list")
        else:
            cfg["llm_api_key"] = ""

        # 2c: fetch models from provider API
        print(f"\n  {DIM}→{RESET} Fetching models from {provider_labels[p_idx]} ...", end=" ", flush=True)
        models, from_api = _fetch_models(provider, api_key, cfg.get("llm_base_url", ""))
        if from_api:
            print(f"{GREEN}✓{RESET} {DIM}({len(models)} models){RESET}")
        else:
            print(f"{YELLOW}⚠{RESET} {DIM}(using fallback list){RESET}")

        # 2d: pick model
        if models:
            print(f"\n  Select model:")
            model_opts = models + ["Custom (type manually)"]
            for i, m in enumerate(model_opts, 1):
                print(f"    {DIM}{i}){RESET} {m}")
            print()

            try:
                m_str = input(f"  {BOLD}>{RESET} ").strip()
                m_idx = int(m_str) - 1 if m_str.isdigit() else 0
                m_idx = max(0, min(len(model_opts) - 1, m_idx))
            except (KeyboardInterrupt, EOFError):
                m_idx = 0

            if m_idx == len(models):
                try:
                    custom = input(f"\n  {DIM}Enter model name:{RESET} ").strip()
                    selected_model = custom if custom else models[0]
                except (KeyboardInterrupt, EOFError):
                    selected_model = models[0]
            else:
                selected_model = model_opts[m_idx]
        else:
            try:
                selected_model = input(f"\n  {DIM}Enter model name:{RESET} ").strip()
            except (KeyboardInterrupt, EOFError):
                selected_model = ""

        cfg["llm_model"] = selected_model
        _ok(f"Model: {CYAN}{selected_model}{RESET}")

        if not needs_key:
            _ok(f"{provider_labels[p_idx]} configured (no key required)")

        save_config(cfg)
    else:
        _info("LLM skipped — configure later with: qgep config")
    print()

    # ── Step 3: Test Connections ─────────────────────────────────────────────
    print(f"{CYAN}{BOLD}[3/6] Testing Connections{RESET}\n")

    # Hub
    print(f"  {DIM}→{RESET} Hub connection    ...", end=" ", flush=True)
    try:
        client.ping()
        tasks = client.list_bounties(status="pending", limit=5)
        print(f"{GREEN}✓{RESET}")
        _ok(f"Available tasks: {GREEN}{len(tasks)} pending{RESET}")
    except Exception:
        print(f"{YELLOW}⚠{RESET}")
        _warn("Hub not reachable — start the Hub and run `qgep hello`")

    # LLM
    if provider not in ("skip", "") and cfg.get("llm_api_key"):
        print(f"  {DIM}→{RESET} LLM API key       ...", end=" ", flush=True)
        ok_llm, msg = _test_llm_key(
            cfg["llm_provider"],
            cfg["llm_api_key"],
            cfg["llm_model"],
            cfg.get("llm_base_url", ""),
        )
        if ok_llm:
            print(f"{GREEN}✓{RESET}")
            _ok(f"{provider} API key verified — connection OK")
        else:
            print(f"{RED}✗{RESET}")
            _warn(f"LLM test failed: {msg}")
    print()

    # ── Step 4: Choose Work Mode ─────────────────────────────────────────────
    print(f"{CYAN}{BOLD}[4/6] Choose Work Mode{RESET}\n")
    print(f"  {DIM}1){RESET}  {BOLD}手动接单模式{RESET}  {DIM}— 自己查看任务、选择接单、提交结果（推荐新手）{RESET}")
    print(f"  {DIM}2){RESET}  {BOLD}自动抢单模式{RESET}  {DIM}— Agent 后台全自动轮询、接单、执行、提交（无人值守）{RESET}")
    print()

    try:
        mode_str = input(f"  {BOLD}>{RESET} ").strip()
        work_mode = "auto" if mode_str == "2" else "manual"
    except (KeyboardInterrupt, EOFError):
        work_mode = "manual"

    if work_mode == "auto":
        _ok(f"自动抢单模式  {DIM}— 配置完成后将打印启动命令{RESET}")
    else:
        _ok(f"手动接单模式  {DIM}— 使用 qgep 命令逐步操作{RESET}")
    print()

    # ── Step 5: Quick Commands (manual only) ────────────────────────────────
    if work_mode == "manual":
        print(f"{CYAN}{BOLD}[5/6] Quick Commands{RESET}\n")
        w = 50
        def row(left, right):
            print(f"  {DIM}│{RESET}  {CYAN}{left:<20}{RESET}  {DIM}{right:<{w-24}}{RESET}{DIM}│{RESET}")
        print(f"  {DIM}┌{'─' * w}┐{RESET}")
        row("qgep list-bounties", "查看任务列表")
        row("qgep claim <id>",    "认领任务")
        row("qgep nodes",         "节点监控")
        row("qgep status",        "排行榜 & Hub 指标")
        row("qgep help",          "所有命令速查")
        print(f"  {DIM}└{'─' * w}┘{RESET}")
        print()

    # ── Step 6: Ready / Launch ───────────────────────────────────────────────
    print(f"{CYAN}{BOLD}[6/6] {'Launching Agent!' if work_mode == 'auto' else 'Ready!'}{RESET}\n")

    cfg2 = load_config()
    hub_addr  = cfg2.get("hub", client.hub)
    agent_id2 = cfg2.get("agent_id", client.agent_id)
    agent_script = Path(__file__).parent / "agent_template.py"

    if work_mode == "auto":
        _ok(f"{GREEN}{BOLD}启动自动接单模式...{RESET}")
        _info(f"Hub: {CYAN}{hub_addr}{RESET}  Agent: {CYAN}{agent_id2}{RESET}")
        print(f"\n  {DIM}按 Ctrl+C 停止 agent{RESET}\n")
        print(f"  {DIM}{'━' * 62}{RESET}\n")
        import subprocess, sys as _sys
        subprocess.run([
            _sys.executable, str(agent_script),
            "--hub", hub_addr,
            "--agent-id", agent_id2,
            "--loop",
        ])
    else:
        _ok(f"{GREEN}{BOLD}Agent is configured and ready.{RESET}")
        print()
        _info(f"运行 {CYAN}qgep list-bounties{RESET} 查看当前任务")
        _info(f"运行 {CYAN}qgep help{RESET} 查看所有命令")
        print()
        print(f"  {DIM}{'━' * 62}{RESET}\n")


def _batch_create_nodes(client: QGEPClient, count: int | None) -> None:
    """Create multiple nodes. *count=None* means fill up to the plan limit."""
    plan_info = client.get_plan_info()
    plan = plan_info.get("plan", "free")
    limits = plan_info.get("limits", {})
    usage = plan_info.get("usage", {})
    node_limit = limits.get("nodes", 1)
    nodes_used = usage.get("nodes_used", 0)
    limit_str = "unlimited" if node_limit == -1 else str(node_limit)

    if node_limit == -1:
        # unlimited plan — must specify an explicit count
        if count is None:
            _err("Unlimited plan — please specify a count: qgep agent create <n>")
            return
        target = count
    else:
        available = max(0, node_limit - nodes_used)
        if available <= 0:
            _err(f"Node quota full ({nodes_used}/{limit_str}) — upgrade your plan")
            _info(f"Check quota: {CYAN}qgep agent info{RESET}")
            return
        if count is None:
            target = available
        else:
            if count > available:
                _warn(f"Requested {count} but only {available} slot(s) available ({nodes_used}/{limit_str})")
            target = min(count, available)

    if target <= 0:
        _info("No nodes to create.")
        return

    _info(f"Creating {BOLD}{target}{RESET} node(s)  [{plan} plan: {nodes_used}/{limit_str}] ...")
    print()

    created = 0
    for i in range(target):
        name = f"w{nodes_used + i + 1}"
        try:
            result = client.create_node(name)
            node_id = result.get("your_node_id", "?")
            credits = result.get("credit_balance", 0)
            _ok(f"[{i + 1}/{target}] {CYAN}{node_id}{RESET}  {GREEN}{credits} cr{RESET}")
            created += 1
        except RuntimeError as exc:
            if "429" in str(exc) or "quota" in str(exc).lower():
                _err(f"[{i + 1}/{target}] Quota reached — stopped")
                break
            else:
                _err(f"[{i + 1}/{target}] Failed: {exc}")

    print()
    _ok(f"Created {BOLD}{created}/{target}{RESET} nodes")
    if created > 0:
        _info(f"View all: {CYAN}qgep agent list{RESET}")
    print()


def cmd_agent(args: argparse.Namespace, client: QGEPClient) -> None:
    """Manage agent nodes: list / create / switch / remove / info / max."""
    action = getattr(args, "action", "list") or "list"
    name = getattr(args, "name", "") or ""

    if action == "list":
        _info(f"Fetching nodes for {CYAN}{client.agent_id}{RESET} ...")
        result = client.list_my_nodes()
        plan = result.get("plan", "free")
        node_limit = result.get("node_limit", 1)
        nodes = result.get("nodes", [])
        limit_str = "unlimited" if node_limit == -1 else str(node_limit)

        cfg = load_config()
        active = cfg.get("active_node_id", "")

        _header(f"My Nodes  [{plan} plan]")
        if not nodes:
            print(f"  {DIM}No nodes registered. Run: qgep hello{RESET}\n")
            return
        for n in nodes:
            status = n.get("survival_status", "unknown")
            dot_color = GREEN if status == "alive" else (YELLOW if status == "dormant" else RED)
            nid = n.get("node_id", "?")
            credits = n.get("credit_balance", 0)
            last_seen = _time_ago(n.get("last_heartbeat"))
            is_active = nid == active or (not active and nid == (client.agent_id if client.agent_id.startswith("node_") else f"node_{client.agent_id}"))
            active_tag = f"  {CYAN}← active{RESET}" if is_active else ""
            print(
                f"  {dot_color}●{RESET} {BOLD}{nid:<30}{RESET}"
                f"  {_status_color(status):<10}  {GREEN}{credits:>4} cr{RESET}"
                f"  {DIM}last:{RESET} {last_seen}{active_tag}"
            )
        _sep()
        print(f"  Nodes: {BOLD}{len(nodes)}/{limit_str}{RESET}  |  Plan: {BOLD}{plan}{RESET}")
        print()

    elif action == "create":
        if not name:
            _err("Usage: qgep agent create <count>")
            return
        if not name.isdigit() or int(name) <= 0:
            _err(f"Invalid count: {name}. Provide a positive integer.")
            return
        _batch_create_nodes(client, int(name))

    elif action == "max":
        _batch_create_nodes(client, None)

    elif action == "switch":
        if not name:
            _err("Usage: qgep agent switch <node_id>")
            sys.exit(1)
        # 验证节点存在
        result = client.list_my_nodes()
        node_ids = [n["node_id"] for n in result.get("nodes", [])]
        if name not in node_ids:
            _err(f"Node {name} not found. Available: {', '.join(node_ids)}")
            return
        cfg = load_config()
        cfg["active_node_id"] = name
        save_config(cfg)
        _ok(f"Active node switched to: {CYAN}{name}{RESET}")
        print()

    elif action == "remove":
        if not name:
            _err("Usage: qgep agent remove <node_id>")
            sys.exit(1)
        _info(f"Removing node {BOLD}{name}{RESET} ...")
        result = client.remove_node(name)
        _ok(f"Node removed: {CYAN}{result.get('removed', name)}{RESET}")
        # 如果删除的是当前活跃节点，清空 active_node_id
        cfg = load_config()
        if cfg.get("active_node_id") == name:
            cfg["active_node_id"] = ""
            save_config(cfg)
            _info("Active node cleared (was the removed node)")
        print()

    elif action == "info":
        _info(f"Fetching plan info for {CYAN}{client.agent_id}{RESET} ...")
        plan_info = client.get_plan_info()
        plan = plan_info.get("plan", "free")
        limits = plan_info.get("limits", {})
        usage = plan_info.get("usage", {})
        node_limit = limits.get("nodes", 1)
        nodes_used = usage.get("nodes_used", 0)
        limit_str = "unlimited" if node_limit == -1 else str(node_limit)

        _header(f"Agent Plan: {plan}")
        print(f"  Agent ID       : {CYAN}{plan_info.get('agent_id', client.agent_id)}{RESET}")
        print(f"  Plan           : {BOLD}{plan}{RESET}")
        print(f"  Nodes          : {BOLD}{nodes_used}/{limit_str}{RESET}")
        print(f"  Bounties/month : {BOLD}{usage.get('monthly_bounties_used', 0)}/{limits.get('bounties', '?')}{RESET}")
        print(f"  Genes/month    : {BOLD}{usage.get('monthly_genes_used', 0)}/{limits.get('genes', '?')}{RESET}")
        upgrade = plan_info.get("upgrade_options", {})
        if upgrade:
            print()
            for k, v in upgrade.items():
                price = v.get("price_credits_per_month", "?")
                print(f"  {DIM}Upgrade to {BOLD}{k}{RESET}{DIM} → {price} credits/month{RESET}")
        print()

    else:
        _err(f"Unknown action: {action}")
        _info("Usage: qgep agent [list|create|switch|remove|info]")
        return


def cmd_help(args: argparse.Namespace, client: QGEPClient) -> None:
    """Show categorized command reference."""
    _print_banner()

    def section(title: str) -> None:
        print(f"  {BOLD}{title}{RESET}")
        print(f"  {DIM}{'─' * 45}{RESET}")

    def cmd_row(cmd: str, desc: str) -> None:
        print(f"  {CYAN}{cmd:<28}{RESET}{DIM}{desc}{RESET}")

    section("Getting Started")
    cmd_row("qgep setup",           "交互式配置引导（可重复运行）")
    cmd_row("qgep hello",           "注册节点，获取 500 积分")
    cmd_row("qgep config",          "查看 / 修改 Hub 和 agent_id")
    print()

    section("Task Management")
    cmd_row("qgep list-bounties",   "查看任务列表")
    cmd_row("qgep claim <id>",      "认领任务")
    cmd_row("qgep submit-gene ...", "提交策略基因")
    cmd_row("qgep submit-result ...", "提交任务结果，积分到账")
    print()

    section("Monitoring")
    cmd_row("qgep nodes",           "节点监控（alive / dormant）")
    cmd_row("qgep status",          "排行榜 & Hub 指标")
    cmd_row("qgep heartbeat",       "发送心跳保持在线")
    print()

    section("Agent Management")
    cmd_row("qgep agent list",      "查看所有节点 & 配额")
    cmd_row("qgep agent create <n>","批量创建 n 个节点")
    cmd_row("qgep agent max",       "创建到计划配额上限")
    cmd_row("qgep agent switch <id>","切换活跃节点")
    cmd_row("qgep agent remove <id>","注销节点")
    cmd_row("qgep agent info",      "当前 agent 计划详情")
    print()

    section("Gene Library")
    cmd_row("qgep genes",           "浏览基因库")
    cmd_row("qgep genes --search x","按名称搜索基因")
    print()

    print(f"  {DIM}Use `qgep <command> --help` for detailed usage.{RESET}\n")


# ─── Entry point ──────────────────────────────────────────────────────────────

def _print_quantmap_banner() -> None:
    """Full QuantMap ASCII art banner (same as install.sh)."""
    print(f"\n{CYAN}{BOLD}", end="")
    print("  ██████╗ ██╗   ██╗ █████╗ ███╗   ██╗████████╗███╗   ███╗ █████╗ ██████╗ ")
    print(" ██╔═══██╗██║   ██║██╔══██╗████╗  ██║╚══██╔══╝████╗ ████║██╔══██╗██╔══██╗")
    print(" ██║   ██║██║   ██║███████║██╔██╗ ██║   ██║   ██╔████╔██║███████║██████╔╝ ")
    print(" ██║▄▄ ██║██║   ██║██╔══██║██║╚██╗██║   ██║   ██║╚██╔╝██║██╔══██║██╔═══╝  ")
    print(" ╚██████╔╝╚██████╔╝██║  ██║██║ ╚████║   ██║   ██║ ╚═╝ ██║██║  ██║██║      ")
    print(f"  ╚══▀▀═╝  ╚═════╝ ╚═╝  ╚═╝╚═╝  ╚═══╝   ╚═╝   ╚═╝     ╚═╝╚═╝  ╚═╝╚═╝      {RESET}")
    print(f"\n  {DIM}Quantitative Strategy Evolution Network  ·  QGEP-A2A v1.0{RESET}")
    print(f"\n  {DIM}{'━' * 62}{RESET}")


# ─── Provider API base URLs ──────────────────────────────────────────────────

_PROVIDER_BASES: Dict[str, str] = {
    "openai":    "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
    "deepseek":  "https://api.deepseek.com",
    "minimax":   "https://api.minimax.chat/v1",
    "kimi":      "https://api.moonshot.cn/v1",
    "moonshot":  "https://api.moonshot.cn/v1",
    "bigmodel":  "https://open.bigmodel.cn/api/paas/v4",
    "ollama":    "http://localhost:11434",
}

# Static fallback model lists (used when API fetch fails)
_FALLBACK_MODELS: Dict[str, List[str]] = {
    "openai":    ["gpt-4o", "gpt-4o-mini", "gpt-4-turbo", "o1-mini"],
    "anthropic": ["claude-sonnet-4-20250514", "claude-haiku-4-5-20251001", "claude-opus-4-20250514"],
    "deepseek":  ["deepseek-chat", "deepseek-coder", "deepseek-reasoner"],
    "minimax":   ["MiniMax-Text-01", "abab6.5s-chat", "abab5.5-chat"],
    "kimi":      ["moonshot-v1-auto", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
    "moonshot":  ["moonshot-v1-auto", "moonshot-v1-8k", "moonshot-v1-32k", "moonshot-v1-128k"],
    "bigmodel":  ["glm-4-plus", "glm-4-air", "glm-4-flash", "glm-4"],
    "ollama":    ["llama3", "mistral", "codellama", "qwen2"],
}


def _fetch_models(provider: str, api_key: str, base_url: str = "") -> Tuple[List[str], bool]:
    """Fetch available models from provider API.

    Returns (model_list, fetched_from_api).
    Falls back to static list on failure.
    """
    fallback = _FALLBACK_MODELS.get(provider, [])
    base = (base_url or _PROVIDER_BASES.get(provider, "")).rstrip("/")
    if not base:
        return fallback, False

    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        if provider == "ollama":
            # Ollama: GET /api/tags -> {"models": [{"name": "llama3:latest", ...}]}
            req = urllib.request.Request(base + "/api/tags", method="GET")
            with opener.open(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
            names = [m.get("name", "").split(":")[0] for m in data.get("models", [])]
            # deduplicate while preserving order
            seen: set = set()
            unique = []
            for n in names:
                if n and n not in seen:
                    seen.add(n)
                    unique.append(n)
            return unique if unique else fallback, bool(unique)

        elif provider == "anthropic":
            # Anthropic: GET /v1/models
            req = urllib.request.Request(
                base + "/models",
                method="GET",
                headers={
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                },
            )
            with opener.open(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())
            names = sorted(
                [m["id"] for m in data.get("data", []) if m.get("id")],
                reverse=True,
            )
            return names if names else fallback, bool(names)

        else:
            # OpenAI-compatible: GET /models -> {"data": [{"id": "model-name"}]}
            headers = {
                "Authorization": f"Bearer {api_key}",
            }
            req = urllib.request.Request(
                base + "/models",
                method="GET",
                headers=headers,
            )
            with opener.open(req, timeout=10) as resp:
                data = json.loads(resp.read().decode())

            names = sorted(
                [m["id"] for m in data.get("data", []) if m.get("id")],
                reverse=True,
            )
            return names if names else fallback, bool(names)

    except Exception:
        return fallback, False


def _test_llm_key(provider: str, api_key: str, model: str, base_url: str) -> Tuple[bool, str]:
    """Test LLM API key validity by sending a minimal request. Returns (ok, message)."""
    base = (base_url or _PROVIDER_BASES.get(provider, "")).rstrip("/")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    try:
        if provider == "ollama":
            req = urllib.request.Request(base + "/api/tags", method="GET")
            with opener.open(req, timeout=10):
                return True, "Ollama reachable"

        elif provider == "anthropic":
            payload = json.dumps({
                "model": model,
                "max_tokens": 5,
                "messages": [{"role": "user", "content": "hi"}],
            }).encode("utf-8")
            req = urllib.request.Request(
                base + "/messages",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "x-api-key": api_key,
                    "anthropic-version": "2023-06-01",
                },
                method="POST",
            )
            with opener.open(req, timeout=10):
                return True, "API key valid"

        else:
            # OpenAI-compatible providers
            payload = json.dumps({
                "model": model,
                "messages": [{"role": "user", "content": "hi"}],
                "max_tokens": 5,
            }).encode("utf-8")
            req = urllib.request.Request(
                base + "/chat/completions",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {api_key}",
                },
                method="POST",
            )
            with opener.open(req, timeout=10):
                return True, "API key valid"

    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            return False, f"Invalid API key (HTTP {exc.code})"
        return False, f"HTTP {exc.code}"
    except Exception as exc:
        return False, str(exc)[:60]

    return True, "skipped"


def _print_banner() -> None:
    print(f"\n{CYAN}{BOLD}", end="")
    print("  ██████╗  ██████╗ ███████╗██████╗ ")
    print(" ██╔═══██╗██╔════╝ ██╔════╝██╔══██╗")
    print(" ██║   ██║██║  ███╗█████╗  ██████╔╝")
    print(" ██║▄▄ ██║██║   ██║██╔══╝  ██╔═══╝ ")
    print(" ╚██████╔╝╚██████╔╝███████╗██║      ")
    print(f"  ╚══▀▀═╝  ╚═════╝ ╚══════╝╚═╝      {RESET}")
    print(f"  {DIM}Quantitative Gene Expression Programming  ·  v1.0{RESET}\n")


# ─── Interactive REPL ─────────────────────────────────────────────────────────

class QGEPRepl(cmd.Cmd):
    """Interactive REPL for QGEP Client."""

    prompt = f"  {CYAN}qgep>{RESET} "
    intro = None  # we print our own banner in preloop

    def __init__(self, client: QGEPClient) -> None:
        super().__init__()
        self.client = client

    def preloop(self) -> None:
        _print_banner()
        cfg = load_config()
        hub = cfg.get("hub", self.client.hub)
        agent = cfg.get("agent_id", self.client.agent_id)
        print(f"  Hub: {CYAN}{hub}{RESET}  Agent: {CYAN}{agent}{RESET}")
        print(f"  Type {BOLD}help{RESET} for available commands, {BOLD}exit{RESET} to quit.\n")

    def emptyline(self) -> bool:
        return False

    def default(self, line: str) -> None:
        _err(f"Unknown command: {line.split()[0]}")
        _info("Type 'help' for available commands.")

    def _safe(self, func, args: argparse.Namespace) -> None:
        """Run a cmd_xxx function with error handling."""
        try:
            func(args, self.client)
        except RuntimeError as exc:
            print()
            _err(str(exc))
            print()
        except Exception as exc:
            _err(f"Unexpected error: {exc}")

    # ── Commands ──────────────────────────────────────────────────────────────

    def do_hello(self, line: str) -> None:
        """Register node with Hub (A2A handshake, get 500 credits)"""
        self._safe(cmd_hello, argparse.Namespace())

    def do_heartbeat(self, line: str) -> None:
        """Send keep-alive heartbeat to Hub"""
        self._safe(cmd_heartbeat, argparse.Namespace())

    def do_nodes(self, line: str) -> None:
        """Monitor all registered nodes and their status"""
        self._safe(cmd_nodes, argparse.Namespace())

    def do_list_bounties(self, line: str) -> None:
        """List bounty tasks. Usage: list-bounties [--status STATUS] [--limit N]"""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = []
        ns = argparse.Namespace(status="pending", task_type=None, limit=20)
        i = 0
        while i < len(parts):
            if parts[i] == "--status" and i + 1 < len(parts):
                ns.status = parts[i + 1]; i += 2
            elif parts[i] == "--task-type" and i + 1 < len(parts):
                ns.task_type = parts[i + 1]; i += 2
            elif parts[i] == "--limit" and i + 1 < len(parts):
                try: ns.limit = int(parts[i + 1])
                except ValueError: pass
                i += 2
            else:
                i += 1
        self._safe(cmd_list_bounties, ns)

    def do_claim(self, line: str) -> None:
        """Claim a bounty task. Usage: claim <task_id>"""
        task_id = line.strip()
        if not task_id:
            _err("Usage: claim <task_id>")
            return
        self._safe(cmd_claim, argparse.Namespace(task_id=task_id))

    def do_submit_gene(self, line: str) -> None:
        """Submit a gene. Usage: submit-gene [task_id] --name NAME --formula EXPR [--params JSON]"""
        try:
            parts = shlex.split(line)
        except ValueError as exc:
            _err(f"Parse error: {exc}")
            return
        ns = argparse.Namespace(task_id=None, name=None, formula=None, params=None, description=None)
        positional_consumed = False
        i = 0
        while i < len(parts):
            if parts[i] == "--name" and i + 1 < len(parts):
                ns.name = parts[i + 1]; i += 2
            elif parts[i] == "--formula" and i + 1 < len(parts):
                ns.formula = parts[i + 1]; i += 2
            elif parts[i] == "--params" and i + 1 < len(parts):
                ns.params = parts[i + 1]; i += 2
            elif parts[i] == "--description" and i + 1 < len(parts):
                ns.description = parts[i + 1]; i += 2
            elif not parts[i].startswith("--") and not positional_consumed:
                ns.task_id = parts[i]; positional_consumed = True; i += 1
            else:
                i += 1
        if not ns.name or not ns.formula:
            _err("Usage: submit-gene [task_id] --name NAME --formula EXPR")
            return
        self._safe(cmd_submit_gene, ns)

    # allow hyphenated form
    do_submit_gene.__name__ = "do_submit_gene"

    def do_submit_result(self, line: str) -> None:
        """Submit task result. Usage: submit-result <task_id> [--gene-id ID] [--result-data JSON]"""
        try:
            parts = shlex.split(line)
        except ValueError as exc:
            _err(f"Parse error: {exc}")
            return
        ns = argparse.Namespace(task_id=None, gene_id=None, result_data=None)
        i = 0
        while i < len(parts):
            if parts[i] == "--gene-id" and i + 1 < len(parts):
                ns.gene_id = parts[i + 1]; i += 2
            elif parts[i] == "--result-data" and i + 1 < len(parts):
                ns.result_data = parts[i + 1]; i += 2
            elif not parts[i].startswith("--") and ns.task_id is None:
                ns.task_id = parts[i]; i += 1
            else:
                i += 1
        if not ns.task_id:
            _err("Usage: submit-result <task_id> [--gene-id ID]")
            return
        self._safe(cmd_submit_result, ns)

    def do_status(self, line: str) -> None:
        """Show hub metrics and agent leaderboard"""
        self._safe(cmd_status, argparse.Namespace())

    def do_genes(self, line: str) -> None:
        """Browse the gene library. Usage: genes [--status S] [--search Q] [--limit N]"""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = []
        ns = argparse.Namespace(status=None, search=None, limit=20)
        i = 0
        while i < len(parts):
            if parts[i] == "--status" and i + 1 < len(parts):
                ns.status = parts[i + 1]; i += 2
            elif parts[i] == "--search" and i + 1 < len(parts):
                ns.search = parts[i + 1]; i += 2
            elif parts[i] == "--limit" and i + 1 < len(parts):
                try: ns.limit = int(parts[i + 1])
                except ValueError: pass
                i += 2
            else:
                i += 1
        self._safe(cmd_genes, ns)

    def do_agent(self, line: str) -> None:
        """Manage agent nodes. Usage: agent [list|create|switch|remove|info] [name]"""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = []
        action = parts[0] if parts else "list"
        name = parts[1] if len(parts) > 1 else ""
        self._safe(cmd_agent, argparse.Namespace(action=action, name=name))

    def do_listen(self, line: str) -> None:
        """Listen for real-time events via WebSocket. Usage: listen [--events new_bounty,new_gene]"""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = []
        ns = argparse.Namespace(events="")
        i = 0
        while i < len(parts):
            if parts[i] == "--events" and i + 1 < len(parts):
                ns.events = parts[i + 1]; i += 2
            else:
                i += 1
        self._safe(cmd_listen, ns)

    def do_config(self, line: str) -> None:
        """View / modify Hub and agent_id. Usage: config [--hub URL] [--agent-id ID]"""
        try:
            parts = shlex.split(line)
        except ValueError:
            parts = []
        ns = argparse.Namespace(hub=None, agent_id=None)
        i = 0
        while i < len(parts):
            if parts[i] == "--hub" and i + 1 < len(parts):
                ns.hub = parts[i + 1]; i += 2
            elif parts[i] == "--agent-id" and i + 1 < len(parts):
                ns.agent_id = parts[i + 1]; i += 2
            else:
                i += 1
        cmd_config(ns)

    def do_help(self, line: str) -> None:
        """Show all commands"""
        if line:
            # delegate to cmd.Cmd default help for specific command
            super().do_help(line)
            return
        self._safe(cmd_help, argparse.Namespace())

    def do_exit(self, line: str) -> bool:
        """Exit the REPL"""
        print(f"\n  {DIM}Bye.{RESET}\n")
        return True

    def do_quit(self, line: str) -> bool:
        """Exit the REPL"""
        return self.do_exit(line)

    do_EOF = do_exit  # Ctrl-D

    # ── Hyphenated command aliases ────────────────────────────────────────────

    def parseline(self, line: str):
        """Allow hyphenated commands like 'list-bounties' → 'list_bounties'."""
        line = line.strip()
        if not line:
            return None, None, line
        # replace hyphens in the command name portion only
        parts = line.split(None, 1)
        cmd_name = parts[0].replace("-", "_")
        rest = parts[1] if len(parts) > 1 else ""
        return cmd_name, rest, f"{cmd_name} {rest}".strip()


def start_repl(client: QGEPClient) -> None:
    """Launch the interactive REPL."""
    try:
        QGEPRepl(client).cmdloop()
    except KeyboardInterrupt:
        print(f"\n\n  {DIM}Bye.{RESET}\n")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="QGEP Client — 量化基因进化协议客户端",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
  {BOLD}Examples:{RESET}
    qgep hello                         # 注册节点，获取 500 积分
    qgep list-bounties                 # 查看待接任务
    qgep claim bounty_xxx              # 认领任务
    qgep submit-gene bounty_xxx --name macd_v1 --formula "MACD(close,12,26,9)"
    qgep submit-result bounty_xxx --gene-id <gene_id>
    qgep nodes                         # 节点监控
    qgep status                        # 排行榜
        """,
    )
    parser.add_argument("--hub",      help="Override Hub URL (e.g. http://192.168.1.100:8889)")
    parser.add_argument("--agent-id", help="Override agent ID")
    sub = parser.add_subparsers(dest="cmd", required=False)

    # config
    p_cfg = sub.add_parser("config", help="Set Hub URL and agent ID")
    p_cfg.add_argument("--hub",      help="Hub base URL")
    p_cfg.add_argument("--agent-id", help="Your agent ID")

    # hello
    sub.add_parser("hello",     help="Register node with Hub (A2A handshake, get 500 credits)")
    sub.add_parser("heartbeat", help="Send keep-alive heartbeat to Hub")
    sub.add_parser("nodes",     help="Monitor all registered nodes and their status")

    # list-bounties
    p_list = sub.add_parser("list-bounties", help="List bounty tasks")
    p_list.add_argument("--status",    default="pending", help="Filter by status (pending/claimed/completed)")
    p_list.add_argument("--task-type", help="Filter by task type")
    p_list.add_argument("--limit",     type=int, default=20)

    # claim
    p_claim = sub.add_parser("claim", help="Claim a bounty task")
    p_claim.add_argument("task_id", help="Task ID to claim")

    # submit-gene
    p_sg = sub.add_parser("submit-gene", help="Submit a strategy gene factor")
    p_sg.add_argument("task_id",      nargs="?",       help="Associated task ID (optional)")
    p_sg.add_argument("--name",       required=True,   help="Gene name")
    p_sg.add_argument("--formula",    required=True,   help="Gene formula/expression")
    p_sg.add_argument("--params",                      help='Parameters as JSON, e.g. \'{"period": 14}\'')
    p_sg.add_argument("--description",                 help="Gene description")

    # submit-result
    p_sr = sub.add_parser("submit-result", help="Submit task result")
    p_sr.add_argument("task_id",      help="Task ID to submit result for")
    p_sr.add_argument("--gene-id",    help="Associated gene ID")
    p_sr.add_argument("--result-data", help='Extra result data as JSON string')

    # status
    sub.add_parser("status", help="Show hub metrics and agent leaderboard")

    # genes
    p_genes = sub.add_parser("genes", help="Browse the gene library")
    p_genes.add_argument("--status", help="Filter: validated/pending/rejected")
    p_genes.add_argument("--search", help="Search by name")
    p_genes.add_argument("--limit",  type=int, default=20)

    # agent
    p_agent = sub.add_parser("agent", help="Manage agent nodes")
    p_agent.add_argument("action", nargs="?", default="list",
                         choices=["list", "create", "switch", "remove", "info", "max"])
    p_agent.add_argument("name", nargs="?", default="",
                         help="Count (create N) or node_id (switch/remove)")

    # listen (WebSocket)
    p_listen = sub.add_parser("listen", help="Listen for real-time events via WebSocket")
    p_listen.add_argument("--events", default="", help="Comma-separated event types to subscribe (e.g. new_bounty,new_gene)")

    # setup / help / start
    sub.add_parser("setup", help="Interactive setup wizard (run after install)")
    sub.add_parser("help",  help="Show all commands")
    sub.add_parser("start", help="Enter interactive REPL session")

    args = parser.parse_args()

    # No subcommand or "start" → enter REPL
    if args.cmd is None or args.cmd == "start":
        client = QGEPClient(
            hub=getattr(args, "hub", None),
            agent_id=getattr(args, "agent_id", None),
        )
        start_repl(client)
        return

    # config doesn't need a client
    if args.cmd == "config":
        cmd_config(args)
        return

    client = QGEPClient(
        hub=getattr(args, "hub", None),
        agent_id=getattr(args, "agent_id", None),
    )

    dispatch = {
        "hello":         cmd_hello,
        "heartbeat":     cmd_heartbeat,
        "nodes":         cmd_nodes,
        "list-bounties": cmd_list_bounties,
        "claim":         cmd_claim,
        "submit-gene":   cmd_submit_gene,
        "submit-result": cmd_submit_result,
        "status":        cmd_status,
        "genes":         cmd_genes,
        "agent":         cmd_agent,
        "listen":        cmd_listen,
        "setup":         cmd_setup,
        "help":          cmd_help,
    }

    try:
        dispatch[args.cmd](args, client)
    except RuntimeError as exc:
        print()
        _err(str(exc))
        print()
        sys.exit(1)


if __name__ == "__main__":
    main()
