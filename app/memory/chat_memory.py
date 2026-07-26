"""供测试和轻量场景使用的内存多会话存储。"""

from threading import RLock

from app.schemas.message import ChatMessage


class ChatMemory:
    """在当前 Python 进程内按 conversation_id 隔离聊天记录。

    正式运行默认使用 SQLiteChatMemory。本实现保留为快速、无外部 I/O 的测试
    替身，并通过锁保证 FastAPI 线程池中的单次存储操作不会互相破坏。
    """

    def __init__(self) -> None:
        self._conversations: dict[str, list[ChatMessage]] = {}
        self._lock = RLock()

    def get_messages(self, conversation_id: str) -> list[ChatMessage]:
        """返回指定会话的深一层副本，避免调用方修改内部消息字典。"""
        with self._lock:
            messages = self._conversations.get(conversation_id, [])
            return [message.copy() for message in messages]

    def append_turn(
        self,
        conversation_id: str,
        user_content: str,
        assistant_content: str,
    ) -> None:
        """在同一个锁区间追加完整一问一答。"""
        with self._lock:
            messages = self._conversations.setdefault(conversation_id, [])
            messages.extend(
                [
                    {"role": "user", "content": user_content},
                    {"role": "assistant", "content": assistant_content},
                ]
            )

    def conversation_exists(self, conversation_id: str) -> bool:
        with self._lock:
            return conversation_id in self._conversations

    def clear(self, conversation_id: str) -> bool:
        """只删除目标会话，不影响其他会话。"""
        with self._lock:
            return self._conversations.pop(conversation_id, None) is not None
