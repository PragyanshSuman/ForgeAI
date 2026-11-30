"""Build LLM providers/clients from settings."""
from __future__ import annotations

from app.config import Settings, get_settings
from app.core.budget import Budget
from app.core.errors import LLMNotConfigured
from app.services.llm.base import LLMClient, LLMProvider
from app.services.llm.providers import AnthropicProvider, OllamaProvider, OpenAICompatProvider


def build_provider(provider: str, model: str, settings: Settings | None = None,
                   reasoning_effort: str | None = None) -> LLMProvider:
    s = settings or get_settings()
    if provider == "ollama":
        return OllamaProvider(model, s.ollama_base_url, s.ollama_num_ctx, s.llm_timeout_seconds, s.llm_max_retries)
    if provider == "openai":
        return OpenAICompatProvider(model, s.openai_base_url, s.openai_api_key, s.llm_timeout_seconds, s.llm_max_retries,
                                    reasoning_effort=reasoning_effort, min_output_tokens=s.llm_min_output_tokens)
    if provider == "anthropic":
        return AnthropicProvider(model, s.anthropic_base_url, s.anthropic_api_key, s.llm_timeout_seconds, s.llm_max_retries)
    raise LLMNotConfigured(
        "No LLM provider configured. Set LLM_PROVIDER to 'ollama', 'openai' or 'anthropic' in backend/.env "
        "(see backend/.env.example). ForgeAI never fabricates model output."
    )


def generator_client(budget: Budget | None = None, settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    p = build_provider(s.llm_provider, s.llm_model, s, s.llm_reasoning_effort)
    p.set_rate_limits(s.llm_requests_per_minute, s.llm_tokens_per_minute)
    return LLMClient(p, budget, s.llm_temperature)


def judge_client(budget: Budget | None = None, settings: Settings | None = None) -> LLMClient:
    s = settings or get_settings()
    p = build_provider(s.effective_judge_provider, s.effective_judge_model, s, s.judge_reasoning_effort)
    rpm = s.llm_requests_per_minute if s.judge_requests_per_minute is None else s.judge_requests_per_minute
    tpm = s.llm_tokens_per_minute if s.judge_tokens_per_minute is None else s.judge_tokens_per_minute
    p.set_rate_limits(rpm, tpm)
    return LLMClient(p, budget, 0.0)


def llm_health(settings: Settings | None = None) -> dict:
    s = settings or get_settings()
    out = {}
    for role, prov, model in (("generator", s.llm_provider, s.llm_model),
                              ("judge", s.effective_judge_provider, s.effective_judge_model)):
        try:
            out[role] = build_provider(prov, model, s).health()
        except LLMNotConfigured as e:
            out[role] = {"ok": False, "provider": prov, "model": model, "hint": e.message}
    return out
