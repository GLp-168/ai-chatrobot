"""应用组合根：正式基础设施只能在这里被装配。"""

from dataclasses import dataclass, field

from app.core.setting import Settings
from app.memory.sqlite_chat_memory import SQLiteChatMemory
from app.prompts.prompt_manager import PromptManager
from app.providers.openai_provider import OpenAIProvider
from app.services.chat_service import ChatService
from app.tools.defaults import create_default_tool_registry


@dataclass(slots=True)
class ApplicationContainer:
    """保存一个应用进程共享的长生命周期对象。

    Container 不进入业务调用链，只负责资源所有权。Router 通过依赖函数取得
    ChatService；应用关闭时则由 Container 反向释放 Provider 的连接池。
    """

    settings: Settings
    chat_service: ChatService
    resources: tuple[object, ...] = field(default_factory=tuple, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def close(self) -> None:
        """幂等释放容器拥有的外部资源。"""
        if self._closed:
            return
        self._closed = True
        # 资源通常依赖更早创建的资源，因此按照装配顺序的反向关闭。
        for resource in reversed(self.resources):
            close = getattr(resource, "close", None)
            if callable(close):
                close()


def create_application_container(settings: Settings) -> ApplicationContainer:
    """根据一份配置快照完成从基础设施到 ChatService 的显式装配。"""
    provider = OpenAIProvider(
        model_name=settings.model_name,
        api_key=settings.openai_api_key,
        base_url=settings.openai_base_url,
        empty_response_retries=settings.model_empty_response_retries,
        request_timeout_seconds=settings.model_request_timeout_seconds,
        transport_retries=settings.model_transport_retries,
        stream_include_usage=settings.stream_include_usage,
    )
    memory = SQLiteChatMemory(settings.database_path)
    prompt_manager = PromptManager(
        system_prompt=settings.system_prompt,
        max_history_messages=settings.max_history_messages,
    )
    tool_registry = create_default_tool_registry(
        knowledge_dir=settings.knowledge_dir,
        chunk_size=settings.knowledge_chunk_size,
        chunk_overlap=settings.knowledge_chunk_overlap,
        default_top_k=settings.knowledge_top_k,
        max_top_k=settings.knowledge_max_top_k,
        max_query_characters=settings.knowledge_max_query_characters,
    )
    chat_service = ChatService(
        provider=provider,
        memory=memory,
        prompt_manager=prompt_manager,
        tool_registry=tool_registry,
        max_tool_rounds=settings.max_tool_rounds,
    )
    return ApplicationContainer(
        settings=settings,
        chat_service=chat_service,
        resources=(provider,),
    )
