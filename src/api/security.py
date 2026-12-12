from __future__ import annotations

import math
import os
import threading
import time
from collections import defaultdict, deque

from src.core.utils.redaction import redact_sensitive_text


class SlidingWindowRateLimiter:
    """Lightweight thread-safe in-memory per-IP sliding window rate limiter."""

    def __init__(self, *, enabled: bool | None = None) -> None:
        if enabled is None:
            env_val = os.getenv("RATE_LIMIT_ENABLED", "true").strip().lower()
            enabled = env_val in {"1", "true", "yes", "on"}
        self.enabled: bool = bool(enabled)
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[int, int]] = {
            "run_pipeline": (30, 60),
            "knowledge_upload": (20, 60),
            "knowledge_reindex": (10, 60),
        }
        self._hits: dict[tuple[str, str], deque[float]] = defaultdict(deque)

    def configure(self, bucket: str, limit: int, window_seconds: int) -> None:
        with self._lock:
            self._buckets[bucket] = (max(1, int(limit)), max(1, int(window_seconds)))

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()

    def check(self, client_ip: str, bucket: str) -> tuple[bool, int]:
        """Return (allowed, retry_after_seconds)."""
        if not self.enabled:
            return True, 0
        limit, window = self._buckets.get(bucket, (60, 60))
        now = time.monotonic()
        cutoff = now - window
        key = (client_ip or "unknown", bucket)
        with self._lock:
            dq = self._hits[key]
            while dq and dq[0] <= cutoff:
                dq.popleft()
            if len(dq) >= limit:
                retry_after = max(1, math.ceil((dq[0] + window) - now))
                return False, retry_after
            dq.append(now)
            return True, 0


def sanitize_error_detail(text: str, *, max_len: int = 300) -> str:
    """Redact credentials and drop traceback/file-path noise from external error messages."""
    cleaned = redact_sensitive_text(str(text or "")).strip()
    first_line = cleaned.splitlines()[0] if cleaned else "Unexpected error."
    if len(first_line) > max_len:
        return first_line[: max_len - 3] + "..."
    return first_line
