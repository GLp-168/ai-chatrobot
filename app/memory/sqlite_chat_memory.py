"""基于 SQLite 的持久化多会话存储。"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from app.schemas.message import ChatMessage


class SQLiteChatMemory:
    """使用短连接和事务持久化聊天会话。

    每次操作创建独立连接，适配 FastAPI 同步路由的线程池模型。WAL 允许读取与
    写入更好地并行；外键级联保证删除会话时不会遗留孤立消息。
    """

    def __init__(self, database_path: Path) -> None:
        self._database_path = database_path.expanduser().resolve()
        self._database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize_schema()

    def get_messages(self, conversation_id: str) -> list[ChatMessage]:
        """按自增主键顺序恢复一段完整对话。"""
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT role, content
                FROM messages
                WHERE conversation_id = ?
                ORDER BY id ASC
                """,
                (conversation_id,),
            ).fetchall()

        return [
            {"role": row["role"], "content": row["content"]}
            for row in rows
        ]

    def append_turn(
        self,
        conversation_id: str,
        user_content: str,
        assistant_content: str,
    ) -> None:
        """在一个数据库事务中保存会话和完整一问一答。"""
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO conversations (id)
                VALUES (?)
                ON CONFLICT(id) DO UPDATE SET updated_at = CURRENT_TIMESTAMP
                """,
                (conversation_id,),
            )
            connection.executemany(
                """
                INSERT INTO messages (conversation_id, role, content)
                VALUES (?, ?, ?)
                """,
                [
                    (conversation_id, "user", user_content),
                    (conversation_id, "assistant", assistant_content),
                ],
            )

    def conversation_exists(self, conversation_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT 1 FROM conversations WHERE id = ? LIMIT 1",
                (conversation_id,),
            ).fetchone()
        return row is not None

    def clear(self, conversation_id: str) -> bool:
        """删除会话，关联消息由外键 ON DELETE CASCADE 清除。"""
        with self._connection() as connection:
            cursor = connection.execute(
                "DELETE FROM conversations WHERE id = ?",
                (conversation_id,),
            )
        return cursor.rowcount > 0

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        """提供会自动提交、回滚并关闭的短连接。"""
        connection = sqlite3.connect(self._database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        try:
            yield connection
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def _initialize_schema(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );

                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (conversation_id)
                        REFERENCES conversations(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_messages_conversation_id_id
                    ON messages (conversation_id, id);

                PRAGMA user_version = 1;
                """
            )
