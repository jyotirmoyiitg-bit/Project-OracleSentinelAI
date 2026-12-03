"""Phase 35: the CPU model served by llama.cpp's llama-server on 127.0.0.1 (OpenAI-compatible API).

It reports itself as "local": nothing leaves the computer, so agents and the copilot may give it evidence, as
they do Ollama. It is "ready" only while the runtime answers /health, so callers fall back to code answers when
the program is stopped, still loading, or not allowed.
"""

from __future__ import annotations

import json

import httpx

from sentinel.ai.cpu_runtime import RUNTIME
from sentinel.ai.providers.common import client_timeout, reject_native_tools
from sentinel.ai.types import ModelReply, ProviderError
from sentinel.config.settings import Settings


class CpuChatProvider:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None) -> None:
        self.name = "local"
        self.model = settings.code_llm_model_file.removesuffix(".gguf") + " (CPU)"
        self.api_base = RUNTIME.base_url(settings)
        self.timeout_seconds = settings.code_llm_agent_seconds
        self.max_output_tokens = settings.ai_local_max_output_tokens or settings.ai_max_output_tokens
        self._client = client

    @property
    def ready(self) -> bool:
        return self._client is not None or RUNTIME.ready("chat")

    async def generate(
        self,
        messages: list[dict[str, str]],
        *,
        tools: list[dict[str, object]] | None,
        structured_schema: dict[str, object] | None,
        correlation_id: str,
    ) -> ModelReply:
        del correlation_id
        reject_native_tools(tools)
        if not self.ready:
            raise ProviderError("cpu_model_not_running")
        response_format: dict[str, object] = {"type": "json_object"}
        if structured_schema:
            # llama-server constrains the reply to this JSON schema (its json_object extension).
            response_format["schema"] = structured_schema
        payload = {
            "messages": messages,
            "max_tokens": self.max_output_tokens,
            "temperature": 0.2,
            "stream": False,
            "response_format": response_format,
        }
        body = await self._post("/v1/chat/completions", payload)
        choices = body.get("choices")
        content = None
        if isinstance(choices, list) and choices and isinstance(choices[0], dict):
            message = choices[0].get("message")
            content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ProviderError("empty_model_response")
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        return ModelReply(
            content=content,
            prompt_tokens=_count(usage.get("prompt_tokens") if isinstance(usage, dict) else 0),
            completion_tokens=_count(usage.get("completion_tokens") if isinstance(usage, dict) else 0),
            provider=self.name,
            model=self.model,
        )

    async def health(self) -> dict[str, str]:
        return {"status": "reachable" if self.ready else "not_running"}

    async def _post(self, path: str, payload: dict[str, object]) -> dict[str, object]:
        try:
            if self._client is not None:
                response = await self._client.post(f"{self.api_base}{path}", json=payload)
            else:
                async with httpx.AsyncClient(
                    timeout=client_timeout(self.timeout_seconds), trust_env=False, follow_redirects=False,
                ) as client:
                    response = await client.post(f"{self.api_base}{path}", json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError("cpu_model_unreachable") from exc
        if response.status_code >= 400:
            raise ProviderError("cpu_model_rejected")
        try:
            body = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderError("invalid_model_response") from exc
        if not isinstance(body, dict):
            raise ProviderError("invalid_model_response")
        return body


def _count(value: object) -> int:
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0
