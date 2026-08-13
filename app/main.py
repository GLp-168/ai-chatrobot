"""FastAPI 应用工厂与进程级资源生命周期。"""

import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.api.errors import model_provider_error_handler
from app.core.container import ApplicationContainer, create_application_container
from app.core.setting import load_settings
from app.observability.logging import configure_logging
from app.observability.middleware import RequestContextMiddleware
from app.providers.errors import ModelProviderError


logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
ContainerFactory = Callable[[], ApplicationContainer]


def _create_default_container() -> ApplicationContainer:
    """在真正启动应用时读取环境，而不是在导入 Python 模块时读取。"""
    return create_application_container(load_settings())


def create_app(
    *,
    container_factory: ContainerFactory | None = None,
) -> FastAPI:
    """创建相互隔离的 FastAPI 实例。

    测试可以传入轻量 ContainerFactory；正式服务使用默认工厂。工厂只在 lifespan
    启动阶段执行，因此 ``import app.main`` 不会打开数据库、创建 SDK 客户端或
    构建知识索引。
    """
    factory = container_factory or _create_default_container

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        container = factory()
        configure_logging(container.settings.log_level)
        application.state.container = container
        application.state.ready = True
        logger.info("application_started")
        try:
            yield
        finally:
            # 先撤销就绪状态，阻止关闭阶段继续接收新的业务请求，再释放资源。
            application.state.ready = False
            application.state.container = None
            container.close()
            logger.info("application_stopped")

    application = FastAPI(
        title="AI ChatBot",
        description="A modern AI chatbot built with FastAPI",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.container = None
    application.state.ready = False
    application.add_middleware(RequestContextMiddleware)
    application.add_exception_handler(
        ModelProviderError,
        model_provider_error_handler,
    )
    application.include_router(chat_router)
    application.include_router(conversations_router)
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
    application.add_api_route(
        "/",
        root,
        include_in_schema=False,
        response_class=FileResponse,
    )
    application.add_api_route("/health/live", liveness, tags=["Health"])
    application.add_api_route("/health/ready", readiness, tags=["Health"])
    # 保留旧地址供浏览器工作台和已有部署探针继续使用。
    application.add_api_route("/health", readiness, tags=["Health"])
    return application


def root() -> FileResponse:
    """返回同源聊天工作台；模型输出由前端以纯文本方式渲染。"""
    return FileResponse(
        STATIC_DIR / "index.html",
        headers={
            "Cache-Control": "no-cache",
            "Content-Security-Policy": (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self'; "
                "connect-src 'self'; "
                "img-src 'self' data:; "
                "object-src 'none'; "
                "base-uri 'none'; "
                "frame-ancestors 'none'"
            ),
            "Referrer-Policy": "no-referrer",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        },
    )


def liveness() -> dict[str, str]:
    """进程存活探针不能依赖模型、数据库或其他下游资源。"""
    return {"status": "ok"}


def readiness(request: Request) -> JSONResponse:
    """只有组合根完成启动装配后，实例才可以接收业务流量。"""
    if not request.app.state.ready or request.app.state.container is None:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready"},
        )
    return JSONResponse(content={"status": "ok"})


# Uvicorn 仍使用 ``app.main:app``；这里只创建路由表，不构建任何外部资源。
app = create_app()
