"""把 FastAPI 请求连接到应用生命周期管理的对象容器。"""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status

from app.core.container import ApplicationContainer
from app.services.chat_service import ChatService


def get_application_container(request: Request) -> ApplicationContainer:
    """取得启动阶段创建的容器，拒绝在应用未就绪时继续处理业务请求。"""
    container = getattr(request.app.state, "container", None)
    if container is None or not getattr(request.app.state, "ready", False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="服务尚未完成初始化",
        )
    return container


def get_chat_service(
    container: Annotated[ApplicationContainer, Depends(get_application_container)],
) -> ChatService:
    """从组合根解析 ChatService；Router 不知道其具体依赖如何构造。"""
    return container.chat_service
