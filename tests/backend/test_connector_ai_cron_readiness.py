"""Regression for connector-only startup readiness, with no real network."""
from io import BytesIO, StringIO
import contextlib
import os
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from backend.app.services import connector_ai_cron_trigger as cron
from backend.app.services import scheduler_http as http

HEALTH = (200, {"status": "healthy", "environment": "sandbox"})
READY = (200, {"status": "ready", "database": "ok", "artifact_storage": "ok"})
DEGRADED = (200, {"status": "degraded", "database": "unavailable", "artifact_storage": "ok"})
ENV = {
    "ENVIRONMENT": "sandbox",
    "CONNECTOR_AI_SCHEDULER_URL": "https://sandbox.example/internal/connector-ai/evaluate",
    "CONNECTOR_AI_SCHEDULER_TOKEN": "synthetic-token",
    "CRON_STRICT_CONFIG": "true",
}

class Response:
    status = 200
    def read(self):
        return b'{"claimed":0,"status":"ok"}'
    def __enter__(self):
        return self
    def __exit__(self, *_):
        return None


class TestConnectorAIReadiness(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.env = self.stack.enter_context(patch.dict(os.environ, ENV, clear=True))
        self.clock = 100.0
        self.stack.enter_context(patch.object(cron.time, "monotonic", lambda: self.clock))
        self.stack.enter_context(patch.object(cron.time, "sleep", self.advance))
        self.probe = self.stack.enter_context(patch.object(http, "_http_get_json"))
        self.post = self.stack.enter_context(patch.object(http, "urlopen", return_value=Response()))
        self.stdout = self.stack.enter_context(contextlib.redirect_stdout(StringIO()))
        self.stack.enter_context(contextlib.redirect_stderr(StringIO()))

    def advance(self, seconds):
        self.clock += seconds

    def test_recover_after_gateway_and_database_startup(self):
        self.probe.side_effect = [
            HTTPError("https://sandbox.example/api/v1/health", 502, "Bad Gateway", None, BytesIO()),
            HEALTH, DEGRADED, HEALTH, READY,
        ]
        self.assertEqual(cron.main(), 0)
        self.assertEqual(self.probe.call_count, 5)
        self.post.assert_called_once()
        request = self.post.call_args.args[0]
        self.assertEqual(request.method, "POST")
        self.assertEqual(request.full_url, ENV["CONNECTOR_AI_SCHEDULER_URL"])
        self.assertEqual(request.data, b"{}")
        self.assertIn("status=ok", self.stdout.getvalue())
        self.assertNotIn(ENV["CONNECTOR_AI_SCHEDULER_TOKEN"], self.stdout.getvalue())
        self.assertLessEqual(cron._READY_WAIT_SECONDS + cron.JOB.deadline, 240)

    def test_environment_mismatch_never_posts(self):
        self.probe.return_value = (200, {"status": "healthy", "environment": "production"})
        self.assertEqual(cron.main(), 1)
        self.post.assert_not_called()
        self.assertIn("environment_mismatch", self.stdout.getvalue())

    def test_permanent_readiness_denial_never_posts(self):
        self.probe.side_effect = HTTPError("https://sandbox.example/api/v1/health", 403, "Forbidden", None, BytesIO())
        self.assertEqual(cron.main(), 1)
        self.probe.assert_called_once()
        self.post.assert_not_called()

    def test_readiness_deadline_never_posts(self):
        def no_ready(url, *, timeout):
            return HEALTH if url.endswith("/health") else DEGRADED
        self.probe.side_effect = no_ready
        self.assertEqual(cron.main(), 1)
        self.post.assert_not_called()
        self.assertLessEqual(self.clock, 100 + cron._READY_WAIT_SECONDS)
        self.assertIn("timed_out", self.stdout.getvalue())

    def test_disabled_cron_never_probes_or_posts(self):
        self.env["CONNECTOR_AI_SCHEDULER_ENABLED"] = "false"
        self.assertEqual(cron.main(), 0)
        self.probe.assert_not_called()
        self.post.assert_not_called()
        self.assertIn("status=disabled", self.stdout.getvalue())

    def test_missing_token_strict_fails_without_network(self):
        del self.env["CONNECTOR_AI_SCHEDULER_TOKEN"]
        self.assertEqual(cron.main(), 1)
        self.probe.assert_not_called()
        self.post.assert_not_called()

    def test_check_stays_read_only(self):
        self.probe.return_value = HEALTH
        self.assertEqual(cron.main(["--check"]), 0)
        self.probe.assert_called_once()
        self.post.assert_not_called()

    def test_wrong_endpoint_never_probes_or_posts(self):
        self.env["CONNECTOR_AI_SCHEDULER_URL"] = "https://sandbox.example/other"
        self.assertEqual(cron.main(), 1)
        self.probe.assert_not_called()
        self.post.assert_not_called()

    def test_unauthorized_post_stays_fail_closed(self):
        self.probe.side_effect = [HEALTH, READY]
        self.post.side_effect = HTTPError("https://sandbox.example/internal/connector-ai/evaluate", 401, "Unauthorized", None, BytesIO())
        self.assertEqual(cron.main(), 1)
        self.post.assert_called_once()

if __name__ == "__main__":
    unittest.main()
