from __future__ import annotations


class ProviderError(Exception):
    """Normalized base exception for LLM provider failures."""

    is_retryable: bool = False
    error_type: str = "provider_error"

    def __init__(
        self,
        message: str,
        *,
        provider: str = "unknown",
        model: str = "unknown",
        status_code: int | None = None,
    ) -> None:
        super().__init__(message)
        self.provider = provider
        self.model = model
        self.status_code = status_code


class AuthenticationError(ProviderError):
    is_retryable = False
    error_type = "authentication_error"


class InvalidRequestError(ProviderError):
    is_retryable = False
    error_type = "invalid_request_error"


class RateLimitError(ProviderError):
    is_retryable = True
    error_type = "rate_limit_error"


class TimeoutError(ProviderError):
    is_retryable = True
    error_type = "timeout_error"


class ConnectionError(ProviderError):
    is_retryable = True
    error_type = "connection_error"


class ModelUnavailableError(ProviderError):
    is_retryable = True
    error_type = "model_unavailable_error"


class InvalidStructuredOutputError(ProviderError):
    is_retryable = False
    error_type = "invalid_structured_output"


def classify_provider_error(exc: Exception, *, provider: str, model: str) -> ProviderError:
    """Classify a raw SDK/HTTP exception into a normalized ProviderError."""
    if isinstance(exc, ProviderError):
        return exc

    status_code = getattr(exc, "status_code", None)
    msg = str(exc)
    lower = msg.lower()
    cls_name = type(exc).__name__.lower()

    if status_code in (401, 403) or "auth" in cls_name or "unauthorized" in lower or "invalid api key" in lower:
        return AuthenticationError(msg, provider=provider, model=model, status_code=status_code)
    if status_code == 429 or "ratelimit" in cls_name or "rate limit" in lower or "429" in lower:
        return RateLimitError(msg, provider=provider, model=model, status_code=status_code)
    if "timeout" in cls_name or "timed out" in lower or status_code == 408:
        return TimeoutError(msg, provider=provider, model=model, status_code=status_code)
    if "connection" in cls_name or "connect" in lower or "network" in lower:
        return ConnectionError(msg, provider=provider, model=model, status_code=status_code)
    if status_code in (400, 404, 422) or "badrequest" in cls_name or "invalid" in lower:
        return InvalidRequestError(msg, provider=provider, model=model, status_code=status_code)
    if status_code in (500, 502, 503, 504) or "503" in lower or "502" in lower or "unavailable" in lower:
        return ModelUnavailableError(msg, provider=provider, model=model, status_code=status_code)
    return ModelUnavailableError(msg, provider=provider, model=model, status_code=status_code)
