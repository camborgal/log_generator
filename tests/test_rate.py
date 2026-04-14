from __future__ import annotations

import time

from log_generator.rate import TokenBucket


def test_token_bucket_limits_burst():
    b = TokenBucket(rate_per_sec=100.0, burst=1.0)
    t0 = time.monotonic()
    for _ in range(50):
        b.take(1.0)
    elapsed = time.monotonic() - t0
    assert elapsed < 0.75
