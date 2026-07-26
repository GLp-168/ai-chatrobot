"""应用对象的统一组装入口。"""

from app.services.chat_service import ChatService


_chat_service = ChatService()


def get_chat_service() -> ChatService:
    """返回进程内共享的无会话状态 ChatService。"""
    return _chat_service
