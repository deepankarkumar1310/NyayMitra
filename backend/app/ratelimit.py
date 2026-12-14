"""Small in-memory rate limiter, so one person (or a script) can't use up the
free Gemini / Groq quota for everyone.

Limits are per client IP and per route: a short burst limit (per minute) and a
daily cap. State lives in this process only, which is fine for a single free
instance; a restart simply resets the counters.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from . import config

MINUTE = 60.0
DAY = 24 * 60 * 60.0


def client_ip(request: Request) -> str:
    """Best guess at the visitor's IP behind Render's proxies.

    CF-Connecting-IP is set (and overwritten) by Cloudflare in front of Render.
    Otherwise use the *last* X-Forwarded-For entry: proxies append to the header,
    so earlier entries can be typed in by the client, the last one can't.
    """
    if config.TRUST_PROXY_HEADERS:
        cf = request.headers.get("cf-connecting-ip", "").strip()
        if cf:
            return cf
        forwarded = [p.strip() for p in request.headers.get("x-forwarded-for", "").split(",") if p.strip()]
        if forwarded:
            return forwarded[-1]
    return request.client.host if request.client else "unknown"


class RateLimiter:
    def __init__(self, per_minute: int, per_day: int, clock=time.monotonic):
        self.per_minute = per_minute
        self.per_day = per_day
        self.clock = clock
        self._hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()
        self._last_sweep = clock()

    def check(self, key: str) -> int | None:
        """Record a hit for `key`. Returns None if allowed, else seconds to wait."""
        if self.per_minute <= 0 and self.per_day <= 0:
            return None
        now = self.clock()
        with self._lock:
            self._sweep(now)
            hits = self._hits[key]
            while hits and now - hits[0] >= DAY:
                hits.popleft()
            if self.per_day > 0 and len(hits) >= self.per_day:
                return max(1, int(hits[0] + DAY - now) + 1)
            if self.per_minute > 0:
                recent = [t for t in hits if now - t < MINUTE]
                if len(recent) >= self.per_minute:
                    return max(1, int(recent[0] + MINUTE - now) + 1)
            hits.append(now)
            return None

    def _sweep(self, now: float) -> None:
        # Drop visitors with no hits in the last day, at most once a minute.
        if now - self._last_sweep < MINUTE:
            return
        self._last_sweep = now
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= DAY]:
            del self._hits[key]

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


ask_limiter = RateLimiter(config.ASK_PER_MINUTE, config.ASK_PER_DAY)
transcribe_limiter = RateLimiter(config.TRANSCRIBE_PER_MINUTE, config.TRANSCRIBE_PER_DAY)


def _guard(limiter: RateLimiter, request: Request) -> None:
    wait = limiter.check(client_ip(request))
    if wait is not None:
        raise HTTPException(429, "rateLimited", headers={"Retry-After": str(wait)})


def limit_ask(request: Request) -> None:
    _guard(ask_limiter, request)


def limit_transcribe(request: Request) -> None:
    _guard(transcribe_limiter, request)
