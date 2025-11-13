from __future__ import annotations

import time
from collections import defaultdict, deque
from typing import Deque, Dict

from fastapi import Depends, HTTPException, Request, status


class RateLimiter:
    def __init__(self):
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def check(self, key: str, limit: int, window_seconds: int) -> None:
        now = time.monotonic()
        window = window_seconds
        dq = self._hits[key]
        while dq and now - dq[0] > window:
            dq.popleft()
        if len(dq) >= limit:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Too many requests")
        dq.append(now)


_rate_limiter = RateLimiter()


def rate_limit(scope: str = "default", limit: int = 30, window_seconds: int = 60):
    async def dependency(request: Request):
        ip = request.client.host if request.client else "unknown"
        key = f"{scope}:{ip}"
        _rate_limiter.check(key, limit, window_seconds)

    return dependency
