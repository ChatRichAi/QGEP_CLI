#!/usr/bin/env python3
"""
Base agent utilities for Quant EvoMap multi-agent workers.
Supports both HTTP polling (fallback) and WebSocket push.
"""

from __future__ import annotations

import argparse
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class AgentConfig:
    agent_id: str
    role: str
    api_base: str = "http://127.0.0.1:8889/api/v1"
    poll_interval: int = 30
    use_websocket: bool = True


class BaseAgent:
    def __init__(self, config: AgentConfig):
        self.config = config
        self.running = True
        self._event_handlers: Dict[str, List[Callable]] = {}
        self._ws_connected = False
        self._ws_thread: Optional[threading.Thread] = None

    # ── HTTP helpers (unchanged) ─────────────────────────────────────────────

    def _request(self, method: str, path: str, data: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        url = f"{self.config.api_base}{path}"
        body = None
        headers = {"Content-Type": "application/json"}
        if data is not None:
            body = json.dumps(data).encode("utf-8")
        req = urllib.request.Request(url, data=body, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read().decode("utf-8")
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8")
            raise RuntimeError(f"HTTP {exc.code} {url}: {payload}") from exc

    def get(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if params:
            encoded = urllib.parse.urlencode(params)
            return self._request("GET", f"{path}?{encoded}")
        return self._request("GET", path)

    def post(self, path: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        return self._request("POST", path, payload)

    def claim_next_bounty(self, task_type: Optional[str] = None) -> Optional[Dict[str, Any]]:
        bounties = self.get("/bounties", {"status": "pending"}).get("items", [])
        for bounty in bounties:
            if task_type and bounty.get("task_type") != task_type:
                continue
            try:
                self.post(f"/bounties/{bounty['task_id']}/claim", {"agent_id": self.config.agent_id})
                return bounty
            except RuntimeError:
                continue
        return None

    # ── Event handler registration ───────────────────────────────────────────

    def on_event(self, event_type: str, handler: Callable) -> None:
        """Register a handler for a specific event type."""
        self._event_handlers.setdefault(event_type, []).append(handler)

    def _dispatch_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Dispatch an event to all registered handlers."""
        for handler in self._event_handlers.get(event_type, []):
            try:
                handler(payload)
            except Exception as exc:
                logger.error("Event handler error (%s): %s", event_type, exc)

    # ── WebSocket listener ───────────────────────────────────────────────────

    def _ws_url(self) -> str:
        """Derive WebSocket URL from api_base."""
        base = self.config.api_base
        # http://host:port/api/v1 -> ws://host:port/ws/{node_id}
        base = base.replace("/api/v1", "").replace("/api", "")
        base = base.replace("https://", "wss://").replace("http://", "ws://")
        return f"{base}/ws/{self.config.agent_id}"

    def _start_ws_listener(self) -> None:
        """Start WebSocket listener in a background thread."""
        if self._ws_thread and self._ws_thread.is_alive():
            return
        self._ws_thread = threading.Thread(target=self._ws_loop, daemon=True, name=f"ws-{self.config.agent_id}")
        self._ws_thread.start()

    def _ws_loop(self) -> None:
        """Background thread: connect to Hub WebSocket with exponential backoff."""
        try:
            import asyncio
            import websockets
        except ImportError:
            logger.warning("websockets not installed, WS listener disabled")
            return

        backoff = 1.0
        max_backoff = 60.0

        async def _run():
            nonlocal backoff
            ws_url = self._ws_url()
            subscribed_events = list(self._event_handlers.keys())

            while self.running:
                try:
                    async with websockets.connect(ws_url) as ws:
                        self._ws_connected = True
                        backoff = 1.0
                        logger.info("WS connected to %s", ws_url)

                        # Subscribe to events we have handlers for
                        if subscribed_events:
                            await ws.send(json.dumps({
                                "type": "subscribe",
                                "events": subscribed_events,
                            }))

                        while self.running:
                            try:
                                raw = await asyncio.wait_for(ws.recv(), timeout=45)
                                data = json.loads(raw)
                                msg_type = data.get("msg_type", data.get("type", ""))
                                payload = data.get("payload", data)
                                if msg_type:
                                    self._dispatch_event(msg_type, payload)
                            except asyncio.TimeoutError:
                                # Send ping to keep alive
                                await ws.send(json.dumps({"type": "ping"}))

                except Exception as exc:
                    self._ws_connected = False
                    if self.running:
                        logger.warning("WS disconnected (%s), reconnect in %.0fs", exc, backoff)
                        await asyncio.sleep(backoff)
                        backoff = min(backoff * 2, max_backoff)

        asyncio.run(_run())

    # ── Main loop ────────────────────────────────────────────────────────────

    def run_once(self) -> Dict[str, Any]:
        raise NotImplementedError

    def run_forever(self) -> None:
        # Start WebSocket listener if enabled and we have event handlers
        if self.config.use_websocket and self._event_handlers:
            self._start_ws_listener()

        while self.running:
            try:
                result = self.run_once()
                print(json.dumps({"agent": self.config.agent_id, "result": result}, ensure_ascii=True))
            except Exception as exc:  # pylint: disable=broad-except
                print(json.dumps({"agent": self.config.agent_id, "error": str(exc)}, ensure_ascii=True))
            time.sleep(self.config.poll_interval)


def common_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--api-base", default="http://127.0.0.1:8889/api/v1")
    parser.add_argument("--poll-interval", type=int, default=30)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--no-ws", action="store_true", help="Disable WebSocket, use polling only")
    return parser
