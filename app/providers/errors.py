"""模型供应商无关的失败分类与安全客户端语义。"""

from dataclasses import dataclass
from typing import Literal


ModelErrorCode = Literal[
    "model_timeout",
    "model_rate_limited",
    "model_unavailable",
    "model_authentication_failed",
    "model_request_rejected",
    "model_response_invalid",
]


@dataclass(frozen=True, slots=True)
class ModelErrorDescriptor:
    """同一种领域错误在 HTTP 和 SSE 两种传输协议中的稳定表达。"""

    code: ModelErrorCode
    message: str
    http_status: int
    retryable: bool


MODEL_ERROR_DESCRIPTORS: dict[ModelErrorCode, ModelErrorDescriptor] = {
    "model_timeout": ModelErrorDescriptor(
        code="model_timeout",
        message="模型响应超时，请稍后重试",
        http_status=504,
        retryable=True,
    ),
    "model_rate_limited": ModelErrorDescriptor(
        code="model_rate_limited",
        message="模型服务当前请求过多，请稍后重试",
        http_status=429,
        retryable=True,
    ),
    "model_unavailable": ModelErrorDescriptor(
        code="model_unavailable",
        message="模型服务暂时不可用，请稍后重试",
        http_status=503,
        retryable=True,
    ),
    "model_authentication_failed": ModelErrorDescriptor(
        code="model_authentication_failed",
        message="模型服务配置错误",
        http_status=502,
        retryable=False,
    ),
    "model_request_rejected": ModelErrorDescriptor(
        code="model_request_rejected",
        message="模型无法处理当前请求",
        http_status=502,
        retryable=False,
    ),
    "model_response_invalid": ModelErrorDescriptor(
        code="model_response_invalid",
        message="模型返回了无效响应，请稍后重试",
        http_status=502,
        retryable=True,
    ),
}


class ModelProviderError(RuntimeError):
    """Provider 对上层公开的统一错误，不携带供应商原始响应。"""

    def __init__(self, code: ModelErrorCode) -> None:
        self.descriptor = MODEL_ERROR_DESCRIPTORS[code]
        super().__init__(self.descriptor.message)

    @property
    def code(self) -> ModelErrorCode:
        return self.descriptor.code

    @property
    def retryable(self) -> bool:
        return self.descriptor.retryable
