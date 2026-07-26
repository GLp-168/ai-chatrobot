"""SQLite 多会话持久化、隔离和级联删除测试。"""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app.memory.sqlite_chat_memory import SQLiteChatMemory


class SQLiteChatMemoryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.temp_dir.name) / "chat.db"

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_messages_survive_new_repository_instance(self) -> None:
        first_instance = SQLiteChatMemory(self.database_path)
        first_instance.append_turn("conversation-a", "第一问", "第一答")

        second_instance = SQLiteChatMemory(self.database_path)

        self.assertTrue(second_instance.conversation_exists("conversation-a"))
        self.assertEqual(
            second_instance.get_messages("conversation-a"),
            [
                {"role": "user", "content": "第一问"},
                {"role": "assistant", "content": "第一答"},
            ],
        )

    def test_conversations_are_isolated_and_turn_order_is_stable(self) -> None:
        memory = SQLiteChatMemory(self.database_path)
        memory.append_turn("conversation-a", "A1", "A1 reply")
        memory.append_turn("conversation-b", "B1", "B1 reply")
        memory.append_turn("conversation-a", "A2", "A2 reply")

        self.assertEqual(
            [message["content"] for message in memory.get_messages("conversation-a")],
            ["A1", "A1 reply", "A2", "A2 reply"],
        )
        self.assertEqual(
            [message["content"] for message in memory.get_messages("conversation-b")],
            ["B1", "B1 reply"],
        )

    def test_clear_cascades_to_messages(self) -> None:
        memory = SQLiteChatMemory(self.database_path)
        memory.append_turn("conversation-a", "问题", "回答")

        self.assertTrue(memory.clear("conversation-a"))
        self.assertFalse(memory.clear("conversation-a"))
        self.assertEqual(memory.get_messages("conversation-a"), [])

        with closing(sqlite3.connect(self.database_path)) as connection:
            message_count = connection.execute(
                "SELECT COUNT(*) FROM messages"
            ).fetchone()[0]
        self.assertEqual(message_count, 0)

    def test_failed_second_message_rolls_back_entire_turn(self) -> None:
        memory = SQLiteChatMemory(self.database_path)

        with self.assertRaises(sqlite3.IntegrityError):
            memory.append_turn(
                conversation_id="conversation-a",
                user_content="不应单独保存的用户消息",
                assistant_content=None,
            )

        self.assertFalse(memory.conversation_exists("conversation-a"))
        self.assertEqual(memory.get_messages("conversation-a"), [])


if __name__ == "__main__":
    unittest.main()
