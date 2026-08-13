"""OpenAIProvider 对 SDK 响应的领域转换测试。"""

import unittest
from types import SimpleNamespace

import httpx
from openai import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    InternalServerError,
    RateLimitError,
)

from app.providers.errors import ModelProviderError
from app.providers.openai_provider import OpenAIProvider
from app.schemas.streaming import ModelStreamEvent
from app.schemas.tool import ToolDefinition


class FakeCompletions:
    def __init__(self, response: object | list[object]) -> None:
        responses = response if isinstance(response, list) else [response]
        self._responses = iter(responses)
        self.request: dict | None = None
        self.call_count = 0

    def create(self, **kwargs: object) -> object:
        self.request = kwargs
        self.call_count += 1
        result = next(self._responses)
        if isinstance(result, Exception):
            raise result
        return result


class FakeClient:
    def __init__(self, response: object) -> None:
        self.completions = FakeCompletions(response)
        self.chat = SimpleNamespace(completions=self.completions)
        self.closed = False

    def close(self) -> None:
        self.closed = True


class FakeStream:
    """模拟 SDK 流对象，并记录 Provider 是否主动释放连接。"""

    def __init__(self, chunks: list[object]) -> None:
        self._chunks = chunks
        self.closed = False

    def __iter__(self):
        for chunk in self._chunks:
            if isinstance(chunk, Exception):
                raise chunk
            yield chunk

    def close(self) -> None:
        self.closed = True


