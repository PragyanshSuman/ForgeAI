"""Concrete LLM providers: Ollama, any OpenAI-compatible endpoint, Anthropic Messages API.

All use plain httpx so no vendor SDK is required."""
from __future__ import annotations

from typing import Any

import httpx

from app.core.errors import LLMError, LLMNotConfigured
from app.services.llm.base import LLMProvider, LLMResponse


class OllamaProvider(LLMProvider):
    name = "ollama"

    def __init__(self, model: str, base_url: str, num_ctx: int, timeout: float, max_retries: int):
        super().__init__(model, timeout, max_retries)
        self.base_url = base_url.rstrip("/")
        self.num_ctx = num_ctx

    def _complete(self, messages, *, json_schema, temperature, max_tokens) -> LLMResponse:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "keep_alive": "30m",
            "options": {"temperature": temperature, "num_predict": max_tokens, "num_ctx": self.num_ctx, "seed": 7},
        }
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            r = httpx.post(f"{self.base_url}/api/chat", json=payload, timeout=self.timeout)
        except httpx.ConnectError as e:
            raise LLMNotConfigured(
                f"Cannot reach Ollama at {self.base_url}. Start it with `ollama serve` and pull the model "
                f"with `ollama pull {self.model}`, or switch LLM_PROVIDER in backend/.env."
            ) from e
        if r.status_code == 404:
            raise LLMNotConfigured(f"Ollama model '{self.model}' is not installed. Run: ollama pull {self.model}")
        r.raise_for_status()
        data = r.json()
        return LLMResponse(
            text=data.get("message", {}).get("content", ""),
            prompt_tokens=int(data.get("prompt_eval_count") or 0),
            completion_tokens=int(data.get("eval_count") or 0),
            model=self.model,
        )

    def health(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.base_url}/api/tags", timeout=5)
            r.raise_for_status()
            names = [m["name"] for m in r.json().get("models", [])]
            ok = any(n == self.model or n.split(":")[0] == self.model for n in names)
            return {"ok": ok, "provider": self.name, "model": self.model, "installed_models": names,
                    "hint": None if ok else f"ollama pull {self.model}"}
        except httpx.HTTPError as e:
            return {"ok": False, "provider": self.name, "model": self.model,
                    "hint": f"Ollama not reachable at {self.base_url}: {e}"}


class OpenAICompatProvider(LLMProvider):
    name = "openai"

    def __init__(self, model: str, base_url: str, api_key: str | None, timeout: float, max_retries: int,
                 reasoning_effort: str | None = None, min_output_tokens: int = 0):
        super().__init__(model, timeout, max_retries)
        if not api_key:
            raise LLMNotConfigured("LLM_PROVIDER=openai requires OPENAI_API_KEY (and OPENAI_BASE_URL for non-OpenAI hosts).")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.reasoning_effort = reasoning_effort
        self.min_output_tokens = min_output_tokens

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    def _complete(self, messages, *, json_schema, temperature, max_tokens) -> LLMResponse:
        out_tokens = max(max_tokens, self.min_output_tokens)
        if self.limiter.tpm:
            # Providers reject (429) any single request whose prompt + max_tokens exceeds the per-minute token limit,
            # however long the client waits. Keep the reservation under the ceiling (never below what was asked for).
            prompt_est = sum(len(m.get("content", "")) for m in messages) // 3 + 300
            out_tokens = max(max_tokens, min(out_tokens, self.limiter.tpm - prompt_est))
        payload: dict[str, Any] = {"model": self.model, "messages": messages,
                                   "temperature": temperature, "max_tokens": out_tokens}
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        if json_schema is not None:
            payload["response_format"] = {"type": "json_object"}
            payload["messages"] = _append_schema_hint(messages, json_schema)
        r = httpx.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers(), timeout=self.timeout)
        if r.status_code == 400 and json_schema is not None and "response_format" in r.text:
            payload.pop("response_format")  # some compatible hosts don't support it
            r = httpx.post(f"{self.base_url}/chat/completions", json=payload, headers=self._headers(), timeout=self.timeout)
        if r.status_code == 400 and "json_validate_failed" in r.text:
            # Host-side JSON validation failed (e.g. output budget exhausted): hand back the partial generation so
            # LLMClient.structured() retries with the validation error instead of aborting the whole run.
            try:
                failed = r.json()["error"].get("failed_generation", "")
            except (ValueError, KeyError):
                failed = ""
            return LLMResponse(text=failed or "", model=self.model)
        r.raise_for_status()
        data = r.json()
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError) as e:
            raise LLMError(f"Unexpected response from OpenAI-compatible endpoint: {str(data)[:300]}") from e
        usage = data.get("usage") or {}
        return LLMResponse(text, int(usage.get("prompt_tokens") or 0), int(usage.get("completion_tokens") or 0), self.model)

    def health(self) -> dict[str, Any]:
        try:
            r = httpx.get(f"{self.base_url}/models", headers=self._headers(), timeout=8)
            return {"ok": r.status_code == 200, "provider": self.name, "model": self.model,
                    "hint": None if r.status_code == 200 else f"HTTP {r.status_code}"}
        except httpx.HTTPError as e:
            return {"ok": False, "provider": self.name, "model": self.model, "hint": str(e)}


class AnthropicProvider(LLMProvider):
    name = "anthropic"

    def __init__(self, model: str, base_url: str, api_key: str | None, timeout: float, max_retries: int):
        super().__init__(model, timeout, max_retries)
        if not api_key:
            raise LLMNotConfigured("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY.")
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    def _complete(self, messages, *, json_schema, temperature, max_tokens) -> LLMResponse:
        if json_schema is not None:
            messages = _append_schema_hint(messages, json_schema)
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        convo = [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] != "system"]
        payload: dict[str, Any] = {"model": self.model, "max_tokens": max_tokens,
                                   "temperature": temperature, "messages": convo}
        if system:
            payload["system"] = system
        r = httpx.post(
            f"{self.base_url}/v1/messages",
            json=payload,
            headers={"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            timeout=self.timeout,
        )
        r.raise_for_status()
        data = r.json()
        text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
        usage = data.get("usage") or {}
        return LLMResponse(text, int(usage.get("input_tokens") or 0), int(usage.get("output_tokens") or 0), self.model)

    def health(self) -> dict[str, Any]:
        return {"ok": True, "provider": self.name, "model": self.model, "hint": "API key present (not validated)"}


def _append_schema_hint(messages: list[dict[str, str]], schema: dict) -> list[dict[str, str]]:
    import json

    hint = "\n\nRespond with ONLY a JSON object that conforms to this JSON schema:\n" + json.dumps(schema)
    out = [dict(m) for m in messages]
    for m in reversed(out):
        if m["role"] == "user":
            m["content"] = m["content"] + hint
            break
    return out
