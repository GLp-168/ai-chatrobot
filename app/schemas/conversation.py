"""会话业务层返回的领域结果。"""

from dataclasses import dataclass, field

from app.schemas.usage import ChatUsage


@dataclass(frozen=True)
class ChatResult:
    """一次成功聊天的会话标识与最终回复。"""

    conversation_id: str
    reply: str
    usage: ChatUsage = field(default_factory=ChatUsage)