class OpenAIProviderTestCase(unittest.TestCase):
    def test_close_releases_sdk_client(self) -> None:
        client = FakeClient(SimpleNamespace(choices=[]))
        provider = OpenAIProvider(model_name="test-model", client=client)

        provider.close()

        self.assertTrue(client.closed)

    def test_missing_choices_is_reported_as_provider_error(self) -> None:
        empty = SimpleNamespace(choices=None)
        client = FakeClient([empty, empty])
        provider = OpenAIProvider(
            model_name="test-model",
            client=client,
            empty_response_retries=1,
        )

        with self.assertRaises(ModelProviderError) as context:
            provider.chat([{"role": "user", "content": "你好"}])

        self.assertEqual(context.exception.code, "model_response_invalid")
        self.assertEqual(client.completions.call_count, 2)

    def test_sdk_errors_are_translated_to_stable_domain_codes(self) -> None:
        request = httpx.Request(
            "POST",
            "https://example.invalid/v1/chat/completions",
        )

        cases = [
            (APITimeoutError(request), "model_timeout"),
            (APIConnectionError(request=request), "model_unavailable"),
            (
                RateLimitError(
                    "provider secret: rate limited",
                    response=httpx.Response(429, request=request),
                    body=None,
                ),
                "model_rate_limited",
            ),
            (
                InternalServerError(
                    "provider secret: crashed",
                    response=httpx.Response(500, request=request),
                    body=None,
                ),
                "model_unavailable",
            ),
            (
                AuthenticationError(
                    "provider secret: invalid key",
                    response=httpx.Response(401, request=request),
                    body=None,
                ),
                "model_authentication_failed",
            ),
            (
                BadRequestError(
                    "provider secret: invalid request",
                    response=httpx.Response(400, request=request),
                    body=None,
                ),
                "model_request_rejected",
            ),
        ]

        for sdk_error, expected_code in cases:
            with self.subTest(expected_code=expected_code):
                provider = OpenAIProvider(
                    model_name="test-model",
                    client=FakeClient(sdk_error),
                )

                with self.assertRaises(ModelProviderError) as context:
                    provider.chat([{"role": "user", "content": "你好"}])

                self.assertEqual(context.exception.code, expected_code)
                self.assertNotIn("provider secret", str(context.exception))

    def test_empty_response_is_retried_before_succeeding(self) -> None:
        empty = SimpleNamespace(choices=None)
        message = SimpleNamespace(content="重试成功", tool_calls=None)
        valid = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        client = FakeClient([empty, valid])
        provider = OpenAIProvider(
            model_name="test-model",
            client=client,
            empty_response_retries=1,
        )

        result = provider.chat([{"role": "user", "content": "你好"}])

        self.assertEqual(result.content, "重试成功")
        self.assertEqual(client.completions.call_count, 2)

    def test_text_response_is_converted(self) -> None:
        message = SimpleNamespace(content="普通回答", tool_calls=None)
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=message)],
            usage=SimpleNamespace(
                prompt_tokens=12,
                completion_tokens=5,
                total_tokens=17,
            ),
        )
        client = FakeClient(response)
        provider = OpenAIProvider(model_name="test-model", client=client)

        result = provider.chat([{"role": "user", "content": "你好"}])

        self.assertEqual(result.content, "普通回答")
        self.assertFalse(result.requests_tools)
        self.assertEqual(result.usage.prompt_tokens, 12)
        self.assertEqual(result.usage.completion_tokens, 5)
        self.assertEqual(result.usage.total_tokens, 17)
        self.assertNotIn("tools", client.completions.request)

    def test_missing_usage_is_normalized_to_zero(self) -> None:
        message = SimpleNamespace(content="没有用量字段", tool_calls=None)
        response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        provider = OpenAIProvider(
            model_name="test-model",
            client=FakeClient(response),
        )

        result = provider.chat([{"role": "user", "content": "你好"}])

        self.assertEqual(result.usage.prompt_tokens, 0)
        self.assertEqual(result.usage.completion_tokens, 0)
        self.assertEqual(result.usage.total_tokens, 0)

    def test_tool_calls_and_definitions_are_converted(self) -> None:
        sdk_tool_call = SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(
                name="get_current_time",
                arguments='{"timezone":"Asia/Tokyo"}',
            ),
        )
        message = SimpleNamespace(content=None, tool_calls=[sdk_tool_call])
        response = SimpleNamespace(choices=[SimpleNamespace(message=message)])
        client = FakeClient(response)
        provider = OpenAIProvider(model_name="test-model", client=client)
        tools: list[ToolDefinition] = [
            {
                "type": "function",
                "function": {
                    "name": "get_current_time",
                    "description": "获取时间",
                    "parameters": {"type": "object"},
                },
            }
        ]

        result = provider.chat(
            [{"role": "user", "content": "东京几点？"}],
            tools=tools,
        )

        self.assertTrue(result.requests_tools)
        self.assertEqual(result.tool_calls[0].id, "call-1")
        self.assertEqual(result.tool_calls[0].name, "get_current_time")
        self.assertEqual(client.completions.request["tools"], tools)

    def test_stream_chunks_are_converted_and_connection_is_closed(self) -> None:
        content_chunk = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content="你好", tool_calls=None)
                )
            ],
            usage=None,
        )
        usage_chunk = SimpleNamespace(
            choices=[],
            usage=SimpleNamespace(
                prompt_tokens=8,
                completion_tokens=2,
                total_tokens=10,
            ),
        )
        stream = FakeStream([content_chunk, usage_chunk])
        client = FakeClient(stream)
        provider = OpenAIProvider(model_name="test-model", client=client)

        events = list(
            provider.stream_chat([{"role": "user", "content": "你好"}])
        )

        self.assertEqual(events[0], ModelStreamEvent(content_delta="你好"))
        self.assertEqual(events[1].usage.total_tokens, 10)
        self.assertTrue(client.completions.request["stream"])
        self.assertEqual(
            client.completions.request["stream_options"],
            {"include_usage": True},
        )
        self.assertTrue(stream.closed)

    def test_stream_tool_call_fragments_are_converted(self) -> None:
        sdk_tool_delta = SimpleNamespace(
            index=0,
            id="call-1",
            function=SimpleNamespace(name="echo", arguments='{"text":'),
        )
        chunk = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(
                        content=None,
                        tool_calls=[sdk_tool_delta],
                    )
                )
            ],
            usage=None,
        )
        provider = OpenAIProvider(
            model_name="test-model",
            client=FakeClient(FakeStream([chunk])),
        )

        events = list(
            provider.stream_chat([{"role": "user", "content": "调用工具"}])
        )

        delta = events[0].tool_call_delta
        self.assertEqual(delta.index, 0)
        self.assertEqual(delta.id, "call-1")
        self.assertEqual(delta.name, "echo")
        self.assertEqual(delta.arguments, '{"text":')

    def test_closing_event_iterator_releases_upstream_stream(self) -> None:
        chunks = [
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(content="第一段", tool_calls=None)
                    )
                ],
                usage=None,
            ),
            SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        delta=SimpleNamespace(content="第二段", tool_calls=None)
                    )
                ],
                usage=None,
            ),
        ]
        stream = FakeStream(chunks)
        events = OpenAIProvider(
            model_name="test-model",
            client=FakeClient(stream)
        ).stream_chat([{"role": "user", "content": "你好"}])

        self.assertEqual(next(events).content_delta, "第一段")
        events.close()

        self.assertTrue(stream.closed)

    def test_stream_creation_error_is_translated(self) -> None:
        request = httpx.Request(
            "POST",
            "https://example.invalid/v1/chat/completions",
        )
        provider = OpenAIProvider(
            model_name="test-model",
            client=FakeClient(APITimeoutError(request)),
        )

        with self.assertRaises(ModelProviderError) as context:
            list(provider.stream_chat([{"role": "user", "content": "你好"}]))

        self.assertEqual(context.exception.code, "model_timeout")

    def test_stream_consumption_error_is_translated_and_closed(self) -> None:
        request = httpx.Request(
            "POST",
            "https://example.invalid/v1/chat/completions",
        )
        first_chunk = SimpleNamespace(
            choices=[
                SimpleNamespace(
                    delta=SimpleNamespace(content="部分", tool_calls=None)
                )
            ],
            usage=None,
        )
        stream = FakeStream([first_chunk, APIConnectionError(request=request)])
        provider = OpenAIProvider(
            model_name="test-model",
            client=FakeClient(stream),
        )

        events = provider.stream_chat([{"role": "user", "content": "你好"}])
        self.assertEqual(next(events).content_delta, "部分")
        with self.assertRaises(ModelProviderError) as context:
            next(events)

        self.assertEqual(context.exception.code, "model_unavailable")
        self.assertTrue(stream.closed)

    def test_invalid_resilience_configuration_is_rejected(self) -> None:
        client = FakeClient(SimpleNamespace(choices=[]))

        with self.assertRaisesRegex(ValueError, "request_timeout_seconds"):
            OpenAIProvider(
                model_name="test-model",
                client=client,
                request_timeout_seconds=0,
            )
        with self.assertRaisesRegex(ValueError, "transport_retries"):
            OpenAIProvider(
                model_name="test-model",
                client=client,
                transport_retries=-1,
            )


if __name__ == "__main__":
    unittest.main()
