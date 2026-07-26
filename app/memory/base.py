"""多会话记忆存储需要遵守的应用层契约。"""

from typing import Protocol

from app.schemas.message import ChatMessage


class ConversationMemory(Protocol):
    """ChatService 所依赖的最小会话存储接口。"""

    def get_messages(self, conversation_id: str) -> list[ChatMessage]:
        """按顺序读取指定会话的用户可见消息。"""
        ...

    def append_turn(
        self,
        conversation_id: str,
        user_content: str,
        assistant_content: str,
    ) -> None:
        """原子保存一轮完整的用户消息与 AI 回复。"""
        ...

    def conversation_exists(self, conversation_id: str) -> bool:
        """判断会话是否已经保存过至少一轮消息。"""
        ...

    def clear(self, conversation_id: str) -> bool:
        """删除指定会话；返回删除前是否存在。"""
        ...
