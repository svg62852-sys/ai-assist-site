"""AI-Assist multi-client server with PostgreSQL lead storage.
Keeps the existing public landing page from ai_widget_server.py.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import psycopg

from ai_widget_server import HTML_PAGE, NICHE_PROMPTS
from admin_panel import AdminPanel

BASE_DIR = Path(__file__).resolve().parent
WIDGET_FILE = BASE_DIR / "widget.js"
CLIENTS_FILE = BASE_DIR / "clients.json"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free")
PORT = int(os.getenv("PORT", "8000"))
CLIENT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
TRACKING_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{12,64}$")
MAX_BODY_BYTES = 20_000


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
        print("ERROR: cannot read clients.json:", repr(exc))
        return {}


CLIENTS = load_clients()


def get_client(client_id: str | None) -> dict | None:
    if not isinstance(client_id, str) or not CLIENT_ID_RE.fullmatch(client_id):
        return None
    config = CLIENTS.get(client_id)
    return config if isinstance(config, dict) else None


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
        for config in CLIENTS.values()
        if isinstance(config, dict)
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
            source_origin TEXT
        )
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
        CREATE TABLE IF NOT EXISTS ai_assist_usage_events (
            id BIGSERIAL PRIMARY KEY,
            client_id VARCHAR(64) NOT NULL,
            event_id VARCHAR(64) NOT NULL UNIQUE,
            session_id VARCHAR(64) NOT NULL,
            event_type VARCHAR(30) NOT NULL DEFAULT 'chat_message',
            created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
        )
        """
    )
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_ai_assist_usage_client_created
        ON ai_assist_usage_events (client_id, created_at DESC)
        """
    )
    ADMIN.ensure_schema(conn)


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
        print("WARNING: PostgreSQL initialization failed:", repr(exc))
        return False


def save_lead(client_id: str, company: str, name: str, contact: str, origin: str | None) -> int:
    """Persist one lead. Returns the new database row ID."""
    with db_connect() as conn:
        # Also ensure schema here: Neon Free can wake from idle after app startup.
        ensure_database_schema(conn)
        row = conn.execute(
            """
            INSERT INTO ai_assist_leads
                (client_id, company, name, contact, source_origin)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
            """,
            (client_id, company[:150], name[:100], contact[:100], origin[:300] if origin else None),
        ).fetchone()
        if not row:
            raise RuntimeError("Database did not return a lead ID")
        return int(row[0])


def reserve_usage_event(client_id: str, session_id: str, event_id: str) -> tuple[bool, int, int]:
    """Atomically reserve one monthly AI message slot without storing chat content."""
    if not TRACKING_ID_RE.fullmatch(session_id or ""):
        session_id = "anon_" + secrets.token_hex(16)
    if not TRACKING_ID_RE.fullmatch(event_id or ""):
        event_id = "event_" + secrets.token_hex(16)

    with db_connect() as conn:
        # Serialize reservations for this company to prevent concurrent over-limit requests.
        conn.execute(
            "SELECT pg_advisory_xact_lock(hashtext(%s)::bigint)",
            (client_id,),
        )
        client_row = conn.execute(
            """
            SELECT monthly_message_limit
            FROM ai_assist_clients
            WHERE client_id = %s AND active = TRUE
            """,
            (client_id,),
        ).fetchone()
        if not client_row:
            return False, 0, 0

        limit = max(0, int(client_row[0] or 0))
        used_row = conn.execute(
            """
            SELECT COUNT(*)
            FROM ai_assist_usage_events
            WHERE client_id = %s
              AND created_at >= date_trunc('month', NOW())
            """,
            (client_id,),
        ).fetchone()
        used = int(used_row[0] or 0)
        if limit > 0 and used >= limit:
            return False, used, limit

        inserted = conn.execute(
            """
            INSERT INTO ai_assist_usage_events (client_id, event_id, session_id, event_type)
            VALUES (%s, %s, %s, 'chat_message')
            ON CONFLICT (event_id) DO NOTHING
            RETURNING id
            """,
            (client_id, event_id, session_id),
        ).fetchone()
        if inserted:
            used += 1
        return True, used, limit


def ask_openrouter(system_prompt: str, history: list) -> str:
    if not OPENROUTER_API_KEY:
        return "AI-консультант временно не настроен. Пожалуйста, оставьте заявку."

    if not isinstance(history, list):
        history = []

    safe_history = []
    for item in history[-10:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            safe_history.append({"role": role, "content": content[:2000]})

    messages = [{"role": "system", "content": system_prompt[:12000]}] + safe_history
    payload = json.dumps(
        {
            "model": LLM_MODEL,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 800,
        }
    ).encode("utf-8")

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
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode("utf-8"))
            choices = result.get("choices") or []
            if choices:
                answer = (choices[0].get("message", {}).get("content") or "").strip()
                if answer:
                    return answer[:5000]
        except urllib.error.HTTPError as exc:
            detail = exc.read(500).decode("utf-8", "replace")
            print(f"OpenRouter HTTP {exc.code}: {detail}")
            if exc.code in (401, 403):
                return "Не удалось авторизоваться в AI-сервисе. Сообщите администратору."
        except Exception as exc:
            print("OpenRouter error:", repr(exc))
        time.sleep(1)

    return "Сейчас не получилось получить ответ. Попробуйте ещё раз или оставьте заявку."


class Handler(BaseHTTPRequestHandler):
    server_version = "AI-Assist/2.1"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_json(self, status: int, payload: dict, allowed_origin: str | None = None, extra_headers: dict | None = None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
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
            parsed = json.loads(self.rfile.read(length).decode("utf-8"))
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
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)

        if parsed.path == "/admin" or parsed.path == "/admin/":
            ADMIN.serve_page(self)
            return

        if parsed.path.startswith("/api/admin/"):
            ADMIN.handle_get(self, parsed)
            return

        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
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
                    print("Health check database error:", repr(exc))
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
                },
                allowed_origin=origin if origin else None,
            )
            return

        self.send_error(404)

    def do_POST(self):
        data = self.read_json()
        origin = self.headers.get("Origin")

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
                event_id = str(data.get("request_id", "")).strip()
                try:
                    allowed, used, limit = reserve_usage_event(client_id, session_id, event_id)
                except Exception as exc:
                    print("Usage limit check failed:", repr(exc))
                    self.send_json(
                        503,
                        {"error": "Не удалось проверить лимит использования. Попробуйте позже."},
                        allowed_origin=origin,
                    )
                    return
                if not allowed:
                    self.send_json(
                        429,
                        {
                            "error": "Месячный лимит сообщений AI для этой компании исчерпан.",
                            "used": used,
                            "limit": limit,
                        },
                        allowed_origin=origin,
                    )
                    return
                reply = ask_openrouter(system_prompt, data.get("history", []))
                self.send_json(200, {"reply": reply}, allowed_origin=origin)
                return

            # Public demo on the AI-Assist homepage.
            niche = data.get("niche", "studio")
            system_prompt = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["studio"])
            reply = ask_openrouter(system_prompt, data.get("history", []))
            self.send_json(200, {"reply": reply})
            return

        if self.path == "/api/lead":
            name = str(data.get("name", "")).strip()[:100]
            contact = str(data.get("phone", "")).strip()[:100]
            if not name or not contact:
                self.send_json(400, {"error": "Name and contact are required"})
                return

            client_id = data.get("client_id")
            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                saved_client_id = client_id
                company = str(config.get("name", "Unknown company"))[:150]
            else:
                # Leads from the public AI-Assist sales/demo site.
                saved_client_id = "ai_assist_studio"
                company = "AI-Assist Studio"

            try:
                lead_id = save_lead(saved_client_id, company, name, contact, origin)
            except Exception as exc:
                print("Could not save lead to PostgreSQL:", repr(exc))
                self.send_json(503, {"error": "Lead storage is temporarily unavailable. Please retry later."}, origin if client_id else None)
                return

            print(f"NEW LEAD SAVED: id={lead_id}, client_id={saved_client_id}, company={company}")
            self.send_json(200, {"status": "ok", "lead_id": lead_id}, allowed_origin=origin if client_id else None)
            return

        self.send_error(404)


if __name__ == "__main__":
    init_database()
    print(f"AI-Assist server listening on 0.0.0.0:{PORT}")
    print(f"Loaded client IDs: {', '.join(CLIENTS.keys()) or '(none)'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
