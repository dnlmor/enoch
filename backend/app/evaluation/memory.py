"""Memory snapshots for eval runs (Milestone 10): is a new model pushing the Mac into swap?

- peak resident memory of this process (`resource.getrusage`; bytes on macOS, KiB on Linux);
- memory PyTorch holds on the Apple GPU (`torch.mps.driver_allocated_memory()`, a current
  value, read only if PyTorch is already loaded);
- system swap in use (`sysctl -n vm.swapusage`, macOS only).

Ollama runs in its own process, so the language model's memory is not in these numbers;
swap is the system-wide signal that the total no longer fits.
"""

import re
import resource
import subprocess  # noqa: S404 — fixed command, no user input
import sys
from typing import Any

_SWAP_USED = re.compile(r"used\s*=\s*([\d.]+)([MG])")


def _swap_used_mb() -> float | None:
    if sys.platform != "darwin":
        return None
    try:
        out = subprocess.run(  # noqa: S603
            ["/usr/sbin/sysctl", "-n", "vm.swapusage"],
            capture_output=True,
            text=True,
            timeout=5,
            check=True,
        ).stdout
    except OSError, subprocess.SubprocessError:
        return None
    match = _SWAP_USED.search(out)
    if not match:
        return None
    value = float(match.group(1))
    return value * 1024 if match.group(2) == "G" else value


def memory_snapshot() -> dict[str, Any]:
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_mb = peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
    mps_mb = None
    torch = sys.modules.get("torch")
    if torch is not None:
        try:
            if torch.backends.mps.is_available():
                mps_mb = torch.mps.driver_allocated_memory() / (1024 * 1024)
        except AttributeError, RuntimeError:
            mps_mb = None
    return {
        "process_peak_mb": round(peak_mb),
        "mps_driver_mb": None if mps_mb is None else round(mps_mb),
        "swap_used_mb": _swap_used_mb(),
    }
