"""Provider 单次调用和聊天请求级别的模型用量。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class TokenUsage:
    """一次模型调用返回的厂商无关 Token 计数。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    def __post_init__(self) -> None:
        if min(self.prompt_tokens, self.completion_tokens, self.total_tokens) < 0:
            raise ValueError("Token 用量不能是负数")

    def __add__(self, other: "TokenUsage") -> "TokenUsage":
        return TokenUsage(
            prompt_tokens=self.prompt_tokens + other.prompt_tokens,
            completion_tokens=self.completion_tokens + other.completion_tokens,
            total_tokens=self.total_tokens + other.total_tokens,
        )


@dataclass(frozen=True)
class ChatUsage:
    """一次聊天请求内全部模型调用和工具调用的聚合用量。"""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    model_calls: int = 0
    tool_calls: int = 0

    def __post_init__(self) -> None:
        values = (
            self.prompt_tokens,
            self.completion_tokens,
            self.total_tokens,
            self.model_calls,
            self.tool_calls,
        )
        if min(values) < 0:
            raise ValueError("聊天用量不能是负数")
