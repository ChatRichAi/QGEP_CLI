"""
WebSocket Event Bus for multi-agent collaboration.

Provides real-time event broadcasting and agent-to-agent message relay
through the Hub, replacing pure polling with push-based communication.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, Optional, Set

from fastapi import WebSocket

logger = logging.getLogger(__name__)


class EventType(str, Enum):
    """Hub-level event types broadcast over WebSocket."""
    NEW_BOUNTY = "new_bounty"
    NEW_GENE = "new_gene"
    NEW_CAPSULE = "new_capsule"
    BOUNTY_CLAIMED = "bounty_claimed"
    BOUNTY_COMPLETED = "bounty_completed"
    SKILL_SIGNAL = "skill_signal"
    EVOLUTION_EVENT = "evolution_event"
    AGENT_ONLINE = "agent_online"
    AGENT_OFFLINE = "agent_offline"
    # P2P collaboration messages (relayed through Hub)
    TASK_PROPOSE = "task_propose"
    TASK_CLAIM = "task_claim"
    TASK_COMPLETE = "task_complete"
    SHARE_GENE = "share_gene"
    VALIDATE = "validate"
    VALIDATE_RESULT = "validate_result"


@dataclass
class MessageEnvelope:
    """Wire format for all WebSocket messages.

    Compatible with step1_p2p_network.P2PMessage.to_dict() format,
    with an added ``target_id`` field for directed messaging.
    """
    msg_type: str           # EventType value or P2P MessageType value
    sender_id: str
    timestamp: float = field(default_factory=time.time)
    payload: Dict[str, Any] = field(default_factory=dict)
    target_id: str = "*"    # "*" = broadcast, specific node_id = directed

    def to_dict(self) -> Dict[str, Any]:
        return {
            "msg_type": self.msg_type,
            "sender_id": self.sender_id,
            "timestamp": self.timestamp,
            "payload": self.payload,
            "target_id": self.target_id,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> MessageEnvelope:
        return cls(
            msg_type=data.get("msg_type", ""),
            sender_id=data.get("sender_id", ""),
            timestamp=data.get("timestamp", time.time()),
            payload=data.get("payload", {}),
            target_id=data.get("target_id", "*"),
        )

    def compute_hash(self) -> str:
        """Compute dedup hash (matches P2PMessage.compute_hash logic)."""
        content = json.dumps({
            "type": self.msg_type,
            "sender": self.sender_id,
            "timestamp": self.timestamp,
            "payload": self.payload,
        }, sort_keys=True)
        return hashlib.sha256(content.encode()).hexdigest()[:16]


class _BoundedSet:
    """Fixed-size set backed by insertion-ordered dict for dedup."""

    def __init__(self, maxlen: int = 10_000):
        self._data: OrderedDict[str, None] = OrderedDict()
        self._maxlen = maxlen

    def __contains__(self, item: str) -> bool:
        return item in self._data

    def add(self, item: str) -> None:
        if item in self._data:
            return
        self._data[item] = None
        while len(self._data) > self._maxlen:
            self._data.popitem(last=False)


class ConnectionManager:
    """Manages WebSocket connections, subscriptions, and message routing."""

    def __init__(self) -> None:
        # node_id -> WebSocket
        self.active_connections: Dict[str, WebSocket] = {}
        # node_id -> set of EventType values they subscribe to
        self.subscriptions: Dict[str, Set[str]] = {}
        # dedup recently seen message hashes
        self._seen: _BoundedSet = _BoundedSet(maxlen=10_000)

    # ── Connection lifecycle ─────────────────────────────────────────────────

    async def connect(self, node_id: str, ws: WebSocket) -> None:
        await ws.accept()
        self.active_connections[node_id] = ws
        # Default: subscribe to all events
        self.subscriptions[node_id] = {e.value for e in EventType}
        logger.info("WS connected: %s (total: %d)", node_id, len(self.active_connections))

    def disconnect(self, node_id: str) -> None:
        self.active_connections.pop(node_id, None)
        self.subscriptions.pop(node_id, None)
        logger.info("WS disconnected: %s (total: %d)", node_id, len(self.active_connections))

    def is_connected(self, node_id: str) -> bool:
        return node_id in self.active_connections

    # ── Subscriptions ────────────────────────────────────────────────────────

    def subscribe(self, node_id: str, events: list[str]) -> None:
        if node_id not in self.subscriptions:
            self.subscriptions[node_id] = set()
        self.subscriptions[node_id].update(events)

    def unsubscribe(self, node_id: str, events: list[str]) -> None:
        if node_id in self.subscriptions:
            self.subscriptions[node_id] -= set(events)

    # ── Message sending ──────────────────────────────────────────────────────

    async def _safe_send(self, node_id: str, data: Dict[str, Any]) -> bool:
        ws = self.active_connections.get(node_id)
        if not ws:
            return False
        try:
            await ws.send_json(data)
            return True
        except Exception:
            self.disconnect(node_id)
            return False

    async def broadcast(self, event_type: str, payload: Dict[str, Any],
                        sender_id: str = "hub") -> int:
        """Push event to all subscribers. Returns number of recipients."""
        envelope = MessageEnvelope(
            msg_type=event_type,
            sender_id=sender_id,
            payload=payload,
        )
        msg_hash = envelope.compute_hash()
        if msg_hash in self._seen:
            return 0
        self._seen.add(msg_hash)

        data = envelope.to_dict()
        sent = 0
        for nid in list(self.active_connections):
            if nid == sender_id:
                continue
            subs = self.subscriptions.get(nid, set())
            if event_type in subs or "*" in subs:
                if await self._safe_send(nid, data):
                    sent += 1
        return sent

    async def send_to(self, node_id: str, envelope: MessageEnvelope) -> bool:
        """Send directly to a specific node."""
        msg_hash = envelope.compute_hash()
        if msg_hash in self._seen:
            return False
        self._seen.add(msg_hash)
        return await self._safe_send(node_id, envelope.to_dict())

    async def relay(self, envelope: MessageEnvelope) -> bool:
        """Relay an agent-to-agent message through the Hub.

        If target_id is "*", broadcasts to all subscribers.
        Otherwise sends directly to the target node.
        """
        msg_hash = envelope.compute_hash()
        if msg_hash in self._seen:
            return False
        self._seen.add(msg_hash)

        if envelope.target_id == "*":
            data = envelope.to_dict()
            for nid in list(self.active_connections):
                if nid == envelope.sender_id:
                    continue
                subs = self.subscriptions.get(nid, set())
                if envelope.msg_type in subs or "*" in subs:
                    await self._safe_send(nid, data)
            return True
        else:
            return await self._safe_send(envelope.target_id, envelope.to_dict())

    # ── Client message handling ──────────────────────────────────────────────

    async def handle_client_message(self, node_id: str, raw: str) -> None:
        """Process an incoming message from a connected client."""
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            return

        msg_type = data.get("type", "")

        if msg_type == "subscribe":
            events = data.get("events", [])
            self.subscribe(node_id, events)
        elif msg_type == "unsubscribe":
            events = data.get("events", [])
            self.unsubscribe(node_id, events)
        elif msg_type == "relay":
            envelope = MessageEnvelope.from_dict(data.get("envelope", data))
            envelope.sender_id = node_id  # enforce sender identity
            await self.relay(envelope)
        elif msg_type == "ping":
            await self._safe_send(node_id, {"type": "pong", "timestamp": time.time()})

    # ── Stats ────────────────────────────────────────────────────────────────

    def status(self) -> Dict[str, Any]:
        return {
            "connected_count": len(self.active_connections),
            "connected_nodes": list(self.active_connections.keys()),
            "subscriptions": {
                nid: sorted(subs) for nid, subs in self.subscriptions.items()
            },
        }
