"""Regression tests for bounded HTTP server capacity."""
import socket
import unittest

from ai_widget_server_v2 import (
    BoundedThreadingHTTPServer,
    Handler,
    MAX_CONCURRENT_REQUESTS,
    HTTP_READ_TIMEOUT_SECONDS,
    build_admin_system_status,
    SYSTEM_REQUIRED_TABLES,
)


class BoundedServerTests(unittest.TestCase):
    def test_production_capacity_defaults_are_bounded(self):
        self.assertGreaterEqual(MAX_CONCURRENT_REQUESTS, 4)
        self.assertLessEqual(MAX_CONCURRENT_REQUESTS, 128)
        self.assertEqual(HTTP_READ_TIMEOUT_SECONDS, 15)
        self.assertEqual(Handler.timeout, HTTP_READ_TIMEOUT_SECONDS)

    def test_server_rejects_requests_when_all_worker_slots_are_busy(self):
        server = BoundedThreadingHTTPServer(
            ("127.0.0.1", 0), Handler, max_workers=1
        )
        client_socket, accepted_socket = socket.socketpair()
        self.assertTrue(server._request_slots.acquire(blocking=False))
        try:
            server.process_request(accepted_socket, ("127.0.0.1", 12345))
            response = client_socket.recv(4096)
            self.assertIn(b"HTTP/1.1 503 Service Unavailable", response)
            self.assertIn(b"Retry-After: 5", response)
            self.assertIn("Сервис временно перегружен".encode("utf-8"), response)
            self.assertIn(b"Connection: close", response)
        finally:
            server._request_slots.release()
            client_socket.close()
            server.server_close()

    def test_server_validates_worker_limit(self):
        with self.assertRaises(ValueError):
            BoundedThreadingHTTPServer(("127.0.0.1", 0), Handler, max_workers=0)
        with self.assertRaises(ValueError):
            BoundedThreadingHTTPServer(("127.0.0.1", 0), Handler, max_workers=129)

    def test_admin_status_reports_configured_capacity_without_secrets(self):
        tables = {name: True for name in SYSTEM_REQUIRED_TABLES}
        status = build_admin_system_status(True, 3.2, tables)
        self.assertEqual(
            status["capacity"]["max_concurrent_http_requests"],
            MAX_CONCURRENT_REQUESTS,
        )
        self.assertEqual(
            status["capacity"]["http_request_read_timeout_seconds"],
            HTTP_READ_TIMEOUT_SECONDS,
        )


if __name__ == "__main__":
    unittest.main()
