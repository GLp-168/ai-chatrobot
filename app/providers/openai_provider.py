"""OpenAI 兼容大模型的访问适配器。"""

from collections.abc import Iterator, Sequence

from openai import OpenAI

from app.schemas.message import ChatMessage
from app.schemas.model import ModelResponse
from app.schemas.streaming import ModelStreamEvent, ToolCallDelta
from app.schemas.tool import ToolCall, ToolDefinition
from app.schemas.usage import TokenUsage


class InvalidModelResponseError(RuntimeError):
    """兼容 API 返回了缺少 choices 的非标准响应。"""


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
        stream_include_usage: bool = True,
    ) -> None:
        # Provider 只使用调用方传入的配置，不再知道环境变量或 Settings 类。
        if not model_name.strip():
            raise ValueError("model_name 不能为空")
        if client is None and not api_key:
            raise ValueError("创建 OpenAI 客户端时 api_key 不能为空")

        self.client = client or OpenAI(api_key=api_key, base_url=base_url)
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
            response = self.client.chat.completions.create(**request)
            if response.choices:
                break
        else:
            raise InvalidModelResponseError(
                "模型响应中没有可用的 choices，且空响应重试已耗尽"
            )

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
        stream = self.client.chat.completions.create(**request)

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
                                    index=int(getattr(tool_call, "index", 0) or 0),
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
