"""应用自有 Logger 的 JSON 日志配置。"""

import json
import logging
from datetime import UTC, datetime
from typing import Any

from app.observability.context import get_request_id


_STANDARD_LOG_RECORD_FIELDS = set(
    logging.LogRecord("", 0, "", 0, "", (), None).__dict__
)


class JsonFormatter(logging.Formatter):
    """把一条日志序列化为机器可检索的 JSON 对象。

    调用方通过 extra 提供的业务字段会被保留。Formatter 不读取请求正文、
    Prompt、工具参数或模型回答：可观测系统不能悄悄变成第二份聊天数据库。
    """

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            "request_id": get_request_id(),
        }

        for key, value in record.__dict__.items():
            if key not in _STANDARD_LOG_RECORD_FIELDS and not key.startswith("_"):
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False, default=str)


def configure_logging(level: str) -> None:
    """只配置应用自己的 ``app`` Logger 层级。

    Uvicorn 自己管理 access/error Logger。这里不替换根 Logger，因此不会破坏
    框架配置；幂等检查也允许测试和开发热重载重复执行该函数。
    """
    app_logger = logging.getLogger("app")
    app_logger.setLevel(level)
    app_logger.propagate = False

    already_configured = any(
        getattr(handler, "_ai_chatbot_handler", False)
        for handler in app_logger.handlers
    )
    if already_configured:
        return

    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler._ai_chatbot_handler = True  # type: ignore[attr-defined]
    app_logger.addHandler(handler)
