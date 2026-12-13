"""Authenticated AI-Assist administration panel backed by PostgreSQL."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent
ADMIN_HTML = BASE_DIR / "admin.html"
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
SESSION_HOURS = 12
CLIENT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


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
                created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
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
                   theme_color, system_prompt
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
            refreshed[row[0]] = {
                "name": row[1],
                "subtitle": row[2],
                "greeting": row[3],
                "allowed_origins": origins,
                "theme_color": row[5],
                "system_prompt": row[6],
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
        handler.end_headers()
        handler.wfile.write(body)

    def _same_origin(self, handler) -> bool:
        origin = handler.headers.get("Origin", "")
        host = handler.headers.get("Host", "")
        try:
            return bool(origin and host and urlparse(origin).netloc.lower() == host.lower())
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
            print("Admin session check failed:", repr(exc))
            return False

    def _require_admin(self, handler) -> bool:
        if self._is_authenticated(handler):
            return True
        handler.send_json(401, {"error": "Требуется вход администратора"})
        return False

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
                        "SELECT COUNT(*) FROM ai_assist_clients WHERE active = TRUE"
                    ).fetchone()[0]
                    leads_count = conn.execute(
                        "SELECT COUNT(*) FROM ai_assist_leads"
                    ).fetchone()[0]
                    recent_count = conn.execute(
                        """
                        SELECT COUNT(*) FROM ai_assist_leads
                        WHERE created_at >= NOW() - INTERVAL '30 days'
                        """
                    ).fetchone()[0]
                handler.send_json(200, {
                    "clients": int(clients_count),
                    "leads": int(leads_count),
                    "leads_30_days": int(recent_count),
                })
            except Exception as exc:
                print("Admin stats failed:", repr(exc))
                handler.send_json(503, {"error": "Не удалось загрузить статистику"})
            return

        if path == "/api/admin/clients":
            try:
                with self.db_connect() as conn:
                    rows = conn.execute(
                        """
                        SELECT client_id, name, subtitle, greeting, allowed_origins,
                               theme_color, system_prompt, created_at, updated_at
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
                    })
                handler.send_json(200, {"clients": clients})
            except Exception as exc:
                print("Admin clients load failed:", repr(exc))
                handler.send_json(503, {"error": "Не удалось загрузить компании"})
            return

        if path == "/api/admin/leads":
            try:
                from urllib.parse import parse_qs
                params = parse_qs(parsed.query)
                client_id = (params.get("client_id") or [""])[0].strip()
                try:
                    limit = int((params.get("limit") or ["100"])[0])
                except ValueError:
                    limit = 100
                limit = max(1, min(limit, 200))
                with self.db_connect() as conn:
                    if client_id:
                        rows = conn.execute(
                            """
                            SELECT id, created_at, client_id, company, name, contact, source_origin
                            FROM ai_assist_leads
                            WHERE client_id = %s
                            ORDER BY created_at DESC
                            LIMIT %s
                            """,
                            (client_id, limit),
                        ).fetchall()
                    else:
                        rows = conn.execute(
                            """
                            SELECT id, created_at, client_id, company, name, contact, source_origin
                            FROM ai_assist_leads
                            ORDER BY created_at DESC
                            LIMIT %s
                            """,
                            (limit,),
                        ).fetchall()
                leads = [{
                    "id": row[0],
                    "created_at": row[1].isoformat() if row[1] else None,
                    "client_id": row[2],
                    "company": row[3],
                    "name": row[4],
                    "contact": row[5],
                    "source_origin": row[6],
                } for row in rows]
                handler.send_json(200, {"leads": leads})
            except Exception as exc:
                print("Admin leads load failed:", repr(exc))
                handler.send_json(503, {"error": "Не удалось загрузить заявки"})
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
                print("Admin login storage failed:", repr(exc))
                handler.send_json(503, {"error": "Не удалось создать сессию"})
            return

        if path == "/api/admin/logout":
            token_hash = self._session_hash(handler)
            try:
                if token_hash:
                    with self.db_connect() as conn:
                        conn.execute(
                            "DELETE FROM ai_assist_admin_sessions WHERE token_hash = %s",
                            (token_hash,),
                        )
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
                print("Admin logout failed:", repr(exc))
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
                             theme_color, system_prompt, active, updated_at)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, TRUE, NOW())
                        ON CONFLICT (client_id) DO UPDATE SET
                            name = EXCLUDED.name,
                            subtitle = EXCLUDED.subtitle,
                            greeting = EXCLUDED.greeting,
                            allowed_origins = EXCLUDED.allowed_origins,
                            theme_color = EXCLUDED.theme_color,
                            system_prompt = EXCLUDED.system_prompt,
                            active = TRUE,
                            updated_at = NOW()
                        """,
                        (
                            client_id, name, subtitle, greeting,
                            json.dumps(origins, ensure_ascii=False),
                            theme_color, system_prompt,
                        ),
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
                print("Admin client save failed:", repr(exc))
                handler.send_json(503, {"error": "Не удалось сохранить компанию"})
            return

        handler.send_json(404, {"error": "Неизвестное действие администратора"})
