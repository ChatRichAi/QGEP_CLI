"""
Multi-Agent Collaborative Evolver.

Adapted from step1_p2p_network.CollaborativeEvolver, but messages are
relayed through the Hub WebSocket event bus instead of direct P2P.

Provides:
- Task distribution (propose → claim → complete)
- Gene sharing across agents
- Distributed validation coordination
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Set

from event_bus import ConnectionManager, EventType, MessageEnvelope

logger = logging.getLogger(__name__)


@dataclass
class CollaborativeTask:
    """A collaborative task distributed among agents."""
    task_id: str
    title: str
    task_type: str
    difficulty: int = 3
    proposer_id: str = ""
    claimed_by: Optional[str] = None
    results: List[Dict[str, Any]] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)


class CollaborativeEvolver:
    """
    Coordinates multi-agent collaboration through the Hub WebSocket.

    Message types (from step1_p2p_network.MessageType):
    - TASK_PROPOSE:  Proposer broadcasts a new task
    - TASK_CLAIM:    Worker claims a task
    - TASK_COMPLETE: Worker submits result
    - SHARE_GENE:    Agent shares a gene discovery
    - VALIDATE:      Request distributed validation
    - VALIDATE_RESULT: Validation vote
    """

    def __init__(self, ws_manager: ConnectionManager) -> None:
        self.ws_manager = ws_manager
        # Active tasks being coordinated
        self.tasks: Dict[str, CollaborativeTask] = {}
        # Callbacks for task events
        self._on_task_complete_cb: Optional[Callable] = None

    # ── Task Distribution ────────────────────────────────────────────────────

    async def propose_task(self, task: Dict[str, Any], proposer_id: str = "hub") -> str:
        """Broadcast a new task proposal to all connected agents."""
        task_id = task.get("task_id", f"collab_{int(time.time())}")
        self.tasks[task_id] = CollaborativeTask(
            task_id=task_id,
            title=task.get("title", "Untitled"),
            task_type=task.get("type", "unknown"),
            difficulty=task.get("difficulty", 3),
            proposer_id=proposer_id,
        )

        await self.ws_manager.broadcast(
            EventType.TASK_PROPOSE,
            {"task": task, "task_id": task_id},
            sender_id=proposer_id,
        )
        logger.info("Proposed task: %s (%s)", task_id, task.get("title"))
        return task_id

    async def handle_task_claim(self, task_id: str, claimer_id: str) -> bool:
        """Process a task claim from an agent."""
        task = self.tasks.get(task_id)
        if not task or task.claimed_by:
            return False

        task.claimed_by = claimer_id
        await self.ws_manager.broadcast(
            EventType.TASK_CLAIM,
            {"task_id": task_id, "claimer": claimer_id},
            sender_id=claimer_id,
        )
        logger.info("Task %s claimed by %s", task_id, claimer_id)
        return True

    async def handle_task_complete(self, task_id: str, submitter_id: str, result: Dict[str, Any]) -> None:
        """Process a task completion from an agent."""
        task = self.tasks.get(task_id)
        if not task:
            return

        task.results.append({
            "submitter": submitter_id,
            "result": result,
            "timestamp": time.time(),
        })

        await self.ws_manager.broadcast(
            EventType.TASK_COMPLETE,
            {"task_id": task_id, "result": result, "submitter": submitter_id},
            sender_id=submitter_id,
        )
        logger.info("Task %s completed by %s", task_id, submitter_id)

        if self._on_task_complete_cb:
            self._on_task_complete_cb(task_id, result)

    # ── Gene Sharing ─────────────────────────────────────────────────────────

    async def share_gene_discovery(self, gene_id: str, gene_data: Dict[str, Any],
                                    discoverer_id: str) -> None:
        """Broadcast a newly discovered gene to all agents."""
        await self.ws_manager.broadcast(
            EventType.SHARE_GENE,
            {"gene_id": gene_id, "gene_data": gene_data, "discoverer": discoverer_id},
            sender_id=discoverer_id,
        )
        logger.info("Shared gene %s from %s", gene_id, discoverer_id)

    # ── Distributed Validation ───────────────────────────────────────────────

    async def request_validation(self, gene_id: str, requester_id: str,
                                  validator_ids: Optional[List[str]] = None) -> int:
        """Send validation requests to specific validators or broadcast.

        Returns number of requests sent.
        """
        payload = {
            "gene_id": gene_id,
            "requester": requester_id,
        }

        if validator_ids:
            sent = 0
            for vid in validator_ids:
                envelope = MessageEnvelope(
                    msg_type=EventType.VALIDATE,
                    sender_id=requester_id,
                    payload=payload,
                    target_id=vid,
                )
                if await self.ws_manager.send_to(vid, envelope):
                    sent += 1
            return sent
        else:
            return await self.ws_manager.broadcast(
                EventType.VALIDATE,
                payload,
                sender_id=requester_id,
            )

    # ── Process incoming relay messages ──────────────────────────────────────

    async def handle_relay_message(self, msg_type: str, payload: Dict[str, Any],
                                    sender_id: str) -> None:
        """Route relay messages from the event bus to appropriate handlers."""
        if msg_type == EventType.TASK_CLAIM:
            await self.handle_task_claim(payload.get("task_id", ""), sender_id)
        elif msg_type == EventType.TASK_COMPLETE:
            await self.handle_task_complete(
                payload.get("task_id", ""),
                sender_id,
                payload.get("result", {}),
            )

    # ── Status ───────────────────────────────────────────────────────────────

    def status(self) -> Dict[str, Any]:
        return {
            "active_tasks": len(self.tasks),
            "tasks": {
                tid: {
                    "title": t.title,
                    "type": t.task_type,
                    "claimed_by": t.claimed_by,
                    "results_count": len(t.results),
                }
                for tid, t in self.tasks.items()
            },
        }
