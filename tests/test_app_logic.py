"""Fast, deterministic tests for AI-Assist's request and client-access rules."""
import json
import unittest
from unittest import mock
import uuid

import ai_widget_server_v2

from ai_widget_server import HTML_PAGE
from admin_panel import AdminPanel
from rate_limit import persistent_rate_limit_allows, persistent_rate_limit_reset, rate_limit_key_hash
import rate_limit
from ai_widget_server_v2 import (
    CLIENTS,
    SYSTEM_REQUIRED_TABLES,
    TRACKING_ID_RE,
    build_admin_system_status,
    client_is_available,
    get_client,
    origin_allowed,
    rate_limit_allows,
    sanitize_chat_history,
)


class ClientAccessTests(unittest.TestCase):
    def test_only_trial_and_active_clients_are_served(self):
        self.assertTrue(client_is_available({"account_status": "trial"}))
        self.assertTrue(client_is_available({"account_status": "active", "activation_ready": True}))
        self.assertFalse(client_is_available({"account_status": "active", "activation_ready": False}))
        self.assertFalse(client_is_available({"account_status": "active"}))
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


class PersistentRateLimitTests(unittest.TestCase):
    class FakeCursor:
        def __init__(self, row=None):
            self.row = row

        def fetchone(self):
            return self.row

    class FakeConnection:
        def __init__(self, count=1):
            self.count = count
            self.statements = []

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def execute(self, sql, params=None):
            self.statements.append((sql, params))
            if "INSERT INTO ai_assist_rate_limits" in sql:
                return PersistentRateLimitTests.FakeCursor((self.count,))
            return PersistentRateLimitTests.FakeCursor()

    def test_rate_limit_key_is_a_hash_not_the_original_identifier(self):
        raw_identifier = "visitor-private-value"
        fingerprint = rate_limit_key_hash(raw_identifier)
        self.assertEqual(len(fingerprint), 64)
        self.assertNotIn(raw_identifier, fingerprint)

    def test_persistent_limiter_allows_the_limit_then_blocks(self):
        allowed_connection = self.FakeConnection(count=8)
        blocked_connection = self.FakeConnection(count=9)

        with mock.patch.object(rate_limit, "_LAST_CLEANUP", 0.0):
            with mock.patch.object(rate_limit.time, "monotonic", return_value=1000.0):
                self.assertTrue(persistent_rate_limit_allows(
                    lambda: allowed_connection, "admin-login", "203.0.113.19", 8, 900
                ))
        with mock.patch.object(rate_limit, "_LAST_CLEANUP", 1000.0):
            with mock.patch.object(rate_limit.time, "monotonic", return_value=1001.0):
                self.assertFalse(persistent_rate_limit_allows(
                    lambda: blocked_connection, "admin-login", "203.0.113.19", 8, 900
                ))

        sql, params = next(
            (sql, params) for sql, params in allowed_connection.statements
            if "INSERT INTO ai_assist_rate_limits" in sql
        )
        self.assertIn("ON CONFLICT", sql)
        self.assertEqual(params[0], "admin-login")
        self.assertEqual(params[1], rate_limit_key_hash("203.0.113.19"))
        self.assertNotIn("203.0.113.19", str(params))

    def test_persistent_limiter_rejects_invalid_limits(self):
        with self.assertRaises(ValueError):
            persistent_rate_limit_allows(lambda: None, "widget", "visitor", 0, 60)
        with self.assertRaises(ValueError):
            persistent_rate_limit_allows(lambda: None, "bad bucket!", "visitor", 1, 60)

    def test_successful_login_counter_can_be_reset(self):
        connection = self.FakeConnection()
        persistent_rate_limit_reset(lambda: connection, "admin-login", "203.0.113.19")
        sql, params = connection.statements[0]
        self.assertIn("DELETE FROM ai_assist_rate_limits", sql)
        self.assertEqual(params, ("admin-login", rate_limit_key_hash("203.0.113.19")))


