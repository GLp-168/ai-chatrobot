"""FastAPI 应用入口与跨请求基础设施组装。"""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.core.setting import Settings
from app.observability.logging import configure_logging
from app.observability.middleware import RequestContextMiddleware

configure_logging(Settings.LOG_LEVEL)

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="AI ChatBot",
    description="A modern AI chatbot built with FastAPI",
    version="0.1.0",
)

app.add_middleware(RequestContextMiddleware)
app.include_router(chat_router)
app.include_router(conversations_router)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False, response_class=FileResponse)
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


@app.get("/health")
def health():
    return {
        "status": "ok"
    }
