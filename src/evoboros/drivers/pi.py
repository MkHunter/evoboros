from __future__ import annotations

import json
from pathlib import Path

from evoboros.drivers.base import BaseSubprocessDriver, DriverRunResult


class PiDriver(BaseSubprocessDriver):
    name = "pi"
    binary = "pi"

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult:
        cmd = ["pi", "-p", "--mode", "json", "--no-session"]
        if model:
            cmd.extend(["--model", model])
        cmd.append(prompt)
        res = self._exec(cmd, workdir=workdir, timeout_s=timeout_s, model=model)
        try:
            for line in reversed(res.raw_output.splitlines()):
                line = line.strip()
                if line.startswith("{") and line.endswith("}"):
                    data = json.loads(line)
                    usage = data.get("usage", {})
                    if isinstance(usage, dict):
                        res.input_tokens = int(usage.get("input", usage.get("input_tokens", 0)))
                        res.output_tokens = int(usage.get("output", usage.get("output_tokens", 0)))
                        res.cost_usd = float(usage.get("cost", 0.0))
                        break
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
        return res
