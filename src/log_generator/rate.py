from __future__ import annotations

import time


class TokenBucket:
    """Simple token bucket for sustained rate with optional burst."""

    def __init__(self, rate_per_sec: float, burst: float) -> None:
        if rate_per_sec <= 0:
            raise ValueError("rate must be positive")
        self.rate = rate_per_sec
        self.capacity = max(burst * rate_per_sec, rate_per_sec)
        self.tokens = self.capacity
        self.last = time.monotonic()

    def take(self, n: float = 1.0) -> None:
        while True:
            now = time.monotonic()
            elapsed = now - self.last
            self.last = now
            self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
            if self.tokens >= n:
                self.tokens -= n
                return
            sleep_for = (n - self.tokens) / self.rate
            if sleep_for > 0:
                time.sleep(sleep_for)
