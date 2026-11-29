"""JSON cache for catalog search results.

Redis is used when it can be reached. When Redis is down, an in-process cache takes over, so the
API keeps answering (NFR-04). After a Redis failure Redis is skipped for a short time, so a
broken Redis does not slow down every request.

Key patterns are in docs/analysis/data/er-diagram.md, section 7.
"""
import json
import logging
import threading
import time
from typing import Any, Optional
from urllib.parse import urlsplit

import redis

from app.core import config

logger = logging.getLogger(__name__)

_REDIS_RETRY_AFTER_SECONDS = 30
_LOCAL_MAX_ENTRIES = 1000

_lock = threading.Lock()
_local: dict[str, tuple[float, str]] = {}  # key -> (expires at, JSON text)
_client: Optional[redis.Redis] = None
_redis_down_until = 0.0


def reset_connection() -> None:
    """Forget the Redis connection and the "Redis is down" mark. Used by tests."""
    global _client, _redis_down_until
    with _lock:
        _client = None
        _redis_down_until = 0.0


def _redis() -> Optional[redis.Redis]:
    global _client, _redis_down_until
    with _lock:
        if time.monotonic() < _redis_down_until:
            return None
        if _client is None:
            url = (config.REDIS_URL or "").strip()
            if not url:
                # No Redis set up (#251): use the in-process cache, without a warning on each call
                return None
            try:
                # Short timeouts: a cache must never make a request wait long
                _client = redis.Redis.from_url(
                    url,
                    socket_connect_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
                    socket_timeout=config.REDIS_SOCKET_TIMEOUT_SECONDS,
                    decode_responses=True,
                )
            except ValueError as exc:  # a value that is not a Redis address
                _redis_down_until = time.monotonic() + _REDIS_RETRY_AFTER_SECONDS
                logger.warning("REDIS_URL is not a valid Redis address (%s). Using the in-process cache.", exc)
                return None
        return _client


def _mark_redis_down(exc: Exception) -> None:
    global _redis_down_until
    with _lock:
        _redis_down_until = time.monotonic() + _REDIS_RETRY_AFTER_SECONDS
    logger.warning(
        "Redis is unavailable (%s). Using the in-process cache for %s seconds.",
        exc.__class__.__name__,
        _REDIS_RETRY_AFTER_SECONDS,
    )


def redis_client() -> Optional[redis.Redis]:
    """The shared Redis client, or None while Redis is marked as down. Used by the rate limits."""
    return _redis()


def mark_redis_down(exc: Exception) -> None:
    """Skip Redis for a short time after a failure. Used by the rate limits."""
    _mark_redis_down(exc)


def is_available() -> bool:
    """True when Redis answers. Used by the readiness check. It never raises."""
    client = _redis()
    if client is None:
        return False
    try:
        return bool(client.ping())
    except redis.RedisError as exc:
        _mark_redis_down(exc)
        return False


def status() -> str:
    """The state of Redis for the readiness check (#422): "ok", "down" (REDIS_URL is set but Redis
    does not answer or the address is not valid) or "not_configured" (REDIS_URL is empty). It
    never raises. Before, an empty REDIS_URL also showed as "down", so an operator could not tell
    a missing setting from a Redis that does not answer."""
    if not (config.REDIS_URL or "").strip():
        return "not_configured"
    return "ok" if is_available() else "down"


def redis_target() -> str:
    """host:port of REDIS_URL for a log line, never the password. Empty when it is not set."""
    url = (config.REDIS_URL or "").strip()
    if not url:
        return ""
    try:
        parsed = urlsplit(url)
        return f"{parsed.hostname or '?'}:{parsed.port or 6379}"
    except ValueError:
        return "an address that is not valid"


def get_json(key: str) -> Optional[Any]:
    """Return the cached value, or None on a miss or an unreadable entry."""
    client = _redis()
    if client is not None:
        try:
            text = client.get(key)
        except redis.RedisError as exc:
            _mark_redis_down(exc)
        else:
            return _loads(text)

    with _lock:
        entry = _local.get(key)
        if entry is None:
            return None
        expires_at, text = entry
        if expires_at <= time.monotonic():
            _local.pop(key, None)
            return None
    return _loads(text)


def set_json(key: str, value: Any, ttl_seconds: int) -> None:
    text = json.dumps(value, ensure_ascii=False)
    client = _redis()
    if client is not None:
        try:
            client.set(key, text, ex=ttl_seconds)
            return
        except redis.RedisError as exc:
            _mark_redis_down(exc)

    with _lock:
        now = time.monotonic()
        if len(_local) >= _LOCAL_MAX_ENTRIES:
            for stale in [k for k, (expires, _) in _local.items() if expires <= now]:
                _local.pop(stale, None)
        if len(_local) >= _LOCAL_MAX_ENTRIES:
            # Still full: drop the entry that would expire first
            _local.pop(min(_local, key=lambda k: _local[k][0]), None)
        _local[key] = (now + ttl_seconds, text)


def delete(key: str) -> None:
    """Delete one cached entry, in Redis and in the in-process cache."""
    with _lock:
        _local.pop(key, None)

    client = _redis()
    if client is None:
        return
    try:
        client.delete(key)
    except redis.RedisError as exc:
        _mark_redis_down(exc)


def clear_prefix(prefix: str) -> None:
    """Delete all cached entries whose key starts with the prefix."""
    with _lock:
        for key in [k for k in _local if k.startswith(prefix)]:
            _local.pop(key, None)

    client = _redis()
    if client is None:
        return
    try:
        for key in client.scan_iter(match=f"{prefix}*"):
            client.delete(key)
    except redis.RedisError as exc:
        _mark_redis_down(exc)


def _loads(text: Optional[str]) -> Optional[Any]:
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None
