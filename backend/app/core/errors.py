"""Typed application errors, mapped to HTTP responses by the handlers in main.py."""
from __future__ import annotations


class ForgeError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, *, details: dict | None = None):
        super().__init__(message)
        self.message = message
        self.details = details or {}


class NotFoundError(ForgeError):
    status_code = 404
    code = "not_found"


class ValidationFailed(ForgeError):
    status_code = 422
    code = "validation_failed"


class ConflictError(ForgeError):
    status_code = 409
    code = "conflict"


class PayloadTooLarge(ForgeError):
    status_code = 413
    code = "payload_too_large"


class LLMNotConfigured(ForgeError):
    status_code = 503
    code = "llm_not_configured"


class LLMError(ForgeError):
    status_code = 502
    code = "llm_error"


class LLMUnavailable(LLMError):
    """The provider itself failed (rate limit, outage, timeout) after all retries.

    This is infrastructure, not model behaviour: it must never be scored as an agent or judge failure.
    Callers that normally swallow LLMError (and degrade gracefully on bad JSON) re-raise this one."""
    status_code = 503
    code = "llm_unavailable"


class BudgetExceeded(ForgeError):
    status_code = 429
    code = "budget_exceeded"


class ToolError(ForgeError):
    status_code = 400
    code = "tool_error"
