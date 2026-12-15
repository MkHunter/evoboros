from __future__ import annotations

import json
from pathlib import Path

from evoboros.drivers.base import BaseSubprocessDriver, DriverRunResult


class ClaudeDriver(BaseSubprocessDriver):
    name = "claude"
    binary = "claude"

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult:
        cmd = ["claude", "-p", prompt, "--output-format", "json"]
        if model:
            cmd.extend(["--model", model])
        res = self._exec(cmd, workdir=workdir, timeout_s=timeout_s, model=model)
        try:
            payload = json.loads(res.raw_output)
            usage = payload.get("usage", {}) if isinstance(payload, dict) else {}
            res.input_tokens = int(usage.get("input_tokens", 0))
            res.output_tokens = int(usage.get("output_tokens", 0))
            res.cost_usd = float(payload.get("total_cost_usd", 0.0)) if isinstance(payload, dict) else 0.0
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        return res
