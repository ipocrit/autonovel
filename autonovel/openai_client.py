from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Protocol, Tuple


class OpenAIAPIError(RuntimeError):
    """Raised when the OpenAI API returns an error."""


class JSONModelClient(Protocol):
    def generate_json(
        self,
        *,
        model: str,
        instructions: str,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        max_output_tokens: int = 12000,
    ) -> Dict[str, Any]:
        ...


@dataclass
class _HTTPJSONClient:
    api_key: str
    base_url: str
    timeout_seconds: int = 180
    max_retries: int = 3
    max_parse_retries: int = 1

    def _post_json(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        encoded = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.base_url,
            data=encoded,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

        attempt = 0
        while True:
            attempt += 1
            try:
                with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                    return json.loads(response.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")
                if exc.code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                    time.sleep(min(2 ** (attempt - 1), 8))
                    continue
                raise OpenAIAPIError(
                    f"OpenAI API 请求失败，HTTP {exc.code}: {body}"
                ) from exc
            except urllib.error.URLError as exc:
                if attempt < self.max_retries:
                    time.sleep(min(2 ** (attempt - 1), 8))
                    continue
                raise OpenAIAPIError(f"OpenAI API 网络请求失败: {exc}") from exc


@dataclass
class ResponsesClient(_HTTPJSONClient):
    base_url: str = "https://api.openai.com/v1/responses"

    def generate_json(
        self,
        *,
        model: str,
        instructions: str,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        max_output_tokens: int = 12000,
    ) -> Dict[str, Any]:
        payload = {
            "model": model,
            "store": False,
            "instructions": instructions,
            "input": prompt,
            "max_output_tokens": max_output_tokens,
            "text": {
                "format": {
                    "type": "json_schema",
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                }
            },
        }
        return self._generate_json_with_parse_retry(payload, self._extract_output_text)

    def _generate_json_with_parse_retry(
        self,
        payload: Dict[str, Any],
        extract_text,
    ) -> Dict[str, Any]:
        last_error: Optional[OpenAIAPIError] = None
        for attempt in range(self.max_parse_retries + 1):
            response = self._post_json(payload)
            text = extract_text(response)
            try:
                return _parse_json_text(text)
            except OpenAIAPIError as exc:
                if "无法解析的 JSON" not in str(exc) or attempt >= self.max_parse_retries:
                    raise
                last_error = exc
                time.sleep(min(attempt + 1, 2))
        if last_error is not None:
            raise last_error
        raise OpenAIAPIError("模型没有返回可解析的 JSON。")

    @staticmethod
    def _extract_output_text(response: Dict[str, Any]) -> str:
        fragments = []
        for item in response.get("output", []):
            if item.get("type") != "message":
                continue
            for content in item.get("content", []):
                if content.get("type") == "output_text":
                    fragments.append(content.get("text", ""))
        text = "".join(fragments).strip()
        if not text:
            raise OpenAIAPIError("模型没有返回可读取的 output_text。")
        return text


@dataclass
class ChatCompletionsClient(_HTTPJSONClient):
    base_url: str = "https://api.openai.com/v1/chat/completions"

    def generate_json(
        self,
        *,
        model: str,
        instructions: str,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        max_output_tokens: int = 12000,
    ) -> Dict[str, Any]:
        payload = self._build_payload(
            model=model,
            instructions=instructions,
            prompt=prompt,
            schema_name=schema_name,
            schema=schema,
            max_output_tokens=max_output_tokens,
            include_response_format=True,
        )
        try:
            return self._generate_json_with_parse_retry(payload)
        except OpenAIAPIError as exc:
            # Some OpenAI-compatible providers reject response_format/json_schema.
            if "response_format" not in str(exc).lower() and "json_schema" not in str(exc).lower():
                raise
            fallback_payload = self._build_payload(
                model=model,
                instructions=instructions,
                prompt=prompt,
                schema_name=schema_name,
                schema=schema,
                max_output_tokens=max_output_tokens,
                include_response_format=False,
            )
            return self._generate_json_with_parse_retry(fallback_payload)

    def _generate_json_with_parse_retry(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        last_error: Optional[OpenAIAPIError] = None
        for attempt in range(self.max_parse_retries + 1):
            response = self._post_json(payload)
            try:
                text = self._extract_output_text(response)
                return _parse_json_text(text)
            except OpenAIAPIError as exc:
                retryable = (
                    "无法解析的 JSON" in str(exc)
                    or "没有返回可读取的 chat completion 文本" in str(exc)
                )
                if not retryable or attempt >= self.max_parse_retries:
                    raise
                last_error = exc
                time.sleep(min(attempt + 1, 2))
        if last_error is not None:
            raise last_error
        raise OpenAIAPIError("模型没有返回可解析的 JSON。")

    @staticmethod
    def _build_payload(
        *,
        model: str,
        instructions: str,
        prompt: str,
        schema_name: str,
        schema: Dict[str, Any],
        max_output_tokens: int,
        include_response_format: bool,
    ) -> Dict[str, Any]:
        schema_block = json.dumps(schema, ensure_ascii=False, indent=2)
        payload = {
            "model": model,
            "messages": [
                {
                    "role": "system",
                    "content": (
                        instructions
                        + "\n\n你必须严格输出一个合法 JSON 对象，不要输出 Markdown 代码块，不要输出任何额外解释。"
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"{prompt}\n\n"
                        f"输出 JSON 必须满足 schema 名称 `{schema_name}`，结构如下：\n{schema_block}"
                    ),
                },
            ],
            "max_tokens": max_output_tokens,
        }
        if include_response_format:
            payload["response_format"] = {
                "type": "json_schema",
                "json_schema": {
                    "name": schema_name,
                    "strict": True,
                    "schema": schema,
                },
            }
        return payload

    @staticmethod
    def _extract_output_text(response: Dict[str, Any]) -> str:
        try:
            choice = response["choices"][0]
        except (KeyError, IndexError, TypeError) as exc:
            raise OpenAIAPIError("模型没有返回可读取的 chat completion 文本。") from exc

        message = choice.get("message") if isinstance(choice, dict) else None
        fragments: List[str] = []

        for candidate in (
            message.get("content") if isinstance(message, dict) else None,
            message.get("output_text") if isinstance(message, dict) else None,
            choice.get("text") if isinstance(choice, dict) else None,
        ):
            fragments.extend(_collect_text_fragments(candidate))

        text = "".join(fragment for fragment in fragments if fragment).strip()

        text = _strip_markdown_fence(text)
        if not text:
            finish_reason = ""
            if isinstance(choice, dict) and choice.get("finish_reason"):
                finish_reason = f" finish_reason={choice.get('finish_reason')}。"
            raise OpenAIAPIError(f"模型没有返回可读取的 chat completion 文本。{finish_reason}".strip())
        return text


def _collect_text_fragments(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else []
    if isinstance(value, list):
        fragments: List[str] = []
        for item in value:
            fragments.extend(_collect_text_fragments(item))
        return fragments
    if isinstance(value, dict):
        fragments: List[str] = []
        item_type = str(value.get("type", "")).strip()
        if item_type in {"text", "output_text"}:
            text_value = value.get("text")
            if isinstance(text_value, dict):
                fragments.extend(_collect_text_fragments(text_value.get("value")))
            else:
                fragments.extend(_collect_text_fragments(text_value))
        elif "text" in value:
            fragments.extend(_collect_text_fragments(value.get("text")))

        if "content" in value:
            fragments.extend(_collect_text_fragments(value.get("content")))
        if "output_text" in value:
            fragments.extend(_collect_text_fragments(value.get("output_text")))
        if "value" in value and item_type not in {"input_image", "image_url"}:
            fragments.extend(_collect_text_fragments(value.get("value")))
        return fragments
    return []


def _strip_markdown_fence(text: str) -> str:
    fence_match = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", text, flags=re.DOTALL)
    if fence_match:
        return fence_match.group(1).strip()
    return text.strip()


def _extract_first_json_object(text: str) -> Optional[str]:
    start = text.find("{")
    if start == -1:
        return None

    depth = 0
    in_string = False
    escape = False

    for index in range(start, len(text)):
        char = text[index]

        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue

        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]

    return None


@dataclass
class _JSONRepairContext:
    kind: str
    state: str


def _tokenize_json_like(text: str) -> List[Tuple[str, str]]:
    tokens: List[Tuple[str, str]] = []
    index = 0

    while index < len(text):
        char = text[index]

        if char.isspace():
            start = index
            while index < len(text) and text[index].isspace():
                index += 1
            tokens.append(("ws", text[start:index]))
            continue

        if char == '"':
            start = index
            index += 1
            escape = False
            while index < len(text):
                current = text[index]
                if escape:
                    escape = False
                elif current == "\\":
                    escape = True
                elif current == '"':
                    index += 1
                    break
                index += 1
            tokens.append(("string", text[start:index]))
            continue

        if char in "{}[]:,":
            tokens.append((char, char))
            index += 1
            continue

        start = index
        while index < len(text) and not text[index].isspace() and text[index] not in '{}[]:,':
            index += 1
        tokens.append(("literal", text[start:index]))

    return tokens


def _strip_trailing_comma(fragments: List[str]) -> None:
    for index in range(len(fragments) - 1, -1, -1):
        if fragments[index].strip() == "":
            continue
        if fragments[index] == ",":
            fragments.pop(index)
        break


def _normalize_string_token(token_text: str) -> str:
    if len(token_text) < 2 or token_text[0] != '"' or token_text[-1] != '"':
        return token_text

    body = token_text[1:-1]
    normalized: List[str] = ['"']
    escape = False
    for char in body:
        if escape:
            normalized.append(char)
            escape = False
            continue
        if char == "\\":
            normalized.append(char)
            escape = True
            continue
        if char == "\n":
            normalized.append("\\n")
            continue
        if char == "\r":
            normalized.append("\\r")
            continue
        if char == "\t":
            normalized.append("\\t")
            continue
        normalized.append(char)
    normalized.append('"')
    return "".join(normalized)


def _repair_json_text(text: str) -> str:
    fragments: List[str] = []
    stack: List[_JSONRepairContext] = []

    for token_type, token_text in _tokenize_json_like(text):
        if token_type == "ws":
            fragments.append(token_text)
            continue

        context = stack[-1] if stack else None
        if context and context.state == "comma_or_end":
            if context.kind == "object" and token_type not in {",", "}"}:
                fragments.append(",")
                context.state = "expect_key_or_end"
            elif context.kind == "array" and token_type not in {",", "]"}:
                fragments.append(",")
                context.state = "expect_value_or_end"

        context = stack[-1] if stack else None
        if context and context.kind == "object" and context.state == "expect_key_or_end" and token_type == "}":
            _strip_trailing_comma(fragments)
        if context and context.kind == "array" and context.state == "expect_value_or_end" and token_type == "]":
            _strip_trailing_comma(fragments)

        if token_type == "string":
            token_text = _normalize_string_token(token_text)
        fragments.append(token_text)

        context = stack[-1] if stack else None

        if token_type == "{":
            if context and context.state in {"expect_value", "expect_value_or_end"}:
                context.state = "comma_or_end"
            stack.append(_JSONRepairContext(kind="object", state="expect_key_or_end"))
            continue

        if token_type == "[":
            if context and context.state in {"expect_value", "expect_value_or_end"}:
                context.state = "comma_or_end"
            stack.append(_JSONRepairContext(kind="array", state="expect_value_or_end"))
            continue

        if token_type == "}":
            if stack and stack[-1].kind == "object":
                stack.pop()
            continue

        if token_type == "]":
            if stack and stack[-1].kind == "array":
                stack.pop()
            continue

        context = stack[-1] if stack else None
        if not context:
            continue

        if context.kind == "object":
            if context.state == "expect_key_or_end":
                if token_type == "string":
                    context.state = "expect_colon"
            elif context.state == "expect_colon":
                if token_type == ":":
                    context.state = "expect_value"
            elif context.state == "expect_value":
                if token_type in {"string", "literal"}:
                    context.state = "comma_or_end"
            elif context.state == "comma_or_end":
                if token_type == ",":
                    context.state = "expect_key_or_end"
        elif context.kind == "array":
            if context.state == "expect_value_or_end":
                if token_type in {"string", "literal"}:
                    context.state = "comma_or_end"
            elif context.state == "comma_or_end":
                if token_type == ",":
                    context.state = "expect_value_or_end"

    return "".join(fragments)


def _parse_json_text(text: str) -> Dict[str, Any]:
    cleaned = _strip_markdown_fence(text)
    candidates = [cleaned]

    extracted = _extract_first_json_object(cleaned)
    if extracted and extracted != cleaned:
        candidates.append(extracted)

    repaired_candidates: List[str] = []
    for candidate in list(candidates):
        repaired = _repair_json_text(candidate)
        if repaired != candidate:
            repaired_candidates.append(repaired)
    candidates.extend(repaired_candidates)

    last_error: Optional[json.JSONDecodeError] = None
    seen: set[str] = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        try:
            return json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc

    snippet = cleaned[:240].replace("\n", "\\n")
    raise OpenAIAPIError(f"模型返回了无法解析的 JSON。原始片段: {snippet}") from last_error


def _normalize_base_url(base_url: str, wire_api: str) -> str:
    cleaned = base_url.rstrip("/")
    if wire_api == "responses":
        if cleaned.endswith("/responses"):
            return cleaned
        if cleaned.endswith("/v1"):
            return cleaned + "/responses"
        return cleaned
    if wire_api == "chat":
        if cleaned.endswith("/chat/completions"):
            return cleaned
        if cleaned.endswith("/v1"):
            return cleaned + "/chat/completions"
        return cleaned
    raise OpenAIAPIError(f"不支持的 OPENAI_WIRE_API: {wire_api}")


def build_client_from_env(env: Optional[Dict[str, str]] = None) -> JSONModelClient:
    import os

    source = env or os.environ
    api_key = source.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise OpenAIAPIError("缺少 OPENAI_API_KEY，无法调用 OpenAI API。")

    wire_api = source.get("OPENAI_WIRE_API", "responses").strip().lower() or "responses"
    configured_base_url = source.get("OPENAI_BASE_URL", "").strip()

    if wire_api == "responses":
        base_url = _normalize_base_url(
            configured_base_url or "https://api.openai.com/v1",
            wire_api,
        )
        return ResponsesClient(api_key=api_key, base_url=base_url)

    if wire_api in {"chat", "chat_completions", "openai_compatible"}:
        base_url = _normalize_base_url(
            configured_base_url or "https://api.openai.com/v1",
            "chat",
        )
        return ChatCompletionsClient(api_key=api_key, base_url=base_url)

    raise OpenAIAPIError(f"不支持的 OPENAI_WIRE_API: {wire_api}")
