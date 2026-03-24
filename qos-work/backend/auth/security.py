"""
API Security Middleware.

Features:
  1. Rate limiting — 100 requests / minute per IP (in-memory sliding window)
  2. Agent API key authentication — agents must send X-Agent-Key header
"""
import time
import os
import logging
import hashlib
import secrets
from collections import defaultdict, deque
from typing import Callable, Dict, Optional

from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# ── Rate limiting config ──────────────────────────────────────────────────
RATE_LIMIT_REQUESTS = int(os.getenv("RATE_LIMIT_REQUESTS", "100"))
RATE_LIMIT_WINDOW   = int(os.getenv("RATE_LIMIT_WINDOW_S", "60"))   # seconds

# ── Agent key config ──────────────────────────────────────────────────────
# Load valid agent keys from environment variable (comma-separated) or generate one
_env_keys = os.getenv("AGENT_API_KEYS", "")
AGENT_API_KEYS: set = set(k.strip() for k in _env_keys.split(",") if k.strip())

# If no keys configured, generate a default one and log it
if not AGENT_API_KEYS:
    _default_key = "dev-key-" + secrets.token_hex(8)
    AGENT_API_KEYS.add(_default_key)
    logger.warning(
        f"No AGENT_API_KEYS env var set. Using generated key: {_default_key}\n"
        "Set AGENT_API_KEYS=your-secret-key in production."
    )

# Paths that require agent authentication (agents POST to these)
AGENT_AUTH_PATHS = {
    "/api/metrics",
    "/api/agent/heartbeat",
    "/api/agent/logs",
}

# Paths exempt from rate limiting (health checks, WebSocket)
RATE_LIMIT_EXEMPT = {"/health", "/api/health", "/ws/metrics", "/"}


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Sliding window rate limiter.
    Limits each IP to RATE_LIMIT_REQUESTS per RATE_LIMIT_WINDOW seconds.
    """

    def __init__(self, app, requests_per_window: int = RATE_LIMIT_REQUESTS,
                 window_seconds: int = RATE_LIMIT_WINDOW):
        super().__init__(app)
        self.requests_per_window = requests_per_window
        self.window_seconds = window_seconds
        # { ip: deque of timestamps }
        self._buckets: Dict[str, deque] = defaultdict(deque)

    def _get_client_ip(self, request: Request) -> str:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request: Request, call_next: Callable):
        path = request.url.path

        if path in RATE_LIMIT_EXEMPT:
            return await call_next(request)

        ip = self._get_client_ip(request)
        now = time.monotonic()
        bucket = self._buckets[ip]

        # Remove timestamps outside the window
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self.requests_per_window:
            retry_after = int(self.window_seconds - (now - bucket[0]))
            logger.warning(f"Rate limit exceeded for IP {ip}")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={
                    "error": "Rate limit exceeded",
                    "retry_after_seconds": retry_after,
                },
                headers={"Retry-After": str(retry_after)},
            )

        bucket.append(now)
        response = await call_next(request)

        # Add rate-limit headers
        response.headers["X-RateLimit-Limit"] = str(self.requests_per_window)
        response.headers["X-RateLimit-Remaining"] = str(
            max(0, self.requests_per_window - len(bucket))
        )
        return response


def verify_agent_key(request: Request) -> str:
    """
    Dependency: verify X-Agent-Key header for agent endpoints.
    Usage in route: key = Depends(verify_agent_key)
    """
    key = request.headers.get("X-Agent-Key")
    if not key or key not in AGENT_API_KEYS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Agent-Key header",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    return key


def add_agent_key(agent_id: str) -> str:
    """
    Generate and register a new agent API key.
    Returns the new key (show to operator once).
    """
    new_key = f"agent-{agent_id}-{secrets.token_hex(12)}"
    AGENT_API_KEYS.add(new_key)
    logger.info(f"New API key registered for agent {agent_id}")
    return new_key


def list_key_count() -> int:
    """Return number of registered agent keys (never expose the keys themselves)."""
    return len(AGENT_API_KEYS)
