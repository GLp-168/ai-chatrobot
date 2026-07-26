"""无会话状态的聊天业务编排与 Tool Calling 闭环。"""

from uuid import UUID, uuid4

from app.core.setting import Settings
from app.memory.base import ConversationMemory
from app.memory.sqlite_chat_memory import SQLiteChatMemory
from app.prompts.prompt_manager import PromptManager
from app.providers.base import ChatProvider
from app.providers.openai_provider import OpenAIProvider
from app.schemas.conversation import ChatResult
from app.schemas.message import ChatMessage
from app.tools.defaults import create_default_tool_registry
from app.tools.registry import ToolRegistry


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
        history = self.memory.get_messages(resolved_id)

        # 当前用户消息先只存在于本次工作流；模型成功前不写入持久化存储。
        current_message: ChatMessage = {"role": "user", "content": message}
        prompt_messages = self.prompt_manager.build_messages(
            [*history, current_message]
        )
        tool_definitions = self.tool_registry.get_definitions()
        completed_tool_rounds = 0

        while True:
            model_response = self.provider.chat(
                prompt_messages,
                tools=tool_definitions,
            )

            if not model_response.requests_tools:
                reply = model_response.content
                if reply is None or not reply.strip():
                    raise RuntimeError("模型既没有返回文本，也没有请求调用工具")

                self.memory.append_turn(
                    conversation_id=resolved_id,
                    user_content=message,
                    assistant_content=reply,
                )
                return ChatResult(conversation_id=resolved_id, reply=reply)

            if completed_tool_rounds >= self.max_tool_rounds:
                raise ToolRoundLimitError(
                    f"工具调用超过最大轮数: {self.max_tool_rounds}"
                )

            prompt_messages.append(model_response.to_assistant_message())
            for tool_call in model_response.tool_calls:
                execution_result = self.tool_registry.execute(tool_call)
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
