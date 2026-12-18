"""Single-user Bearer token authentication and modest per-client rate limiting."""

from collections import defaultdict, deque
import secrets
from threading import Lock
import time


class InMemoryRateLimiter:
    """Thread-safe sliding 60-second request limiter per client key."""

    def __init__(self, max_requests_per_minute: int = 120, window_seconds: float = 60.0) -> None:
        self._max_requests = max(1, int(max_requests_per_minute))
        self._window = float(window_seconds)
        self._buckets: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def allow(self, key: str, *, now: float | None = None) -> tuple[bool, int]:
        """Record a hit for key and return (allowed, retry_after_seconds)."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self._window
        with self._lock:
            q = self._buckets[key]
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self._max_requests:
                retry_after = max(1, int(q[0] + self._window - ts) + 1)
                return False, retry_after
            q.append(ts)
            return True, 0


def verify_bearer_token(authorization_header: str | None, expected_token: str) -> bool:
    """Constant-time check for 'Authorization: Bearer <expected_token>'."""
    if not expected_token:
        return True
    if not authorization_header:
        return False
    parts = authorization_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return False
    return secrets.compare_digest(parts[1].strip(), expected_token)
