"""聊天与会话 HTTP API 契约测试。"""

import unittest
from collections.abc import Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.core.container import ApplicationContainer
from app.core.setting import Settings
from app.main import create_app
from app.observability.context import get_request_id
from app.providers.errors import ModelProviderError
from app.schemas.conversation import ChatResult
from app.schemas.streaming import ChatStreamEvent


class FakeChatService:
    def __init__(self) -> None:
        self.messages: dict[str, list[dict[str, str]]] = {}
        self.last_message: str | None = None
        self.last_request_id: str | None = None
        self.chat_error: ModelProviderError | None = None

    def chat(
        self,
        message: str,
        conversation_id: UUID | None = None,
    ) -> ChatResult:
        if self.chat_error is not None:
            raise self.chat_error
        resolved_id = str(conversation_id or uuid4())
        self.last_message = message
        self.last_request_id = get_request_id()
        self.messages.setdefault(resolved_id, []).extend(
            [
                {"role": "user", "content": message},
                {"role": "assistant", "content": "测试回复"},
            ]
        )
        return ChatResult(conversation_id=resolved_id, reply="测试回复")

    def get_history(self, conversation_id: UUID) -> list[dict[str, str]] | None:
        return self.messages.get(str(conversation_id))

    def stream_chat(
        self,
        message: str,
        conversation_id: UUID | None = None,
    ) -> Iterator[ChatStreamEvent]:
        resolved_id = str(conversation_id or uuid4())
        self.last_request_id = get_request_id()
        yield ChatStreamEvent(
            event="conversation",
            data={"conversation_id": resolved_id},
        )
        yield ChatStreamEvent(event="delta", data={"content": "流式回复"})
        yield ChatStreamEvent(
            event="usage",
            data={
                "prompt_tokens": 3,
                "completion_tokens": 2,
                "total_tokens": 5,
                "model_calls": 1,
                "tool_calls": 0,
            },
        )
        yield ChatStreamEvent(event="done")

    def clear_conversation(self, conversation_id: UUID) -> bool:
        return self.messages.pop(str(conversation_id), None) is not None


class ChatApiTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = TemporaryDirectory()
        self.service = FakeChatService()
        settings = Settings.from_mapping(
            {
                "OPENAI_API_KEY": "test-secret",
                "MODEL_NAME": "test-model",
            },
            project_root=Path(self.temp_dir.name),
        )
        container = ApplicationContainer(
            settings=settings,
            chat_service=self.service,  # type: ignore[arg-type]
        )
        application = create_app(container_factory=lambda: container)
        self.client_context = TestClient(application)
        self.client = self.client_context.__enter__()

    def tearDown(self) -> None:
        self.client_context.__exit__(None, None, None)
        self.temp_dir.cleanup()

    def test_chat_creates_conversation_and_returns_id(self) -> None:
        response = self.client.post("/chat/", json={"message": " 你好 "})

        self.assertEqual(response.status_code, 200)
        body = response.json()
        UUID(body["conversation_id"])
        self.assertEqual(body["reply"], "测试回复")
        self.assertEqual(
            body["usage"],
            {
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "total_tokens": 0,
                "model_calls": 0,
                "tool_calls": 0,
            },
        )
        self.assertEqual(self.service.last_message, "你好")
        request_id = response.headers["X-Request-ID"]
        UUID(request_id)
        self.assertEqual(self.service.last_request_id, request_id)

    def test_each_http_request_receives_a_different_request_id(self) -> None:
        first = self.client.get("/health")
        second = self.client.get("/health")

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        UUID(first.headers["X-Request-ID"])
        UUID(second.headers["X-Request-ID"])
        self.assertNotEqual(
            first.headers["X-Request-ID"],
            second.headers["X-Request-ID"],
        )

    def test_stream_endpoint_uses_sse_contract(self) -> None:
        response = self.client.post(
            "/chat/stream",
            json={"message": "流式聊天"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            response.headers["content-type"].startswith("text/event-stream")
        )
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertEqual(response.headers["x-accel-buffering"], "no")
        UUID(response.headers["X-Request-ID"])
        self.assertEqual(
            self.service.last_request_id,
            response.headers["X-Request-ID"],
        )
        self.assertIn("event: conversation\n", response.text)
        self.assertIn(
            'event: delta\ndata: {"content":"流式回复"}\n\n',
            response.text,
        )
        self.assertTrue(response.text.endswith("event: done\ndata: {}\n\n"))

    def test_existing_conversation_can_be_continued_and_queried(self) -> None:
        conversation_id = str(uuid4())
        chat_response = self.client.post(
            "/chat/",
            json={
                "message": "继续聊天",
                "conversation_id": conversation_id,
            },
        )
        history_response = self.client.get(f"/conversations/{conversation_id}")

        self.assertEqual(chat_response.json()["conversation_id"], conversation_id)
        self.assertEqual(history_response.status_code, 200)
        self.assertEqual(
            history_response.json()["messages"],
            [
                {"role": "user", "content": "继续聊天"},
                {"role": "assistant", "content": "测试回复"},
            ],
        )

    def test_delete_removes_conversation_and_unknown_id_returns_404(self) -> None:
        conversation_id = str(uuid4())
        self.client.post(
            "/chat/",
            json={"message": "待删除", "conversation_id": conversation_id},
        )

        delete_response = self.client.delete(f"/conversations/{conversation_id}")
        history_response = self.client.get(f"/conversations/{conversation_id}")
        second_delete = self.client.delete(f"/conversations/{conversation_id}")

        self.assertEqual(delete_response.status_code, 204)
        self.assertEqual(delete_response.content, b"")
        self.assertEqual(history_response.status_code, 404)
        self.assertEqual(second_delete.status_code, 404)

    def test_blank_message_and_invalid_conversation_id_are_rejected(self) -> None:
        blank = self.client.post("/chat/", json={"message": "   "})
        invalid_id = self.client.post(
            "/chat/",
            json={"message": "你好", "conversation_id": "not-a-uuid"},
        )

        self.assertEqual(blank.status_code, 422)
        self.assertEqual(invalid_id.status_code, 422)

    def test_model_failures_have_stable_safe_http_contract(self) -> None:
        cases = [
            ("model_timeout", 504, True),
            ("model_rate_limited", 429, True),
            ("model_unavailable", 503, True),
            ("model_authentication_failed", 502, False),
            ("model_request_rejected", 502, False),
            ("model_response_invalid", 502, True),
        ]

        for code, expected_status, retryable in cases:
            with self.subTest(code=code):
                self.service.chat_error = ModelProviderError(code)  # type: ignore[arg-type]

                response = self.client.post(
                    "/chat/",
                    json={"message": "触发模型错误"},
                )

                self.assertEqual(response.status_code, expected_status)
                self.assertEqual(response.json()["error"]["code"], code)
                self.assertEqual(
                    response.json()["error"]["retryable"],
                    retryable,
                )
                self.assertNotIn("provider", response.text.lower())


if __name__ == "__main__":
    unittest.main()
