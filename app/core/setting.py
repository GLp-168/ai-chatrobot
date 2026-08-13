"""把外部环境转换成应用内部可验证的不可变配置。"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from app.prompts.templates import DEFAULT_SYSTEM_PROMPT


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def _required_text(values: Mapping[str, str], name: str) -> str:
    """读取必填文本，避免把配置错误拖到第一次模型调用才暴露。"""
    value = (values.get(name) or "").strip()
    if not value:
        raise ValueError(f"环境变量 {name} 不能为空")
    return value


def _positive_int(
    values: Mapping[str, str],
    name: str,
    default: int,
) -> int:
    """读取正整数，并保留具体变量名帮助定位部署配置。"""
    raw_value = values.get(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"环境变量 {name} 必须是整数，当前值为 {raw_value!r}"
        ) from exc
    if value < 1:
        raise ValueError(f"环境变量 {name} 必须大于 0，当前值为 {value}")
    return value


def _non_negative_int(
    values: Mapping[str, str],
    name: str,
    default: int,
) -> int:
    raw_value = values.get(name, str(default))
    try:
        value = int(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"环境变量 {name} 必须是整数，当前值为 {raw_value!r}"
        ) from exc
    if value < 0:
        raise ValueError(f"环境变量 {name} 不能小于 0，当前值为 {value}")
    return value


def _boolean(
    values: Mapping[str, str],
    name: str,
    default: bool,
) -> bool:
    raw_value = values.get(name, str(default)).strip().lower()
    if raw_value in {"1", "true", "yes", "on"}:
        return True
    if raw_value in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"环境变量 {name} 必须是 true/false，当前值为 {raw_value!r}")


def _positive_float(
    values: Mapping[str, str],
    name: str,
    default: float,
) -> float:
    """读取正浮点数，供秒级网络超时等配置使用。"""
    raw_value = values.get(name, str(default))
    try:
        value = float(raw_value)
    except ValueError as exc:
        raise ValueError(
            f"环境变量 {name} 必须是数字，当前值为 {raw_value!r}"
        ) from exc
    if value <= 0:
        raise ValueError(f"环境变量 {name} 必须大于 0，当前值为 {value}")
    return value


def _project_path(
    values: Mapping[str, str],
    name: str,
    default: Path,
    project_root: Path,
) -> Path:
    """把相对部署路径稳定地解析到项目根目录，而不是当前终端目录。"""
    configured = Path(values.get(name) or default).expanduser()
    if not configured.is_absolute():
        configured = project_root / configured
    return configured.resolve()


@dataclass(frozen=True, slots=True)
class Settings:
    """启动配置快照。

    业务对象只接收这个已经验证过的值对象，不直接读取 ``os.environ``。这样同一
    进程中的测试可以构造不同配置，运行期间的环境变量变化也不会悄悄改变行为。
    """

    openai_api_key: str = field(repr=False)
    openai_base_url: str | None
    model_name: str
    model_empty_response_retries: int
    model_request_timeout_seconds: float
    model_transport_retries: int
    stream_include_usage: bool
    database_path: Path
    log_level: str
    system_prompt: str
    max_history_messages: int
    max_tool_rounds: int
    knowledge_dir: Path
    knowledge_chunk_size: int
    knowledge_chunk_overlap: int
    knowledge_top_k: int
    knowledge_max_top_k: int
    knowledge_max_query_characters: int

    @classmethod
    def from_mapping(
        cls,
        values: Mapping[str, str],
        *,
        project_root: Path = PROJECT_ROOT,
    ) -> "Settings":
        """从显式键值集合构造配置；该入口不读取或修改进程环境。"""
        log_level = values.get("LOG_LEVEL", "INFO").upper()
        if log_level not in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}:
            raise ValueError(
                f"环境变量 LOG_LEVEL 不是有效日志级别: {log_level!r}"
            )

        chunk_size = _positive_int(values, "KNOWLEDGE_CHUNK_SIZE", 800)
        chunk_overlap = _non_negative_int(
            values,
            "KNOWLEDGE_CHUNK_OVERLAP",
            80,
        )
        if chunk_overlap >= chunk_size:
            raise ValueError("KNOWLEDGE_CHUNK_OVERLAP 必须小于 KNOWLEDGE_CHUNK_SIZE")

        top_k = _positive_int(values, "KNOWLEDGE_TOP_K", 3)
        max_top_k = _positive_int(values, "KNOWLEDGE_MAX_TOP_K", 5)
        if top_k > max_top_k:
            raise ValueError("KNOWLEDGE_TOP_K 不能大于 KNOWLEDGE_MAX_TOP_K")

        return cls(
            openai_api_key=_required_text(values, "OPENAI_API_KEY"),
            openai_base_url=(values.get("OPENAI_BASE_URL") or None),
            model_name=_required_text(values, "MODEL_NAME"),
            model_empty_response_retries=_non_negative_int(
                values,
                "MODEL_EMPTY_RESPONSE_RETRIES",
                1,
            ),
            model_request_timeout_seconds=_positive_float(
                values,
                "MODEL_REQUEST_TIMEOUT_SECONDS",
                30.0,
            ),
            model_transport_retries=_non_negative_int(
                values,
                "MODEL_TRANSPORT_RETRIES",
                2,
            ),
            stream_include_usage=_boolean(values, "STREAM_INCLUDE_USAGE", True),
            database_path=_project_path(
                values,
                "DATABASE_PATH",
                Path("data/chatbot.db"),
                project_root,
            ),
            log_level=log_level,
            system_prompt=values.get("SYSTEM_PROMPT") or DEFAULT_SYSTEM_PROMPT,
            max_history_messages=_positive_int(
                values,
                "MAX_HISTORY_MESSAGES",
                21,
            ),
            max_tool_rounds=_positive_int(values, "MAX_TOOL_ROUNDS", 3),
            knowledge_dir=_project_path(
                values,
                "KNOWLEDGE_DIR",
                Path("knowledge"),
                project_root,
            ),
            knowledge_chunk_size=chunk_size,
            knowledge_chunk_overlap=chunk_overlap,
            knowledge_top_k=top_k,
            knowledge_max_top_k=max_top_k,
            knowledge_max_query_characters=_positive_int(
                values,
                "KNOWLEDGE_MAX_QUERY_CHARACTERS",
                500,
            ),
        )


def load_settings() -> Settings:
    """在应用启动边界加载一次 ``.env``，随后返回稳定配置快照。"""
    load_dotenv(override=True)
    return Settings.from_mapping(os.environ)
