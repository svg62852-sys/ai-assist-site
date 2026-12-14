"""Provider usage and cost accounting regression tests."""
import json
import unittest
from decimal import Decimal
from unittest import mock

import ai_widget_server_v2 as server


class RecordingConnection:
    def __init__(self):
        self.calls = []

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        return self


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def read(self):
        return self.payload


class OpenRouterUsageTests(unittest.TestCase):
    def test_extracts_provider_cost_tokens_model_and_request_id(self):
        metadata = server.extract_openrouter_usage({
            "id": "gen-test-123",
            "model": "provider/test-model",
            "provider": "Test Provider",
            "choices": [{"message": {"content": "private answer"}}],
            "usage": {
                "prompt_tokens": 120,
                "completion_tokens": 45,
                "total_tokens": 165,
                "cost": 0.0012345,
            },
        })
        self.assertEqual(metadata["prompt_tokens"], 120)
        self.assertEqual(metadata["completion_tokens"], 45)
        self.assertEqual(metadata["total_tokens"], 165)
        self.assertEqual(metadata["provider_cost_credits"], Decimal("0.0012345"))
        self.assertEqual(metadata["provider_model"], "provider/test-model")
        self.assertEqual(metadata["provider_name"], "Test Provider")
        self.assertEqual(metadata["provider_request_id"], "gen-test-123")
        self.assertNotIn("private answer", json.dumps(metadata, default=str))

    def test_rejects_negative_and_malformed_accounting_values(self):
        metadata = server.extract_openrouter_usage({
            "usage": {
                "prompt_tokens": -1,
                "completion_tokens": "not-a-number",
                "total_tokens": 2.7,
                "cost": "-0.5",
            },
        })
        self.assertIsNone(metadata["prompt_tokens"])
        self.assertIsNone(metadata["completion_tokens"])
        self.assertIsNone(metadata["total_tokens"])
        self.assertIsNone(metadata["provider_cost_credits"])

    def test_openrouter_request_explicitly_asks_for_usage(self):
        response = FakeResponse({
            "id": "gen-test-456",
            "model": "provider/test-model",
            "provider": "Test Provider",
            "choices": [{"message": {"content": "Hello"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7, "cost": 0.0001},
        })
        with (
            mock.patch.object(server, "OPENROUTER_API_KEY", "test-key"),
            mock.patch.object(server.urllib.request, "urlopen", return_value=response) as urlopen,
        ):
            reply, success, metadata = server.ask_openrouter(
                "test instructions", [{"role": "user", "content": "hello"}]
            )
        request = urlopen.call_args.args[0]
        body = json.loads(request.data.decode("utf-8"))
        self.assertTrue(body["usage"]["include"])
        self.assertTrue(success)
        self.assertEqual(reply, "Hello")
        self.assertEqual(metadata["provider_cost_credits"], Decimal("0.0001"))

    def test_finish_usage_event_persists_metadata_without_chat_text(self):
        connection = RecordingConnection()
        metadata = server.extract_openrouter_usage({
            "id": "gen-finish",
            "model": "provider/model",
            "provider": "provider",
            "usage": {"prompt_tokens": 10, "completion_tokens": 6, "total_tokens": 16, "cost": 0.002},
        })
        with mock.patch.object(server, "db_connect", return_value=connection):
            server.finish_usage_event("event-1234567890", True, metadata)
        sql, params = connection.calls[-1]
        self.assertIn("provider_cost_credits", sql)
        self.assertIn("prompt_tokens", sql)
        self.assertEqual(params[0], "completed")
        self.assertEqual(params[-1], "event-1234567890")
        self.assertNotIn("message content", str(params))

    def test_public_demo_usage_is_separated_and_request_id_is_hashed(self):
        connection = RecordingConnection()
        metadata = server.extract_openrouter_usage({
            "usage": {"prompt_tokens": 7, "completion_tokens": 9, "total_tokens": 16, "cost": 0.0003},
        })
        with mock.patch.object(server, "db_connect", return_value=connection):
            server.record_public_demo_usage(
                "aaw_session_123456", "demo_request_123456", True, metadata
            )
        sql, params = connection.calls[-1]
        self.assertIn("ai_assist_public_demo", sql)
        self.assertIn("public_demo", sql)
        self.assertEqual(len(params[0]), 64)
        self.assertNotEqual(params[0], "demo_request_123456")
        self.assertEqual(params[2], "completed")


if __name__ == "__main__":
    unittest.main()
