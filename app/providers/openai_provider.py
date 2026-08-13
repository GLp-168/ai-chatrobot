"""OpenAI 兼容大模型的访问适配器。"""

from collections.abc import Iterator, Sequence

from openai import (
    APIConnectionError,
    APIStatusError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    OpenAI,
    PermissionDeniedError,
    RateLimitError,
)

from app.providers.errors import ModelProviderError
from app.schemas.message import ChatMessage
from app.schemas.model import ModelResponse
from app.schemas.streaming import ModelStreamEvent, ToolCallDelta
from app.schemas.tool import ToolCall, ToolDefinition
from app.schemas.usage import TokenUsage


class OpenAIProvider:
    """把应用内部的聊天消息转换为一次 OpenAI 兼容 API 调用。"""

    def __init__(
        self,
        *,
        model_name: str,
        client: OpenAI | None = None,
        api_key: str | None = None,
        base_url: str | None = None,
        empty_response_retries: int = 1,
        request_timeout_seconds: float = 30.0,
        transport_retries: int = 2,
        stream_include_usage: bool = True,
    ) -> None:
        # Provider 只使用调用方传入的配置，不再知道环境变量或 Settings 类。
        if not model_name.strip():
            raise ValueError("model_name 不能为空")
        if client is None and not api_key:
            raise ValueError("创建 OpenAI 客户端时 api_key 不能为空")
        if request_timeout_seconds <= 0:
            raise ValueError("request_timeout_seconds 必须大于 0")
        if transport_retries < 0:
            raise ValueError("transport_retries 不能小于 0")

        # SDK 只重试建立响应前的网络错误、429 和 5xx。业务层不会重跑整个
        # ChatService 工作流，因此已经执行过的工具和数据库提交不会被重复。
        self.client = client or OpenAI(
            api_key=api_key,
            base_url=base_url,
            timeout=request_timeout_seconds,
            max_retries=transport_retries,
        )
        self._model_name = model_name
        self._empty_response_retries = empty_response_retries
        self._stream_include_usage = stream_include_usage
        if self._empty_response_retries < 0:
            raise ValueError("empty_response_retries 不能小于 0")

    def chat(
        self,
        messages: list[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
    ) -> ModelResponse:
        """调用兼容 API，并把厂商响应转换成应用领域对象。"""
        request = self._build_request(messages, tools)

        for _ in range(self._empty_response_retries + 1):
            try:
                response = self.client.chat.completions.create(**request)
            except Exception as error:
                raise self._translate_sdk_error(error) from error
            if response.choices:
                break
        else:
            raise ModelProviderError("model_response_invalid")

        message = response.choices[0].message

        tool_calls = tuple(
            ToolCall(
                id=tool_call.id,
                name=tool_call.function.name,
                arguments=tool_call.function.arguments,
            )
            for tool_call in (message.tool_calls or [])
        )

        return ModelResponse(
            content=message.content,
            tool_calls=tool_calls,
            usage=self._extract_usage(response),
        )

    def stream_chat(
        self,
        messages: list[ChatMessage],
        tools: Sequence[ToolDefinition] | None = None,
    ) -> Iterator[ModelStreamEvent]:
        """把 OpenAI 兼容流转换成内容、工具调用和用量增量。

        SDK 流对象必须在客户端断开时关闭，否则连接可能一直占用连接池。
        ``stream_options`` 请求最终 usage chunk；不返回 usage 的兼容服务仍可
        正常完成，只是本次流式请求的 Token 数显示为零。
        """
        request = self._build_request(messages, tools)
        request["stream"] = True
        if self._stream_include_usage:
            request["stream_options"] = {"include_usage": True}
        try:
            stream = self.client.chat.completions.create(**request)
        except Exception as error:
            raise self._translate_sdk_error(error) from error

        try:
            try:
                for chunk in stream:
                    choices = getattr(chunk, "choices", None) or []
                    if choices:
                        delta = getattr(choices[0], "delta", None)
                        if delta is not None:
                            content = getattr(delta, "content", None)
                            if content:
                                yield ModelStreamEvent(content_delta=content)

                            for tool_call in getattr(delta, "tool_calls", None) or []:
                                function = getattr(tool_call, "function", None)
                                yield ModelStreamEvent(
                                    tool_call_delta=ToolCallDelta(
                                        index=int(
                                            getattr(tool_call, "index", 0) or 0
                                        ),
                                        id=getattr(tool_call, "id", None),
                                        name=(
                                            getattr(function, "name", None)
                                            if function is not None
                                            else None
                                        ),
                                        arguments=(
                                            getattr(function, "arguments", None)
                                            if function is not None
                                            else None
                                        ),
                                    )
                                )

                    usage = self._extract_usage(chunk)
                    if usage != TokenUsage():
                        yield ModelStreamEvent(usage=usage)
            except GeneratorExit:
                raise
            except Exception as error:
                raise self._translate_sdk_error(error) from error
        finally:
            close = getattr(stream, "close", None)
            if callable(close):
                close()

    def _build_request(
        self,
        messages: list[ChatMessage],
        tools: Sequence[ToolDefinition] | None,
    ) -> dict[str, object]:
        request: dict[str, object] = {
            "model": self._model_name,
            "messages": messages,
        }
        if tools:
            request["tools"] = list(tools)
        return request

    @staticmethod
    def _extract_usage(response: object) -> TokenUsage:
        """把可选的 OpenAI 兼容用量字段转换成领域对象。

        部分本地模型或第三方兼容接口不会返回 usage。缺失值按零处理，不能因为
        计量信息缺失而让一次已经成功的聊天失败。
        """
        usage = getattr(response, "usage", None)
        if usage is None:
            return TokenUsage()

        prompt_tokens = max(0, int(getattr(usage, "prompt_tokens", 0) or 0))
        completion_tokens = max(
            0,
            int(getattr(usage, "completion_tokens", 0) or 0),
        )
        raw_total_tokens = getattr(usage, "total_tokens", None)
        total_tokens = (
            prompt_tokens + completion_tokens
            if raw_total_tokens is None
            else max(0, int(raw_total_tokens))
        )
        return TokenUsage(
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
        )

    def close(self) -> None:
        """释放 SDK 持有的 HTTP 连接池；由应用生命周期统一调用。"""
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

    @staticmethod
    def _translate_sdk_error(error: Exception) -> ModelProviderError:
        """把 SDK 异常压缩成稳定分类，不向领域层泄露响应正文和供应商类型。"""
        if isinstance(error, APITimeoutError):
            return ModelProviderError("model_timeout")
        if isinstance(error, RateLimitError):
            return ModelProviderError("model_rate_limited")
        if isinstance(error, (AuthenticationError, PermissionDeniedError)):
            return ModelProviderError("model_authentication_failed")
        if isinstance(error, BadRequestError):
            return ModelProviderError("model_request_rejected")
        if isinstance(error, APIConnectionError):
            return ModelProviderError("model_unavailable")
        if isinstance(error, APIStatusError):
            return ModelProviderError(
                "model_unavailable"
                if error.status_code >= 500
                else "model_request_rejected"
            )
        if isinstance(error, ModelProviderError):
            return error
        return ModelProviderError("model_response_invalid")
