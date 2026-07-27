"""定义 HTTP 请求可观测边界的 ASGI 中间件。"""

import logging
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.observability.context import bind_request_id


logger = logging.getLogger(__name__)


class RequestContextMiddleware:
    """生成请求标识、通过响应头返回，并记录 HTTP 总耗时。"""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(
        self,
        scope: Scope,
        receive: Receive,
        send: Send,
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = str(uuid4())
        method = scope["method"]
        path = scope["path"]
        status_code = 500
        started_at = perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = MutableHeaders(raw=message["headers"])
                headers["X-Request-ID"] = request_id
            await send(message)

        with bind_request_id(request_id):
            logger.info(
                "http_request_started",
                extra={"http_method": method, "http_path": path},
            )
            try:
                await self.app(scope, receive, send_with_request_id)
            except Exception:
                logger.exception(
                    "http_request_failed",
                    extra={
                        "http_method": method,
                        "http_path": path,
                        "duration_ms": _elapsed_ms(started_at),
                    },
                )
                raise

            logger.info(
                "http_request_completed",
                extra={
                    "http_method": method,
                    "http_path": path,
                    "status_code": status_code,
                    "duration_ms": _elapsed_ms(started_at),
                },
            )


def _elapsed_ms(started_at: float) -> float:
    return round((perf_counter() - started_at) * 1000, 2)
