from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import shutil
import subprocess
import time
from typing import Protocol


@dataclass
class DriverRunResult:
    exit_code: int
    duration_s: float
    raw_output: str
    model: str = "default"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    commands: list[str] = field(default_factory=list)


class HarnessDriver(Protocol):
    name: str
    binary: str

    def is_installed(self) -> bool: ...

    def version(self) -> str | None: ...

    def run_prompt(
        self,
        prompt: str,
        *,
        workdir: Path,
        model: str | None = None,
        timeout_s: int = 600,
    ) -> DriverRunResult: ...


class BaseSubprocessDriver:
    name: str = "generic"
    binary: str = ""

    def is_installed(self) -> bool:
        return bool(self.binary) and shutil.which(self.binary) is not None

    def version(self) -> str | None:
        if not self.is_installed():
            return None
        try:
            proc = subprocess.run(
                [self.binary, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            out = (proc.stdout or proc.stderr).strip().splitlines()
            return out[0] if out else "installed"
        except (OSError, subprocess.SubprocessError):
            return "installed"

    def _exec(self, cmd: list[str], *, workdir: Path, timeout_s: int, model: str | None) -> DriverRunResult:
        t0 = time.monotonic()
        try:
            proc = subprocess.run(
                cmd,
                cwd=str(workdir),
                capture_output=True,
                text=True,
                timeout=timeout_s,
            )
            rc = proc.returncode
            out = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        except subprocess.TimeoutExpired as exc:
            rc = 124
            out = f"Driver timeout after {timeout_s}s: {exc}"
        except FileNotFoundError:
            rc = 127
            out = f"Driver binary not found: {self.binary}"
        return DriverRunResult(
            exit_code=rc,
            duration_s=round(time.monotonic() - t0, 3),
            raw_output=out,
            model=model or "default",
            commands=[" ".join(cmd)],
        )
