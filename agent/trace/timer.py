from __future__ import annotations

import time
from contextlib import contextmanager
from typing import Iterator


class Timer:
    def __init__(self) -> None:
        self._start = time.perf_counter()
        self.duration_ms: float | None = None

    def stop(self) -> float:
        self.duration_ms = (time.perf_counter() - self._start) * 1000
        return self.duration_ms


@contextmanager
def timed() -> Iterator[Timer]:
    t = Timer()
    try:
        yield t
    finally:
        t.stop()
