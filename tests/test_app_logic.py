"""Fast, deterministic tests for AI-Assist's request and client-access rules."""
import unittest
import uuid

from ai_widget_server import HTML_PAGE
from admin_panel import AdminPanel, LOGIN_FAILED_ATTEMPTS, LOGIN_ATTEMPTS_LOCK
from ai_widget_server_v2 import (
    CLIENTS,
    TRACKING_ID_RE,
    client_is_available,
    get_client,
    origin_allowed,
    rate_limit_allows,
    sanitize_chat_history,
)


class ClientAccessTests(unittest.TestCase):
    def test_only_trial_and_active_clients_are_served(self):
        self.assertTrue(client_is_available({"account_status": "trial"}))
        self.assertTrue(client_is_available({"account_status": "active"}))
        self.assertFalse(client_is_available({"account_status": "paused"}))
        self.assertFalse(client_is_available({"account_status": "closed"}))
        self.assertFalse(client_is_available(None))

    def test_get_client_blocks_paused_and_closed_accounts(self):
        test_id = "unit_status_" + uuid.uuid4().hex[:12]
        previous = CLIENTS.get(test_id)
        try:
            CLIENTS[test_id] = {
                "account_status": "paused",
                "allowed_origins": ["https://sample.example"],
            }
            self.assertIsNone(get_client(test_id))
            CLIENTS[test_id]["account_status"] = "closed"
            self.assertIsNone(get_client(test_id))
            CLIENTS[test_id]["account_status"] = "trial"
            self.assertIsNotNone(get_client(test_id))
        finally:
            if previous is None:
                CLIENTS.pop(test_id, None)
            else:
                CLIENTS[test_id] = previous

    def test_origin_allowlist_requires_exact_origin(self):
        config = {"allowed_origins": ["https://shop.example", "https://www.shop.example"]}
        self.assertTrue(origin_allowed("https://shop.example", config))
        self.assertTrue(origin_allowed("https://shop.example/", config))
        self.assertFalse(origin_allowed("https://shop.example.attacker.test", config))
        self.assertFalse(origin_allowed("https://shop.example/path", config))
        self.assertFalse(origin_allowed(None, config))


class AdminLoginThrottleTests(unittest.TestCase):
    class Handler:
        client_address = ("203.0.113.19", 54321)

    def test_eight_failed_attempts_block_and_success_can_clear(self):
        panel = AdminPanel(db_connect=None, clients={})
        handler = self.Handler()
        key = panel._login_fingerprint(handler)
        try:
            with LOGIN_ATTEMPTS_LOCK:
                LOGIN_FAILED_ATTEMPTS.pop(key, None)
            for _ in range(8):
                panel._record_login_failure(handler)
            self.assertFalse(panel._login_attempt_allowed(handler))
            panel._clear_login_failures(handler)
            self.assertTrue(panel._login_attempt_allowed(handler))
        finally:
            with LOGIN_ATTEMPTS_LOCK:
                LOGIN_FAILED_ATTEMPTS.pop(key, None)


class RequestSafetyTests(unittest.TestCase):
    def test_tracking_id_format(self):
        self.assertTrue(TRACKING_ID_RE.fullmatch("aaw_session_123456"))
        self.assertFalse(TRACKING_ID_RE.fullmatch("short"))
        self.assertFalse(TRACKING_ID_RE.fullmatch("id with spaces"))

    def test_chat_history_filters_roles_and_bounds_content(self):
        long_message = "x" * 3000
        history = [
            {"role": "system", "content": "untrusted system"},
            {"role": "user", "content": long_message},
            {"role": "assistant", "content": "valid answer"},
            {"role": "developer", "content": "untrusted developer"},
        ]
        safe = sanitize_chat_history(history)
        self.assertEqual([item["role"] for item in safe], ["user", "assistant"])
        self.assertEqual(len(safe[0]["content"]), 2000)
        self.assertEqual(safe[1]["content"], "valid answer")
        self.assertEqual(sanitize_chat_history(None), [])

    def test_rate_limiter_allows_limit_then_blocks(self):
        identifier = "unit-test-" + uuid.uuid4().hex
        self.assertTrue(rate_limit_allows("unit-test", identifier, 2, 60))
        self.assertTrue(rate_limit_allows("unit-test", identifier, 2, 60))
        self.assertFalse(rate_limit_allows("unit-test", identifier, 2, 60))


class PublicExperienceTests(unittest.TestCase):
    def test_landing_page_has_responsive_navigation_and_feature_section(self):
        self.assertIn('id="nav-toggle"', HTML_PAGE)
        self.assertIn('id="features"', HTML_PAGE)
        self.assertIn("feature-grid", HTML_PAGE)
        self.assertIn('name="description"', HTML_PAGE)

    def test_landing_page_does_not_claim_fixed_three_second_response(self):
        self.assertNotIn("Ответ за 3 сек", HTML_PAGE)
        self.assertNotIn("бесплатный 2-дневный тест-драйв", HTML_PAGE)


if __name__ == "__main__":
    unittest.main()
