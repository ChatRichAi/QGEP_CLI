#!/usr/bin/env python3
"""
QuantClaw Bounty Generator — Gap 3: Auto-create bounties from skill signals.

Reads skill_signals/*/latest.json and converts detected problems into
BountyTask entries via the Hub, ensuring agents always have work to do.

Signal → Bounty mapping:
  api_timeout / data_stale / auth_error  → repair bounty (100 credits)
  low_confidence / unstructured_output   → optimize bounty (200 credits)
  market_gap / capability_gap            → innovate bounty (300 credits)
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from signal_emitter import SignalScanner, SIGNAL_GENE_MAP
from evolution_ecosystem import BountyTask, QuantClawEvolutionHub, TaskStatus


# Bounty templates keyed by signal name
BOUNTY_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "api_timeout": {
        "title": "Repair {skill}: API timeout",
        "description": "The {skill} skill encountered an API timeout. Investigate the data source, add retry/fallback logic.",
        "task_type": "repair_skill",
        "reward_credits": 100,
        "difficulty": 2,
    },
    "auth_error": {
        "title": "Repair {skill}: authentication failure",
        "description": "The {skill} skill failed authentication (401/403). Check API key rotation or endpoint changes.",
        "task_type": "repair_skill",
        "reward_credits": 100,
        "difficulty": 2,
    },
    "rate_limit": {
        "title": "Repair {skill}: rate limit hit",
        "description": "The {skill} skill hit rate limits. Implement request throttling or use a different API tier.",
        "task_type": "repair_skill",
        "reward_credits": 100,
        "difficulty": 2,
    },
    "data_stale": {
        "title": "Repair {skill}: stale data",
        "description": "The {skill} skill is returning stale data. Verify data source freshness and caching.",
        "task_type": "repair_skill",
        "reward_credits": 100,
        "difficulty": 2,
    },
    "llm_error": {
        "title": "Repair {skill}: LLM call failure",
        "description": "The {skill} skill failed during LLM execution. Debug the prompt or switch providers.",
        "task_type": "repair_skill",
        "reward_credits": 150,
        "difficulty": 3,
    },
    "low_confidence": {
        "title": "Optimize {skill}: low analysis confidence",
        "description": "The {skill} skill produced output with low confidence (<0.4). Improve prompt quality or add more data sources.",
        "task_type": "optimize_strategy",
        "reward_credits": 200,
        "difficulty": 3,
    },
    "unstructured_output": {
        "title": "Optimize {skill}: missing structured output",
        "description": "The {skill} skill did not produce structured JSON output. Improve the system prompt to enforce JSON formatting.",
        "task_type": "optimize_strategy",
        "reward_credits": 200,
        "difficulty": 3,
    },
    "low_accuracy": {
        "title": "Optimize {skill}: low signal accuracy",
        "description": "The {skill} skill has low prediction accuracy. Review the analysis methodology and data quality.",
        "task_type": "optimize_strategy",
        "reward_credits": 250,
        "difficulty": 4,
    },
    "market_gap": {
        "title": "Innovate: new market strategy for {skill}",
        "description": "A market gap was detected by {skill}. Create a new strategy to exploit this opportunity.",
        "task_type": "discover_factor",
        "reward_credits": 300,
        "difficulty": 4,
    },
    "capability_gap": {
        "title": "Innovate: new capability for {skill}",
        "description": "The {skill} skill lacks a needed capability. Design and implement a new analysis module.",
        "task_type": "discover_factor",
        "reward_credits": 300,
        "difficulty": 5,
    },
}

# Signals that should NOT generate bounties (normal operation)
IGNORE_SIGNALS = {"output_ready", "dry_run", "mock_data", "bullish", "bearish", "high_volatility"}


class BountyGenerator:
    """Convert skill execution signals into BountyTask entries."""

    def __init__(self, hub: QuantClawEvolutionHub, max_open_bounties: int = 20):
        self.hub = hub
        self.max_open = max_open_bounties
        self.scanner = SignalScanner()

    def generate(self) -> List[str]:
        """
        Scan signals and create bounties for actionable problems.

        Returns list of created bounty task_ids.
        """
        records = self.scanner.scan()
        existing = self.hub.list_bounties(status=TaskStatus.PENDING)
        existing_titles = {b.title for b in existing}
        open_count = len(existing)

        created: List[str] = []

        for rec in records:
            if open_count >= self.max_open:
                break

            skill = rec["skill"]
            for signal in rec.get("signals", []):
                if signal in IGNORE_SIGNALS:
                    continue
                if open_count >= self.max_open:
                    break

                template = BOUNTY_TEMPLATES.get(signal)
                if not template:
                    continue

                title = template["title"].format(skill=skill)

                # Skip if a similar bounty already exists
                if title in existing_titles:
                    continue

                bounty = BountyTask(
                    task_id="",
                    title=title,
                    description=template["description"].format(skill=skill),
                    task_type=template["task_type"],
                    reward_credits=template["reward_credits"],
                    difficulty=template["difficulty"],
                    requirements={"skill": skill, "signal": signal},
                    deadline=datetime.now() + timedelta(days=7),
                )

                task_id = self.hub.create_bounty(bounty)
                created.append(task_id)
                existing_titles.add(title)
                open_count += 1

        return created


def run_bounty_generation(db_path: str) -> List[str]:
    """Convenience function: create bounties from current signals."""
    hub = QuantClawEvolutionHub(db_path)
    gen = BountyGenerator(hub)
    return gen.generate()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="QuantClaw Bounty Generator")
    parser.add_argument("--db", default="/Users/oneday/.openclaw/workspace/quantclaw/evolution_hub.db")
    args = parser.parse_args()

    created = run_bounty_generation(args.db)
    if created:
        print(f"Created {len(created)} bounties:")
        for tid in created:
            print(f"  - {tid}")
    else:
        print("No new bounties needed (no actionable signals or bounty limit reached).")
