"""Security and interaction regression tests."""
import inspect
import unittest
from pathlib import Path
from types import SimpleNamespace

from admin_panel import AdminPanel
from ai_widget_server_v2 import Handler


ROOT = Path(__file__).resolve().parents[1]


class AdminOriginValidationTests(unittest.TestCase):
    def setUp(self):
        self.panel = AdminPanel(db_connect=None, clients={})

    def handler(self, origin, host="ai-assist-site.onrender.com"):
        return SimpleNamespace(headers={"Origin": origin, "Host": host})

    def test_accepts_exact_https_origin(self):
        self.assertTrue(self.panel._same_origin(
            self.handler("https://ai-assist-site.onrender.com")
        ))

    def test_rejects_http_scheme_on_production_host(self):
        self.assertFalse(self.panel._same_origin(
            self.handler("http://ai-assist-site.onrender.com")
        ))

    def test_allows_http_loopback_for_local_development(self):
        self.assertTrue(self.panel._same_origin(
            self.handler("http://localhost:8000", host="localhost:8000")
        ))
        self.assertTrue(self.panel._same_origin(
            self.handler("http://127.0.0.1:8000", host="127.0.0.1:8000")
        ))

    def test_rejects_other_hosts_and_non_origin_urls(self):
        self.assertFalse(self.panel._same_origin(
            self.handler("https://attacker.example")
        ))
        self.assertFalse(self.panel._same_origin(
            self.handler("https://ai-assist-site.onrender.com/path")
        ))
        self.assertFalse(self.panel._same_origin(
            self.handler("https://ai-assist-site.onrender.com?x=1")
        ))
        self.assertFalse(self.panel._same_origin(self.handler("")))


class AdminRouteProtectionTests(unittest.TestCase):
    def test_notification_retry_checks_origin_before_authentication(self):
        source = inspect.getsource(Handler.do_POST)
        start = source.index('if self.path == "/api/admin/notifications/retry":')
        end = source.index('if self.path.startswith("/api/admin/"):', start)
        retry_route = source[start:end]
        origin_check = retry_route.index("ADMIN._same_origin(self)")
        auth_check = retry_route.index("ADMIN._require_admin(self)")
        self.assertLess(origin_check, auth_check)

    def test_telegram_lookup_does_not_return_raw_provider_error_text(self):
        source = (ROOT / "ai_widget_server_v2.py").read_text(encoding="utf-8")
        self.assertIn('{"error": "Не удалось получить список Telegram-чатов"}', source)
        self.assertNotIn('{"error": str(exc)[:250]', source)

    def test_hsts_is_added_to_json_and_public_html_responses(self):
        source = (ROOT / "ai_widget_server_v2.py").read_text(encoding="utf-8")
        admin = (ROOT / "admin_panel.py").read_text(encoding="utf-8")
        self.assertIn('Strict-Transport-Security", "max-age=31536000"', source)
        self.assertIn('Strict-Transport-Security", "max-age=31536000"', admin)


class ChatInteractionHardeningTests(unittest.TestCase):
    def test_homepage_demo_chat_serializes_requests_and_exposes_dialog_state(self):
        source = (ROOT / "ai_widget_server.py").read_text(encoding="utf-8")
        self.assertIn("let widgetBusy = false", source)
        self.assertIn('aria-hidden="true"', source)
        self.assertIn("if (!text || widgetBusy) return", source)
        self.assertIn("launcher.setAttribute('aria-expanded', String(open))", source)

    def test_embedded_widget_clears_typing_and_bounds_config_fetch(self):
        source = (ROOT / "widget.js").read_text(encoding="utf-8")
        self.assertGreaterEqual(source.count("pending.classList.remove('aaw-typing')"), 2)
        self.assertIn("panelOpenFrame", source)
        self.assertIn("configController.abort()", source)
        self.assertIn("window.clearTimeout(configTimeoutId)", source)


if __name__ == "__main__":
    unittest.main()
