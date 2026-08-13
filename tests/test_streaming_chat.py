"""流式聊天、工具闭环与中断一致性测试。"""

import json
import unittest
from collections.abc import Iterable, Iterator, Sequence
from copy import deepcopy
from typing import Any

from app.memory.chat_memory import ChatMemory
from app.prompts.prompt_manager import PromptManager
from app.providers.errors import ModelProviderError
from app.schemas.message import ChatMessage
from app.schemas.streaming import ModelStreamEvent, ToolCallDelta
from app.schemas.tool import ToolDefinition
from app.schemas.usage import TokenUsage
from app.services.chat_service import ChatService
from app.tools.registry import ToolRegistry


class EchoTool:
    name = "echo"

    @property
    def definition(self) -> ToolDefinition:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": "返回输入文本",
                "parameters": {
                    "type": "object",
                    "properties": {"text": {"type": "string"}},
                    "required": ["text"],
                },
            },
        }

    def execute(self, arguments: dict[str, Any]) -> dict[str, str]:
        return {"text": str(arguments["text"])}


class FakeStreamingProvider:
    """每次模型调用返回一组预设增量，并保留收到的完整消息。"""

    def __init__(self, streams: list[Iterable[ModelStreamEvent]]) -> None:
        self._streams = iter(streams)
        self.received_messages: list[list[ChatMessage]] = []

    def stream_chat(
        self,
        messages: list[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
    ) -> Iterator[ModelStreamEvent]:
        self.received_messages.append(deepcopy(messages))
        yield from next(self._streams)


class FailingMemory(ChatMemory):
    """模拟模型完整生成后，数据库提交阶段发生故障。"""

    def append_turn(
        self,
        conversation_id: str,
        user_content: str,
        assistant_content: str,
    ) -> None:
        raise RuntimeError("模拟数据库写入失败")


def failing_stream() -> Iterator[ModelStreamEvent]:
    yield ModelStreamEvent(content_delta="部分回答")
    raise RuntimeError("模拟模型流中断")


def timed_out_stream() -> Iterator[ModelStreamEvent]:
    raise ModelProviderError("model_timeout")
    yield  # pragma: no cover - 让函数保持生成器协议


class StreamingChatTestCase(unittest.TestCase):
    def _create_service(
        self,
        provider: FakeStreamingProvider,
        memory: ChatMemory,
        tool_registry: ToolRegistry | None = None,
    ) -> ChatService:
        return ChatService(
            provider=provider,
            memory=memory,
            prompt_manager=PromptManager(
                system_prompt="你是一个测试助手。",
                max_history_messages=10,
            ),
            tool_registry=tool_registry or ToolRegistry(),
            max_tool_rounds=3,
        )

    def test_text_deltas_are_streamed_then_atomically_saved(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeStreamingProvider(
                [
                    [
                        ModelStreamEvent(content_delta="你"),
                        ModelStreamEvent(content_delta="好"),
                        ModelStreamEvent(
                            usage=TokenUsage(
                                prompt_tokens=5,
                                completion_tokens=2,
                                total_tokens=7,
                            )
                        ),
                    ]
                ]
            ),
            memory,
        )

        events = list(service.stream_chat("你好"))
        conversation_id = events[0].data["conversation_id"]

        self.assertEqual(
            [event.event for event in events],
            ["conversation", "delta", "delta", "usage", "done"],
        )
        self.assertEqual(
            "".join(
                event.data["content"]
                for event in events
                if event.event == "delta"
            ),
            "你好",
        )
        self.assertEqual(events[-2].data["total_tokens"], 7)
        self.assertEqual(
            memory.get_messages(conversation_id),
            [
                {"role": "user", "content": "你好"},
                {"role": "assistant", "content": "你好"},
            ],
        )

    def test_streaming_tool_fragments_are_hidden_and_reassembled(self) -> None:
        provider = FakeStreamingProvider(
            [
                [
                    ModelStreamEvent(
                        tool_call_delta=ToolCallDelta(
                            index=0,
                            id="call-1",
                            name="echo",
                            arguments='{"text":',
                        )
                    ),
                    ModelStreamEvent(
                        tool_call_delta=ToolCallDelta(
                            index=0,
                            arguments='"工具结果"}',
                        )
                    ),
                    ModelStreamEvent(
                        usage=TokenUsage(
                            prompt_tokens=10,
                            completion_tokens=2,
                            total_tokens=12,
                        )
                    ),
                ],
                [
                    ModelStreamEvent(content_delta="工具执行完成"),
                    ModelStreamEvent(
                        usage=TokenUsage(
                            prompt_tokens=20,
                            completion_tokens=3,
                            total_tokens=23,
                        )
                    ),
                ],
            ]
        )
        memory = ChatMemory()
        service = self._create_service(
            provider,
            memory,
            ToolRegistry([EchoTool()]),
        )

        events = list(service.stream_chat("调用工具"))

        visible_text = "".join(
            event.data["content"]
            for event in events
            if event.event == "delta"
        )
        self.assertEqual(visible_text, "工具执行完成")
        self.assertEqual(events[-2].data["model_calls"], 2)
        self.assertEqual(events[-2].data["tool_calls"], 1)
        self.assertEqual(events[-2].data["total_tokens"], 35)

        second_request = provider.received_messages[1]
        self.assertEqual(second_request[-2]["tool_calls"][0]["id"], "call-1")
        self.assertEqual(
            json.loads(second_request[-1]["content"]),
            {"ok": True, "result": {"text": "工具结果"}},
        )

    def test_client_cancellation_does_not_save_partial_answer(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeStreamingProvider(
                [[ModelStreamEvent(content_delta="尚未完成")]]
            ),
            memory,
        )
        events = service.stream_chat("问题")

        conversation = next(events)
        delta = next(events)
        events.close()

        self.assertEqual(delta.event, "delta")
        self.assertFalse(
            memory.conversation_exists(conversation.data["conversation_id"])
        )

    def test_model_failure_emits_error_and_does_not_save(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeStreamingProvider([failing_stream()]),
            memory,
        )

        events = list(service.stream_chat("问题"))
        conversation_id = events[0].data["conversation_id"]

        self.assertEqual(
            [event.event for event in events],
            ["conversation", "delta", "error"],
        )
        self.assertEqual(events[-1].data["code"], "stream_failed")
        self.assertFalse(memory.conversation_exists(conversation_id))

    def test_model_domain_error_uses_stable_sse_contract(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeStreamingProvider([timed_out_stream()]),
            memory,
        )

        events = list(service.stream_chat("问题"))
        conversation_id = events[0].data["conversation_id"]

        self.assertEqual(
            [event.event for event in events],
            ["conversation", "error"],
        )
        self.assertEqual(
            events[-1].data,
            {
                "code": "model_timeout",
                "message": "模型响应超时，请稍后重试",
                "retryable": True,
            },
        )
        self.assertFalse(memory.conversation_exists(conversation_id))

    def test_storage_failure_emits_error_instead_of_done(self) -> None:
        memory = FailingMemory()
        service = self._create_service(
            FakeStreamingProvider(
                [[ModelStreamEvent(content_delta="模型已生成完整回答")]]
            ),
            memory,
        )

        events = list(service.stream_chat("问题"))

        self.assertEqual(
            [event.event for event in events],
            ["conversation", "delta", "error"],
        )
        self.assertNotIn("done", [event.event for event in events])


if __name__ == "__main__":
    unittest.main()
