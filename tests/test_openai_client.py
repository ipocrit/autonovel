import unittest

from autonovel.openai_client import (
    ChatCompletionsClient,
    OpenAIAPIError,
    ResponsesClient,
    _parse_json_text,
    _normalize_base_url,
    build_client_from_env,
)


class ResponsesClientTests(unittest.TestCase):
    def test_extract_output_text_reads_message_content(self) -> None:
        response = {
            "output": [
                {
                    "type": "message",
                    "content": [
                        {"type": "output_text", "text": '{"ok": true}'},
                    ],
                }
            ]
        }
        self.assertEqual(ResponsesClient._extract_output_text(response), '{"ok": true}')

    def test_extract_output_text_raises_on_missing_text(self) -> None:
        with self.assertRaises(OpenAIAPIError):
            ResponsesClient._extract_output_text({"output": []})


class ChatCompletionsClientTests(unittest.TestCase):
    def test_extract_output_text_reads_string_content(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "content": '{"ok": true}',
                    }
                }
            ]
        }
        self.assertEqual(ChatCompletionsClient._extract_output_text(response), '{"ok": true}')

    def test_extract_output_text_strips_markdown_fence(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "content": "```json\n{\"ok\": true}\n```",
                    }
                }
            ]
        }
        self.assertEqual(ChatCompletionsClient._extract_output_text(response), '{"ok": true}')

    def test_extract_output_text_reads_nested_text_value(self) -> None:
        response = {
            "choices": [
                {
                    "message": {
                        "content": [
                            {
                                "type": "text",
                                "text": {
                                    "value": '{"ok": true}',
                                },
                            }
                        ],
                    }
                }
            ]
        }
        self.assertEqual(ChatCompletionsClient._extract_output_text(response), '{"ok": true}')

    def test_generate_json_retries_on_missing_text(self) -> None:
        class StubChatClient(ChatCompletionsClient):
            def __init__(self) -> None:
                super().__init__(api_key="sk-test", base_url="https://example.com")
                self.calls = 0

            def _post_json(self, payload):
                self.calls += 1
                if self.calls == 1:
                    return {
                        "choices": [
                            {
                                "finish_reason": "stop",
                                "message": {
                                    "content": None,
                                },
                            }
                        ]
                    }
                return {"choices": [{"message": {"content": '{"ok": true}'}}]}

        client = StubChatClient()
        payload = client.generate_json(
            model="mimo-v2-pro",
            instructions="test",
            prompt="test",
            schema_name="probe",
            schema={
                "type": "object",
                "properties": {"ok": {"type": "boolean"}},
                "required": ["ok"],
            },
            max_output_tokens=120,
        )

        self.assertEqual(client.calls, 2)
        self.assertEqual(payload, {"ok": True})

    def test_build_payload_uses_response_format_json_schema(self) -> None:
        payload = ChatCompletionsClient._build_payload(
            model="mimo-v2-pro",
            instructions="test",
            prompt="test",
            schema_name="probe",
            schema={
                "type": "object",
                "properties": {"ok": {"type": "string"}},
                "required": ["ok"],
            },
            max_output_tokens=120,
            include_response_format=True,
        )
        self.assertEqual(payload["response_format"]["type"], "json_schema")
        self.assertEqual(payload["response_format"]["json_schema"]["name"], "probe")

    def test_generate_json_retries_on_parse_failure(self) -> None:
        class StubChatClient(ChatCompletionsClient):
            def __init__(self) -> None:
                super().__init__(api_key="sk-test", base_url="https://example.com")
                self.calls = 0

            def _post_json(self, payload):
                self.calls += 1
                if self.calls == 1:
                    return {"choices": [{"message": {"content": '{"ok": "first"'}}]}
                return {"choices": [{"message": {"content": '{"ok": "second", "retry": true}'}}]}

        client = StubChatClient()
        payload = client.generate_json(
            model="mimo-v2-pro",
            instructions="test",
            prompt="test",
            schema_name="probe",
            schema={
                "type": "object",
                "properties": {"ok": {"type": "string"}, "retry": {"type": "boolean"}},
                "required": ["ok", "retry"],
            },
            max_output_tokens=120,
        )

        self.assertEqual(client.calls, 2)
        self.assertEqual(payload["ok"], "second")


class JSONParseTests(unittest.TestCase):
    def test_parse_json_text_accepts_plain_json(self) -> None:
        self.assertEqual(_parse_json_text('{"ok": true}'), {"ok": True})

    def test_parse_json_text_extracts_object_from_extra_text(self) -> None:
        self.assertEqual(
            _parse_json_text('好的，结果如下：\n{"ok": true}\n祝你顺利'),
            {"ok": True},
        )

    def test_parse_json_text_repairs_missing_commas(self) -> None:
        broken = """{
 "title": "古卷预言：她每窥天机，便失一寸心"
 "one_liner": "能预知未来三日的她，每次使用古卷都会遗忘至亲，而预言画面，可能出自幕后执笔人的恶意篡改。"
 "selling_points": [
 "强设定：预知未来三日，代价是随机失去珍贵记忆。"
 "智商在线：女主借残缺预知信息步步为营。"
 ]
}"""
        self.assertEqual(
            _parse_json_text(broken),
            {
                "title": "古卷预言：她每窥天机，便失一寸心",
                "one_liner": "能预知未来三日的她，每次使用古卷都会遗忘至亲，而预言画面，可能出自幕后执笔人的恶意篡改。",
                "selling_points": [
                    "强设定：预知未来三日，代价是随机失去珍贵记忆。",
                    "智商在线：女主借残缺预知信息步步为营。",
                ],
            },
        )

    def test_parse_json_text_repairs_raw_newlines_in_strings(self) -> None:
        broken = '{"summary": "第一行\n第二行", "ok": true}'
        self.assertEqual(
            _parse_json_text(broken),
            {"summary": "第一行\n第二行", "ok": True},
        )


class BuildClientTests(unittest.TestCase):
    def test_build_client_defaults_to_responses(self) -> None:
        client = build_client_from_env({"OPENAI_API_KEY": "sk-test"})
        self.assertIsInstance(client, ResponsesClient)
        self.assertEqual(client.base_url, "https://api.openai.com/v1/responses")

    def test_build_client_supports_chat_wire_api(self) -> None:
        client = build_client_from_env(
            {
                "OPENAI_API_KEY": "sk-test",
                "OPENAI_WIRE_API": "chat",
                "OPENAI_BASE_URL": "https://api.xiaomimimo.com/v1",
            }
        )
        self.assertIsInstance(client, ChatCompletionsClient)
        self.assertEqual(client.base_url, "https://api.xiaomimimo.com/v1/chat/completions")

    def test_normalize_base_url_accepts_full_endpoint(self) -> None:
        self.assertEqual(
            _normalize_base_url("https://api.xiaomimimo.com/v1/chat/completions", "chat"),
            "https://api.xiaomimimo.com/v1/chat/completions",
        )


if __name__ == "__main__":
    unittest.main()
