from __future__ import annotations

import time

_START = time.perf_counter()


def log(message: str) -> None:
    """Print a message with seconds elapsed since this module was first imported."""
    print(f"[startup {time.perf_counter() - _START:6.2f}s] {message}", flush=True)
