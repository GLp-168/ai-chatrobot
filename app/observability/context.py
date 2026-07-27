"""供各应用层共享的单次请求上下文。"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar


_request_id: ContextVar[str] = ContextVar("request_id", default="-")


def get_request_id() -> str:
    """返回当前执行上下文绑定的请求标识；非 HTTP 场景返回占位符。"""
    return _request_id.get()


@contextmanager
def bind_request_id(request_id: str) -> Iterator[None]:
    """临时绑定请求标识，并在退出时恢复之前的上下文。

    ContextVar 会随 asyncio Task 传播，但不同 Task 之间相互隔离，因此并发
    请求不需要把 request_id 逐层添加到每个函数参数中，也不会串号。
    """
    token = _request_id.set(request_id)
    try:
        yield
    finally:
        _request_id.reset(token)
