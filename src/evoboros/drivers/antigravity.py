from __future__ import annotations

import os
from pathlib import Path
import shlex

from evoboros.drivers.base import BaseSubprocessDriver, DriverRunResult


class AntigravityDriver(BaseSubprocessDriver):
    """Driver for Antigravity CLI (`agy`) or custom harness command via `EVOBOROS_HARNESS_CMD`."""

    name = "antigravity"
    binary = "agy"

    def is_installed(self) -> bool:
        return bool(os.environ.get("EVOBOROS_HARNESS_CMD")) or super().is_installed()

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult:
        custom = os.environ.get("EVOBOROS_HARNESS_CMD")
        if custom:
            rendered = custom.format(prompt=prompt, model=model or "")
            cmd = shlex.split(rendered)
        else:
            cmd = ["agy", "run", prompt]
            if model:
                cmd.extend(["--model", model])
        return self._exec(cmd, workdir=workdir, timeout_s=timeout_s, model=model)


class MockDriver:
    """Deterministic driver for tests, offline CI, and self-hosting verification."""

    name = "mock"
    binary = "mock"

    def is_installed(self) -> bool:
        return True

    def version(self) -> str | None:
        return "mock-1.0"

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult:
        # Support deterministic latency/token profiles by model name for swap testing
        model_name = model or "mock-fast"
        speed_factor = 0.02 if "fast" in model_name or "flash" in model_name else 0.05
        tokens_in = 1200 if "fast" in model_name else 2400
        tokens_out = 400 if "fast" in model_name else 800
        cost = 0.004 if "fast" in model_name else 0.02
        return DriverRunResult(
            exit_code=0,
            duration_s=speed_factor,
            raw_output=f"[mock driver model={model_name}] Executed prompt in {workdir.name}: {prompt[:160]}",
            model=model_name,
            input_tokens=tokens_in,
            output_tokens=tokens_out,
            cost_usd=cost,
            commands=["mock-run"],
        )
