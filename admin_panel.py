"""Authenticated AI-Assist administration panel backed by PostgreSQL."""
from __future__ import annotations

import csv
import hashlib
import hmac
import io
import json
import os
import re
import secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlparse

from rate_limit import persistent_rate_limit_allows, persistent_rate_limit_reset

BASE_DIR = Path(__file__).resolve().parent
ADMIN_HTML = BASE_DIR / "admin.html"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SESSION_HOURS = 12
CLIENT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
TELEGRAM_CHAT_ID_RE = re.compile(r"^-?[0-9]{5,20}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
ONBOARDING_CHECKLIST_KEYS = (
    "company_profile",
    "knowledge_base",
    "website_domain",
    "privacy_policy",
    "widget_installed",
    "chat_tested",
    "lead_tested",
    "lead_handoff",
)
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60
LOGIN_ATTEMPT_MAX_FAILURES = 8


def company_activation_issues(
    privacy_url: str,
    allowed_origins: list[str],
    monthly_message_limit: int,
    checklist: dict,
    *,
    platform_privacy_details_complete: bool,
    paid_model_configured: bool,
    admin_password_minimum_length_met: bool,
) -> list[str]:
    """Return operational prerequisites that must be met before serving a live client."""
    issues = []
    parsed_policy = urlparse(str(privacy_url or "").strip())
    if parsed_policy.scheme != "https" or not parsed_policy.netloc:
        issues.append("Добавьте действующую HTTPS-ссылку на политику конфиденциальности компании.")

    secure_origins = [
        str(origin).strip()
        for origin in (allowed_origins if isinstance(allowed_origins, list) else [])
        if urlparse(str(origin).strip()).scheme == "https"
        and bool(urlparse(str(origin).strip()).netloc)
    ]
    if not secure_origins:
        issues.append("Добавьте хотя бы один разрешённый HTTPS-домен сайта.")

    try:
        limit = int(monthly_message_limit)
    except (TypeError, ValueError):
        limit = 0
    if limit < 1:
        issues.append("Для активной компании установите положительный месячный лимит AI-сообщений.")

    missing = [
        key for key in ONBOARDING_CHECKLIST_KEYS
        if not isinstance(checklist, dict) or checklist.get(key) is not True
    ]
    if missing:
        issues.append("Завершите все 8 этапов подключения, включая проверку передачи заявок.")
    if not platform_privacy_details_complete:
        issues.append("Заполните реквизиты оператора в политике конфиденциальности AI-Assist.")
    if not paid_model_configured:
        issues.append("Настройте проверенную платную AI-модель и ключ провайдера.")
    if not admin_password_minimum_length_met:
        issues.append("Установите пароль администратора длиной не менее 20 символов.")

    return issues


class AdminPanel:
    def __init__(self, db_connect, clients: dict):
        self.db_connect = db_connect
        self.clients = clients

    def ensure_schema(self, conn) -> None:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_assist_clients (
                client_id VARCHAR(64) PRIMARY KEY,
                name TEXT NOT NULL,
                subtitle TEXT NOT NULL DEFAULT '',
                greeting TEXT NOT NULL DEFAULT '',
                allowed_origins TEXT NOT NULL DEFAULT '[]',
                theme_color VARCHAR(30) NOT NULL DEFAULT '#111827',
                system_prompt TEXT NOT NULL,
                active BOOLEAN NOT NULL DEFAULT TRUE,
                plan_code VARCHAR(30) NOT NULL DEFAULT 'demo',
                account_status VARCHAR(20) NOT NULL DEFAULT 'trial',
                connected_at DATE NOT NULL DEFAULT CURRENT_DATE,
                renewal_date DATE,
                setup_fee_byn NUMERIC(12,2) NOT NULL DEFAULT 0,
                monthly_fee_byn NUMERIC(12,2) NOT NULL DEFAULT 0,
                monthly_message_limit INTEGER NOT NULL DEFAULT 0,
                telegram_chat_id VARCHAR(30) NOT NULL DEFAULT '',
                privacy_url TEXT NOT NULL DEFAULT '',
                internal_note TEXT NOT NULL DEFAULT '',
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )
        # Idempotent client CRM migrations; existing rows receive safe defaults.
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS plan_code VARCHAR(30) NOT NULL DEFAULT 'demo'
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS account_status VARCHAR(20) NOT NULL DEFAULT 'trial'
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS connected_at DATE NOT NULL DEFAULT CURRENT_DATE
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS renewal_date DATE
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS setup_fee_byn NUMERIC(12,2) NOT NULL DEFAULT 0
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS monthly_fee_byn NUMERIC(12,2) NOT NULL DEFAULT 0
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS internal_note TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS monthly_message_limit INTEGER NOT NULL DEFAULT 0
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS telegram_chat_id VARCHAR(30) NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS privacy_url TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_clients
            ADD COLUMN IF NOT EXISTS onboarding_checklist JSONB NOT NULL DEFAULT '{}'::jsonb
            """
        )
        # Idempotent migrations: existing leads remain intact and receive defaults.
        conn.execute(
            """
            ALTER TABLE ai_assist_leads
            ADD COLUMN IF NOT EXISTS status VARCHAR(20) NOT NULL DEFAULT 'new'
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_leads
            ADD COLUMN IF NOT EXISTS manager_note TEXT NOT NULL DEFAULT ''
            """
        )
        conn.execute(
            """
            ALTER TABLE ai_assist_leads
            ADD COLUMN IF NOT EXISTS updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_assist_admin_sessions (
                token_hash CHAR(64) PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                expires_at TIMESTAMPTZ NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ai_assist_admin_sessions_expiry
            ON ai_assist_admin_sessions (expires_at)
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS ai_assist_admin_audit_logs (
                id BIGSERIAL PRIMARY KEY,
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                actor VARCHAR(50) NOT NULL DEFAULT 'admin',
                action VARCHAR(80) NOT NULL,
                target_type VARCHAR(40) NOT NULL,
                target_id VARCHAR(100),
                details JSONB NOT NULL DEFAULT '{}'::jsonb
            )
            """
        )
        conn.execute(
            """
            CREATE INDEX IF NOT EXISTS idx_ai_assist_admin_audit_created
            ON ai_assist_admin_audit_logs (created_at DESC)
            """
        )

    def _write_admin_audit(
        self, conn, action: str, target_type: str,
        target_id: str | int | None = None, details: dict | None = None
    ) -> None:
        """Write a minimal audit event; never persist passwords, contacts, notes or prompts."""
        safe_details = {}
        details = details if isinstance(details, dict) else {}

        saved_fields = details.get("saved_fields")
        if isinstance(saved_fields, list):
            allowed_fields = {
                "name", "subtitle", "greeting", "theme_color", "allowed_origins",
                "plan_code", "account_status", "connected_at", "renewal_date",
                "setup_fee_byn", "monthly_fee_byn", "monthly_message_limit",
                "privacy_url", "onboarding_checklist",
            }
            safe_details["saved_fields"] = [
                value for value in saved_fields
                if isinstance(value, str) and value in allowed_fields
            ][:20]

        status = details.get("status")
        if isinstance(status, str) and status in ("new", "in_progress", "done", "trial", "active", "paused", "closed"):
            safe_details["status"] = status

        client_id = details.get("client_id")
        if isinstance(client_id, str) and CLIENT_ID_RE.fullmatch(client_id):
            safe_details["client_id"] = client_id

        row_count = details.get("row_count")
        if isinstance(row_count, int) and 0 <= row_count <= 10000:
            safe_details["row_count"] = row_count

        filters = details.get("filters")
        if isinstance(filters, dict):
            safe_filters = {}
            filter_client = filters.get("client_id")
            filter_status = filters.get("status")
            if isinstance(filter_client, str) and CLIENT_ID_RE.fullmatch(filter_client):
                safe_filters["client_id"] = filter_client
            if isinstance(filter_status, str) and filter_status in ("new", "in_progress", "done"):
                safe_filters["status"] = filter_status
            if safe_filters:
                safe_details["filters"] = safe_filters

        conn.execute(
            """
            INSERT INTO ai_assist_admin_audit_logs
                (actor, action, target_type, target_id, details)
            VALUES ('admin', %s, %s, %s, %s::jsonb)
            """,
            (
                str(action)[:80],
                str(target_type)[:40],
                str(target_id)[:100] if target_id is not None else None,
                json.dumps(safe_details, ensure_ascii=False),
            ),
        )

    def seed_default_clients(self, conn) -> None:
        """Copy clients.json into Postgres once; later edits live in Postgres."""
        for client_id, config in list(self.clients.items()):
            if not isinstance(config, dict):
                continue
            conn.execute(
                """
                INSERT INTO ai_assist_clients
                    (client_id, name, subtitle, greeting, allowed_origins,
                     theme_color, system_prompt)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (client_id) DO NOTHING
                """,
                (
                    client_id,
                    str(config.get("name", "Новая компания"))[:100],
                    str(config.get("subtitle", ""))[:200],
                    str(config.get("greeting", ""))[:500],
                    json.dumps(config.get("allowed_origins", []), ensure_ascii=False),
                    str(config.get("theme_color", "#111827"))[:30],
                    str(config.get("system_prompt", ""))[:12000],
                ),
            )

    def refresh_cache(self, conn) -> None:
        rows = conn.execute(
            """
            SELECT client_id, name, subtitle, greeting, allowed_origins,
                   theme_color, system_prompt, monthly_message_limit, telegram_chat_id,
                   privacy_url, account_status, onboarding_checklist
            FROM ai_assist_clients
            WHERE active = TRUE
            """
        ).fetchall()
        refreshed = {}
        for row in rows:
            try:
                origins = json.loads(row[4] or "[]")
            except (TypeError, ValueError):
                origins = []
            if not isinstance(origins, list):
                origins = []
            account_status = row[10] or "trial"
            message_limit = int(row[7] or 0)
            checklist = row[11] if isinstance(row[11], dict) else {}
            if isinstance(row[11], str):
                try:
                    checklist = json.loads(row[11])
                except (TypeError, ValueError):
                    checklist = {}
            privacy_template_complete = False
            try:
                privacy_source = (BASE_DIR / "privacy.html").read_text(encoding="utf-8").lower()
                privacy_template_complete = "[укажите" not in privacy_source
            except OSError:
                privacy_template_complete = False
            configured_model = os.environ.get("LLM_MODEL", "openrouter/free").strip().lower()
            paid_model_configured = bool(os.environ.get("OPENROUTER_API_KEY")) and configured_model != "openrouter/free"
            activation_ready = not company_activation_issues(
                row[9] or "",
                origins,
                message_limit,
                checklist,
                platform_privacy_details_complete=privacy_template_complete,
                paid_model_configured=paid_model_configured,
                admin_password_minimum_length_met=len(ADMIN_PASSWORD) >= 20,
            )
            refreshed[row[0]] = {
                "name": row[1],
                "subtitle": row[2],
                "greeting": row[3],
                "allowed_origins": origins,
                "theme_color": row[5],
                "system_prompt": row[6],
                "monthly_message_limit": message_limit,
                "telegram_chat_id": row[8] or "",
                "privacy_url": row[9] or "",
                "account_status": account_status,
                "activation_ready": activation_ready,
            }
        self.clients.clear()
        self.clients.update(refreshed)

    def serve_page(self, handler) -> None:
        try:
            body = ADMIN_HTML.read_bytes()
        except OSError:
            handler.send_error(404, "Admin page not found")
            return
        handler.send_response(200)
        handler.send_header("Content-Type", "text/html; charset=utf-8")
        handler.send_header("Content-Length", str(len(body)))
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("X-Frame-Options", "DENY")
        handler.send_header("X-Robots-Tag", "noindex, nofollow")
        handler.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        handler.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        handler.send_header("Strict-Transport-Security", "max-age=31536000")
        handler.end_headers()
        handler.wfile.write(body)

    def _same_origin(self, handler) -> bool:
        """Accept only requests initiated from this HTTPS origin."""
        origin = handler.headers.get("Origin", "")
        host = handler.headers.get("Host", "")
        try:
            parsed = urlparse(origin)
            secure_origin = parsed.scheme.lower() == "https"
            local_dev_origin = (
                parsed.scheme.lower() == "http"
                and parsed.hostname in ("localhost", "127.0.0.1", "::1")
            )
            return bool(
                origin
                and host
                and (secure_origin or local_dev_origin)
                and parsed.netloc.lower() == host.lower()
                and not parsed.path
                and not parsed.params
                and not parsed.query
                and not parsed.fragment
                and not parsed.username
                and not parsed.password
            )
        except Exception:
            return False

    def _session_token(self, handler) -> str:
        cookie = SimpleCookie()
        try:
            cookie.load(handler.headers.get("Cookie", ""))
            morsel = cookie.get("aiassist_admin_session")
            return morsel.value if morsel else ""
        except Exception:
            return ""

    def _session_hash(self, handler) -> str:
        token = self._session_token(handler)
        return hashlib.sha256(token.encode("utf-8")).hexdigest() if token else ""

    def _is_authenticated(self, handler) -> bool:
        token_hash = self._session_hash(handler)
        if not token_hash:
            return False
        try:
            with self.db_connect() as conn:
                row = conn.execute(
                    """
                    SELECT 1 FROM ai_assist_admin_sessions
                    WHERE token_hash = %s AND expires_at > NOW()
                    """,
                    (token_hash,),
                ).fetchone()
            return bool(row)
        except Exception as exc:
            print("Admin session check failed:", type(exc).__name__)
            return False

    def _require_admin(self, handler) -> bool:
        if self._is_authenticated(handler):
            return True
        handler.send_json(401, {"error": "Требуется вход администратора"})
        return False

    def _login_fingerprint(self, handler) -> str:
        # Hash the network address before using it as a rate-limit key.
        address = str(getattr(handler, "client_address", ("unknown",))[0])
        return hashlib.sha256(address.encode("utf-8")).hexdigest()

    def handle_get(self, handler, parsed) -> None:
        path = parsed.path
        if path == "/api/admin/me":
            handler.send_json(200, {"authenticated": self._is_authenticated(handler)})
            return
        if not self._require_admin(handler):
            return

        if path == "/api/admin/stats":
            try:
                with self.db_connect() as conn:
                    clients_count = conn.execute(
                        """
                        SELECT COUNT(*) FROM ai_assist_clients
                        WHERE active = TRUE AND account_status IN ('trial', 'active')
                        """
                    ).fetchone()[0]
                    leads_count = conn.execute(
                        "SELECT COUNT(*) FROM ai_assist_leads"
                    ).fetchone()[0]
                    new_leads_count = conn.execute(
                        "SELECT COUNT(*) FROM ai_assist_leads WHERE status = 'new'"
                    ).fetchone()[0]
                    recent_count = conn.execute(
                        """
                        SELECT COUNT(*) FROM ai_assist_leads
                        WHERE created_at >= NOW() - INTERVAL '30 days'
                        """
                    ).fetchone()[0]
                    crm_totals = conn.execute(
                        """
                        SELECT
                            COUNT(*) FILTER (
                                WHERE active = TRUE AND account_status = 'active'
                                  AND monthly_fee_byn > 0
                            ),
                            COALESCE(SUM(monthly_fee_byn) FILTER (
                                WHERE active = TRUE AND account_status = 'active'
                            ), 0),
                            COALESCE(SUM(setup_fee_byn) FILTER (
                                WHERE active = TRUE AND account_status IN ('trial', 'active')
                            ), 0),
                            COUNT(*) FILTER (
                                WHERE active = TRUE AND account_status = 'active'
                                  AND renewal_date >= CURRENT_DATE
                                  AND renewal_date <= CURRENT_DATE + 30
                            )
                        FROM ai_assist_clients
                        """
                    ).fetchone()
                    renewal_rows = conn.execute(
                        """
                        SELECT client_id, name, plan_code, renewal_date, monthly_fee_byn
                        FROM ai_assist_clients
                        WHERE active = TRUE
                          AND account_status = 'active'
                          AND renewal_date IS NOT NULL
                          AND renewal_date <= CURRENT_DATE + 30
                        ORDER BY renewal_date ASC, name ASC
                        LIMIT 100
                        """
                    ).fetchall()
                handler.send_json(200, {
                    "clients": int(clients_count),
                    "leads": int(leads_count),
                    "new_leads": int(new_leads_count),
                    "leads_30_days": int(recent_count),
                    "paying_clients": int(crm_totals[0] or 0),
                    "monthly_recurring_byn": str(crm_totals[1] or 0),
                    "setup_fees_byn": str(crm_totals[2] or 0),
                    "renewals_30_days": int(crm_totals[3] or 0),
                    "renewals": [{
                        "client_id": row[0],
                        "name": row[1],
                        "plan_code": row[2] or "demo",
                        "renewal_date": row[3].isoformat() if row[3] else None,
                        "monthly_fee_byn": str(row[4] or 0),
                    } for row in renewal_rows],
                })
            except Exception as exc:
                print("Admin stats failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось загрузить статистику"})
            return

        if path == "/api/admin/audit":
            try:
                with self.db_connect() as conn:
                    rows = conn.execute(
                        """
                        SELECT created_at, action, target_type, target_id, details
                        FROM ai_assist_admin_audit_logs
                        ORDER BY created_at DESC, id DESC
                        LIMIT 100
                        """
                    ).fetchall()
                events = []
                for row in rows:
                    details = row[4]
                    if isinstance(details, str):
                        try:
                            details = json.loads(details)
                        except (TypeError, ValueError):
                            details = {}
                    events.append({
                        "created_at": row[0].isoformat() if row[0] else None,
                        "action": row[1],
                        "target_type": row[2],
                        "target_id": row[3] or "",
                        "details": details if isinstance(details, dict) else {},
                    })
                handler.send_json(200, {"events": events})
            except Exception as exc:
                print("Admin audit log load failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось загрузить журнал действий"})
            return

        if path == "/api/admin/usage":
            try:
                with self.db_connect() as conn:
                    totals = conn.execute(
                        """
                        SELECT
                            COUNT(*) FILTER (WHERE status = 'completed'),
                            COUNT(DISTINCT session_id) FILTER (WHERE status = 'completed'),
                            COALESCE(SUM(provider_cost_credits), 0),
                            COUNT(provider_cost_credits),
                            COALESCE(SUM(prompt_tokens), 0),
                            COALESCE(SUM(completion_tokens), 0),
                            COALESCE(SUM(total_tokens), 0),
                            COUNT(*)
                        FROM ai_assist_usage_events
                        WHERE created_at >= date_trunc('month', NOW())
                        """
                    ).fetchone()
                    rows = conn.execute(
                        """
                        SELECT c.client_id, c.name,
                               COUNT(u.id) FILTER (WHERE u.status = 'completed') AS message_count,
                               COUNT(DISTINCT u.session_id) FILTER (WHERE u.status = 'completed') AS conversation_count,
                               c.monthly_message_limit,
                               COALESCE(SUM(u.provider_cost_credits), 0) AS provider_cost_credits,
                               COUNT(u.provider_cost_credits) AS cost_events,
                               COALESCE(SUM(u.prompt_tokens), 0) AS prompt_tokens,
                               COALESCE(SUM(u.completion_tokens), 0) AS completion_tokens,
                               COALESCE(SUM(u.total_tokens), 0) AS total_tokens
                        FROM ai_assist_clients c
                        LEFT JOIN ai_assist_usage_events u
                          ON u.client_id = c.client_id
                         AND u.created_at >= date_trunc('month', NOW())
                        WHERE c.active = TRUE
                        GROUP BY c.client_id, c.name, c.monthly_message_limit
                        ORDER BY COUNT(u.id) DESC, c.name ASC
                        """
                    ).fetchall()
                    demo = conn.execute(
                        """
                        SELECT COUNT(*) FILTER (WHERE status = 'completed'),
                               COUNT(DISTINCT session_id) FILTER (WHERE status = 'completed'),
                               COALESCE(SUM(provider_cost_credits), 0),
                               COUNT(provider_cost_credits),
                               COALESCE(SUM(prompt_tokens), 0),
                               COALESCE(SUM(completion_tokens), 0),
                               COALESCE(SUM(total_tokens), 0)
                        FROM ai_assist_usage_events
                        WHERE client_id = 'ai_assist_public_demo'
                          AND created_at >= date_trunc('month', NOW())
                        """
                    ).fetchone()
                client_rows = [{
                    "client_id": row[0],
                    "name": row[1],
                    "messages": int(row[2] or 0),
                    "conversations": int(row[3] or 0),
                    "monthly_message_limit": int(row[4] or 0),
                    "provider_cost_credits": str(row[5] or 0),
                    "cost_events": int(row[6] or 0),
                    "prompt_tokens": int(row[7] or 0),
                    "completion_tokens": int(row[8] or 0),
                    "total_tokens": int(row[9] or 0),
                } for row in rows]
                if demo and any(int(value or 0) for value in (demo[0], demo[3], demo[4], demo[5], demo[6])):
                    client_rows.append({
                        "client_id": "ai_assist_public_demo",
                        "name": "Публичное демо AI-Assist",
                        "messages": int(demo[0] or 0),
                        "conversations": int(demo[1] or 0),
                        "monthly_message_limit": 0,
                        "provider_cost_credits": str(demo[2] or 0),
                        "cost_events": int(demo[3] or 0),
                        "prompt_tokens": int(demo[4] or 0),
                        "completion_tokens": int(demo[5] or 0),
                        "total_tokens": int(demo[6] or 0),
                    })
                handler.send_json(200, {
                    "messages": int(totals[0] or 0),
                    "conversations": int(totals[1] or 0),
                    "provider_cost_credits": str(totals[2] or 0),
                    "cost_events": int(totals[3] or 0),
                    "prompt_tokens": int(totals[4] or 0),
                    "completion_tokens": int(totals[5] or 0),
                    "total_tokens": int(totals[6] or 0),
                    "total_events": int(totals[7] or 0),
                    "clients": client_rows,
                })
            except Exception as exc:
                print("Admin usage failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось загрузить статистику использования"})
            return

        if path == "/api/admin/clients":
            try:
                with self.db_connect() as conn:
                    rows = conn.execute(
                        """
                        SELECT client_id, name, subtitle, greeting, allowed_origins,
                               theme_color, system_prompt, created_at, updated_at,
                               plan_code, account_status, connected_at, renewal_date,
                               setup_fee_byn, monthly_fee_byn, internal_note,
                               monthly_message_limit, telegram_chat_id, privacy_url,
                               onboarding_checklist
                        FROM ai_assist_clients
                        WHERE active = TRUE
                        ORDER BY created_at DESC, name ASC
                        """
                    ).fetchall()
                clients = []
                for row in rows:
                    try:
                        origins = json.loads(row[4] or "[]")
                    except (TypeError, ValueError):
                        origins = []
                    clients.append({
                        "client_id": row[0],
                        "name": row[1],
                        "subtitle": row[2],
                        "greeting": row[3],
                        "allowed_origins": origins if isinstance(origins, list) else [],
                        "theme_color": row[5],
                        "system_prompt": row[6],
                        "created_at": row[7].isoformat() if row[7] else None,
                        "updated_at": row[8].isoformat() if row[8] else None,
                        "plan_code": row[9] or "demo",
                        "account_status": row[10] or "trial",
                        "connected_at": row[11].isoformat() if row[11] else None,
                        "renewal_date": row[12].isoformat() if row[12] else None,
                        "setup_fee_byn": str(row[13] or 0),
                        "monthly_fee_byn": str(row[14] or 0),
                        "internal_note": row[15] or "",
                        "monthly_message_limit": int(row[16] or 0),
                        "telegram_chat_id": row[17] or "",
                        "privacy_url": row[18] or "",
                        "onboarding_checklist": {
                            key: bool((row[19] or {}).get(key, False))
                            for key in ONBOARDING_CHECKLIST_KEYS
                        } if isinstance(row[19], dict) else {
                            key: False for key in ONBOARDING_CHECKLIST_KEYS
                        },
                    })
                handler.send_json(200, {"clients": clients})
            except Exception as exc:
                print("Admin clients load failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось загрузить компании"})
            return

        if path in ("/api/admin/leads", "/api/admin/leads/export"):
            try:
                from urllib.parse import parse_qs
                params = parse_qs(parsed.query)
                client_id = (params.get("client_id") or [""])[0].strip()
                status = (params.get("status") or [""])[0].strip()
                search = (params.get("q") or [""])[0].strip()[:120]
                default_limit = "10000" if path == "/api/admin/leads/export" else "100"
                try:
                    limit = int((params.get("limit") or [default_limit])[0])
                except ValueError:
                    limit = 10000 if path == "/api/admin/leads/export" else 100
                limit = max(1, min(limit, 10000 if path == "/api/admin/leads/export" else 200))

                if status and status not in ("new", "in_progress", "done"):
                    handler.send_json(400, {"error": "Некорректный статус заявки"})
                    return

                conditions = []
                values = []
                if client_id:
                    conditions.append("client_id = %s")
                    values.append(client_id)
                if status:
                    conditions.append("status = %s")
                    values.append(status)
                if search:
                    conditions.append(
                        "(company ILIKE %s OR name ILIKE %s OR contact ILIKE %s OR client_id ILIKE %s)"
                    )
                    pattern = "%" + search + "%"
                    values.extend([pattern, pattern, pattern, pattern])
                where_sql = (" WHERE " + " AND ".join(conditions)) if conditions else ""

                with self.db_connect() as conn:
                    rows = conn.execute(
                        """
                        SELECT id, created_at, client_id, company, name, contact,
                               source_origin, status, manager_note
                        FROM ai_assist_leads
                        """
                        + where_sql
                        + " ORDER BY created_at DESC LIMIT %s",
                        (*values, limit),
                    ).fetchall()
                    if path == "/api/admin/leads/export":
                        self._write_admin_audit(
                            conn,
                            "leads.exported",
                            "leads",
                            None,
                            {
                                "row_count": len(rows),
                                "filters": {"client_id": client_id, "status": status},
                            },
                        )

                if path == "/api/admin/leads/export":
                    output = io.StringIO(newline="")
                    output.write("\ufeff")
                    writer = csv.writer(output)
                    writer.writerow([
                        "ID", "Дата", "ID компании", "Компания", "Имя",
                        "Контакт", "Источник", "Статус", "Заметка менеджера"
                    ])

                    def safe_csv_cell(value):
                        text = "" if value is None else str(value)
                        if text.startswith(("=", "+", "-", "@", "\t", "\r")):
                            text = "'" + text
                        return text

                    for row in rows:
                        writer.writerow([safe_csv_cell(value) for value in row])
                    body = output.getvalue().encode("utf-8")
                    filename = "ai-assist-leads-" + datetime.now(timezone.utc).strftime("%Y%m%d") + ".csv"
                    handler.send_response(200)
                    handler.send_header("Content-Type", "text/csv; charset=utf-8")
                    handler.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                    handler.send_header("Content-Length", str(len(body)))
                    handler.send_header("Cache-Control", "no-store")
                    handler.send_header("X-Content-Type-Options", "nosniff")
                    handler.end_headers()
                    handler.wfile.write(body)
                    return

                leads = [{
                    "id": row[0],
                    "created_at": row[1].isoformat() if row[1] else None,
                    "client_id": row[2],
                    "company": row[3],
                    "name": row[4],
                    "contact": row[5],
                    "source_origin": row[6],
                    "status": row[7],
                    "manager_note": row[8],
                } for row in rows]
                handler.send_json(200, {"leads": leads})
            except Exception as exc:
                print("Admin leads load/export failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось загрузить или экспортировать заявки"})
            return

        handler.send_json(404, {"error": "Неизвестный раздел администратора"})

    def handle_post(self, handler, path: str, data: dict) -> None:
        if not self._same_origin(handler):
            handler.send_json(403, {"error": "Недопустимый источник запроса"})
            return

        if path == "/api/admin/login":
            if not ADMIN_PASSWORD:
                handler.send_json(503, {"error": "Сначала настройте ADMIN_PASSWORD в Render"})
                return
            try:
                login_allowed = persistent_rate_limit_allows(
                    self.db_connect,
                    "admin-login",
                    self._login_fingerprint(handler),
                    LOGIN_ATTEMPT_MAX_FAILURES,
                    LOGIN_ATTEMPT_WINDOW_SECONDS,
                )
            except Exception as exc:
                print("Persistent admin login rate limit unavailable:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось проверить ограничение входа. Попробуйте позже."})
                return
            if not login_allowed:
                handler.send_json(429, {"error": "Слишком много попыток входа. Повторите через 15 минут."})
                return

            password = data.get("password")
            if not isinstance(password, str) or not hmac.compare_digest(password, ADMIN_PASSWORD):
                handler.send_json(401, {"error": "Неверный пароль"})
                return

            token = secrets.token_urlsafe(32)
            token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
            expires_at = datetime.now(timezone.utc) + timedelta(hours=SESSION_HOURS)
            try:
                with self.db_connect() as conn:
                    conn.execute("DELETE FROM ai_assist_admin_sessions WHERE expires_at <= NOW()")
                    conn.execute(
                        """
                        INSERT INTO ai_assist_admin_sessions (token_hash, expires_at)
                        VALUES (%s, %s)
                        """,
                        (token_hash, expires_at),
                    )
                    self._write_admin_audit(conn, "admin.login_succeeded", "session")
                persistent_rate_limit_reset(
                    self.db_connect, "admin-login", self._login_fingerprint(handler)
                )
                handler.send_json(
                    200,
                    {"status": "ok"},
                    extra_headers={
                        "Set-Cookie": (
                            f"aiassist_admin_session={token}; HttpOnly; Secure; SameSite=Strict; "
                            f"Path=/; Max-Age={SESSION_HOURS * 3600}"
                        )
                    },
                )
            except Exception as exc:
                print("Admin login storage failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось создать сессию"})
            return

        if path == "/api/admin/logout":
            token_hash = self._session_hash(handler)
            try:
                if token_hash:
                    with self.db_connect() as conn:
                        row = conn.execute(
                            "DELETE FROM ai_assist_admin_sessions WHERE token_hash = %s RETURNING token_hash",
                            (token_hash,),
                        ).fetchone()
                        if row:
                            self._write_admin_audit(conn, "admin.logout", "session")
                handler.send_json(
                    200,
                    {"status": "ok"},
                    extra_headers={
                        "Set-Cookie": (
                            "aiassist_admin_session=; HttpOnly; Secure; SameSite=Strict; "
                            "Path=/; Max-Age=0"
                        )
                    },
                )
            except Exception as exc:
                print("Admin logout failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось завершить сессию"})
            return

        if path == "/api/admin/clients/save":
            if not self._require_admin(handler):
                return
            name = str(data.get("name", "")).strip()[:100]
            subtitle = str(data.get("subtitle", "")).strip()[:200]
            greeting = str(data.get("greeting", "")).strip()[:500]
            system_prompt = str(data.get("system_prompt", "")).strip()[:12000]
            theme_color = str(data.get("theme_color", "#111827")).strip()
            requested_id = str(data.get("client_id", "")).strip()
            plan_code = str(data.get("plan_code", "demo")).strip()
            account_status = str(data.get("account_status", "trial")).strip()
            connected_at_raw = str(data.get("connected_at", "")).strip()
            renewal_date_raw = str(data.get("renewal_date", "")).strip()
            internal_note = str(data.get("internal_note", "")).strip()[:1000]
            telegram_chat_id = str(data.get("telegram_chat_id", "")).strip()[:30]
            privacy_url = str(data.get("privacy_url", "")).strip()[:500]
            raw_checklist = data.get("onboarding_checklist", {})
            if not isinstance(raw_checklist, dict):
                handler.send_json(400, {"error": "Чек-лист подключения имеет неверный формат"})
                return
            unknown_checklist_keys = set(raw_checklist) - set(ONBOARDING_CHECKLIST_KEYS)
            if unknown_checklist_keys:
                handler.send_json(400, {"error": "Чек-лист содержит неизвестные пункты"})
                return
            if any(not isinstance(value, bool) for value in raw_checklist.values()):
                handler.send_json(400, {"error": "Пункты чек-листа должны иметь логические значения"})
                return
            onboarding_checklist = {
                key: raw_checklist.get(key, False) for key in ONBOARDING_CHECKLIST_KEYS
            }
            if telegram_chat_id and not TELEGRAM_CHAT_ID_RE.fullmatch(telegram_chat_id):
                handler.send_json(400, {"error": "Telegram Chat ID должен быть числовым идентификатором"})
                return
            if privacy_url:
                parsed_privacy_url = urlparse(privacy_url)
                if parsed_privacy_url.scheme not in ("https", "http") or not parsed_privacy_url.netloc:
                    handler.send_json(400, {"error": "Ссылка на политику должна начинаться с https:// или http://"})
                    return
            try:
                monthly_message_limit = int(data.get("monthly_message_limit", 0) or 0)
                if monthly_message_limit < 0 or monthly_message_limit > 10000000:
                    raise ValueError("Лимит должен быть от 0 до 10 000 000")
            except (TypeError, ValueError):
                handler.send_json(400, {"error": "Укажите целое число для месячного лимита от 0 до 10 000 000"})
                return

            if plan_code not in ("demo", "start", "business", "custom"):
                handler.send_json(400, {"error": "Некорректный тариф"})
                return
            if account_status not in ("trial", "active", "paused", "closed"):
                handler.send_json(400, {"error": "Некорректный статус клиента"})
                return
            try:
                connected_at = date.fromisoformat(connected_at_raw) if connected_at_raw else date.today()
                renewal_date = date.fromisoformat(renewal_date_raw) if renewal_date_raw else None
                setup_fee_byn = Decimal(str(data.get("setup_fee_byn", "0") or "0")).quantize(Decimal("0.01"))
                monthly_fee_byn = Decimal(str(data.get("monthly_fee_byn", "0") or "0")).quantize(Decimal("0.01"))
                max_fee = Decimal("9999999.99")
                if (
                    not setup_fee_byn.is_finite()
                    or not monthly_fee_byn.is_finite()
                    or setup_fee_byn < 0
                    or monthly_fee_byn < 0
                    or setup_fee_byn > max_fee
                    or monthly_fee_byn > max_fee
                ):
                    raise ValueError("Стоимость должна быть от 0 до 9 999 999,99 BYN")
            except (ValueError, InvalidOperation):
                handler.send_json(400, {"error": "Проверьте даты и стоимость в BYN"})
                return

            raw_origins = data.get("allowed_origins", [])
            if not isinstance(raw_origins, list):
                handler.send_json(400, {"error": "Список доменов имеет неверный формат"})
                return
            origins = []
            for raw_origin in raw_origins[:20]:
                value = str(raw_origin).strip().rstrip("/")
                if not value:
                    continue
                parsed_origin = urlparse(value)
                if (
                    parsed_origin.scheme not in ("https", "http")
                    or not parsed_origin.netloc
                    or parsed_origin.path not in ("", "/")
                    or parsed_origin.query
                    or parsed_origin.fragment
                    or (parsed_origin.scheme == "http" and parsed_origin.hostname not in ("localhost", "127.0.0.1"))
                ):
                    handler.send_json(400, {"error": f"Некорректный домен: {value[:120]}"})
                    return
                if value not in origins:
                    origins.append(value)

            if account_status == "active":
                privacy_template_complete = False
                try:
                    platform_privacy_source = (BASE_DIR / "privacy.html").read_text(encoding="utf-8").lower()
                    privacy_template_complete = "[укажите" not in platform_privacy_source
                except OSError:
                    privacy_template_complete = False
                configured_model = os.environ.get("LLM_MODEL", "openrouter/free").strip().lower()
                paid_model_configured = bool(os.environ.get("OPENROUTER_API_KEY")) and configured_model != "openrouter/free"
                activation_issues = company_activation_issues(
                    privacy_url,
                    origins,
                    monthly_message_limit,
                    onboarding_checklist,
                    platform_privacy_details_complete=privacy_template_complete,
                    paid_model_configured=paid_model_configured,
                    admin_password_minimum_length_met=len(ADMIN_PASSWORD) >= 20,
                )
                if activation_issues:
                    handler.send_json(400, {
                        "error": "Нельзя активировать компанию: " + " ".join(activation_issues),
                        "issues": activation_issues,
                    })
                    return

            if not name or not system_prompt:
                handler.send_json(400, {"error": "Заполните название компании и инструкцию AI"})
                return
            if not COLOR_RE.fullmatch(theme_color):
                handler.send_json(400, {"error": "Цвет должен быть в формате #RRGGBB"})
                return
            if requested_id and not CLIENT_ID_RE.fullmatch(requested_id):
                handler.send_json(400, {"error": "Некорректный ID компании"})
                return

            try:
                with self.db_connect() as conn:
                    if requested_id:
                        exists = conn.execute(
                            "SELECT 1 FROM ai_assist_clients WHERE client_id = %s AND active = TRUE",
                            (requested_id,),
                        ).fetchone()
                        if not exists:
                            handler.send_json(404, {"error": "Компания не найдена"})
                            return
                        client_id = requested_id
                    else:
                        client_id = "company_" + secrets.token_hex(4)
                        while conn.execute(
                            "SELECT 1 FROM ai_assist_clients WHERE client_id = %s",
                            (client_id,),
                        ).fetchone():
                            client_id = "company_" + secrets.token_hex(4)

                    conn.execute(
                        """
                        INSERT INTO ai_assist_clients
                            (client_id, name, subtitle, greeting, allowed_origins,
                             theme_color, system_prompt, plan_code, account_status,
                             connected_at, renewal_date, setup_fee_byn, monthly_fee_byn,
                             monthly_message_limit, telegram_chat_id, privacy_url, internal_note,
                             onboarding_checklist, active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, TRUE, NOW())
                        ON CONFLICT (client_id) DO UPDATE SET
                            name = EXCLUDED.name,
                            subtitle = EXCLUDED.subtitle,
                            greeting = EXCLUDED.greeting,
                            allowed_origins = EXCLUDED.allowed_origins,
                            theme_color = EXCLUDED.theme_color,
                            system_prompt = EXCLUDED.system_prompt,
                            plan_code = EXCLUDED.plan_code,
                            account_status = EXCLUDED.account_status,
                            connected_at = EXCLUDED.connected_at,
                            renewal_date = EXCLUDED.renewal_date,
                            setup_fee_byn = EXCLUDED.setup_fee_byn,
                            monthly_fee_byn = EXCLUDED.monthly_fee_byn,
                            monthly_message_limit = EXCLUDED.monthly_message_limit,
                            telegram_chat_id = EXCLUDED.telegram_chat_id,
                            privacy_url = EXCLUDED.privacy_url,
                            internal_note = EXCLUDED.internal_note,
                            onboarding_checklist = EXCLUDED.onboarding_checklist,
                            active = TRUE,
                            updated_at = NOW()
                        """,
                        (
                            client_id, name, subtitle, greeting,
                            json.dumps(origins, ensure_ascii=False),
                            theme_color, system_prompt, plan_code, account_status,
                            connected_at, renewal_date, setup_fee_byn, monthly_fee_byn,
                            monthly_message_limit, telegram_chat_id, privacy_url, internal_note,
                            json.dumps(onboarding_checklist, ensure_ascii=False),
                        ),
                    )
                    self._write_admin_audit(
                        conn,
                        "company.updated" if requested_id else "company.created",
                        "company",
                        client_id,
                        {
                            "saved_fields": [
                                "name", "subtitle", "greeting", "theme_color", "allowed_origins",
                                "plan_code", "account_status", "connected_at", "renewal_date",
                                "setup_fee_byn", "monthly_fee_byn", "monthly_message_limit",
                                "privacy_url", "onboarding_checklist",
                            ]
                        },
                    )
                    self.refresh_cache(conn)

                handler.send_json(200, {
                    "status": "ok",
                    "client_id": client_id,
                    "widget_script": (
                        '<script src="https://ai-assist-site.onrender.com/widget.js?client='
                        + client_id + '" defer></script>'
                    ),
                })
            except Exception as exc:
                print("Admin client save failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось сохранить компанию"})
            return

        if path == "/api/admin/leads/update":
            if not self._require_admin(handler):
                return

            try:
                lead_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                handler.send_json(400, {"error": "Некорректный ID заявки"})
                return

            status = str(data.get("status", "new")).strip()
            manager_note = str(data.get("manager_note", "")).strip()[:1000]
            if lead_id < 1 or status not in ("new", "in_progress", "done"):
                handler.send_json(400, {"error": "Проверьте ID и статус заявки"})
                return

            try:
                with self.db_connect() as conn:
                    row = conn.execute(
                        """
                        UPDATE ai_assist_leads
                        SET status = %s, manager_note = %s, updated_at = NOW()
                        WHERE id = %s
                        RETURNING id, client_id
                        """,
                        (status, manager_note, lead_id),
                    ).fetchone()
                    if row:
                        self._write_admin_audit(
                            conn,
                            "lead.updated",
                            "lead",
                            lead_id,
                            {"status": status, "client_id": row[1]},
                        )
                if not row:
                    handler.send_json(404, {"error": "Заявка не найдена"})
                    return
                handler.send_json(200, {"status": "ok", "id": lead_id})
            except Exception as exc:
                print("Admin lead update failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось сохранить изменения заявки"})
            return

        if path == "/api/admin/leads/delete":
            if not self._require_admin(handler):
                return
            try:
                lead_id = int(data.get("id", 0))
            except (TypeError, ValueError):
                handler.send_json(400, {"error": "Некорректный ID заявки"})
                return
            if lead_id < 1:
                handler.send_json(400, {"error": "Некорректный ID заявки"})
                return
            try:
                with self.db_connect() as conn:
                    row = conn.execute(
                        "DELETE FROM ai_assist_leads WHERE id = %s RETURNING id, client_id",
                        (lead_id,),
                    ).fetchone()
                    if row:
                        self._write_admin_audit(
                            conn,
                            "lead.deleted",
                            "lead",
                            lead_id,
                            {"client_id": row[1]},
                        )
                if not row:
                    handler.send_json(404, {"error": "Заявка не найдена"})
                    return
                handler.send_json(200, {"status": "ok", "id": lead_id})
            except Exception as exc:
                print("Admin lead deletion failed:", type(exc).__name__)
                handler.send_json(503, {"error": "Не удалось удалить заявку"})
            return

        handler.send_json(404, {"error": "Неизвестное действие администратора"})
