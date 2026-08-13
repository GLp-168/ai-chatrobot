"""应用领域错误到 HTTP 响应的统一映射。"""

from fastapi import Request
from fastapi.responses import JSONResponse

from app.providers.errors import ModelProviderError


async def model_provider_error_handler(
    request: Request,
    error: ModelProviderError,
) -> JSONResponse:
    """返回稳定、安全且机器可判定的模型失败响应。"""
    return JSONResponse(
        status_code=error.descriptor.http_status,
        content={
            "error": {
                "code": error.code,
                "message": str(error),
                "retryable": error.retryable,
            }
        },
    )
