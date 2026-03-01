#!/usr/bin/env python3
"""
QuantClaw Skill Runner — Gap 1: Let Agents autonomously execute Skills.

Skills are SKILL.md prompt templates. This module:
1. Reads SKILL.md for a given skill
2. Calls an LLM (OpenAI-compatible or Anthropic) to execute the analysis
3. Parses structured output (JSON)
4. Writes results to skill_outputs/{skill}/{timestamp}.json
5. Emits signals to skill_signals/{skill}/latest.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
WORKSPACE = Path(__file__).resolve().parent.parent          # workspace/
SKILLS_DIR = WORKSPACE / "skills"
SKILL_OUTPUTS_DIR = WORKSPACE / "skill_outputs"
SKILL_SIGNALS_DIR = WORKSPACE / "skill_signals"
QGEP_CONFIG = WORKSPACE / "skills" / "qgep-client" / "config.json"


# ---------------------------------------------------------------------------
# LLM Config
# ---------------------------------------------------------------------------

def _load_llm_config() -> Dict[str, str]:
    """Load LLM config from qgep-client/config.json or env vars."""
    config: Dict[str, str] = {
        "provider": os.environ.get("LLM_PROVIDER", ""),
        "api_key": os.environ.get("LLM_API_KEY", ""),
        "model": os.environ.get("LLM_MODEL", ""),
        "base_url": os.environ.get("LLM_BASE_URL", ""),
    }

    # Fall back to qgep-client config
    if not config["api_key"] and QGEP_CONFIG.exists():
        try:
            qc = json.loads(QGEP_CONFIG.read_text())
            config["provider"] = config["provider"] or qc.get("llm_provider", "openai")
            config["api_key"] = config["api_key"] or qc.get("llm_api_key", "")
            config["model"] = config["model"] or qc.get("llm_model", "gpt-4o-mini")
            config["base_url"] = config["base_url"] or qc.get("llm_base_url", "")
        except (json.JSONDecodeError, KeyError):
            pass

    # Provider-specific defaults
    provider = config["provider"].lower()
    if provider == "moonshot" and not config["base_url"]:
        config["base_url"] = "https://api.moonshot.cn/v1"
    elif provider == "anthropic" and not config["base_url"]:
        config["base_url"] = "https://api.anthropic.com"

    return config


# ---------------------------------------------------------------------------
# LLM Call (OpenAI-compatible)
# ---------------------------------------------------------------------------

def _call_llm_openai(prompt: str, system: str, config: Dict[str, str]) -> str:
    """Call an OpenAI-compatible LLM endpoint."""
    import urllib.request
    import urllib.error

    base_url = config["base_url"].rstrip("/")
    url = f"{base_url}/chat/completions"

    payload = {
        "model": config["model"],
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ],
        "temperature": 0.3,
        "max_tokens": 4096,
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {config['api_key']}",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    return body["choices"][0]["message"]["content"]


def _call_llm_anthropic(prompt: str, system: str, config: Dict[str, str]) -> str:
    """Call the Anthropic Messages API directly."""
    import urllib.request

    url = "https://api.anthropic.com/v1/messages"
    payload = {
        "model": config["model"] or "claude-sonnet-4-20250514",
        "max_tokens": 4096,
        "system": system,
        "messages": [{"role": "user", "content": prompt}],
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-api-key": config["api_key"],
            "anthropic-version": "2023-06-01",
        },
        method="POST",
    )

    with urllib.request.urlopen(req, timeout=120) as resp:
        body = json.loads(resp.read().decode("utf-8"))

    return body["content"][0]["text"]


def call_llm(prompt: str, system: str, config: Dict[str, str]) -> str:
    """Dispatch to the correct LLM backend."""
    provider = config.get("provider", "").lower()
    if provider == "anthropic":
        return _call_llm_anthropic(prompt, system, config)
    else:
        # moonshot, openai, kimi, deepseek — all OpenAI-compatible
        return _call_llm_openai(prompt, system, config)


# ---------------------------------------------------------------------------
# Skill Runner
# ---------------------------------------------------------------------------

class SkillRunner:
    """Execute a Skill by reading its SKILL.md and feeding it to an LLM."""

    def __init__(self, skills_dir: Path = SKILLS_DIR, dry_run: bool = False):
        self.skills_dir = skills_dir
        self.dry_run = dry_run
        self.llm_config = _load_llm_config()

    def list_skills(self) -> List[str]:
        """List all available skill names."""
        skills = []
        for d in sorted(self.skills_dir.iterdir()):
            if d.is_dir() and (d / "SKILL.md").exists():
                skills.append(d.name)
        return skills

    def read_skill_prompt(self, skill_name: str) -> str:
        """Read the SKILL.md for a given skill."""
        path = self.skills_dir / skill_name / "SKILL.md"
        if not path.exists():
            raise FileNotFoundError(f"SKILL.md not found: {path}")
        return path.read_text(encoding="utf-8")

    def run(
        self,
        skill_name: str,
        params: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """
        Execute a skill.

        Returns: {
            "skill": str,
            "success": bool,
            "output": str | dict,
            "signals": [str],
            "errors": [str],
            "timestamp": str,
            "duration_ms": int,
        }
        """
        params = params or {}
        timestamp = datetime.utcnow().isoformat() + "Z"
        t0 = time.time()

        # 1. Read SKILL.md
        try:
            skill_prompt = self.read_skill_prompt(skill_name)
        except FileNotFoundError as e:
            return self._make_result(
                skill_name, False, "", ["skill_not_found"], [str(e)], timestamp, 0
            )

        # 2. Build user prompt with parameters
        user_prompt = self._build_user_prompt(skill_name, skill_prompt, params)

        # 3. Call LLM (or return mock in dry-run mode)
        signals: List[str] = []
        errors: List[str] = []
        output = ""

        if self.dry_run:
            output = self._mock_output(skill_name, params)
            signals.append("dry_run")
        else:
            try:
                system_msg = (
                    "You are an autonomous quant agent executing a trading analysis skill. "
                    "Follow the skill instructions precisely. "
                    "At the END of your response, include a JSON block wrapped in ```json\\n...\\n``` "
                    "with keys: summary (string), confidence (0-1), signals (array of strings like "
                    "'bullish', 'bearish', 'high_volatility', 'data_stale', etc.), "
                    "key_levels (object with support/resistance arrays)."
                )
                output = call_llm(user_prompt, system_msg, self.llm_config)
                signals.append("output_ready")

                # Try to extract structured JSON from output
                parsed = self._extract_json(output)
                if parsed:
                    if parsed.get("signals"):
                        signals.extend(parsed["signals"])
                    confidence = parsed.get("confidence", 0)
                    if isinstance(confidence, (int, float)) and confidence < 0.4:
                        signals.append("low_confidence")
                else:
                    signals.append("unstructured_output")

            except Exception as e:
                error_str = str(e)
                errors.append(error_str)
                if "timeout" in error_str.lower() or "timed out" in error_str.lower():
                    signals.append("api_timeout")
                elif "rate" in error_str.lower() and "limit" in error_str.lower():
                    signals.append("rate_limit")
                elif "401" in error_str or "403" in error_str:
                    signals.append("auth_error")
                else:
                    signals.append("llm_error")

        duration_ms = int((time.time() - t0) * 1000)
        success = len(errors) == 0

        result = self._make_result(
            skill_name, success, output, signals, errors, timestamp, duration_ms
        )

        # 4. Write outputs and signals
        self._write_output(skill_name, timestamp, result)
        self._write_signal(skill_name, result)

        return result

    def _build_user_prompt(
        self, skill_name: str, skill_prompt: str, params: Dict[str, str]
    ) -> str:
        """Build the user prompt by combining SKILL.md content with parameters."""
        parts = [skill_prompt, "\n---\n## Execution Parameters\n"]
        if params:
            for k, v in params.items():
                parts.append(f"- {k}: {v}")
        else:
            parts.append("- (default parameters)")
        parts.append(f"\n## Execution Time: {datetime.utcnow().isoformat()}Z")
        parts.append("\nPlease execute this analysis now.")
        return "\n".join(parts)

    def _extract_json(self, text: str) -> Optional[Dict]:
        """Extract JSON block from LLM output."""
        # Try ```json ... ``` blocks
        pattern = r"```json\s*\n(.*?)\n```"
        matches = re.findall(pattern, text, re.DOTALL)
        for match in matches:
            try:
                return json.loads(match)
            except json.JSONDecodeError:
                continue
        # Try raw JSON at end
        for line in reversed(text.strip().split("\n")):
            line = line.strip()
            if line.startswith("{"):
                try:
                    return json.loads(line)
                except json.JSONDecodeError:
                    continue
        return None

    def _mock_output(self, skill_name: str, params: Dict[str, str]) -> str:
        """Generate mock output for dry-run mode."""
        return json.dumps({
            "mode": "dry_run",
            "skill": skill_name,
            "params": params,
            "summary": f"Mock execution of {skill_name}",
            "confidence": 0.5,
            "signals": ["dry_run", "mock_data"],
            "key_levels": {"support": [], "resistance": []},
        }, indent=2)

    def _make_result(
        self,
        skill_name: str,
        success: bool,
        output: str,
        signals: List[str],
        errors: List[str],
        timestamp: str,
        duration_ms: int,
    ) -> Dict[str, Any]:
        return {
            "skill": skill_name,
            "success": success,
            "output": output,
            "signals": list(set(signals)),
            "errors": errors,
            "timestamp": timestamp,
            "duration_ms": duration_ms,
        }

    def _write_output(self, skill_name: str, timestamp: str, result: Dict) -> None:
        """Write execution output to skill_outputs/{skill}/{timestamp}.json."""
        out_dir = SKILL_OUTPUTS_DIR / skill_name
        out_dir.mkdir(parents=True, exist_ok=True)
        safe_ts = timestamp.replace(":", "-").replace(".", "-")
        path = out_dir / f"{safe_ts}.json"
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False))

    def _write_signal(self, skill_name: str, result: Dict) -> None:
        """Write signals to skill_signals/{skill}/latest.json."""
        sig_dir = SKILL_SIGNALS_DIR / skill_name
        sig_dir.mkdir(parents=True, exist_ok=True)
        signal_payload = {
            "skill": skill_name,
            "signals": result["signals"],
            "success": result["success"],
            "timestamp": result["timestamp"],
            "duration_ms": result["duration_ms"],
            "errors": result["errors"],
        }
        path = sig_dir / "latest.json"
        path.write_text(json.dumps(signal_payload, indent=2, ensure_ascii=False))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="QuantClaw Skill Runner")
    parser.add_argument("--skill", required=True, help="Skill name (e.g. crypto-ta-okx)")
    parser.add_argument("--dry-run", action="store_true", help="Mock execution without calling LLM")
    parser.add_argument("--list", action="store_true", help="List available skills")
    parser.add_argument("--param", action="append", default=[], help="Key=value parameter (repeatable)")

    args = parser.parse_args()

    runner = SkillRunner(dry_run=args.dry_run)

    if args.list:
        skills = runner.list_skills()
        print(f"Available skills ({len(skills)}):")
        for s in skills:
            print(f"  - {s}")
        return

    # Parse params
    params: Dict[str, str] = {}
    for p in args.param:
        if "=" in p:
            k, v = p.split("=", 1)
            params[k] = v

    print(f"Running skill: {args.skill}")
    print(f"  Params: {params}")
    print(f"  Dry run: {args.dry_run}")
    print()

    result = runner.run(args.skill, params)

    print(f"Result:")
    print(f"  Success: {result['success']}")
    print(f"  Signals: {result['signals']}")
    print(f"  Duration: {result['duration_ms']}ms")
    if result["errors"]:
        print(f"  Errors: {result['errors']}")
    print(f"\n  Output written to: skill_outputs/{args.skill}/")
    print(f"  Signals written to: skill_signals/{args.skill}/latest.json")


if __name__ == "__main__":
    main()
