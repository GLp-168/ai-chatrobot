"""ChatService 多会话、原子存储与 Tool Calling 闭环测试。"""

import json
import tempfile
import unittest
from collections.abc import Sequence
from copy import deepcopy
from typing import Any
from uuid import UUID, uuid4
from pathlib import Path

from app.knowledge.models import KnowledgeChunk
from app.knowledge.retriever import BM25Retriever
from app.memory.chat_memory import ChatMemory
from app.memory.sqlite_chat_memory import SQLiteChatMemory
from app.prompts.prompt_manager import PromptManager
from app.schemas.message import ChatMessage
from app.schemas.model import ModelResponse
from app.schemas.tool import ToolCall, ToolDefinition
from app.schemas.usage import TokenUsage
from app.services.chat_service import ChatService, ToolRoundLimitError
from app.tools.knowledge_search import KnowledgeSearchTool
from app.tools.registry import ToolRegistry


class FakeProvider:
    """按顺序返回预设响应，同时记录 Service 发来的完整请求。"""

    def __init__(self, responses: list[ModelResponse]) -> None:
        self._responses = iter(responses)
        self.received_messages: list[list[ChatMessage]] = []
        self.received_tools: list[list[ToolDefinition]] = []

    def chat(
        self,
        messages: list[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
    ) -> ModelResponse:
        self.received_messages.append(deepcopy(messages))
        self.received_tools.append(deepcopy(list(tools or [])))
        return next(self._responses)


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


class ChatServiceTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.prompt_manager = PromptManager(
            system_prompt="你是一个测试助手。",
            max_history_messages=10,
        )

    def _create_service(
        self,
        provider: FakeProvider,
        memory: ChatMemory,
        tool_registry: ToolRegistry | None = None,
        max_tool_rounds: int | None = None,
    ) -> ChatService:
        return ChatService(
            provider=provider,
            memory=memory,
            prompt_manager=self.prompt_manager,
            tool_registry=tool_registry or ToolRegistry(),
            max_tool_rounds=(
                3 if max_tool_rounds is None else max_tool_rounds
            ),
        )

    def test_same_conversation_restores_history(self) -> None:
        provider = FakeProvider(
            [
                ModelResponse(content="你好，小李"),
                ModelResponse(content="你叫小李"),
            ]
        )
        memory = ChatMemory()
        service = self._create_service(provider, memory)

        first = service.chat("我叫小李")
        second = service.chat("我叫什么？", first.conversation_id)

        UUID(first.conversation_id)
        self.assertEqual(first.reply, "你好，小李")
        self.assertEqual(second.conversation_id, first.conversation_id)
        self.assertEqual(second.reply, "你叫小李")
        self.assertEqual(
            provider.received_messages[1],
            [
                {"role": "system", "content": "你是一个测试助手。"},
                {"role": "user", "content": "我叫小李"},
                {"role": "assistant", "content": "你好，小李"},
                {"role": "user", "content": "我叫什么？"},
            ],
        )
        self.assertEqual(len(memory.get_messages(first.conversation_id)), 4)

    def test_different_conversations_do_not_share_history(self) -> None:
        provider = FakeProvider(
            [ModelResponse(content="A reply"), ModelResponse(content="B reply")]
        )
        memory = ChatMemory()
        service = self._create_service(provider, memory)

        conversation_a = service.chat("A")
        conversation_b = service.chat("B")

        self.assertNotEqual(
            conversation_a.conversation_id,
            conversation_b.conversation_id,
        )
        self.assertEqual(
            provider.received_messages[1],
            [
                {"role": "system", "content": "你是一个测试助手。"},
                {"role": "user", "content": "B"},
            ],
        )

    def test_new_service_instance_restores_sqlite_conversation(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "chat.db"
            first_service = self._create_service(
                FakeProvider([ModelResponse(content="第一答")]),
                SQLiteChatMemory(database_path),
            )
            first = first_service.chat("第一问")

            second_provider = FakeProvider([ModelResponse(content="第二答")])
            second_service = self._create_service(
                second_provider,
                SQLiteChatMemory(database_path),
            )
            second = second_service.chat("第二问", first.conversation_id)

        self.assertEqual(second.conversation_id, first.conversation_id)
        self.assertEqual(
            second_provider.received_messages[0],
            [
                {"role": "system", "content": "你是一个测试助手。"},
                {"role": "user", "content": "第一问"},
                {"role": "assistant", "content": "第一答"},
                {"role": "user", "content": "第二问"},
            ],
        )

    def test_tool_result_is_sent_back_before_atomic_turn_save(self) -> None:
        provider = FakeProvider(
            [
                ModelResponse(
                    tool_calls=(
                        ToolCall(
                            id="call-1",
                            name="echo",
                            arguments='{"text": "工具结果"}',
                        ),
                    ),
                    usage=TokenUsage(
                        prompt_tokens=10,
                        completion_tokens=2,
                        total_tokens=12,
                    ),
                ),
                ModelResponse(
                    content="工具返回了：工具结果",
                    usage=TokenUsage(
                        prompt_tokens=20,
                        completion_tokens=3,
                        total_tokens=23,
                    ),
                ),
            ]
        )
        memory = ChatMemory()
        service = self._create_service(
            provider,
            memory,
            ToolRegistry([EchoTool()]),
        )

        result = service.chat("请调用工具")

        second_request = provider.received_messages[1]
        self.assertEqual(second_request[-2]["tool_calls"][0]["id"], "call-1")
        self.assertEqual(second_request[-1]["tool_call_id"], "call-1")
        self.assertEqual(
            json.loads(second_request[-1]["content"]),
            {"ok": True, "result": {"text": "工具结果"}},
        )
        self.assertEqual(
            memory.get_messages(result.conversation_id),
            [
                {"role": "user", "content": "请调用工具"},
                {"role": "assistant", "content": "工具返回了：工具结果"},
            ],
        )
        self.assertEqual(result.usage.prompt_tokens, 30)
        self.assertEqual(result.usage.completion_tokens, 5)
        self.assertEqual(result.usage.total_tokens, 35)
        self.assertEqual(result.usage.model_calls, 2)
        self.assertEqual(result.usage.tool_calls, 1)

    def test_observability_logs_do_not_copy_message_content(self) -> None:
        secret_message = "不要把这句话写进日志"
        service = self._create_service(
            FakeProvider([ModelResponse(content="安全回答")]),
            ChatMemory(),
        )

        with self.assertLogs("app.services.chat_service", level="INFO") as logs:
            service.chat(secret_message)

        self.assertNotIn(secret_message, "\n".join(logs.output))

    def test_failed_request_does_not_save_half_turn(self) -> None:
        repeated_call = ModelResponse(
            tool_calls=(
                ToolCall(id="call-1", name="echo", arguments='{"text": "x"}'),
            )
        )
        provider = FakeProvider([repeated_call, repeated_call])
        memory = ChatMemory()
        service = self._create_service(
            provider,
            memory,
            ToolRegistry([EchoTool()]),
            max_tool_rounds=1,
        )
        conversation_id = str(uuid4())

        with self.assertRaisesRegex(ToolRoundLimitError, "最大轮数: 1"):
            service.chat("不断调用工具", conversation_id)

        self.assertFalse(memory.conversation_exists(conversation_id))
        self.assertEqual(memory.get_messages(conversation_id), [])

    def test_knowledge_tool_keeps_citation_metadata(self) -> None:
        knowledge_tool = KnowledgeSearchTool(
            retriever=BM25Retriever(
                [
                    KnowledgeChunk(
                        id="chunk-memory",
                        source="architecture.md",
                        position=0,
                        content="工具轨迹不写入 Memory，而是进入独立审计日志。",
                    )
                ]
            )
        )
        provider = FakeProvider(
            [
                ModelResponse(
                    tool_calls=(
                        ToolCall(
                            id="call-rag",
                            name="search_knowledge_base",
                            arguments='{"query": "工具轨迹 Memory"}',
                        ),
                    )
                ),
                ModelResponse(
                    content="工具轨迹不写入 Memory。[architecture.md#chunk-memory]"
                ),
            ]
        )
        memory = ChatMemory()
        service = self._create_service(
            provider,
            memory,
            ToolRegistry([knowledge_tool]),
        )

        result = service.chat("为什么工具轨迹不写入 Memory？")

        tool_payload = json.loads(
            provider.received_messages[1][-1]["content"]
        )["result"]
        self.assertEqual(tool_payload["matches"][0]["source"], "architecture.md")
        self.assertEqual(tool_payload["matches"][0]["chunk_id"], "chunk-memory")
        self.assertIn("architecture.md#chunk-memory", result.reply)

    def test_history_can_be_read_and_cleared(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeProvider([ModelResponse(content="回答")]),
            memory,
        )
        result = service.chat("问题")

        self.assertEqual(len(service.get_history(result.conversation_id)), 2)
        self.assertTrue(service.clear_conversation(result.conversation_id))
        self.assertIsNone(service.get_history(result.conversation_id))
        self.assertFalse(service.clear_conversation(result.conversation_id))

    def test_empty_model_response_does_not_create_conversation(self) -> None:
        memory = ChatMemory()
        service = self._create_service(
            FakeProvider([ModelResponse()]),
            memory,
        )
        conversation_id = str(uuid4())

        with self.assertRaisesRegex(RuntimeError, "既没有返回文本"):
            service.chat("你好", conversation_id)

        self.assertFalse(memory.conversation_exists(conversation_id))


if __name__ == "__main__":
    unittest.main()
