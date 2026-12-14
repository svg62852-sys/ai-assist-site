"""AI-Assist multi-client server with PostgreSQL lead storage.
Keeps the existing public landing page from ai_widget_server.py.
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import secrets
import threading
import time
from decimal import Decimal, InvalidOperation
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg

from ai_widget_server import HTML_PAGE, NICHE_PROMPTS
from admin_panel import AdminPanel
from rate_limit import persistent_rate_limit_allows as _persistent_rate_limit_allows

BASE_DIR = Path(__file__).resolve().parent
WIDGET_FILE = BASE_DIR / "widget.js"
CLIENTS_FILE = BASE_DIR / "clients.json"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free").strip() or "openrouter/free"
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
ADMIN_TELEGRAM_CHAT_ID = os.getenv("ADMIN_TELEGRAM_CHAT_ID", "").strip()
try:
    AI_TIMEOUT_SECONDS = max(5, min(60, int(os.getenv("AI_TIMEOUT_SECONDS", "25"))))
except ValueError:
    AI_TIMEOUT_SECONDS = 25
try:
    DATA_RETENTION_MONTHS = max(1, min(60, int(os.getenv("DATA_RETENTION_MONTHS", "12"))))
except ValueError:
    DATA_RETENTION_MONTHS = 12
try:
    ADMIN_AUDIT_RETENTION_DAYS = max(30, min(730, int(os.getenv("ADMIN_AUDIT_RETENTION_DAYS", "180"))))
except ValueError:
    ADMIN_AUDIT_RETENTION_DAYS = 180
RETENTION_LOCK = threading.Lock()
LAST_RETENTION_CLEANUP = 0.0
PORT = int(os.getenv("PORT", "8000"))
CLIENT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
TRACKING_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{12,64}$")
MAX_BODY_BYTES = 20_000
HTTP_READ_TIMEOUT_SECONDS = 15
try:
    MAX_CONCURRENT_REQUESTS = max(4, min(128, int(os.getenv("MAX_CONCURRENT_REQUESTS", "32"))))
except ValueError:
    MAX_CONCURRENT_REQUESTS = 32
RATE_LIMIT_BUCKETS: dict[str, list[float]] = {}
RATE_LIMIT_LOCK = threading.Lock()
NOTIFICATION_POLL_SECONDS = 5
NOTIFICATION_BATCH_SIZE = 10
NOTIFICATION_MAX_ATTEMPTS = 8
NOTIFICATION_WORKER_STOP = threading.Event()


def load_clients() -> dict:
    try:
        with CLIENTS_FILE.open("r", encoding="utf-8") as file:
            value = json.load(file)
        if not isinstance(value, dict):
            print("ERROR: clients.json must contain a JSON object.")
            return {}
        return value
    except FileNotFoundError:
        print("WARNING: clients.json not found; client widgets will not work.")
        return {}
    except Exception as exc:
        print("ERROR: cannot read clients.json:", type(exc).__name__)
        return {}


CLIENTS = load_clients()


def get_client(client_id: str | None) -> dict | None:
    if not isinstance(client_id, str) or not CLIENT_ID_RE.fullmatch(client_id):
        return None
    config = CLIENTS.get(client_id)
    if not client_is_available(config):
        return None
    return config


def client_is_available(config: dict | None) -> bool:
    """Trial clients serve demos; active clients must pass the full pilot readiness gate."""
    if not isinstance(config, dict):
        return False
    status = str(config.get("account_status", "trial")).strip().lower()
    if status == "trial":
        return True
    return status == "active" and config.get("activation_ready") is True


def origin_allowed(origin: str | None, config: dict | None) -> bool:
    if not origin or not config:
        return False
    allowed = config.get("allowed_origins", [])
    if not isinstance(allowed, list):
        return False
    normalized_origin = origin.rstrip("/")
    return normalized_origin in [str(item).rstrip("/") for item in allowed]


def origin_allowed_for_any_client(origin: str | None) -> bool:
    return bool(origin) and any(
        origin_allowed(origin, config)
        for client_id in CLIENTS
        for config in [get_client(client_id)]
        if config is not None
    )


def db_connect():
    if not DATABASE_URL:
        raise RuntimeError("DATABASE_URL is not configured")
    return psycopg.connect(DATABASE_URL, connect_timeout=10)


ADMIN = AdminPanel(db_connect=db_connect, clients=CLIENTS)


def ensure_database_schema(conn) -> None:
    """Create all persistent application tables and indexes."""
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_assist_leads (
            id BIGSERIAL PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            client_id VARCHAR(64) NOT NULL,
            company TEXT NOT NULL,
            name TEXT NOT NULL,
            contact TEXT NOT NULL,
            source_origin TEXT,
            submission_id VARCHAR(64)
        )
        """
    )
    conn.execute(
        """
        ALTER TABLE ai_assist_leads
        ADD COLUMN IF NOT EXISTS submission_id VARCHAR(64)
        """
    )
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_ai_assist_leads_submission
        ON ai_assist_leads (submission_id)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_assist_leads_client_created
        ON ai_assist_leads (client_id, created_at DESC)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_assist_notification_outbox (
            id BIGSERIAL PRIMARY KEY,
            lead_id BIGINT NOT NULL REFERENCES ai_assist_leads(id) ON DELETE CASCADE,
            client_id VARCHAR(64) NOT NULL,
            channel VARCHAR(20) NOT NULL DEFAULT 'telegram',
            recipient VARCHAR(30) NOT NULL DEFAULT '',
            status VARCHAR(20) NOT NULL DEFAULT 'pending',
            attempts INTEGER NOT NULL DEFAULT 0,
            next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            locked_at TIMESTAMPTZ,
            sent_at TIMESTAMPTZ,
            last_error VARCHAR(100) NOT NULL DEFAULT '',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (lead_id, channel)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_assist_notification_outbox_due
        ON ai_assist_notification_outbox (status, next_attempt_at, id)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_assist_rate_limits (
            bucket VARCHAR(40) NOT NULL,
            key_hash CHAR(64) NOT NULL,
            window_started_at TIMESTAMPTZ NOT NULL,
            request_count INTEGER NOT NULL DEFAULT 0,
            updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            PRIMARY KEY (bucket, key_hash)
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_assist_rate_limits_updated
        ON ai_assist_rate_limits (updated_at)
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS ai_assist_usage_events (
            id BIGSERIAL PRIMARY KEY,
            client_id VARCHAR(64) NOT NULL,
            event_id VARCHAR(64) NOT NULL UNIQUE,
            session_id VARCHAR(64) NOT NULL,
            event_type VARCHAR(30) NOT NULL DEFAULT 'chat_message',
            status VARCHAR(20) NOT NULL DEFAULT 'completed',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    conn.execute(
        """
        ALTER TABLE ai_assist_usage_events
        ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'completed'
        """
    )
    # Store provider accounting metadata only; never persist prompts or completions.
    conn.execute(
        """
        ALTER TABLE ai_assist_usage_events
        ADD COLUMN IF NOT EXISTS prompt_tokens INTEGER,
        ADD COLUMN IF NOT EXISTS completion_tokens INTEGER,
        ADD COLUMN IF NOT EXISTS total_tokens INTEGER,
        ADD COLUMN IF NOT EXISTS provider_cost_credits NUMERIC(30, 12),
        ADD COLUMN IF NOT EXISTS provider_model VARCHAR(160),
        ADD COLUMN IF NOT EXISTS provider_name VARCHAR(120),
        ADD COLUMN IF NOT EXISTS provider_request_id VARCHAR(160)
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_assist_usage_client_created
        ON ai_assist_usage_events (client_id, created_at DESC)
        """
    )
    ADMIN.ensure_schema(conn)

    # Migrate the original seeded demo tenant in existing databases. Updating
    # clients.json alone is insufficient because tenant settings are persisted
    # in PostgreSQL after the first initialization.
    legacy_demo = conn.execute(
        """
        SELECT name, subtitle, greeting, allowed_origins, system_prompt
        FROM ai_assist_clients
        WHERE client_id = 'company_001'
        """
    ).fetchone()
    if legacy_demo:
        try:
            legacy_origins = json.loads(legacy_demo[3] or "[]")
        except (TypeError, ValueError):
            legacy_origins = []
        if not isinstance(legacy_origins, list):
            legacy_origins = []
        safe_origins = [
            str(origin).rstrip("/")
            for origin in legacy_origins
            if str(origin).rstrip("/") != "https://www.your-company-site.by"
        ]
        legacy_prompt = str(legacy_demo[4] or "")
        has_fake_seed_content = "Услуга 1 — 100 BYN" in legacy_prompt or "Услуга 2 — от 150 BYN" in legacy_prompt
        origins_changed = safe_origins != [str(origin).rstrip("/") for origin in legacy_origins]
        if has_fake_seed_content or origins_changed:
            safe_subtitle = (
                "Демонстрация AI-Assist на вымышленном примере"
                if has_fake_seed_content else str(legacy_demo[1] or "")
            )
            safe_greeting = (
                "Здравствуйте! Это демонстрационная версия AI-Assist. Какие услуги детейлинга вас интересуют?"
                if has_fake_seed_content else str(legacy_demo[2] or "")
            )
            safe_prompt = (
                "Ты — демонстрационный AI-консультант вымышленной детейлинг-студии. Не представляйся реальной компанией и напоминай, что это демонстрация AI-Assist. Объясняй в общих чертах различия между мойкой, химчисткой, полировкой, керамической защитой и защитной плёнкой. Не выдумывай цены, скидки, сроки, наличие, гарантии, адрес, расписание или реальные отзывы. Если спрашивают стоимость или запись, честно говори, что в демонстрации нет подтверждённого прайса и расписания, и предложи оставить тестовую заявку. Проси только имя и контакт. Не проси документы, платёжные данные или другие лишние персональные сведения."
                if has_fake_seed_content else legacy_prompt
            )
            conn.execute(
                """
                UPDATE ai_assist_clients
                SET name = CASE WHEN name = 'Демо-компания' THEN 'Демо-автодетейлинг' ELSE name END,
                    subtitle = %s,
                    greeting = %s,
                    allowed_origins = %s,
                    system_prompt = %s,
                    updated_at = NOW()
                WHERE client_id = 'company_001'
                """,
                (
                    safe_subtitle,
                    safe_greeting,
                    json.dumps(safe_origins, ensure_ascii=False),
                    safe_prompt,
                ),
            )


def maybe_cleanup_expired_data() -> None:
    """Delete old leads and usage counters according to the configured retention period."""
    global LAST_RETENTION_CLEANUP
    now = time.monotonic()
    if now - LAST_RETENTION_CLEANUP < 24 * 60 * 60:
        return
    with RETENTION_LOCK:
        now = time.monotonic()
        if now - LAST_RETENTION_CLEANUP < 24 * 60 * 60:
            return
        cleanup_succeeded = False
        try:
            with db_connect() as conn:
                conn.execute(
                    "DELETE FROM ai_assist_leads WHERE created_at < NOW() - (%s * INTERVAL '1 month')",
                    (DATA_RETENTION_MONTHS,),
                )
                conn.execute(
                    "DELETE FROM ai_assist_usage_events WHERE created_at < NOW() - (%s * INTERVAL '1 month')",
                    (DATA_RETENTION_MONTHS,),
                )
                conn.execute("DELETE FROM ai_assist_admin_sessions WHERE expires_at <= NOW()")
                conn.execute(
                    "DELETE FROM ai_assist_admin_audit_logs WHERE created_at < NOW() - (%s * INTERVAL '1 day')",
                    (ADMIN_AUDIT_RETENTION_DAYS,),
                )
                conn.execute(
                    "DELETE FROM ai_assist_rate_limits WHERE updated_at < NOW() - INTERVAL '1 hour'"
                )
            cleanup_succeeded = True
            print(f"Data retention cleanup completed: {DATA_RETENTION_MONTHS} months.")
        except Exception as exc:
            print("Data retention cleanup failed:", type(exc).__name__)
        finally:
            # Retry after one hour on DB failure; otherwise run once per day.
            LAST_RETENTION_CLEANUP = time.monotonic() if cleanup_succeeded else time.monotonic() - (23 * 60 * 60)


SYSTEM_REQUIRED_TABLES = (
    "ai_assist_clients",
    "ai_assist_leads",
    "ai_assist_notification_outbox",
    "ai_assist_usage_events",
    "ai_assist_admin_sessions",
    "ai_assist_admin_audit_logs",
    "ai_assist_rate_limits",
)


def build_admin_system_status(
    database_connected: bool,
    database_latency_ms: float | None,
    database_tables: dict[str, bool],
) -> dict:
    """Build a safe operator-only status payload without exposing credential values."""
    tables = {
        table_name: bool(database_tables.get(table_name, False))
        for table_name in SYSTEM_REQUIRED_TABLES
    }
    schema_ready = all(tables.values())
    ai_key_configured = bool(OPENROUTER_API_KEY)
    using_development_model = LLM_MODEL.lower() == "openrouter/free"
    telegram_configured = bool(TELEGRAM_BOT_TOKEN)
    fallback_chat_configured = bool(ADMIN_TELEGRAM_CHAT_ID)

    privacy_details_complete = False
    try:
        privacy_source = (BASE_DIR / "privacy.html").read_text(encoding="utf-8").lower()
        privacy_details_complete = "[укажите" not in privacy_source
    except OSError:
        privacy_details_complete = False
    company_chat_configured = any(
        isinstance(config, dict) and bool(str(config.get("telegram_chat_id") or "").strip())
        for config in CLIENTS.values()
    )
    admin_password = os.environ.get("ADMIN_PASSWORD", "")
    notification_route_configured = telegram_configured and bool(
        fallback_chat_configured or company_chat_configured
    )

    return {
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "pilot_readiness": {
            "privacy_operator_details_complete": privacy_details_complete,
            "admin_password_minimum_length_met": len(admin_password) >= 20,
            "automated_notification_route_configured": notification_route_configured,
            "paid_ai_model_configured": ai_key_configured and not using_development_model,
        },
        "database": {
            "connected": bool(database_connected),
            "latency_ms": round(max(0.0, float(database_latency_ms)), 1)
            if database_latency_ms is not None else None,
            "schema_ready": schema_ready,
            "tables": tables,
        },
        "ai": {
            "api_key_configured": ai_key_configured,
            "model": LLM_MODEL[:120],
            "development_model": using_development_model,
            "paid_model_configured": ai_key_configured and not using_development_model,
        },
        "notifications": {
            "telegram_bot_configured": telegram_configured,
            "fallback_chat_configured": fallback_chat_configured,
            "queue_table_ready": tables["ai_assist_notification_outbox"],
        },
        "rate_limits": {
            "storage": "postgresql",
            "shared_table_ready": tables["ai_assist_rate_limits"],
        },
        "retention": {
            "lead_and_usage_months": DATA_RETENTION_MONTHS,
            "admin_audit_days": ADMIN_AUDIT_RETENTION_DAYS,
        },
        "ai_timeout_seconds": AI_TIMEOUT_SECONDS,
        "capacity": {
            "max_concurrent_http_requests": MAX_CONCURRENT_REQUESTS,
            "http_request_read_timeout_seconds": HTTP_READ_TIMEOUT_SECONDS,
        },
    }


def init_database() -> bool:
    """Create the leads table if it does not exist. Safe to run on every deploy."""
    if not DATABASE_URL:
        print("WARNING: DATABASE_URL is missing. Lead submissions will return HTTP 503.")
        return False

    try:
        with db_connect() as conn:
            ensure_database_schema(conn)
            ADMIN.seed_default_clients(conn)
            ADMIN.refresh_cache(conn)
        print("PostgreSQL ready: leads, clients and admin sessions are available.")
        return True
    except Exception as exc:
        print("WARNING: PostgreSQL initialization failed:", type(exc).__name__)
        return False


def notification_initial_state(
    recipient: str, bot_token_configured: bool | None = None
) -> tuple[str, str]:
    """Describe notification readiness without pretending an unconfigured item is queued."""
    token_ready = bool(TELEGRAM_BOT_TOKEN) if bot_token_configured is None else bool(bot_token_configured)
    if not token_ready:
        return "blocked", "telegram_bot_token_not_configured"
    if not str(recipient or "").strip():
        return "blocked", "telegram_recipient_not_configured"
    return "pending", ""


def save_lead(
    client_id: str,
    company: str,
    name: str,
    contact: str,
    origin: str | None,
    submission_id: str,
    notification_chat_id: str = "",
) -> tuple[int, bool, str, str]:
    """Persist a lead and its notification state atomically."""
    notification_status, notification_error = notification_initial_state(notification_chat_id)
    with db_connect() as conn:
        # Also ensure schema here: Neon Free can wake from idle after app startup.
        ensure_database_schema(conn)
        row = conn.execute(
            """
            INSERT INTO ai_assist_leads
                (client_id, company, name, contact, source_origin, submission_id)
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (submission_id) DO NOTHING
            RETURNING id
            """,
            (
                client_id, company[:150], name[:100], contact[:100],
                origin[:300] if origin else None, submission_id,
            ),
        ).fetchone()
        if row:
            lead_id = int(row[0])
            # This insert shares the lead transaction: a new lead cannot be
            # committed without also recording its notification work item.
            conn.execute(
                """
                INSERT INTO ai_assist_notification_outbox
                    (lead_id, client_id, channel, recipient, status, last_error)
                VALUES (%s, %s, 'telegram', %s, %s, %s)
                ON CONFLICT (lead_id, channel) DO NOTHING
                """,
                (
                    lead_id, client_id, str(notification_chat_id or "").strip()[:30],
                    notification_status, notification_error,
                ),
            )
            return lead_id, True, notification_status, notification_error

        existing = conn.execute(
            "SELECT id FROM ai_assist_leads WHERE submission_id = %s",
            (submission_id,),
        ).fetchone()
        if not existing:
            raise RuntimeError("Database did not return a lead ID after idempotent insert")
        notification = conn.execute(
            """
            SELECT status, last_error
            FROM ai_assist_notification_outbox
            WHERE lead_id = %s AND channel = 'telegram'
            """,
            (int(existing[0]),),
        ).fetchone()
        if not notification:
            return int(existing[0]), False, "blocked", "notification_record_missing"
        return int(existing[0]), False, str(notification[0]), str(notification[1] or "")


def reserve_usage_event(client_id: str, session_id: str, event_id: str) -> tuple[bool, int, int, str, str]:
    """Reserve one monthly AI slot; failed provider calls are released afterwards."""
    if not TRACKING_ID_RE.fullmatch(session_id or ""):
        session_id = "anon_" + secrets.token_hex(16)
    if not TRACKING_ID_RE.fullmatch(event_id or ""):
        event_id = "event_" + secrets.token_hex(16)

    with db_connect() as conn:
        # Serialize reservations per company so concurrent requests cannot exceed a limit.
        conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)", (client_id,))
        client_row = conn.execute(
            "SELECT monthly_message_limit FROM ai_assist_clients WHERE client_id = %s AND active = TRUE",
            (client_id,),
        ).fetchone()
        if not client_row:
            return False, 0, 0, event_id, "inactive"

        limit = max(0, int(client_row[0] or 0))
        conn.execute(
            """
            UPDATE ai_assist_usage_events
            SET status = 'failed'
            WHERE client_id = %s AND status = 'processing'
              AND created_at < NOW() - INTERVAL '5 minutes'
            """,
            (client_id,),
        )

        existing = conn.execute(
            "SELECT status FROM ai_assist_usage_events WHERE event_id = %s",
            (event_id,),
        ).fetchone()
        if existing:
            used = conn.execute(
                """
                SELECT COUNT(*) FROM ai_assist_usage_events
                WHERE client_id = %s
                  AND created_at >= date_trunc('month', NOW())
                  AND status IN ('processing', 'completed')
                """,
                (client_id,),
            ).fetchone()[0]
            return False, int(used or 0), limit, event_id, "duplicate"

        used_row = conn.execute(
            """
            SELECT COUNT(*)
            FROM ai_assist_usage_events
            WHERE client_id = %s
              AND created_at >= date_trunc('month', NOW())
              AND status IN ('processing', 'completed')
            """,
            (client_id,),
        ).fetchone()
        used = int(used_row[0] or 0)
        if limit > 0 and used >= limit:
            return False, used, limit, event_id, "limit"

        inserted = conn.execute(
            """
            INSERT INTO ai_assist_usage_events
                (client_id, event_id, session_id, event_type, status)
            VALUES (%s, %s, %s, 'chat_message', 'processing')
            ON CONFLICT (event_id) DO NOTHING
            RETURNING id
            """,
            (client_id, event_id, session_id),
        ).fetchone()
        if not inserted:
            return False, used, limit, event_id, "duplicate"
        return True, used + 1, limit, event_id, "reserved"


def _usage_db_values(usage_metadata: object) -> tuple:
    """Return bounded, DB-safe accounting fields from provider metadata."""
    data = usage_metadata if isinstance(usage_metadata, dict) else {}
    cost = data.get("provider_cost_credits")
    if not isinstance(cost, Decimal) or not cost.is_finite() or cost < 0:
        cost = None
    return (
        _safe_nonnegative_int(data.get("prompt_tokens")),
        _safe_nonnegative_int(data.get("completion_tokens")),
        _safe_nonnegative_int(data.get("total_tokens")),
        cost,
        data.get("provider_model")[:160] if isinstance(data.get("provider_model"), str) else None,
        data.get("provider_name")[:120] if isinstance(data.get("provider_name"), str) else None,
        data.get("provider_request_id")[:160] if isinstance(data.get("provider_request_id"), str) else None,
    )


def finish_usage_event(event_id: str, successful: bool, usage_metadata: object = None) -> None:
    """Finalize quota use and persist provider-reported accounting metadata."""
    status = "completed" if successful else "failed"
    values = _usage_db_values(usage_metadata)
    with db_connect() as conn:
        conn.execute(
            """
            UPDATE ai_assist_usage_events
            SET status = %s,
                prompt_tokens = COALESCE(%s, prompt_tokens),
                completion_tokens = COALESCE(%s, completion_tokens),
                total_tokens = COALESCE(%s, total_tokens),
                provider_cost_credits = COALESCE(%s, provider_cost_credits),
                provider_model = COALESCE(%s, provider_model),
                provider_name = COALESCE(%s, provider_name),
                provider_request_id = COALESCE(%s, provider_request_id)
            WHERE event_id = %s AND status = 'processing'
            """,
            (status, *values, event_id),
        )


def record_public_demo_usage(
    session_id: str, request_id: str, successful: bool, usage_metadata: object = None
) -> None:
    """Record public landing-page demo spend separately from customer tenants."""
    if not TRACKING_ID_RE.fullmatch(session_id or ""):
        session_id = "anon_" + secrets.token_hex(16)
    if not TRACKING_ID_RE.fullmatch(request_id or ""):
        request_id = secrets.token_urlsafe(24)
    event_id = hashlib.sha256(
        ("public_demo:" + request_id).encode("utf-8")
    ).hexdigest()
    values = _usage_db_values(usage_metadata)
    with db_connect() as conn:
        conn.execute(
            """
            INSERT INTO ai_assist_usage_events (
                client_id, event_id, session_id, event_type, status,
                prompt_tokens, completion_tokens, total_tokens,
                provider_cost_credits, provider_model, provider_name, provider_request_id
            )
            VALUES ('ai_assist_public_demo', %s, %s, 'public_demo', %s,
                    %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (event_id) DO NOTHING
            """,
            (event_id, session_id, "completed" if successful else "failed", *values),
        )


def rate_limit_allows(scope: str, identifier: str, max_requests: int, window_seconds: int) -> bool:
    """Small in-memory rate limiter. Identifiers are hashed and never persisted."""
    key = hashlib.sha256((scope + ":" + identifier).encode("utf-8")).hexdigest()
    now = time.monotonic()
    cutoff = now - window_seconds
    with RATE_LIMIT_LOCK:
        recent = [stamp for stamp in RATE_LIMIT_BUCKETS.get(key, []) if stamp > cutoff]
        if len(recent) >= max_requests:
            RATE_LIMIT_BUCKETS[key] = recent
            return False
        recent.append(now)
        RATE_LIMIT_BUCKETS[key] = recent
        if len(RATE_LIMIT_BUCKETS) > 8000:
            for bucket_key in list(RATE_LIMIT_BUCKETS.keys()):
                retained = [stamp for stamp in RATE_LIMIT_BUCKETS[bucket_key] if stamp > now - 600]
                if retained:
                    RATE_LIMIT_BUCKETS[bucket_key] = retained
                else:
                    RATE_LIMIT_BUCKETS.pop(bucket_key, None)
        return True


def send_telegram_notification(chat_id: str, lead_id: int, company: str, name: str, contact: str, origin: str | None) -> bool:
    """Send a lead notification without allowing Telegram failures to break lead capture."""
    if not TELEGRAM_BOT_TOKEN or not chat_id:
        return False
    message = (
        "<b>Новая заявка AI-Assist</b>\n"
        f"<b>Компания:</b> {html.escape(company[:150])}\n"
        f"<b>Заявка:</b> #{lead_id}\n"
        f"<b>Имя:</b> {html.escape(name[:100])}\n"
        f"<b>Контакт:</b> {html.escape(contact[:100])}\n"
        f"<b>Сайт:</b> {html.escape((origin or 'не указан')[:250])}"
    )
    payload = json.dumps({
        "chat_id": chat_id,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        result = json.loads(response.read().decode("utf-8"))
    if not result.get("ok"):
        raise RuntimeError("Telegram API did not confirm message delivery")
    return True


def resolve_telegram_chat_id(client_id: str) -> str:
    """Resolve the current company chat, falling back to the operator chat."""
    config = CLIENTS.get(client_id) or {}
    if not isinstance(config, dict):
        config = {}
    return str(config.get("telegram_chat_id") or ADMIN_TELEGRAM_CHAT_ID or "").strip()[:30]


def notification_retry_delay_seconds(attempts: int) -> int:
    """Exponential retry delay capped at one hour."""
    safe_attempts = max(1, min(int(attempts or 1), 16))
    return min(30 * (2 ** (safe_attempts - 1)), 3600)


def telegram_error_label(exc: Exception) -> str:
    """Return a safe error code; never persist exception text or bot-token URLs."""
    if isinstance(exc, urllib.error.HTTPError):
        return f"telegram_http_error_{int(exc.code)}"
    if isinstance(exc, urllib.error.URLError):
        return "telegram_network_error"
    if isinstance(exc, TimeoutError):
        return "telegram_timeout"
    return "telegram_delivery_error"


def refresh_blocked_notification_targets() -> None:
    """Resolve missing chat IDs and requeue blocked items after bot configuration is fixed."""
    with db_connect() as conn:
        # A recipient may already be known while the bot token was missing.
        # Requeue those rows automatically once the worker is running with a token.
        conn.execute(
            """
            UPDATE ai_assist_notification_outbox
            SET status = 'pending', last_error = '', next_attempt_at = NOW(),
                updated_at = NOW()
            WHERE status = 'blocked'
              AND recipient <> ''
              AND last_error = 'telegram_bot_token_not_configured'
            """
        )
        rows = conn.execute(
            """
            SELECT id, client_id
            FROM ai_assist_notification_outbox
            WHERE status IN ('pending', 'blocked')
              AND recipient = ''
              AND updated_at <= NOW() - INTERVAL '60 seconds'
            ORDER BY created_at ASC
            LIMIT 100
            """
        ).fetchall()
        for notification_id, client_id in rows:
            recipient = resolve_telegram_chat_id(str(client_id))
            if recipient:
                conn.execute(
                    """
                    UPDATE ai_assist_notification_outbox
                    SET recipient = %s, status = 'pending', last_error = '',
                        next_attempt_at = NOW(), updated_at = NOW()
                    WHERE id = %s AND status IN ('pending', 'blocked') AND recipient = ''
                    """,
                    (recipient, notification_id),
                )
            else:
                conn.execute(
                    """
                    UPDATE ai_assist_notification_outbox
                    SET status = 'blocked', last_error = 'telegram_recipient_not_configured',
                        updated_at = NOW()
                    WHERE id = %s AND status IN ('pending', 'blocked') AND recipient = ''
                    """,
                    (notification_id,),
                )


def process_notification_batch(batch_size: int = NOTIFICATION_BATCH_SIZE) -> int:
    """Claim due notifications safely across multiple app instances and send them."""
    if not TELEGRAM_BOT_TOKEN or not DATABASE_URL:
        return 0

    refresh_blocked_notification_targets()
    with db_connect() as conn:
        claimed = conn.execute(
            """
            WITH due AS (
                SELECT id
                FROM ai_assist_notification_outbox
                WHERE recipient <> ''
                  AND (
                    (status = 'pending' AND next_attempt_at <= NOW())
                    OR
                    (status = 'processing' AND locked_at < NOW() - INTERVAL '2 minutes')
                  )
                ORDER BY next_attempt_at ASC, id ASC
                FOR UPDATE SKIP LOCKED
                LIMIT %s
            )
            UPDATE ai_assist_notification_outbox AS outbox
            SET status = 'processing',
                attempts = outbox.attempts + 1,
                locked_at = NOW(),
                updated_at = NOW()
            FROM due, ai_assist_leads AS lead
            WHERE outbox.id = due.id
              AND lead.id = outbox.lead_id
            RETURNING
                outbox.id, outbox.lead_id, outbox.client_id, outbox.recipient,
                outbox.attempts, lead.company, lead.name, lead.contact, lead.source_origin
            """,
            (max(1, min(int(batch_size), 50)),),
        ).fetchall()

    for row in claimed:
        notification_id, lead_id, client_id, recipient, attempts, company, name, contact, origin = row
        try:
            send_telegram_notification(
                str(recipient), int(lead_id), str(company), str(name), str(contact), origin
            )
        except Exception as exc:
            error_code = telegram_error_label(exc)
            is_final = int(attempts) >= NOTIFICATION_MAX_ATTEMPTS
            next_status = "failed" if is_final else "pending"
            retry_delay = notification_retry_delay_seconds(int(attempts))
            with db_connect() as conn:
                conn.execute(
                    """
                    UPDATE ai_assist_notification_outbox
                    SET status = %s,
                        next_attempt_at = NOW() + (%s * INTERVAL '1 second'),
                        locked_at = NULL,
                        last_error = %s,
                        updated_at = NOW()
                    WHERE id = %s AND status = 'processing'
                    """,
                    (next_status, retry_delay, error_code, notification_id),
                )
            print(
                f"Telegram notification {next_status}: outbox_id={notification_id}, "
                f"lead_id={lead_id}, error={error_code}"
            )
        else:
            with db_connect() as conn:
                conn.execute(
                    """
                    UPDATE ai_assist_notification_outbox
                    SET status = 'sent', sent_at = NOW(), locked_at = NULL,
                        last_error = '', updated_at = NOW()
                    WHERE id = %s AND status = 'processing'
                    """,
                    (notification_id,),
                )
            print(f"Telegram notification sent: outbox_id={notification_id}, lead_id={lead_id}")

    return len(claimed)


def notification_worker_loop() -> None:
    """Background delivery loop; the public lead request never waits for Telegram."""
    print("Telegram notification worker started.")
    while not NOTIFICATION_WORKER_STOP.is_set():
        try:
            process_notification_batch()
        except Exception as exc:
            # Do not print exception text: HTTP errors can contain a token-bearing URL.
            print("Telegram notification worker cycle failed:", type(exc).__name__)
        NOTIFICATION_WORKER_STOP.wait(NOTIFICATION_POLL_SECONDS)


def get_telegram_chats() -> list[dict]:
    """Return recent chat IDs for the authenticated admin; never return message text or bot token."""
    if not TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN не настроен в Render")
    payload = json.dumps({
        "limit": 20,
        "allowed_updates": ["message"],
    }).encode("utf-8")
    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/getUpdates",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=8) as response:
        data = json.loads(response.read().decode("utf-8"))
    if not data.get("ok"):
        raise RuntimeError("Telegram не вернул обновления. Проверьте токен и настройки webhook.")
    chats = {}
    for update in data.get("result") or []:
        message = update.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if chat_id is None:
            continue
        first_name = str(chat.get("first_name") or "").strip()
        last_name = str(chat.get("last_name") or "").strip()
        title = str(chat.get("title") or "").strip()
        username = str(chat.get("username") or "").strip()
        display = title or " ".join(x for x in (first_name, last_name) if x) or (("@" + username) if username else "Telegram chat")
        chats[str(chat_id)] = {
            "id": str(chat_id),
            "title": display[:100],
            "username": username[:64],
            "type": str(chat.get("type") or "unknown"),
        }
    return list(chats.values())[-20:]


def sanitize_chat_history(history: object) -> list[dict]:
    """Keep only bounded user/assistant messages before forwarding to an AI provider."""
    if not isinstance(history, list):
        return []
    safe_history = []
    for item in history[-10:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            safe_history.append({"role": role, "content": content[:2000]})
    return safe_history


def _safe_nonnegative_int(value: object) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed < 0 or parsed > 2_147_483_647:
        return None
    if isinstance(value, float) and not value.is_integer():
        return None
    return parsed


def extract_openrouter_usage(response_data: object) -> dict:
    """Extract accounting metadata without retaining message content."""
    if not isinstance(response_data, dict):
        return {}
    usage = response_data.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    metadata = {
        "prompt_tokens": _safe_nonnegative_int(usage.get("prompt_tokens")),
        "completion_tokens": _safe_nonnegative_int(usage.get("completion_tokens")),
        "total_tokens": _safe_nonnegative_int(usage.get("total_tokens")),
        "provider_cost_credits": None,
        "provider_model": (
            response_data.get("model")[:160]
            if isinstance(response_data.get("model"), str) else LLM_MODEL[:160]
        ),
        "provider_name": (
            response_data.get("provider")[:120]
            if isinstance(response_data.get("provider"), str) else None
        ),
        "provider_request_id": (
            response_data.get("id")[:160]
            if isinstance(response_data.get("id"), str) else None
        ),
    }
    raw_cost = usage.get("cost")
    if raw_cost is not None and not isinstance(raw_cost, bool):
        try:
            cost = Decimal(str(raw_cost))
            maximum = Decimal("999999999999999999.999999999999")
            if cost.is_finite() and Decimal("0") <= cost <= maximum:
                metadata["provider_cost_credits"] = cost
        except (InvalidOperation, TypeError, ValueError):
            pass
    return metadata


def ask_openrouter(system_prompt: str, history: list) -> tuple[str, bool, dict]:
    if not OPENROUTER_API_KEY:
        return "AI-консультант временно не настроен. Пожалуйста, оставьте заявку.", False, {}

    safe_history = sanitize_chat_history(history)
    messages = [{"role": "system", "content": system_prompt[:12000]}] + safe_history
    payload = json.dumps(
        {
            "model": LLM_MODEL,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 800,
            "usage": {"include": True},
            # Leave provider routing automatic so OpenRouter can retry healthy providers.
        }
    ).encode("utf-8")

    last_usage = {}
    for attempt in range(2):
        request = urllib.request.Request(
            "https://openrouter.ai/api/v1/chat/completions",
            data=payload,
            headers={
                "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://ai-assist-site.onrender.com",
                "X-Title": "AI-Assist Widget",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=AI_TIMEOUT_SECONDS) as response:
                result = json.loads(response.read().decode("utf-8"))
            usage_metadata = extract_openrouter_usage(result)
            if usage_metadata:
                last_usage = usage_metadata
            choices = result.get("choices") or []
            if choices:
                answer = (choices[0].get("message", {}).get("content") or "").strip()
                if answer:
                    return answer[:5000], True, usage_metadata
            print("OpenRouter returned no usable choices")
            # A metered HTTP 200 without a usable answer may still have incurred
            # provider cost. Record it and do not issue a second billable attempt.
            if any(usage_metadata.get(key) is not None for key in (
                "prompt_tokens", "completion_tokens", "total_tokens", "provider_cost_credits"
            )):
                return "Сейчас не получилось получить ответ. Попробуйте ещё раз или оставьте заявку.", False, usage_metadata
        except urllib.error.HTTPError as exc:
            print(f"OpenRouter HTTP error: status={exc.code}")
            if exc.code in (401, 403):
                return "Не удалось авторизоваться в AI-сервисе. Сообщите администратору.", False, last_usage
        except Exception as exc:
            print("OpenRouter error:", type(exc).__name__)
        if attempt == 0:
            time.sleep(1)

    return "Сейчас не получилось получить ответ. Попробуйте ещё раз или оставьте заявку.", False, last_usage


class Handler(BaseHTTPRequestHandler):
    server_version = "AI-Assist"
    sys_version = ""
    timeout = HTTP_READ_TIMEOUT_SECONDS

    def parse_request(self):
        # Protect request-line and header parsing from clients that trickle bytes.
        try:
            return super().parse_request()
        finally:
            # Long AI-provider calls must not inherit the short request-read timeout.
            self.connection.settimeout(None)

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_json(self, status: int, payload: dict, allowed_origin: str | None = None, extra_headers: dict | None = None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        for header_name, header_value in (extra_headers or {}).items():
            self.send_header(header_name, header_value)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > MAX_BODY_BYTES:
                return {}
            # Apply a finite timeout only while reading the bounded request body.
            self.connection.settimeout(HTTP_READ_TIMEOUT_SECONDS)
            try:
                raw_body = self.rfile.read(length)
            finally:
                self.connection.settimeout(None)
            if len(raw_body) != length:
                return {}
            parsed = json.loads(raw_body.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}

    def do_OPTIONS(self):
        origin = self.headers.get("Origin")
        if not origin_allowed_for_any_client(origin):
            self.send_error(403, "Origin is not allowlisted")
            return
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", origin)
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Max-Age", "600")
        self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.end_headers()

    def do_GET(self):
        maybe_cleanup_expired_data()
        parsed = urlparse(self.path)

        if parsed.path == "/admin" or parsed.path == "/admin/":
            ADMIN.serve_page(self)
            return

        if parsed.path == "/api/admin/system":
            if not ADMIN._require_admin(self):
                return
            started_at = time.perf_counter()
            try:
                placeholders = ", ".join(
                    "to_regclass(%s) IS NOT NULL" for _ in SYSTEM_REQUIRED_TABLES
                )
                params = tuple("public." + name for name in SYSTEM_REQUIRED_TABLES)
                with db_connect() as conn:
                    row = conn.execute(
                        "SELECT " + placeholders,
                        params,
                    ).fetchone()
                tables = {
                    name: bool(row[index])
                    for index, name in enumerate(SYSTEM_REQUIRED_TABLES)
                } if row else {}
                latency_ms = (time.perf_counter() - started_at) * 1000
                self.send_json(
                    200,
                    build_admin_system_status(True, latency_ms, tables),
                )
            except Exception as exc:
                print("Admin system status check failed:", type(exc).__name__)
                self.send_json(
                    200,
                    build_admin_system_status(False, None, {}),
                )
            return

        if parsed.path == "/api/admin/notifications":
            if not ADMIN._require_admin(self):
                return
            try:
                with db_connect() as conn:
                    summary_rows = conn.execute(
                        """
                        SELECT status, COUNT(*)
                        FROM ai_assist_notification_outbox
                        GROUP BY status
                        """
                    ).fetchall()
                    rows = conn.execute(
                        """
                        SELECT outbox.id, outbox.lead_id, outbox.client_id, lead.company,
                               outbox.status, outbox.attempts, outbox.last_error,
                               outbox.created_at, outbox.next_attempt_at, outbox.sent_at
                        FROM ai_assist_notification_outbox AS outbox
                        JOIN ai_assist_leads AS lead ON lead.id = outbox.lead_id
                        ORDER BY outbox.created_at DESC, outbox.id DESC
                        LIMIT 50
                        """
                    ).fetchall()
                summary = {"pending": 0, "processing": 0, "sent": 0, "failed": 0, "blocked": 0}
                for status, count in summary_rows:
                    if status in summary:
                        summary[status] = int(count)
                self.send_json(200, {
                    "summary": summary,
                    "recent": [{
                        "id": int(row[0]),
                        "lead_id": int(row[1]),
                        "client_id": str(row[2]),
                        "company": str(row[3]),
                        "status": str(row[4]),
                        "attempts": int(row[5] or 0),
                        "last_error": str(row[6] or ""),
                        "created_at": row[7].isoformat() if row[7] else None,
                        "next_attempt_at": row[8].isoformat() if row[8] else None,
                        "sent_at": row[9].isoformat() if row[9] else None,
                    } for row in rows],
                })
            except Exception as exc:
                print("Admin notification queue load failed:", type(exc).__name__)
                self.send_json(503, {"error": "Не удалось загрузить очередь уведомлений"})
            return

        if parsed.path == "/api/admin/telegram/chats":
            if not ADMIN._require_admin(self):
                return
            try:
                self.send_json(200, {"chats": get_telegram_chats()})
            except Exception as exc:
                print("Telegram chat lookup failed:", type(exc).__name__)
                self.send_json(503, {"error": "Не удалось получить список Telegram-чатов"})
            return

        if parsed.path.startswith("/api/admin/"):
            ADMIN.handle_get(self, parsed)
            return

        if parsed.path in ("/privacy", "/privacy/"):
            privacy_file = BASE_DIR / "privacy.html"
            try:
                body = privacy_file.read_bytes()
            except OSError:
                self.send_error(404, "Privacy page not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/health":
            database_ok = False
            if DATABASE_URL:
                try:
                    with db_connect() as conn:
                        conn.execute("SELECT 1")
                    database_ok = True
                except Exception as exc:
                    print("Health check database error:", type(exc).__name__)
            self.send_json(
                200 if database_ok else 503,
                {"status": "ok" if database_ok else "degraded", "database": "connected" if database_ok else "unavailable"},
            )
            return

        if parsed.path == "/widget.js":
            try:
                body = WIDGET_FILE.read_bytes()
            except FileNotFoundError:
                self.send_error(404, "widget.js not found")
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/javascript; charset=utf-8")
            self.send_header("Cache-Control", "public, max-age=300")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Strict-Transport-Security", "max-age=31536000")
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/config":
            params = parse_qs(parsed.query)
            client_id = (params.get("client_id") or [""])[0]
            config = get_client(client_id)
            origin = self.headers.get("Origin")

            # A same-origin or direct GET can omit Origin; this endpoint returns
            # only public display settings. Cross-origin browser requests are
            # checked against the configured allowlist.
            if not config or (origin and not origin_allowed(origin, config)):
                self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                return

            self.send_json(
                200,
                {
                    "name": str(config.get("name", "AI-консультант"))[:100],
                    "subtitle": str(config.get("subtitle", "Ответим на ваши вопросы"))[:120],
                    "greeting": str(config.get("greeting", "Здравствуйте! Чем могу помочь?"))[:500],
                    "theme_color": str(config.get("theme_color", "#111827"))[:30],
                    "privacy_url": str(config.get("privacy_url", ""))[:500],
                },
                allowed_origin=origin if origin else None,
            )
            return

        self.send_error(404)

    def do_POST(self):
        maybe_cleanup_expired_data()
        data = self.read_json()
        origin = self.headers.get("Origin")

        if self.path == "/api/admin/notifications/retry":
            if not ADMIN._same_origin(self):
                self.send_json(403, {"error": "Недопустимый источник запроса"})
                return
            if not ADMIN._require_admin(self):
                return
            try:
                with db_connect() as conn:
                    retried = conn.execute(
                        """
                        UPDATE ai_assist_notification_outbox
                        SET status = 'pending', attempts = 0, next_attempt_at = NOW(),
                            locked_at = NULL, last_error = '', updated_at = NOW()
                        WHERE status = 'failed'
                        RETURNING id
                        """
                    ).fetchall()
                    ADMIN._write_admin_audit(
                        conn, "notifications.retried", "notification_outbox", None,
                        {"row_count": len(retried)}
                    )
                self.send_json(200, {"status": "ok", "retried": len(retried)})
            except Exception as exc:
                print("Admin notification retry failed:", type(exc).__name__)
                self.send_json(503, {"error": "Не удалось вернуть уведомления в очередь"})
            return

        if self.path.startswith("/api/admin/"):
            ADMIN.handle_post(self, self.path, data)
            return

        if self.path == "/api/chat":
            client_id = data.get("client_id")
            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                system_prompt = config.get("system_prompt")
                if not isinstance(system_prompt, str) or not system_prompt.strip():
                    self.send_json(500, {"error": "Client prompt is not configured"}, origin)
                    return

                session_id = str(data.get("session_id", "")).strip()
                visitor_key = session_id if TRACKING_ID_RE.fullmatch(session_id) else self.client_address[0]
                try:
                    session_allowed = _persistent_rate_limit_allows(
                        db_connect, "chat-session", f"{client_id}:{visitor_key}", 30, 60
                    )
                    client_allowed = _persistent_rate_limit_allows(
                        db_connect, "chat-client", client_id, 300, 60
                    )
                except Exception as exc:
                    print("Persistent chat rate limit unavailable:", type(exc).__name__)
                    self.send_json(
                        503,
                        {"error": "Сервис временно недоступен. Попробуйте позже."},
                        allowed_origin=origin,
                    )
                    return
                if not session_allowed:
                    self.send_json(429, {"error": "Слишком много сообщений за короткое время. Попробуйте через минуту."}, allowed_origin=origin)
                    return
                if not client_allowed:
                    self.send_json(429, {"error": "У этого AI-консультанта сейчас высокая нагрузка. Попробуйте чуть позже."}, allowed_origin=origin)
                    return

                event_id = str(data.get("request_id", "")).strip()
                try:
                    allowed, used, limit, reserved_event_id, reason = reserve_usage_event(client_id, session_id, event_id)
                except Exception as exc:
                    print("Usage limit check failed:", type(exc).__name__)
                    self.send_json(
                        503,
                        {"error": "Не удалось проверить лимит использования. Попробуйте позже."},
                        allowed_origin=origin,
                    )
                    return
                if not allowed:
                    if reason == "limit":
                        self.send_json(429, {
                            "error": "Месячный лимит сообщений AI для этой компании исчерпан.",
                            "used": used,
                            "limit": limit,
                        }, allowed_origin=origin)
                    elif reason == "duplicate":
                        self.send_json(409, {"error": "Этот запрос уже был обработан. Отправьте новое сообщение."}, allowed_origin=origin)
                    else:
                        self.send_json(403, {"error": "Компания не активна."}, allowed_origin=origin)
                    return

                reply, ai_success, usage_metadata = ask_openrouter(system_prompt, data.get("history", []))
                try:
                    finish_usage_event(reserved_event_id, ai_success, usage_metadata)
                except Exception as exc:
                    print("Could not finalize usage event:", type(exc).__name__)
                if not ai_success:
                    self.send_json(502, {"error": reply}, allowed_origin=origin)
                    return
                self.send_json(200, {"reply": reply, "used": used, "limit": limit}, allowed_origin=origin)
                return

            # Public homepage demo is separately rate-limited and is not stored in client analytics.
            public_session = str(data.get("session_id", "")).strip()
            visitor_key = public_session if TRACKING_ID_RE.fullmatch(public_session) else self.client_address[0]
            try:
                demo_allowed = _persistent_rate_limit_allows(
                    db_connect, "public-demo", visitor_key, 20, 60
                )
            except Exception as exc:
                print("Persistent public-demo rate limit unavailable:", type(exc).__name__)
                self.send_json(503, {"error": "Демо временно недоступно. Попробуйте позже."})
                return
            if not demo_allowed:
                self.send_json(429, {"error": "Слишком много запросов. Попробуйте через минуту."})
                return
            niche = data.get("niche", "studio")
            system_prompt = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["studio"])
            reply, ai_success, usage_metadata = ask_openrouter(system_prompt, data.get("history", []))
            try:
                record_public_demo_usage(public_session, str(data.get("request_id", "")).strip(), ai_success, usage_metadata)
            except Exception as exc:
                print("Could not record public demo usage:", type(exc).__name__)
            self.send_json(200 if ai_success else 502, {"reply": reply})
            return

        if self.path == "/api/lead":
            name = str(data.get("name", "")).strip()[:100]
            contact = str(data.get("phone", "")).strip()[:100]
            if not name or not contact:
                self.send_json(400, {"error": "Укажите имя и способ связи."}, allowed_origin=origin if origin else None)
                return

            if str(data.get("website", "")).strip():
                self.send_json(200, {"status": "ok"})
                return

            client_id = data.get("client_id")
            config = None
            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                saved_client_id = client_id
                company = str(config.get("name", "Unknown company"))[:150]
            else:
                saved_client_id = "ai_assist_studio"
                company = "AI-Assist Studio"

            session_id = str(data.get("session_id", "")).strip()
            visitor_key = session_id if TRACKING_ID_RE.fullmatch(session_id) else self.client_address[0]
            rate_key = f"{saved_client_id}:{visitor_key}:{origin or 'direct'}"
            try:
                visitor_allowed = _persistent_rate_limit_allows(
                    db_connect, "lead-visitor", rate_key, 5, 600
                )
                company_allowed = _persistent_rate_limit_allows(
                    db_connect, "lead-company", saved_client_id, 60, 600
                )
            except Exception as exc:
                print("Persistent lead rate limit unavailable:", type(exc).__name__)
                self.send_json(
                    503,
                    {"error": "Форма временно недоступна. Попробуйте позже."},
                    allowed_origin=origin if client_id else None,
                )
                return
            if not visitor_allowed:
                self.send_json(429, {"error": "Слишком много заявок. Попробуйте позже."}, allowed_origin=origin if client_id else None)
                return
            if not company_allowed:
                self.send_json(429, {"error": "Форма временно перегружена. Попробуйте позже."}, allowed_origin=origin if client_id else None)
                return

            notification_chat_id = ""
            if config:
                notification_chat_id = str(config.get("telegram_chat_id") or "").strip()
            if not notification_chat_id:
                notification_chat_id = ADMIN_TELEGRAM_CHAT_ID

            request_id = str(data.get("request_id", "")).strip()
            if not TRACKING_ID_RE.fullmatch(request_id):
                request_id = "lead_" + secrets.token_hex(16)
            submission_id = hashlib.sha256(
                (saved_client_id + ":" + request_id).encode("utf-8")
            ).hexdigest()
            try:
                lead_id, created, notification_status, notification_error = save_lead(
                    saved_client_id, company, name, contact, origin, submission_id,
                    notification_chat_id=notification_chat_id,
                )
            except Exception as exc:
                print("Could not save lead to PostgreSQL:", type(exc).__name__)
                self.send_json(503, {"error": "Не удалось сохранить заявку. Повторите попытку позже."}, allowed_origin=origin if client_id else None)
                return

            # Telegram delivery happens in the background. The request confirms the
            # database save and never waits for the Telegram API.
            if created:
                print(f"NEW LEAD SAVED: id={lead_id}, client_id={saved_client_id}, company={company}")
            self.send_json(
                200,
                {
                    "status": "ok",
                    "lead_id": lead_id,
                    "duplicate": not created,
                    "telegram_notified": notification_status == "sent",
                    "notification_queued": notification_status in ("pending", "processing"),
                    "notification_status": notification_status,
                },
                allowed_origin=origin if client_id else None,
            )
            return

        self.send_error(404)


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server with bounded concurrency and an explicit overload response."""

    daemon_threads = True
    request_queue_size = 64

    def __init__(self, server_address, request_handler_class, max_workers: int = MAX_CONCURRENT_REQUESTS):
        if not isinstance(max_workers, int) or not 1 <= max_workers <= 128:
            raise ValueError("max_workers must be an integer between 1 and 128")
        self.max_workers = max_workers
        self._request_slots = threading.BoundedSemaphore(max_workers)
        super().__init__(server_address, request_handler_class)

    @staticmethod
    def _reject_overloaded_request(request) -> None:
        body = json.dumps(
            {"error": "Сервис временно перегружен. Попробуйте через несколько секунд."},
            ensure_ascii=False,
        ).encode("utf-8")
        headers = (
            b"HTTP/1.1 503 Service Unavailable\r\n"
            b"Content-Type: application/json; charset=utf-8\r\n"
            b"Cache-Control: no-store\r\n"
            b"X-Content-Type-Options: nosniff\r\n"
            b"Strict-Transport-Security: max-age=31536000\r\n"
            b"Retry-After: 5\r\n"
            b"Connection: close\r\n"
            + f"Content-Length: {len(body)}\r\n\r\n".encode("ascii")
        )
        try:
            request.sendall(headers + body)
        except OSError:
            pass

    def process_request(self, request, client_address):
        if not self._request_slots.acquire(blocking=False):
            self._reject_overloaded_request(request)
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._request_slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._request_slots.release()


if __name__ == "__main__":
    init_database()
    threading.Thread(
        target=notification_worker_loop,
        name="telegram-notification-worker",
        daemon=True,
    ).start()
    print(f"HTTP concurrency limit: {MAX_CONCURRENT_REQUESTS} workers; request read timeout: {HTTP_READ_TIMEOUT_SECONDS}s")
    print(f"AI-Assist server listening on 0.0.0.0:{PORT}")
    print(f"Loaded client IDs: {', '.join(CLIENTS.keys()) or '(none)'}")
    print(f"LLM model: {LLM_MODEL}; API key configured: {bool(OPENROUTER_API_KEY)}")
    if LLM_MODEL == "openrouter/free":
        print("WARNING: openrouter/free is for development; set a paid production model in Render as LLM_MODEL.")
    if not TELEGRAM_BOT_TOKEN:
        print("INFO: Telegram notifications are disabled until TELEGRAM_BOT_TOKEN is configured.")
    BoundedThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
