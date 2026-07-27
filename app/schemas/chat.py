"""聊天与会话 HTTP API 的请求响应模型。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    """新建会话或继续已有会话的聊天请求。"""

    message: str = Field(min_length=1, max_length=10_000)
    conversation_id: UUID | None = None

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("message 不能为空")
        return cleaned


class UsageResponse(BaseModel):
    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    model_calls: int = Field(ge=0)
    tool_calls: int = Field(ge=0)


class ChatResponse(BaseModel):
    conversation_id: UUID
    reply: str
    usage: UsageResponse


class ConversationMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class ConversationHistoryResponse(BaseModel):
    conversation_id: UUID
    messages: list[ConversationMessage]
