"""请求上下文与 JSON 日志格式测试。"""

import json
import logging
import unittest

from app.observability.context import bind_request_id, get_request_id
from app.observability.logging import JsonFormatter
from app.schemas.usage import ChatUsage, TokenUsage


class ObservabilityTestCase(unittest.TestCase):
    def test_json_log_contains_request_id_and_structured_fields(self) -> None:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="model_call_completed",
            args=(),
            exc_info=None,
        )
        record.duration_ms = 12.5
        record.total_tokens = 42

        with bind_request_id("request-test-id"):
            payload = json.loads(JsonFormatter().format(record))

        self.assertEqual(payload["event"], "model_call_completed")
        self.assertEqual(payload["request_id"], "request-test-id")
        self.assertEqual(payload["duration_ms"], 12.5)
        self.assertEqual(payload["total_tokens"], 42)

    def test_request_context_is_restored_after_scope_exits(self) -> None:
        self.assertEqual(get_request_id(), "-")

        with bind_request_id("temporary-id"):
            self.assertEqual(get_request_id(), "temporary-id")

        self.assertEqual(get_request_id(), "-")

    def test_usage_metrics_reject_negative_values(self) -> None:
        with self.assertRaisesRegex(ValueError, "Token 用量"):
            TokenUsage(total_tokens=-1)

        with self.assertRaisesRegex(ValueError, "聊天用量"):
            ChatUsage(tool_calls=-1)


if __name__ == "__main__":
    unittest.main()
