from typing import Any

def get_document_fallback(
    user_query: str,
    route_trace: dict[str, Any],
    outputs: dict[str, str],
) -> str:
    """Generate marketing brief document fallback markdown."""
    sections = [
        "## EXECUTIVE MARKETING BRIEF: DI DONG VIET PRIORITY PRODUCT",
        "",
        "### 1. Market Context & Competitor Signals (Sourced from Web Search)",
    ]
    if route_trace.get("vector_evidence"):
        sections.append("- Internal brand knowledge and messaging guidance were referenced from ChromaDB.")
    else:
        sections.append("- External and internal market evidence is limited in this run; validate live search before budget-heavy decisions.")
    sections.extend(
        [
            "",
            "### 2. Internal Sales Performance (Sourced from SQLite 7,500 records)",
        ]
    )
    if route_trace.get("sql_evidence"):
        sections.append("- Deterministic campaign and revenue evidence was referenced from the SQLite marketing database.")
    else:
        sections.append("- Sales evidence could not be retrieved in this run; do not infer unsupported KPI changes.")
    sections.extend(
        [
            "",
            "### 3. Tactical Action Items & Target Audience",
            f"- Original request: {user_query}",
            outputs.get("Insight Synthesizer Agent", "- Insufficient evidence was available to produce a complete brief."),
        ]
    )
    return "\n".join(sections)
