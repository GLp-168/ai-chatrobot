"""内存多会话存储的单元测试。"""

import unittest

from app.memory.chat_memory import ChatMemory


class ChatMemoryTestCase(unittest.TestCase):
    def test_turns_are_saved_in_order_and_isolated_by_conversation(self) -> None:
        memory = ChatMemory()

        memory.append_turn("conversation-a", "我叫小李", "你好，小李")
        memory.append_turn("conversation-b", "我叫小王", "你好，小王")

        self.assertEqual(
            memory.get_messages("conversation-a"),
            [
                {"role": "user", "content": "我叫小李"},
                {"role": "assistant", "content": "你好，小李"},
            ],
        )
        self.assertEqual(
            memory.get_messages("conversation-b"),
            [
                {"role": "user", "content": "我叫小王"},
                {"role": "assistant", "content": "你好，小王"},
            ],
        )

    def test_returned_messages_cannot_modify_memory(self) -> None:
        memory = ChatMemory()
        memory.append_turn("conversation-a", "你好", "你好")

        messages = memory.get_messages("conversation-a")
        messages[0]["content"] = "被外部修改"
        messages.append({"role": "assistant", "content": "额外消息"})

        self.assertEqual(
            memory.get_messages("conversation-a"),
            [
                {"role": "user", "content": "你好"},
                {"role": "assistant", "content": "你好"},
            ],
        )

    def test_clear_only_removes_target_conversation(self) -> None:
        memory = ChatMemory()
        memory.append_turn("conversation-a", "A", "A reply")
        memory.append_turn("conversation-b", "B", "B reply")

        self.assertTrue(memory.clear("conversation-a"))
        self.assertFalse(memory.clear("conversation-a"))

        self.assertFalse(memory.conversation_exists("conversation-a"))
        self.assertTrue(memory.conversation_exists("conversation-b"))
        self.assertEqual(memory.get_messages("conversation-a"), [])


if __name__ == "__main__":
    unittest.main()
