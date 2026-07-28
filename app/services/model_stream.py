"""把厂商无关的模型增量重组为完整模型响应。"""

from collections.abc import Generator, Iterator
from dataclasses import dataclass, field

from app.schemas.model import ModelResponse
from app.schemas.streaming import ChatStreamEvent, ModelStreamEvent, ToolCallDelta
from app.schemas.tool import ToolCall
from app.schemas.usage import TokenUsage


@dataclass
class _ToolCallBuilder:
    """按 index 拼接模型分散在多个 chunk 中的工具调用字段。"""

    index: int
    id_parts: list[str] = field(default_factory=list)
    name_parts: list[str] = field(default_factory=list)
    argument_parts: list[str] = field(default_factory=list)

    def append(self, delta: ToolCallDelta) -> None:
        if delta.id:
            self.id_parts.append(delta.id)
        if delta.name:
            self.name_parts.append(delta.name)
        if delta.arguments:
            self.argument_parts.append(delta.arguments)

    def build(self) -> ToolCall:
        call_id = "".join(self.id_parts)
        name = "".join(self.name_parts)
        if not call_id or not name:
            raise RuntimeError(
                f"模型流中的工具调用 {self.index} 缺少 id 或 name"
            )
        return ToolCall(
            id=call_id,
            name=name,
            arguments="".join(self.argument_parts),
        )


def assemble_model_stream(
    events: Iterator[ModelStreamEvent],
) -> Generator[ChatStreamEvent, None, ModelResponse]:
    """转发可见文本，并在流结束时返回完整的 ModelResponse。

    一次模型选择正常情况下只产生文本或工具调用。工具参数属于内部轨迹，
    必须完整重组后交给 ToolRegistry，绝不能作为 delta 暴露给客户端。
    无论正常结束、模型异常还是客户端取消，都主动关闭上游迭代器。
    """
    content_parts: list[str] = []
    tool_call_builders: dict[int, _ToolCallBuilder] = {}
    usage = TokenUsage()
    response_mode: str | None = None

    try:
        for event in events:
            if event.content_delta is not None:
                if response_mode == "tools":
                    raise RuntimeError("模型流同时包含文本和工具调用")
                response_mode = "content"
                content_parts.append(event.content_delta)
                yield ChatStreamEvent(
                    event="delta",
                    data={"content": event.content_delta},
                )
                continue

            if event.tool_call_delta is not None:
                if response_mode == "content":
                    raise RuntimeError("模型流同时包含文本和工具调用")
                response_mode = "tools"
                delta = event.tool_call_delta
                builder = tool_call_builders.setdefault(
                    delta.index,
                    _ToolCallBuilder(index=delta.index),
                )
                builder.append(delta)
                continue

            if event.usage is not None:
                # OpenAI 的 usage chunk 表示整次调用总量，不是需要累加的增量。
                usage = event.usage
    finally:
        close = getattr(events, "close", None)
        if callable(close):
            close()

    tool_calls = tuple(
        tool_call_builders[index].build()
        for index in sorted(tool_call_builders)
    )
    return ModelResponse(
        content="".join(content_parts) or None,
        tool_calls=tool_calls,
        usage=usage,
    )
