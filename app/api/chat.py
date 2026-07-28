"""聊天命令 API。"""

import json
from collections.abc import Iterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.dependencies import get_chat_service
from app.schemas.chat import ChatRequest, ChatResponse, UsageResponse
from app.schemas.streaming import ChatStreamEvent
from app.services.chat_service import ChatService


router = APIRouter(prefix="/chat", tags=["Chat"])


class EventStreamResponse(StreamingResponse):
    """让 FastAPI 在 OpenAPI 中声明正确的 SSE 媒体类型。"""

    media_type = "text/event-stream"


@router.post("/", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatResponse:
    result = chat_service.chat(
        message=request.message,
        conversation_id=request.conversation_id,
    )
    return ChatResponse(
        conversation_id=result.conversation_id,
        reply=result.reply,
        usage=UsageResponse(
            prompt_tokens=result.usage.prompt_tokens,
            completion_tokens=result.usage.completion_tokens,
            total_tokens=result.usage.total_tokens,
            model_calls=result.usage.model_calls,
            tool_calls=result.usage.tool_calls,
        ),
    )


@router.post(
    "/stream",
    response_class=EventStreamResponse,
    summary="Stream chat completion",
    response_description="SSE conversation, delta, usage, done, or error events",
)
def stream_chat(
    request: ChatRequest,
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> EventStreamResponse:
    """用 SSE 持续返回回答；运行期失败通过 error 事件表达。"""
    events = chat_service.stream_chat(
        message=request.message,
        conversation_id=request.conversation_id,
    )
    return EventStreamResponse(
        _encode_sse_events(events),
        headers={
            "Cache-Control": "no-cache",
            # 禁止 Nginx 等反向代理缓存多个 chunk 后再一次性发送。
            "X-Accel-Buffering": "no",
        },
    )


def _encode_sse_events(events: Iterator[ChatStreamEvent]) -> Iterator[str]:
    """把领域事件编码为 SSE 帧，JSON 负责安全转义换行等特殊字符。"""
    for event in events:
        data = json.dumps(event.data, ensure_ascii=False, separators=(",", ":"))
        yield f"event: {event.event}\ndata: {data}\n\n"
