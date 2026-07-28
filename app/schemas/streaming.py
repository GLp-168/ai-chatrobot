"""模型增量与聊天流对外事件的领域对象。"""

from dataclasses import dataclass, field
from typing import Any, Literal

from app.schemas.usage import TokenUsage


@dataclass(frozen=True)
class ToolCallDelta:
    """模型流中某个工具调用的一段增量。

    OpenAI 兼容协议会把工具名称和 JSON 参数拆到多个 chunk 中。index 用来
    区分同一轮并行产生的多个工具调用，其余字段在某个 chunk 中可能缺失。
    """

    index: int
    id: str | None = None
    name: str | None = None
    arguments: str | None = None

    def __post_init__(self) -> None:
        if self.index < 0:
            raise ValueError("工具调用增量的 index 不能是负数")


@dataclass(frozen=True)
class ModelStreamEvent:
    """Provider 向 Service 输出的一种厂商无关模型增量。"""

    content_delta: str | None = None
    tool_call_delta: ToolCallDelta | None = None
    usage: TokenUsage | None = None

    def __post_init__(self) -> None:
        populated_fields = sum(
            value is not None
            for value in (self.content_delta, self.tool_call_delta, self.usage)
        )
        if populated_fields != 1:
            raise ValueError("ModelStreamEvent 必须且只能携带一种增量")


ChatStreamEventName = Literal[
    "conversation",
    "delta",
    "usage",
    "done",
    "error",
]


@dataclass(frozen=True)
class ChatStreamEvent:
    """ChatService 向任意流式传输层输出的稳定事件。"""

    event: ChatStreamEventName
    data: dict[str, Any] = field(default_factory=dict)
