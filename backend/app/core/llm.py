# app/core/llm.py
"""Claude on Amazon Bedrock behind the small slice of the OpenAI chat API this codebase uses.

Call sites keep `client.chat.completions.create(...)` and `response.choices[0].message.content`;
this adapter translates system prompts, base64 images and JSON mode. Credentials come from the AWS
default chain (the EC2 instance role in production), so no API key is stored.
"""
import logging
import os
import re
from types import SimpleNamespace
from typing import Any, Dict, List

import anthropic

MODEL = os.environ.get("CUBITS_MODEL", "us.anthropic.claude-haiku-4-5-20251001-v1:0")
REGION = os.environ.get("CUBITS_AWS_REGION", "us-east-1")
JSON_INSTRUCTION = "Respond with a single valid JSON object only: no prose, no markdown code fences."

log = logging.getLogger("cubits.llm")
_client = None


def llm_credential() -> str:
    """Legacy call sites gate features on an API key. Bedrock uses the AWS credential chain, so return a marker."""
    return "aws-bedrock"


def _bedrock():
    global _client
    if _client is None:
        _client = anthropic.AnthropicBedrock(aws_region=REGION)
    return _client


def _convert_part(part: Dict[str, Any]) -> Dict[str, Any]:
    if part.get("type") == "image_url":
        match = re.match(r"data:([^;]+);base64,(.*)", part["image_url"]["url"], re.S)
        if not match:
            raise ValueError("Only base64 data URLs are supported for images.")
        media_type = match.group(1) if match.group(1) in ("image/png", "image/jpeg", "image/gif", "image/webp") else "image/png"
        return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": match.group(2)}}
    return {"type": "text", "text": part.get("text", "")}


def _extract_json(text: str) -> str:
    """Strip code fences or stray prose so json.loads works on the result."""
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fenced:
        text = fenced.group(1)
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text.strip()


class _Completions:
    def create(self, messages: List[Dict[str, Any]], model: str = None, response_format: Dict = None,
               max_tokens: int = 2000, temperature: float = None, **_ignored):
        system_parts, converted = [], []
        for message in messages:
            if message["role"] == "system":
                system_parts.append(message["content"])
                continue
            content = message["content"]
            if isinstance(content, list):
                content = [_convert_part(p) for p in content]
            converted.append({"role": message["role"], "content": content})

        wants_json = (response_format or {}).get("type") == "json_object"
        if wants_json:
            system_parts.append(JSON_INSTRUCTION)

        kwargs = {"model": MODEL, "max_tokens": max_tokens or 2000, "messages": converted}
        if system_parts:
            kwargs["system"] = "\n\n".join(system_parts)
        if temperature is not None:
            kwargs["temperature"] = min(max(temperature, 0.0), 1.0)

        response = _bedrock().messages.create(**kwargs)
        log.info("bedrock %s: %s in / %s out tokens", MODEL, response.usage.input_tokens, response.usage.output_tokens)
        text = "".join(block.text for block in response.content if block.type == "text")
        if wants_json:
            text = _extract_json(text)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=text))])


class ChatClient:
    """Drop-in for `OpenAI(api_key=...)` within this codebase."""

    def __init__(self, api_key: str = None):
        self.chat = SimpleNamespace(completions=_Completions())
