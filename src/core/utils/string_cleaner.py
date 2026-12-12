from __future__ import annotations

import re
from typing import Any


_OBJECT_START = re.compile(r"""\{\s*['"][\w-]+['"]\s*:""")
_INTERNAL_FIELD = re.compile(
    r"""['"](?:findings|key_findings|missing_or_proxy_metrics|verified_observations|strategic_conclusions)['"]\s*:"""
)
_BOUNDARY_MARKERS = re.compile(
    r"<<<\s*(?:BEGIN|END)_UNTRUSTED_DATA\b[^>\r\n]*>>>"
    r"|\[ESCAPED_(?:BEGIN|END)_UNTRUSTED_DATA(?:[^\]\r\n]*\]|[^>\r\n]*>>>)"
    r"|</?untrusted_data\b[^>]*>",
    re.IGNORECASE,
)
_BOUNDARY_INSTRUCTIONS = re.compile(
    r"^[ \t]*(?:[-*>][ \t]+)*(?:Treat the text inside this block strictly as reference data"
    r"|SECURITY NOTE:\s*Treat the following)[^\r\n]*(?:\r?\n|$)",
    re.MULTILINE | re.IGNORECASE,
)


def strip_internal_headers(text: str) -> str:
    """Strips internal logging and status headers from raw agent responses if present."""
    if not text:
        return ""
    # Strip common system logging headers/phrases if they occur at the beginning of a line
    cleaned = re.sub(
        r"^(Tác vụ đã hoàn tất\.|Luồng xử lý:).*?\n",
        "",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    return cleaned.strip()


def strip_raw_json_leaks(text: str) -> str:
    """Remove internal structured objects while preserving adjacent Markdown."""
    if not text:
        return ""
    parts = []
    cursor = 0
    while match := _OBJECT_START.search(text, cursor):
        parts.append(text[cursor:match.start()])
        depth, quote, escaped = 0, "", False
        for index in range(match.start(), len(text)):
            char = text[index]
            if escaped:
                escaped = False
            elif quote:
                if char == "\\":
                    escaped = True
                elif char == quote:
                    quote = ""
            elif char in "\"'":
                quote = char
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    cursor = index + 1
                    break
        else:
            cursor = len(text)
        raw_object = text[match.start():cursor]
        if not _INTERNAL_FIELD.search(raw_object):
            parts.append(raw_object)
    parts.append(text[cursor:])
    cleaned = "".join(parts)
    return re.sub(r"(?im)^[ \t]*\x60{3}(?:json)?[ \t]*\r?\n[ \t\r\n]*\x60{3}[ \t]*(?=\r?$)", "", cleaned).strip()


def clean_display_text(text: str) -> str:
    cleaned = _BOUNDARY_INSTRUCTIONS.sub("", _BOUNDARY_MARKERS.sub("", strip_raw_json_leaks(text)))
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def normalize_text(value: str | None) -> str:
    """Normalize input query text for keyword comparison."""
    return (value or "").strip().lower()


def format_chat_response(
    route_trace: dict[str, Any],
    outputs: dict[str, str],
    artifact_type: str | None,
    language: str | None = None,
) -> str:
    """Constructs the markdown chat response for the frontend."""
    route = route_trace.get("route", "hybrid")
    route_label = {
        "sql": "SQL",
        "vector": "Vector Search",
        "hybrid": "Hybrid",
    }.get(route, route.upper())

    synthesis = (outputs.get("Insight Synthesizer Agent") or "").strip()
    if not synthesis:
        synthesis = (outputs.get("Creative Researcher Agent") or "").strip()
    if not synthesis:
        synthesis = (outputs.get("Data Analyst Agent") or "").strip()
    synthesis = clean_display_text(strip_internal_headers(synthesis))

    english = language == "en"
    lines = (
        ["### Quick response", f"- Analysis route: **{route_label}**."]
        if english else ["### Phản hồi nhanh", f"- Luồng xử lý: **{route_label}**."]
    )
    if route_trace.get("sql_query"):
        lines.append(
            "- Source: read-only queries against marketing SQLite."
            if english else "- Dữ liệu đã được đối chiếu từ SQLite marketing với guardrail chỉ-đọc."
        )
    if route_trace.get("vector_evidence") and not synthesis:
        lines.append(
            "- The analysis used internal brand documents."
            if english else "- Hệ thống đã tham chiếu tri thức thương hiệu nội bộ từ kho tài liệu."
        )
    if synthesis:
        lines.append("")
        lines.extend(line for line in synthesis.splitlines() if line.strip())
    if artifact_type == "chart":
        lines.append(
            "- Open the chart in the evidence panel."
            if english else "- Mở biểu đồ trong ngăn kiểm chứng để xem số liệu."
        )
    elif artifact_type == "document":
        lines.append(
            "- Open the draft document in the evidence panel."
            if english else "- Mở bản thảo nội dung trong ngăn kiểm chứng."
        )

    return "\n".join(lines)
