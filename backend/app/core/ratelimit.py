"""Fixed-window rate limits. Shared through Redis when REDIS_URL is set, otherwise per process."""
from __future__ import annotations

import logging
import time
from collections import defaultdict

from fastapi import HTTPException, Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from app.core.config import get_settings

log = logging.getLogger(__name__)
_local: dict[str, int] = defaultdict(int)
_redis: Redis | None = None


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


async def _hit(key: str, window: int) -> int:
    global _redis
    bucket = f"rl:{key}:{int(time.time()) // window}"
    if url := get_settings().redis_url:
        _redis = _redis or Redis.from_url(url, socket_timeout=0.5, socket_connect_timeout=0.5)
        try:
            count = await _redis.incr(bucket)
            if count == 1:
                await _redis.expire(bucket, window * 2)
            return int(count)
        except RedisError:
            log.warning("redis unavailable; using in-process rate limits")
    if len(_local) > 10_000:
        _local.clear()
    _local[bucket] += 1
    return _local[bucket]


async def limit(key: str, maximum: int, window: int = 60) -> None:
    if await _hit(key, window) > maximum:
        raise HTTPException(429, "Too many requests. Please wait a moment and try again.",
                            headers={"Retry-After": str(window)})


def reset() -> None:
    _local.clear()
