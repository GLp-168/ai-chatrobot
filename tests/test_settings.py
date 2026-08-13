"""配置快照的解析、验证与不可变性测试。"""

import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from tempfile import TemporaryDirectory

from app.core.setting import Settings


class SettingsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.values = {
            "OPENAI_API_KEY": "test-secret",
            "OPENAI_BASE_URL": "https://example.invalid/v1",
            "MODEL_NAME": "test-model",
        }

    def test_mapping_is_converted_to_immutable_snapshot(self) -> None:
        with TemporaryDirectory() as directory:
            project_root = Path(directory)
            settings = Settings.from_mapping(
                self.values,
                project_root=project_root,
            )

        self.assertEqual(settings.model_name, "test-model")
        self.assertEqual(settings.database_path, project_root / "data" / "chatbot.db")
        self.assertEqual(settings.knowledge_dir, project_root / "knowledge")
        self.assertNotIn("test-secret", repr(settings))
        with self.assertRaises(FrozenInstanceError):
            settings.model_name = "changed"  # type: ignore[misc]

    def test_required_model_configuration_fails_fast(self) -> None:
        missing_model = dict(self.values)
        missing_model["MODEL_NAME"] = ""

        with self.assertRaisesRegex(ValueError, "MODEL_NAME"):
            Settings.from_mapping(missing_model)

    def test_cross_field_knowledge_limits_are_validated(self) -> None:
        invalid_overlap = {
            **self.values,
            "KNOWLEDGE_CHUNK_SIZE": "100",
            "KNOWLEDGE_CHUNK_OVERLAP": "100",
        }
        invalid_top_k = {
            **self.values,
            "KNOWLEDGE_TOP_K": "6",
            "KNOWLEDGE_MAX_TOP_K": "5",
        }

        with self.assertRaisesRegex(ValueError, "OVERLAP"):
            Settings.from_mapping(invalid_overlap)
        with self.assertRaisesRegex(ValueError, "TOP_K"):
            Settings.from_mapping(invalid_top_k)

    def test_model_resilience_configuration_is_parsed(self) -> None:
        settings = Settings.from_mapping(
            {
                **self.values,
                "MODEL_REQUEST_TIMEOUT_SECONDS": "12.5",
                "MODEL_TRANSPORT_RETRIES": "4",
            }
        )

        self.assertEqual(settings.model_request_timeout_seconds, 12.5)
        self.assertEqual(settings.model_transport_retries, 4)

    def test_invalid_model_timeout_fails_fast(self) -> None:
        for value in ("0", "not-a-number"):
            with self.subTest(value=value):
                with self.assertRaisesRegex(
                    ValueError,
                    "MODEL_REQUEST_TIMEOUT_SECONDS",
                ):
                    Settings.from_mapping(
                        {
                            **self.values,
                            "MODEL_REQUEST_TIMEOUT_SECONDS": value,
                        }
                    )

    def test_negative_transport_retries_fail_fast(self) -> None:
        with self.assertRaisesRegex(ValueError, "MODEL_TRANSPORT_RETRIES"):
            Settings.from_mapping(
                {
                    **self.values,
                    "MODEL_TRANSPORT_RETRIES": "-1",
                }
            )


if __name__ == "__main__":
    unittest.main()