class AdminAuditLogTests(unittest.TestCase):
    class FakeConnection:
        def __init__(self):
            self.statements = []

        def execute(self, sql, params=None):
            self.statements.append((sql, params))
            return None

    def test_audit_writer_persists_only_allowlisted_metadata(self):
        panel = AdminPanel(db_connect=None, clients={})
        connection = self.FakeConnection()
        panel._write_admin_audit(
            connection,
            "company.updated",
            "company",
            "company_001",
            {
                "saved_fields": ["name", "system_prompt", "telegram_chat_id", "internal_note"],
                "client_id": "company_001",
                "status": "active",
                "row_count": 77,
                "filters": {
                    "client_id": "company_001",
                    "status": "done",
                    "q": "private search text",
                },
                "phone": "+375000000000",
                "prompt": "confidential prompt text",
            },
        )

        sql, params = connection.statements[0]
        self.assertIn("INSERT INTO ai_assist_admin_audit_logs", sql)
        self.assertEqual(params[0], "company.updated")
        self.assertEqual(params[1], "company")
        self.assertEqual(params[2], "company_001")
        safe_details = json.loads(params[3])
        self.assertEqual(safe_details["saved_fields"], ["name"])
        self.assertEqual(safe_details["client_id"], "company_001")
        self.assertEqual(safe_details["status"], "active")
        self.assertEqual(safe_details["row_count"], 77)
        self.assertEqual(safe_details["filters"], {"client_id": "company_001", "status": "done"})
        serialized = json.dumps(safe_details)
        self.assertNotIn("private search text", serialized)
        self.assertNotIn("+375000000000", serialized)
        self.assertNotIn("confidential prompt text", serialized)
        self.assertNotIn("system_prompt", serialized)
        self.assertNotIn("telegram_chat_id", serialized)


class AdminSystemStatusTests(unittest.TestCase):
    def test_status_payload_never_exposes_secret_values(self):
        tables = {name: True for name in SYSTEM_REQUIRED_TABLES}
        api_secret = "sk-test-secret-must-not-appear"
        telegram_secret = "telegram-token-must-not-appear"
        with (
            mock.patch.object(ai_widget_server_v2, "OPENROUTER_API_KEY", api_secret),
            mock.patch.object(ai_widget_server_v2, "TELEGRAM_BOT_TOKEN", telegram_secret),
            mock.patch.object(ai_widget_server_v2, "ADMIN_TELEGRAM_CHAT_ID", "123456789"),
            mock.patch.object(ai_widget_server_v2, "LLM_MODEL", "openrouter/free"),
        ):
            payload = build_admin_system_status(True, 12.345, tables)

        serialized = json.dumps(payload, ensure_ascii=False)
        self.assertTrue(payload["database"]["connected"])
        self.assertTrue(payload["database"]["schema_ready"])
        self.assertTrue(payload["ai"]["api_key_configured"])
        self.assertTrue(payload["notifications"]["telegram_bot_configured"])
        self.assertTrue(payload["notifications"]["fallback_chat_configured"])
        self.assertFalse(payload["ai"]["paid_model_configured"])
        self.assertTrue(payload["ai"]["development_model"])
        self.assertNotIn(api_secret, serialized)
        self.assertNotIn(telegram_secret, serialized)
        self.assertNotIn("123456789", serialized)

    def test_status_reports_missing_schema_tables(self):
        tables = {name: True for name in SYSTEM_REQUIRED_TABLES}
        tables["ai_assist_rate_limits"] = False
        payload = build_admin_system_status(False, None, tables)
        self.assertFalse(payload["database"]["connected"])
        self.assertFalse(payload["database"]["schema_ready"])
        self.assertFalse(payload["rate_limits"]["shared_table_ready"])
        self.assertFalse(payload["database"]["tables"]["ai_assist_rate_limits"])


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
