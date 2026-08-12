"""正式默认工具集合的组装测试。"""

import unittest
from pathlib import Path

from app.tools.defaults import create_default_tool_registry


class DefaultToolsTestCase(unittest.TestCase):
    def test_time_and_knowledge_tools_are_registered(self) -> None:
        registry = create_default_tool_registry(
            knowledge_dir=Path(__file__).resolve().parents[1] / "knowledge",
            chunk_size=800,
            chunk_overlap=80,
            default_top_k=3,
            max_top_k=5,
            max_query_characters=500,
        )

        names = [
            definition["function"]["name"]
            for definition in registry.get_definitions()
        ]

        self.assertEqual(names, ["get_current_time", "search_knowledge_base"])


if __name__ == "__main__":
    unittest.main()
