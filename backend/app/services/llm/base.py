"""Provider-agnostic LLM interface.

Every pipeline stage talks to `LLMClient`, never to a vendor SDK, so switching between
Ollama, an OpenAI-compatible endpoint or Anthropic is a configuration change only."""
from __future__ import annotations

import logging
import threading
import time
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.budget import Budget
from app.core.errors import LLMError, LLMUnavailable
from app.core.jsonutil import extract_json

log = logging.getLogger("forgeai.llm")
T = TypeVar("T", bound=BaseModel)


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    model: str = ""


class RateLimiter:
    """Client-side sliding-window throttle (requests and estimated tokens per minute).

    Hosted free tiers (e.g. Groq) enforce per-minute token limits; staying under them is far cheaper than
    hitting 429s and backing off. 0 disables a limit. Token use is estimated before the call
    (prompt chars / 4 + requested output tokens) and corrected with the provider's real usage afterwards."""

    WINDOW = 60.0

    def __init__(self, requests_per_minute: int = 0, tokens_per_minute: int = 0,
                 clock=time.monotonic, sleep=time.sleep):
        self.rpm = max(0, requests_per_minute)
        self.tpm = max(0, tokens_per_minute)
        self._clock, self._sleep = clock, sleep
        self._events: deque[list[float]] = deque()  # [timestamp, tokens]
        self._lock = threading.Lock()

    @property
    def enabled(self) -> bool:
        return bool(self.rpm or self.tpm)

    def _prune(self, now: float) -> None:
        while self._events and now - self._events[0][0] >= self.WINDOW:
            self._events.popleft()

    def acquire(self, est_tokens: int) -> list[float] | None:
        if not self.enabled:
            return None
        est = min(est_tokens, self.tpm) if self.tpm else est_tokens  # a single call larger than the limit still runs
        with self._lock:
            while True:
                now = self._clock()
                self._prune(now)
                used = sum(e[1] for e in self._events)
                if (not self.rpm or len(self._events) < self.rpm) and (not self.tpm or used + est <= self.tpm):
                    event = [now, float(est)]
                    self._events.append(event)
                    return event
                wait = self.WINDOW - (now - self._events[0][0]) + 0.05
                log.info("rate limiter: waiting %.1fs (window has %d calls, ~%d tokens)", wait, len(self._events), used)
                self._sleep(max(0.05, wait))

    def settle(self, event: list[float] | None, actual_tokens: int) -> None:
        if event is not None and actual_tokens > 0:
            with self._lock:
                event[1] = float(actual_tokens)


def _retry_after_seconds(e: httpx.HTTPStatusError) -> float | None:
    raw = e.response.headers.get("retry-after")
    try:
        return float(raw) if raw is not None else None
    except ValueError:
        return None


class LLMProvider(ABC):
    name: str = "base"
    RATE_LIMIT_RETRIES = 6  # 429s get more patience than other transient errors
    MAX_BACKOFF = 60.0

    def __init__(self, model: str, timeout: float, max_retries: int):
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.limiter = RateLimiter()

    def set_rate_limits(self, requests_per_minute: int = 0, tokens_per_minute: int = 0) -> "LLMProvider":
        self.limiter = RateLimiter(requests_per_minute, tokens_per_minute)
        return self

    @abstractmethod
    def _complete(
        self,
        messages: list[dict[str, str]],
        *,
        json_schema: dict | None,
        temperature: float,
        max_tokens: int,
    ) -> LLMResponse: ...

    @abstractmethod
    def health(self) -> dict[str, Any]: ...

    def complete(self, messages, *, json_schema=None, temperature=0.1, max_tokens=1024) -> LLMResponse:
        last: Exception | None = None
        est = sum(len(m.get("content", "")) for m in messages) // 4 + max_tokens
        attempt = rate_limited = 0
        while True:
            slot = self.limiter.acquire(est)
            retry_after = None
            try:
                resp = self._complete(messages, json_schema=json_schema, temperature=temperature, max_tokens=max_tokens)
                self.limiter.settle(slot, resp.prompt_tokens + resp.completion_tokens)
                return resp
            except (httpx.TimeoutException, httpx.TransportError) as e:
                last = e
            except httpx.HTTPStatusError as e:
                code = e.response.status_code
                if code == 429:
                    last, rate_limited = e, rate_limited + 1
                    log.warning("429 from %s: %s", self.name, e.response.text[:300])
                    retry_after = _retry_after_seconds(e)
                elif code in (408, 409, 425) or code >= 500:
                    last = e
                else:
                    raise LLMError(f"{self.name} returned HTTP {code}: {e.response.text[:300]}") from e
            attempt += 1
            limit = max(self.max_retries, self.RATE_LIMIT_RETRIES) if rate_limited else self.max_retries
            if attempt > limit:
                break
            wait = min(max(retry_after or 0.0, 2 ** attempt * 2), self.MAX_BACKOFF)
            log.warning("LLM call failed (%s), retry %d/%d in %.0fs", last, attempt, limit, wait)
            time.sleep(wait)
        kind = "rate-limited" if rate_limited else "unavailable"
        raise LLMUnavailable(f"{self.name} {kind}: request failed after {attempt} attempts: {last}")


