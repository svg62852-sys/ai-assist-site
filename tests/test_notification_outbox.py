"""Tests for durable Telegram notification delivery."""
import inspect
import unittest
import urllib.error
from unittest import mock

import ai_widget_server_v2 as server


class FakeCursor:
    def __init__(self, row=None):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConnection:
    def __init__(self, create_lead=True, lead_id=41, notification_status=("pending", "")):
        self.create_lead = create_lead
        self.lead_id = lead_id
        self.notification_status = notification_status
        self.statements = []
        self.entered = False
        self.exited = False

    def __enter__(self):
        self.entered = True
        return self

    def __exit__(self, exc_type, exc, traceback):
        self.exited = True
        return False

    def execute(self, sql, params=None):
        self.statements.append((sql, params))
        if "INSERT INTO ai_assist_leads" in sql:
            return FakeCursor((self.lead_id,) if self.create_lead else None)
        if "SELECT id FROM ai_assist_leads" in sql:
            return FakeCursor((self.lead_id,))
        if "SELECT status, last_error" in sql:
            return FakeCursor(self.notification_status)
        return FakeCursor()


class NotificationOutboxTests(unittest.TestCase):
    def test_new_lead_and_notification_are_saved_in_one_transaction(self):
        connection = FakeConnection(create_lead=True, lead_id=41)
        with (
            mock.patch.object(server, "db_connect", return_value=connection),
            mock.patch.object(server, "ensure_database_schema"),
            mock.patch.object(server, "TELEGRAM_BOT_TOKEN", "test-token"),
        ):
            lead_id, created, notification_status, notification_error = server.save_lead(
                "company_001",
                "Example company",
                "Test visitor",
                "test-contact",
                "https://example.com",
                "submission-hash",
                notification_chat_id="123456789",
            )

        self.assertEqual((lead_id, created, notification_status, notification_error), (41, True, "pending", ""))
        self.assertTrue(connection.entered)
        self.assertTrue(connection.exited)
        statements = [sql for sql, _ in connection.statements]
        lead_insert_index = next(i for i, sql in enumerate(statements) if "INSERT INTO ai_assist_leads" in sql)
        outbox_insert_index = next(i for i, sql in enumerate(statements) if "INSERT INTO ai_assist_notification_outbox" in sql)
        self.assertLess(lead_insert_index, outbox_insert_index)
        outbox_params = connection.statements[outbox_insert_index][1]
        self.assertEqual(outbox_params, (41, "company_001", "123456789", "pending", ""))

    def test_duplicate_submission_does_not_create_second_notification(self):
        connection = FakeConnection(create_lead=False, lead_id=41)
        with (
            mock.patch.object(server, "db_connect", return_value=connection),
            mock.patch.object(server, "ensure_database_schema"),
            mock.patch.object(server, "TELEGRAM_BOT_TOKEN", "test-token"),
        ):
            lead_id, created, notification_status, notification_error = server.save_lead(
                "company_001",
                "Example company",
                "Test visitor",
                "test-contact",
                "https://example.com",
                "submission-hash",
                notification_chat_id="123456789",
            )

        self.assertEqual((lead_id, created, notification_status, notification_error), (41, False, "pending", ""))
        self.assertFalse(any(
            "INSERT INTO ai_assist_notification_outbox" in sql
            for sql, _ in connection.statements
        ))

    def test_missing_telegram_configuration_creates_blocked_not_pending_state(self):
        self.assertEqual(
            server.notification_initial_state("123456789", bot_token_configured=False),
            ("blocked", "telegram_bot_token_not_configured"),
        )
        self.assertEqual(
            server.notification_initial_state("", bot_token_configured=True),
            ("blocked", "telegram_recipient_not_configured"),
        )
        self.assertEqual(
            server.notification_initial_state("123456789", bot_token_configured=True),
            ("pending", ""),
        )


    def test_new_lead_without_telegram_token_is_saved_but_notification_is_blocked(self):
        connection = FakeConnection(create_lead=True, lead_id=77)
        with (
            mock.patch.object(server, "db_connect", return_value=connection),
            mock.patch.object(server, "ensure_database_schema"),
            mock.patch.object(server, "TELEGRAM_BOT_TOKEN", ""),
        ):
            lead_id, created, notification_status, notification_error = server.save_lead(
                "company_001",
                "Example company",
                "Test visitor",
                "test-contact",
                "https://example.com",
                "submission-hash-no-bot",
                notification_chat_id="123456789",
            )

        self.assertEqual(
            (lead_id, created, notification_status, notification_error),
            (77, True, "blocked", "telegram_bot_token_not_configured"),
        )
        outbox_params = next(
            params for sql, params in connection.statements
            if "INSERT INTO ai_assist_notification_outbox" in sql
        )
        self.assertEqual(outbox_params[-2:], ("blocked", "telegram_bot_token_not_configured"))

    def test_retry_delay_grows_exponentially_and_is_capped(self):
        self.assertEqual(server.notification_retry_delay_seconds(1), 30)
        self.assertEqual(server.notification_retry_delay_seconds(2), 60)
        self.assertEqual(server.notification_retry_delay_seconds(3), 120)
        self.assertEqual(server.notification_retry_delay_seconds(8), 3600)
        self.assertEqual(server.notification_retry_delay_seconds(20), 3600)

    def test_telegram_error_label_never_contains_token_bearing_url(self):
        secret = "BOT_TOKEN_DO_NOT_LOG"
        error = urllib.error.HTTPError(
            f"https://api.telegram.org/bot{secret}/sendMessage",
            503,
            "Service Unavailable",
            None,
            None,
        )
        label = server.telegram_error_label(error)
        self.assertEqual(label, "telegram_http_error_503")
        self.assertNotIn(secret, label)
        self.assertNotIn("api.telegram.org", label)

    def test_notification_outbox_is_part_of_required_database_schema(self):
        self.assertIn("ai_assist_notification_outbox", server.SYSTEM_REQUIRED_TABLES)
        source = inspect.getsource(server.Handler.do_POST)
        self.assertNotIn("send_telegram_notification(", source)
        self.assertIn("notification_queued", source)
        self.assertIn("notification_status", source)


if __name__ == "__main__":
    unittest.main()
