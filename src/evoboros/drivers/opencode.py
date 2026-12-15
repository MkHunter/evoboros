from __future__ import annotations

from pathlib import Path

from evoboros.drivers.base import BaseSubprocessDriver, DriverRunResult


class OpenCodeDriver(BaseSubprocessDriver):
    name = "opencode"
    binary = "opencode"

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult:
        cmd = ["opencode", "run", prompt]
        if model:
            cmd.extend(["--model", model])
        return self._exec(cmd, workdir=workdir, timeout_s=timeout_s, model=model)
