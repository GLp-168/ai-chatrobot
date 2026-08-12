"""正式运行时启用的默认工具集合。"""

from pathlib import Path

from app.knowledge.factory import create_knowledge_retriever
from app.tools.current_time import CurrentTimeTool
from app.tools.knowledge_search import KnowledgeSearchTool
from app.tools.registry import ToolRegistry


def create_default_tool_registry(
    *,
    knowledge_dir: Path,
    chunk_size: int,
    chunk_overlap: int,
    default_top_k: int,
    max_top_k: int,
    max_query_characters: int,
) -> ToolRegistry:
    """使用显式配置创建 Registry，避免工具层读取全局环境。"""
    knowledge_retriever = create_knowledge_retriever(
        knowledge_dir=knowledge_dir,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    return ToolRegistry(
        tools=[
            CurrentTimeTool(),
            KnowledgeSearchTool(
                retriever=knowledge_retriever,
                default_top_k=default_top_k,
                max_top_k=max_top_k,
                max_query_characters=max_query_characters,
            ),
        ]
    )
