"""聊天工作台静态资源与同源安全契约测试。"""

import unittest

from fastapi.testclient import TestClient

from app.main import app


class FrontendTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.client = TestClient(app)

    def test_root_serves_chat_workspace_with_security_headers(self) -> None:
        response = self.client.get("/")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/html"))
        self.assertIn('id="chat-workspace"', response.text)
        self.assertIn('src="/static/app.js"', response.text)
        self.assertIn("default-src 'self'", response.headers["content-security-policy"])
        self.assertEqual(response.headers["x-frame-options"], "DENY")
        self.assertEqual(response.headers["x-content-type-options"], "nosniff")

    def test_stylesheet_and_javascript_are_served(self) -> None:
        stylesheet = self.client.get("/static/styles.css")
        javascript = self.client.get("/static/app.js")

        self.assertEqual(stylesheet.status_code, 200)
        self.assertTrue(stylesheet.headers["content-type"].startswith("text/css"))
        self.assertIn(".chat-workspace", stylesheet.text)
        self.assertEqual(javascript.status_code, 200)
        self.assertIn("javascript", javascript.headers["content-type"])
        self.assertIn("consumeEventStream", javascript.text)


if __name__ == "__main__":
    unittest.main()