def inline_schema(schema: dict) -> dict:
    """Resolve $defs/$ref so constrained-decoding backends get a self-contained schema."""
    defs = schema.get("$defs", {})

    def walk(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                ref = node["$ref"].split("/")[-1]
                return walk(defs.get(ref, {}))
            return {k: walk(v) for k, v in node.items() if k not in ("$defs", "title", "default")}
        if isinstance(node, list):
            return [walk(x) for x in node]
        return node

    return walk(schema)


class LLMClient:
    """A provider bound to a budget, with structured-output helpers."""

    def __init__(self, provider: LLMProvider, budget: Budget | None = None, default_temperature: float = 0.1):
        self.provider = provider
        self.budget = budget
        self.default_temperature = default_temperature

    @property
    def model_id(self) -> str:
        return f"{self.provider.name}:{self.provider.model}"

    def chat(
        self,
        messages: list[dict[str, str]],
        *,
        stage: str = "misc",
        json_schema: dict | None = None,
        temperature: float | None = None,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        if self.budget:
            self.budget.check()
        t0 = time.monotonic()
        resp = self.provider.complete(
            messages,
            json_schema=json_schema,
            temperature=self.default_temperature if temperature is None else temperature,
            max_tokens=max_tokens,
        )
        dt = time.monotonic() - t0
        if self.budget:
            self.budget.record(stage, resp.prompt_tokens, resp.completion_tokens, dt)
        log.debug("[%s] %s %.1fs %d+%d tok", stage, self.model_id, dt, resp.prompt_tokens, resp.completion_tokens)
        return resp

    def structured(
        self,
        system: str,
        user: str,
        model: type[T],
        *,
        stage: str,
        temperature: float | None = None,
        max_tokens: int = 1500,
        retries: int = 2,
    ) -> T:
        """Ask for JSON matching `model`; validate with Pydantic and retry with the error fed back."""
        schema = inline_schema(model.model_json_schema())
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        last_err = ""
        for attempt in range(retries + 1):
            resp = self.chat(messages, stage=stage, json_schema=schema, temperature=temperature, max_tokens=max_tokens)
            try:
                data = extract_json(resp.text)
                return model.model_validate(data)
            except (ValueError, ValidationError) as e:
                last_err = str(e)[:800]
                log.warning("[%s] invalid structured output (attempt %d): %s", stage, attempt + 1, last_err[:200])
                messages = messages[:2] + [
                    {"role": "assistant", "content": resp.text[:4000]},
                    {
                        "role": "user",
                        "content": "Your previous reply was not valid for the required JSON schema. "
                        f"Error: {last_err}\nReturn ONLY corrected JSON matching the schema.",
                    },
                ]
        raise LLMError(f"[{stage}] model did not produce valid JSON after {retries + 1} attempts: {last_err}")
