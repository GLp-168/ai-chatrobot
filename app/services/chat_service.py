"""无会话状态的聊天业务编排、Tool Calling 与使用量聚合。"""

import logging
from time import perf_counter
from uuid import UUID, uuid4

from app.core.setting import Settings
from app.memory.base import ConversationMemory
from app.memory.sqlite_chat_memory import SQLiteChatMemory
from app.prompts.prompt_manager import PromptManager
from app.providers.base import ChatProvider
from app.providers.openai_provider import OpenAIProvider
from app.schemas.conversation import ChatResult
from app.schemas.message import ChatMessage
from app.schemas.usage import ChatUsage, TokenUsage
from app.tools.defaults import create_default_tool_registry
from app.tools.registry import ToolRegistry


logger = logging.getLogger(__name__)


class ToolRoundLimitError(RuntimeError):
    """模型持续请求工具并超过单次请求允许的最大轮数。"""


class ChatService:
    """按 conversation_id 编排聊天、Prompt、模型与工具。

    Service 自身不再持有某个用户的会话状态，因此一个实例可以服务多个隔离会话。
    存储只在得到最终模型回复后写入，避免失败请求留下半轮聊天记录。
    """

    def __init__(
        self,
        provider: ChatProvider | None = None,
        memory: ConversationMemory | None = None,
        prompt_manager: PromptManager | None = None,
        tool_registry: ToolRegistry | None = None,
        max_tool_rounds: int | None = None,
    ) -> None:
        self.provider = provider if provider is not None else OpenAIProvider()
        self.memory = (
            memory
            if memory is not None
            else SQLiteChatMemory(Settings.DATABASE_PATH)
        )
        self.prompt_manager = (
            prompt_manager
            if prompt_manager is not None
            else PromptManager(
                system_prompt=Settings.SYSTEM_PROMPT,
                max_history_messages=Settings.MAX_HISTORY_MESSAGES,
            )
        )
        self.tool_registry = (
            tool_registry
            if tool_registry is not None
            else create_default_tool_registry()
        )
        self.max_tool_rounds = (
            max_tool_rounds
            if max_tool_rounds is not None
            else Settings.MAX_TOOL_ROUNDS
        )
        if self.max_tool_rounds < 1:
            raise ValueError("max_tool_rounds 必须大于 0")

    def chat(
        self,
        message: str,
        conversation_id: str | UUID | None = None,
    ) -> ChatResult:
        """恢复目标会话、完成一次聊天并原子保存最终对话。"""
        resolved_id = self._resolve_conversation_id(conversation_id)
        started_at = perf_counter()

        logger.info(
            "chat_started",
            extra={"conversation_id": resolved_id},
        )

        try:
            history = self.memory.get_messages(resolved_id)
            logger.info(
                "chat_context_loaded",
                extra={
                    "conversation_id": resolved_id,
                    "history_messages": len(history),
                },
            )
            return self._complete_chat(
                message=message,
                conversation_id=resolved_id,
                history=history,
                started_at=started_at,
            )
        except Exception:
            logger.exception(
                "chat_failed",
                extra={
                    "conversation_id": resolved_id,
                    "duration_ms": self._elapsed_ms(started_at),
                },
            )
            raise

    def _complete_chat(
        self,
        message: str,
        conversation_id: str,
        history: list[ChatMessage],
        started_at: float,
    ) -> ChatResult:
        """执行模型/工具闭环，并汇总这次请求的运行指标。"""

        # 当前用户消息先只存在于本次工作流；模型成功前不写入持久化存储。
        current_message: ChatMessage = {"role": "user", "content": message}
        prompt_messages = self.prompt_manager.build_messages(
            [*history, current_message]
        )
        tool_definitions = self.tool_registry.get_definitions()
        completed_tool_rounds = 0
        model_calls = 0
        tool_calls = 0
        token_usage = TokenUsage()

        while True:
            model_started_at = perf_counter()
            try:
                model_response = self.provider.chat(
                    prompt_messages,
                    tools=tool_definitions,
                )
            except Exception:
                logger.exception(
                    "model_call_failed",
                    extra={
                        "conversation_id": conversation_id,
                        "model_call": model_calls + 1,
                        "duration_ms": self._elapsed_ms(model_started_at),
                    },
                )
                raise
            model_calls += 1
            token_usage += model_response.usage

            logger.info(
                "model_call_completed",
                extra={
                    "conversation_id": conversation_id,
                    "model_call": model_calls,
                    "duration_ms": self._elapsed_ms(model_started_at),
                    "prompt_tokens": model_response.usage.prompt_tokens,
                    "completion_tokens": model_response.usage.completion_tokens,
                    "total_tokens": model_response.usage.total_tokens,
                    "requested_tools": model_response.requests_tools,
                },
            )

            if not model_response.requests_tools:
                reply = model_response.content
                if reply is None or not reply.strip():
                    raise RuntimeError("模型既没有返回文本，也没有请求调用工具")

                self.memory.append_turn(
                    conversation_id=conversation_id,
                    user_content=message,
                    assistant_content=reply,
                )
                usage = ChatUsage(
                    prompt_tokens=token_usage.prompt_tokens,
                    completion_tokens=token_usage.completion_tokens,
                    total_tokens=token_usage.total_tokens,
                    model_calls=model_calls,
                    tool_calls=tool_calls,
                )
                logger.info(
                    "chat_completed",
                    extra={
                        "conversation_id": conversation_id,
                        "duration_ms": self._elapsed_ms(started_at),
                        "model_calls": usage.model_calls,
                        "tool_calls": usage.tool_calls,
                        "prompt_tokens": usage.prompt_tokens,
                        "completion_tokens": usage.completion_tokens,
                        "total_tokens": usage.total_tokens,
                    },
                )
                return ChatResult(
                    conversation_id=conversation_id,
                    reply=reply,
                    usage=usage,
                )

            if completed_tool_rounds >= self.max_tool_rounds:
                raise ToolRoundLimitError(
                    f"工具调用超过最大轮数: {self.max_tool_rounds}"
                )

            prompt_messages.append(model_response.to_assistant_message())
            for tool_call in model_response.tool_calls:
                tool_started_at = perf_counter()
                execution_result = self.tool_registry.execute(tool_call)
                tool_calls += 1
                logger.info(
                    "tool_call_completed",
                    extra={
                        "conversation_id": conversation_id,
                        "tool_name": tool_call.name,
                        "success": execution_result.success,
                        "duration_ms": self._elapsed_ms(tool_started_at),
                    },
                )
                prompt_messages.append(execution_result.to_message())

            completed_tool_rounds += 1

    def get_history(self, conversation_id: str | UUID) -> list[ChatMessage] | None:
        """读取存在的会话；不存在时返回 None 供 API 映射为 404。"""
        resolved_id = self._resolve_conversation_id(conversation_id)
        if not self.memory.conversation_exists(resolved_id):
            return None
        return self.memory.get_messages(resolved_id)

    def clear_conversation(self, conversation_id: str | UUID) -> bool:
        """删除一个会话及其全部消息。"""
        resolved_id = self._resolve_conversation_id(conversation_id)
        return self.memory.clear(resolved_id)

    @staticmethod
    def _resolve_conversation_id(conversation_id: str | UUID | None) -> str:
        if conversation_id is None:
            return str(uuid4())
        return str(UUID(str(conversation_id)))

    @staticmethod
    def _elapsed_ms(started_at: float) -> float:
        return round((perf_counter() - started_at) * 1000, 2)
