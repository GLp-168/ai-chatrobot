"""会话历史查询与删除 API。"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.core.dependencies import get_chat_service
from app.schemas.chat import ConversationHistoryResponse, ConversationMessage
from app.services.chat_service import ChatService


router = APIRouter(prefix="/conversations", tags=["Conversations"])


@router.get("/{conversation_id}", response_model=ConversationHistoryResponse)
def get_conversation(
    conversation_id: UUID,
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> ConversationHistoryResponse:
    messages = chat_service.get_history(conversation_id)
    if messages is None:
        raise HTTPException(status_code=404, detail="会话不存在")

    return ConversationHistoryResponse(
        conversation_id=conversation_id,
        messages=[
            ConversationMessage(role=message["role"], content=message["content"])
            for message in messages
        ],
    )


@router.delete("/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_conversation(
    conversation_id: UUID,
    chat_service: Annotated[ChatService, Depends(get_chat_service)],
) -> Response:
    if not chat_service.clear_conversation(conversation_id):
        raise HTTPException(status_code=404, detail="会话不存在")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
