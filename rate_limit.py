"""PostgreSQL-backed rate limiting shared by all application workers.

Only SHA-256 fingerprints are stored; raw visitor IDs and network addresses are
never written to the rate-limit table. PostgreSQL upserts make increments
atomic across concurrent requests and separate server processes.
"""
from __future__ import annotations

import hashlib
import re
import threading
import time
from typing import Callable

BUCKET_RE = re.compile(r"^[a-z][a-z0-9_-]{0,39}$")
CLEANUP_INTERVAL_SECONDS = 10 * 60
STALE_ROW_AGE = "1 hour"

_LAST_CLEANUP = 0.0
_CLEANUP_LOCK = threading.Lock()


def rate_limit_key_hash(identifier: str) -> str:
    """Return a non-reversible fingerprint suitable for database keys."""
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("Rate-limit identifier must be a non-empty string")
    return hashlib.sha256(identifier.encode("utf-8")).hexdigest()


def persistent_rate_limit_allows(
    db_connect: Callable,
    bucket: str,
    identifier: str,
    max_requests: int,
    window_seconds: int,
) -> bool:
    """Atomically increment a shared fixed-window counter in PostgreSQL."""
    global _LAST_CLEANUP

    if not isinstance(bucket, str) or not BUCKET_RE.fullmatch(bucket):
        raise ValueError("Invalid rate-limit bucket")
    if not isinstance(max_requests, int) or max_requests < 1:
        raise ValueError("max_requests must be a positive integer")
    if not isinstance(window_seconds, int) or window_seconds < 1:
        raise ValueError("window_seconds must be a positive integer")

    key_hash = rate_limit_key_hash(identifier)
    now = time.monotonic()

    with db_connect() as conn:
        # Bound table growth without adding a cleanup query to every request.
        if now - _LAST_CLEANUP >= CLEANUP_INTERVAL_SECONDS:
            with _CLEANUP_LOCK:
                now = time.monotonic()
                if now - _LAST_CLEANUP >= CLEANUP_INTERVAL_SECONDS:
                    conn.execute(
                        "DELETE FROM ai_assist_rate_limits WHERE updated_at < NOW() - INTERVAL '1 hour'"
                    )
                    _LAST_CLEANUP = now

        row = conn.execute(
            """
            INSERT INTO ai_assist_rate_limits
                (bucket, key_hash, window_started_at, request_count, updated_at)
            VALUES (%s, %s, NOW(), 1, NOW())
            ON CONFLICT (bucket, key_hash) DO UPDATE SET
                request_count = CASE
                    WHEN ai_assist_rate_limits.window_started_at
                         <= NOW() - (%s * INTERVAL '1 second')
                    THEN 1
                    ELSE ai_assist_rate_limits.request_count + 1
                END,
                window_started_at = CASE
                    WHEN ai_assist_rate_limits.window_started_at
                         <= NOW() - (%s * INTERVAL '1 second')
                    THEN NOW()
                    ELSE ai_assist_rate_limits.window_started_at
                END,
                updated_at = NOW()
            RETURNING request_count
            """,
            (bucket, key_hash, window_seconds, window_seconds),
        ).fetchone()

    if not row:
        raise RuntimeError("PostgreSQL did not return the updated rate-limit counter")
    return int(row[0]) <= max_requests


def persistent_rate_limit_reset(db_connect: Callable, bucket: str, identifier: str) -> None:
    """Reset one counter, for example after a successful admin login."""
    if not isinstance(bucket, str) or not BUCKET_RE.fullmatch(bucket):
        raise ValueError("Invalid rate-limit bucket")
    key_hash = rate_limit_key_hash(identifier)
    with db_connect() as conn:
        conn.execute(
            "DELETE FROM ai_assist_rate_limits WHERE bucket = %s AND key_hash = %s",
            (bucket, key_hash),
        )
