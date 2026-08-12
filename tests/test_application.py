"""应用工厂、就绪状态和资源释放测试。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.container import ApplicationContainer
from app.core.setting import Settings
from app.main import create_app
from app.schemas.conversation import ChatResult


class ClosableProvider:
    def __init__(self) -> None:
        self.close_count = 0

    def close(self) -> None:
        self.close_count += 1


class LifecycleChatService:
    """只实现本测试会触达的契约，同时暴露 Provider 供 Container 释放。"""

    def __init__(self, provider: ClosableProvider) -> None:
        self.provider = provider

    def chat(self, message: str, conversation_id=None) -> ChatResult:
        return ChatResult(
            conversation_id=str(conversation_id or uuid4()),
            reply=f"echo: {message}",
        )


class ApplicationLifecycleTestCase(unittest.TestCase):
    def test_factory_is_deferred_and_resource_is_closed_once(self) -> None:
        with TemporaryDirectory() as directory:
            settings = Settings.from_mapping(
                {
                    "OPENAI_API_KEY": "test-secret",
                    "MODEL_NAME": "test-model",
                    "DATABASE_PATH": "data/test.db",
                    "KNOWLEDGE_DIR": "knowledge",
                },
                project_root=Path(directory),
            )
            provider = ClosableProvider()
            service = LifecycleChatService(provider)
            container = ApplicationContainer(
                settings=settings,
                chat_service=service,  # type: ignore[arg-type]
                resources=(provider,),
            )
            factory_calls = 0

            def container_factory() -> ApplicationContainer:
                nonlocal factory_calls
                factory_calls += 1
                return container

            application = create_app(container_factory=container_factory)
            self.assertEqual(factory_calls, 0)
            self.assertFalse(application.state.ready)

            # 不进入 lifespan 时进程可以存活，但不能接收业务流量。
            unstarted_client = TestClient(application)
            self.assertEqual(unstarted_client.get("/health/live").status_code, 200)
            self.assertEqual(unstarted_client.get("/health/ready").status_code, 503)

            with TestClient(application) as client:
                self.assertEqual(factory_calls, 1)
                self.assertTrue(application.state.ready)
                self.assertEqual(client.get("/health/live").json(), {"status": "ok"})
                self.assertEqual(client.get("/health/ready").json(), {"status": "ok"})
                self.assertEqual(client.get("/health").json(), {"status": "ok"})

                response = client.post("/chat/", json={"message": "生命周期"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["reply"], "echo: 生命周期")

            self.assertFalse(application.state.ready)
            self.assertIsNone(application.state.container)
            self.assertEqual(provider.close_count, 1)

            # close 是幂等的，外层清理代码重复调用也不会重复关闭 SDK。
            container.close()
            self.assertEqual(provider.close_count, 1)


if __name__ == "__main__":
    unittest.main()
