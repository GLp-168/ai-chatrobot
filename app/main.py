"""FastAPI 应用入口与跨请求基础设施组装。"""

from fastapi import FastAPI

from app.api.chat import router as chat_router
from app.api.conversations import router as conversations_router
from app.core.setting import Settings
from app.observability.logging import configure_logging
from app.observability.middleware import RequestContextMiddleware

configure_logging(Settings.LOG_LEVEL)

app = FastAPI(
    title="AI ChatBot",
    description="A modern AI chatbot built with FastAPI",
    version="0.1.0",
)

app.add_middleware(RequestContextMiddleware)
app.include_router(chat_router)
app.include_router(conversations_router)


@app.get("/")
def root():
    return {
        "message": "AI ChatBot API is running!"
    }


@app.get("/health")
def health():
    return {
        "status": "ok"
    }
