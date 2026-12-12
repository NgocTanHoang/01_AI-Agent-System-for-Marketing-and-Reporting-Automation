from __future__ import annotations

import ast
import json
import re
from typing import Any

_SECRET_TEXT_PATTERNS = (
    re.compile(r"nvapi-[A-Za-z0-9_-]{8,}"),
    re.compile(r"gsk_[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-or-(?:v1-)?[A-Za-z0-9_-]{8,}"),
    re.compile(r"sk-(?:proj-|live-|test-)?[A-Za-z0-9_-]{8,}"),
    re.compile(r"(Authorization\s*:\s*(?:Bearer|Basic)\s+)[A-Za-z0-9+/=._-]{6,}", re.IGNORECASE),
    re.compile(r"\bBearer\s+[A-Za-z0-9+/=._-]{8,}", re.IGNORECASE),
    re.compile(r"\b(Basic\s+)(?=[A-Za-z0-9+/=]{8,}\b)(?=(?:.*[A-Z0-9+/=]))[A-Za-z0-9+/]{8,}={0,2}", re.IGNORECASE),
)

_SENSITIVE_KEY_NAMES = (
    "password|passwd|pwd|api_key|apikey|api-key|client_secret|api_secret|"
    "secret|access_token|refresh_token|auth_token|private_key|token"
)

# Handles quoted keys in malformed/escaped JSON fragments (e.g. "password": "val", \"api_key\": \"val\")
_QUOTED_KEY_SECRET_RE = re.compile(
    rf'(?i)(\\?["\'])\b({_SENSITIVE_KEY_NAMES})\b\1(\s*[:=]\s*)(?:(\\?["\'])((?:\\.|(?!\4).)*?)\4|([^\s,&;)}}\]]+))'
)

# Handles unquoted keys in plain text, YAML-like KV, URL query params (?api_key=...&ok=1), and multiline logs
_KEY_VALUE_SECRET_RE = re.compile(
    rf'(?i)\b({_SENSITIVE_KEY_NAMES})(\s*[:=]\s*)(?:(["\'])([^"\']*?)\3|([^\s,&;)}}\]]+))'
)

_SENSITIVE_KEY_TERMS = (
    "api_key",
    "apikey",
    "api-key",
    "authorization",
    "password",
    "passwd",
    "pwd",
    "secret",
    "access_token",
    "refresh_token",
    "auth_token",
    "private_key",
    "token",
)


def _replace_quoted_kv_secret(match: re.Match[str]) -> str:
    kq, key, sep, vq = match.group(1), match.group(2), match.group(3), match.group(4)
    if vq is not None:
        return f"{kq}{key}{kq}{sep}{vq}[REDACTED]{vq}"
    return f"{kq}{key}{kq}{sep}[REDACTED]"


def _replace_kv_secret(match: re.Match[str]) -> str:
    key, sep, quote = match.group(1), match.group(2), match.group(3)
    if quote is not None:
        return f"{key}{sep}{quote}[REDACTED]{quote}"
    return f"{key}{sep}[REDACTED]"


def redact_sensitive_text(text: str | None) -> str:
    """Redact credentials in structured JSON/dicts, headers, URLs, YAML/KV, and plain text."""
    if not text:
        return ""
    raw = str(text)
    stripped = raw.strip()
    if stripped.startswith(("{", "[")):
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, (dict, list)):
                return json.dumps(sanitize_structured_payload(parsed), ensure_ascii=False)
        except Exception:
            pass
        try:
            parsed_py = ast.literal_eval(stripped)
            if isinstance(parsed_py, (dict, list)):
                return repr(sanitize_structured_payload(parsed_py))
        except Exception:
            pass

    redacted = _QUOTED_KEY_SECRET_RE.sub(_replace_quoted_kv_secret, raw)
    redacted = _KEY_VALUE_SECRET_RE.sub(_replace_kv_secret, redacted)
    for pattern in _SECRET_TEXT_PATTERNS:
        if pattern.groups >= 1:
            redacted = pattern.sub(r"\1[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def sanitize_structured_payload(payload: Any) -> Any:
    """Recursively redact sensitive keys and credential patterns in structured payloads."""
    if payload is None:
        return None
    if isinstance(payload, str):
        return redact_sensitive_text(payload)
    if isinstance(payload, list):
        return [sanitize_structured_payload(item) for item in payload]
    if isinstance(payload, dict):
        cleaned: dict[str, Any] = {}
        for key, value in payload.items():
            key_lower = str(key).lower()
            if any(term in key_lower for term in _SENSITIVE_KEY_TERMS):
                cleaned[key] = "[REDACTED]"
            else:
                cleaned[key] = sanitize_structured_payload(value)
        return cleaned
    return payload
