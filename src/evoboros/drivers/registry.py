from __future__ import annotations

from evoboros.drivers.antigravity import AntigravityDriver, MockDriver
from evoboros.drivers.base import HarnessDriver
from evoboros.drivers.claude import ClaudeDriver
from evoboros.drivers.opencode import OpenCodeDriver
from evoboros.drivers.pi import PiDriver

_DRIVERS: dict[str, HarnessDriver] = {
    "claude": ClaudeDriver(),
    "opencode": OpenCodeDriver(),
    "pi": PiDriver(),
    "antigravity": AntigravityDriver(),
    "mock": MockDriver(),
}


def get_driver(name: str) -> HarnessDriver:
    key = name.strip().lower()
    if key == "auto":
        for candidate in ("claude", "opencode", "pi", "antigravity"):
            drv = _DRIVERS[candidate]
            if drv.is_installed():
                return drv
        return _DRIVERS["mock"]
    if key not in _DRIVERS:
        raise ValueError(f"Unknown harness driver '{name}'. Available: {', '.join(_DRIVERS)}")
    return _DRIVERS[key]


def detect_installed_drivers() -> list[dict[str, str | bool | None]]:
    report: list[dict[str, str | bool | None]] = []
    for name, drv in _DRIVERS.items():
        if name == "mock":
            continue
        installed = drv.is_installed()
        report.append(
            {
                "name": name,
                "binary": drv.binary,
                "installed": installed,
                "version": drv.version() if installed else None,
            }
        )
    return report
