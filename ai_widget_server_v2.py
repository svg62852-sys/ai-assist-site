"""Multi-tenant AI-Assist backend. Keeps the existing landing page from ai_widget_server.py."""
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
from urllib.parse import urlparse, parse_qs

# Reuse the existing landing page and demo niche prompts without rewriting the HTML.
from ai_widget_server import HTML_PAGE, NICHE_PROMPTS

BASE_DIR = Path(__file__).resolve().parent
WIDGET_FILE = BASE_DIR / "widget.js"
CLIENTS_FILE = BASE_DIR / "clients.json"
LEADS_DIR = Path(os.getenv("LEADS_DIR", str(BASE_DIR / "leads_data")))
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "openrouter/free")
PORT = int(os.getenv("PORT", "8000"))
CLIENT_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")


def load_clients() -> dict:
    try:
        with CLIENTS_FILE.open("r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else {}
    except FileNotFoundError:
        print("WARNING: clients.json not found; embedded client widgets will not work.")
        return {}
    except Exception as exc:
        print("ERROR: cannot read clients.json:", exc)
        return {}


CLIENTS = load_clients()


def get_client(client_id: str | None) -> dict | None:
    if not client_id or not CLIENT_ID_RE.fullmatch(client_id):
        return None
    config = CLIENTS.get(client_id)
    return config if isinstance(config, dict) else None


def origin_allowed(origin: str | None, config: dict | None) -> bool:
    if not origin or not config:
        return False
    allowed = config.get("allowed_origins", [])
    if not isinstance(allowed, list):
        return False
    return origin.rstrip("/") in [str(item).rstrip("/") for item in allowed]


def origin_allowed_for_any_client(origin: str | None) -> bool:
    return bool(origin) and any(
        origin_allowed(origin, cfg)
        for cfg in CLIENTS.values()
        if isinstance(cfg, dict)
    )


def ask_openrouter(system_prompt: str, history: list) -> str:
    if not OPENROUTER_API_KEY:
        return "AI-консультант временно не настроен. Пожалуйста, оставьте заявку."

    safe_history = []
    if not isinstance(history, list):
        history = []
    for item in history[-10:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and isinstance(content, str):
            safe_history.append({"role": role, "content": content[:2000]})

    messages = [{"role": "system", "content": system_prompt[:12000]}] + safe_history
    payload = json.dumps({
        "model": LLM_MODEL,
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 800,
    }).encode("utf-8")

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
    server_version = "AI-Assist/2.0"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    def send_json(self, status: int, payload: dict, allowed_origin: str | None = None):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if allowed_origin:
            self.send_header("Access-Control-Allow-Origin", allowed_origin)
            self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length < 1 or length > 20000:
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

        if parsed.path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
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
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/api/config":
            params = parse_qs(parsed.query)
            client_id = (params.get("client_id") or [""])[0]
            config = get_client(client_id)
            origin = self.headers.get("Origin")

            # A same-origin GET may omit the Origin header. Allow that only for
            # a known client ID. Cross-origin browser requests still must match
            # this client's explicit allowed_origins list.
            if not config or (origin and not origin_allowed(origin, config)):
                self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                return

            self.send_json(200, {
                "name": str(config.get("name", "AI-консультант"))[:100],
                "subtitle": str(config.get("subtitle", "Ответим на ваши вопросы"))[:120],
                "greeting": str(config.get("greeting", "Здравствуйте! Чем могу помочь?"))[:500],
                "theme_color": str(config.get("theme_color", "#111827"))[:30],
            }, allowed_origin=origin if origin else None)
            return

        self.send_error(404)

    def do_POST(self):
        data = self.read_json()
        origin = self.headers.get("Origin")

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
                reply = ask_openrouter(system_prompt, data.get("history", []))
                self.send_json(200, {"reply": reply}, allowed_origin=origin)
                return

            # Keep the existing homepage demo working with its niche selector.
            niche = data.get("niche", "studio")
            system_prompt = NICHE_PROMPTS.get(niche, NICHE_PROMPTS["studio"])
            reply = ask_openrouter(system_prompt, data.get("history", []))
            self.send_json(200, {"reply": reply})
            return

        if self.path == "/api/lead":
            client_id = data.get("client_id")
            name = str(data.get("name", "")).strip()[:100]
            contact = str(data.get("phone", "")).strip()[:100]
            if not name or not contact:
                self.send_json(400, {"error": "Name and contact are required"})
                return

            record = {
                "created_at": datetime.now(timezone.utc).isoformat(),
                "name": name,
                "contact": contact,
            }

            if client_id:
                config = get_client(client_id)
                if not config or not origin_allowed(origin, config):
                    self.send_json(403, {"error": "Unknown client or origin is not allowed"})
                    return
                record["client_id"] = client_id
                record["company"] = str(config.get("name", ""))[:100]
                try:
                    LEADS_DIR.mkdir(parents=True, exist_ok=True)
                    with (LEADS_DIR / f"{client_id}.jsonl").open("a", encoding="utf-8") as f:
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                except Exception as exc:
                    print("Could not save lead:", repr(exc))
                    self.send_json(500, {"error": "Could not save lead"}, allowed_origin=origin)
                    return
                print("NEW CLIENT LEAD:", json.dumps(record, ensure_ascii=False))
                self.send_json(200, {"status": "ok"}, allowed_origin=origin)
                return

            # Keep the current homepage's own lead form compatible.
            try:
                with (BASE_DIR / "leads.txt").open("a", encoding="utf-8") as f:
                    f.write(f"[{record['created_at']}] Имя: {name} | Контакт: {contact}\n")
            except Exception as exc:
                print("Could not save homepage lead:", repr(exc))
                self.send_json(500, {"error": "Could not save lead"})
                return
            print("NEW HOMEPAGE LEAD:", name, contact)
            self.send_json(200, {"status": "ok"})
            return

        self.send_error(404)


if __name__ == "__main__":
    print(f"AI-Assist multi-tenant server listening on 0.0.0.0:{PORT}")
    print(f"Loaded client IDs: {', '.join(CLIENTS.keys()) or '(none)'}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
