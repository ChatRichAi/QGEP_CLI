"""
Distributed Validation Consensus.

Manages validation sessions where multiple online validators independently
verify a gene, then consensus is reached via majority vote + Sharpe threshold.
"""

from __future__ import annotations

import logging
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from event_bus import ConnectionManager, EventType, MessageEnvelope

logger = logging.getLogger(__name__)

# Consensus thresholds
MIN_VOTES = 3
PASS_RATIO = 0.5       # >50% must vote pass
SHARPE_THRESHOLD = 0.5  # average Sharpe must exceed this


@dataclass
class Vote:
    validator_id: str
    passed: bool
    sharpe_ratio: float
    timestamp: float = field(default_factory=time.time)


@dataclass
class ValidationSession:
    session_id: str
    gene_id: str
    requester_id: str
    validators: List[str]
    votes: List[Vote] = field(default_factory=list)
    created_at: float = field(default_factory=time.time)
    timeout: float = 300.0  # 5 minute deadline
    resolved: bool = False
    consensus_result: Optional[Dict[str, Any]] = None


class ValidationConsensus:
    """Manages distributed validation sessions."""

    def __init__(self, ws_manager: ConnectionManager, db_path: str) -> None:
        self.ws_manager = ws_manager
        self.db_path = db_path
        self.sessions: Dict[str, ValidationSession] = {}  # keyed by gene_id

    def _select_validators(self, count: int = 3) -> List[str]:
        """Select top-reputation online validators.

        Mirrors step1_p2p_network.CollaborativeEvolver._select_validators.
        """
        conn = sqlite3.connect(self.db_path)
        # Get online + ws-connected nodes, prefer those with higher reputation
        rows = conn.execute(
            """SELECT a.node_id, COALESCE(r.score, 50) as rep
               FROM a2a_nodes a
               LEFT JOIN agent_reputation r ON a.agent_id = r.agent_id
               WHERE a.ws_connected = 1 AND a.survival_status = 'alive'
               ORDER BY rep DESC
               LIMIT ?""",
            (count * 2,),  # fetch extras in case some are offline
        ).fetchall()
        conn.close()

        # Filter to nodes actually connected via WS
        selected = []
        for node_id, rep in rows:
            if self.ws_manager.is_connected(node_id):
                selected.append(node_id)
                if len(selected) >= count:
                    break
        return selected

    async def request_validation(self, gene_id: str, requester_id: str = "") -> Dict[str, Any]:
        """Start a distributed validation session for a gene.

        Selects top-reputation online validators, sends them VALIDATE messages,
        and returns session info.
        """
        validators = self._select_validators(MIN_VOTES)
        session_id = f"vs_{gene_id}_{int(time.time())}"

        session = ValidationSession(
            session_id=session_id,
            gene_id=gene_id,
            requester_id=requester_id,
            validators=validators,
        )
        self.sessions[gene_id] = session

        # Send validation requests to selected validators
        for vid in validators:
            envelope = MessageEnvelope(
                msg_type=EventType.VALIDATE,
                sender_id=requester_id or "hub",
                payload={
                    "gene_id": gene_id,
                    "session_id": session_id,
                    "requester": requester_id,
                },
                target_id=vid,
            )
            await self.ws_manager.send_to(vid, envelope)

        logger.info("Validation session %s started for gene %s with %d validators",
                     session_id, gene_id, len(validators))

        return {
            "session_id": session_id,
            "gene_id": gene_id,
            "validators": validators,
        }

    def submit_vote(self, gene_id: str, validator_id: str,
                    passed: bool, sharpe_ratio: float) -> Dict[str, Any]:
        """Record a validation vote and check for consensus."""
        session = self.sessions.get(gene_id)
        if not session:
            return {"ok": False, "error": "no_active_session"}
        if session.resolved:
            return {"ok": False, "error": "session_already_resolved", "result": session.consensus_result}

        # Prevent duplicate votes
        existing = {v.validator_id for v in session.votes}
        if validator_id in existing:
            return {"ok": False, "error": "duplicate_vote"}

        vote = Vote(
            validator_id=validator_id,
            passed=passed,
            sharpe_ratio=sharpe_ratio,
        )
        session.votes.append(vote)
        logger.info("Vote received for gene %s from %s: passed=%s sharpe=%.3f (%d/%d)",
                     gene_id, validator_id, passed, sharpe_ratio,
                     len(session.votes), MIN_VOTES)

        # Check consensus
        result = self._check_consensus(gene_id)
        return {"ok": True, "votes_received": len(session.votes), "consensus": result}

    def _check_consensus(self, gene_id: str) -> Optional[Dict[str, Any]]:
        """Check if enough votes have been received to reach consensus.

        Consensus requires:
        1. At least MIN_VOTES votes
        2. >50% pass votes
        3. Average Sharpe > SHARPE_THRESHOLD
        """
        session = self.sessions.get(gene_id)
        if not session or len(session.votes) < MIN_VOTES:
            return None

        pass_count = sum(1 for v in session.votes if v.passed)
        total = len(session.votes)
        pass_ratio = pass_count / total
        avg_sharpe = sum(v.sharpe_ratio for v in session.votes) / total

        consensus_passed = pass_ratio > PASS_RATIO and avg_sharpe > SHARPE_THRESHOLD

        result = {
            "gene_id": gene_id,
            "passed": consensus_passed,
            "pass_ratio": pass_ratio,
            "avg_sharpe": avg_sharpe,
            "votes": total,
            "pass_votes": pass_count,
            "reject_votes": total - pass_count,
        }

        session.resolved = True
        session.consensus_result = result

        logger.info("Consensus for gene %s: %s (ratio=%.1f%%, sharpe=%.3f)",
                     gene_id, "PASSED" if consensus_passed else "REJECTED",
                     pass_ratio * 100, avg_sharpe)

        return result

    def list_sessions(self) -> List[Dict[str, Any]]:
        """List all active and resolved sessions."""
        now = time.time()
        result = []
        for gene_id, s in self.sessions.items():
            timed_out = (now - s.created_at) > s.timeout and not s.resolved
            result.append({
                "session_id": s.session_id,
                "gene_id": s.gene_id,
                "requester_id": s.requester_id,
                "validators": s.validators,
                "votes_received": len(s.votes),
                "resolved": s.resolved,
                "timed_out": timed_out,
                "consensus_result": s.consensus_result,
                "created_at": s.created_at,
            })
        return result
