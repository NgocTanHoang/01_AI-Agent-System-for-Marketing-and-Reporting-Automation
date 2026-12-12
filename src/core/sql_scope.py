from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from src.rag.bm25 import DualTokenizer


@dataclass(frozen=True)
class SalesScope:
    start: str | None = None
    end: str | None = None
    regions: tuple[str, ...] = ()
    products: tuple[str, ...] = ()

    def select(self) -> tuple[str, tuple[str, ...]]:
        predicates = []
        parameters = []
        if self.start and self.end:
            predicates.extend(("launch_date >= ?", "launch_date < ?"))
            parameters.extend((self.start, self.end))
        for column, values in (("region", self.regions), ("model_name", self.products)):
            if values:
                placeholders = ", ".join("?" for _ in values)
                predicates.append(f"{column} IN ({placeholders})")
                parameters.extend(values)
        return "SELECT * FROM sales WHERE " + " AND ".join(predicates), tuple(parameters)

    def describe(self) -> str:
        parts = [", ".join(values) for values in (self.regions, self.products) if values]
        if self.start and self.end:
            inclusive_end = date.fromisoformat(self.end) - timedelta(days=1)
            parts.append(f"{self.start} – {inclusive_end.isoformat()}")
        return " | ".join(parts)


def _named_values(query: str, rows: list[dict[str, Any]], column: str) -> tuple[str, ...]:
    values = sorted({str(row[column]) for row in rows if row.get(column)}, key=lambda name: (-len(name), name))
    matched = []
    for value in values:
        normalized = " ".join(DualTokenizer.tokenize_normalized(value))
        if normalized and re.search(rf"\b{re.escape(normalized)}\b", query):
            matched.append(value)
            query = re.sub(rf"\b{re.escape(normalized)}\b", " ", query)
    return tuple(matched)


def resolve_sales_scope(query: str, sales: list[dict[str, Any]]) -> SalesScope | None:
    normalized = " ".join(DualTokenizer.tokenize_normalized(query))
    regions = _named_values(normalized, sales, "region")
    years = set(re.findall(r"\b20\d{2}\b", normalized))
    dates = re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", query)
    start = end = None
    if dates:
        try:
            days = sorted(date.fromisoformat(value) for value in dates)
        except ValueError:
            return None
        start, end = days[0], days[-1] + timedelta(days=1)
    elif years:
        year = int(min(years))
        quarter = re.search(r"\b(?:q\s*|quy\s+|quarter\s+)([1-4])\b", normalized)
        month = re.search(r"\b(?:thang|month)\s+(0?[1-9]|1[0-2])\b", normalized)
        iso_month = re.search(r"\b(20\d{2})[-/](0?[1-9]|1[0-2])\b", query)
        vietnamese_month = re.search(r"\b(0?[1-9]|1[0-2])/(20\d{2})\b", query)
        if quarter:
            first_month, duration = 3 * int(quarter.group(1)) - 2, 3
        elif month or iso_month or vietnamese_month:
            first_month = int(month.group(1) if month else iso_month.group(2) if iso_month else vietnamese_month.group(1))
            duration = 1
        else:
            first_month, duration = 1, 12 * (int(max(years)) - year + 1)
        start = date(year, first_month, 1)
        end_year, end_month = divmod(first_month - 1 + duration, 12)
        end = date(year + end_year, end_month + 1, 1)
    if not (start or regions):
        return None
    return SalesScope(
        start.isoformat() if start else None,
        end.isoformat() if end else None,
        regions,
        _named_values(normalized, sales, "model_name"),
    )


def scoped_sales_snapshot(rows: list[dict[str, Any]], campaigns: list[dict[str, Any]]) -> dict[str, Any]:
    campaign_lookup = {row["id"]: row for row in campaigns}
    campaign_totals = defaultdict(lambda: [0.0, 0])
    monthly_totals = defaultdict(float)
    for row in rows:
        units = int(row.get("units_sold") or 0)
        revenue = units * float(row.get("unit_price") or 0)
        campaign = campaign_lookup.get(row.get("campaign_id"), {})
        key = campaign.get("campaign_name", "Organic / Unattributed"), campaign.get("channel", "Unknown")
        campaign_totals[key][0] += revenue
        campaign_totals[key][1] += units
        monthly_totals[str(row.get("launch_date") or "")[:7]] += revenue
    return {
        "sales": rows,
        "performance": [{"month_period": month, "revenue": total} for month, total in monthly_totals.items()],
        "campaign_sales": [
            {"campaign_name": name, "channel": channel, "revenue": total, "units_sold": units}
            for (name, channel), (total, units) in campaign_totals.items()
        ],
    }
