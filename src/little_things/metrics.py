"""Lightweight resource sampling for benchmarks (CPU %, RSS) and per-stage timers."""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

import psutil


class ResourceMonitor:
    """Samples system CPU % and this process tree's RSS on a background thread.

    GPU utilisation is not sampled: on macOS it requires `sudo powermetrics`. Ollama's
    reported VRAM residency (/api/ps) is recorded instead as a proxy.
    """

    def __init__(self, interval_s: float = 0.25):
        self.interval = interval_s
        self.cpu: list[float] = []
        self.peak_rss = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._proc = psutil.Process()

    def _tree_rss(self) -> int:
        total = 0
        try:
            total += self._proc.memory_info().rss
            for c in self._proc.children(recursive=True):
                try:
                    total += c.memory_info().rss
                except psutil.Error:
                    pass
        except psutil.Error:
            pass
        return total

    def _loop(self) -> None:
        psutil.cpu_percent(None)
        while not self._stop.wait(self.interval):
            self.cpu.append(psutil.cpu_percent(None))
            self.peak_rss = max(self.peak_rss, self._tree_rss())

    def __enter__(self) -> ResourceMonitor:
        self.peak_rss = self._tree_rss()
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._thread.join(timeout=2)

    @property
    def cpu_mean(self) -> float | None:
        return round(sum(self.cpu) / len(self.cpu), 1) if self.cpu else None

    @property
    def cpu_peak(self) -> float | None:
        return max(self.cpu) if self.cpu else None


@contextmanager
def timed(store: dict[str, float], key: str) -> Iterator[None]:
    t0 = time.perf_counter()
    try:
        yield
    finally:
        store[key] = round(store.get(key, 0.0) + time.perf_counter() - t0, 3)
