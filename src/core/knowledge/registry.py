from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import TypeAdapter

from src.config import CONFIG_DIR
from src.core.knowledge.interfaces import (
    BaseKnowledgeStore,
    BenchmarkRegistry,
    DecisionRulesRegistry,
    DomainEvaluationInterface,
    DomainEvaluationResult,
    FormulaRegistry,
    FrameworkRegistry,
    MarketingKnowledgeModule,
    MetricsRegistry,
)
from src.core.knowledge.schemas import (
    BenchmarkKnowledge,
    DecisionRuleKnowledge,
    FormulaKnowledge,
    FrameworkKnowledge,
    KnowledgeItem,
    MetricKnowledge,
)
from src.core.knowledge.taxonomy import (
    DataAvailabilityStatus,
    KnowledgeOriginCategory,
    KnowledgeType,
    MarketingDomain,
    ReliabilityLevel,
    VerificationStatus,
)

logger = logging.getLogger("marketing_knowledge")

_KNOWLEDGE_LIST_ADAPTER = TypeAdapter(list[KnowledgeItem])


class MarketingDomainIntelligenceLayer(
    BaseKnowledgeStore,
    MarketingKnowledgeModule,
    FrameworkRegistry,
    FormulaRegistry,
    MetricsRegistry,
    DecisionRulesRegistry,
    BenchmarkRegistry,
    DomainEvaluationInterface,
):
    """Unified Phase 1 registry implementing the 7 logical Marketing Domain Intelligence modules."""

    def __init__(self, knowledge_dir: str | Path | None = None) -> None:
        self.knowledge_dir = Path(knowledge_dir) if knowledge_dir else (CONFIG_DIR / "knowledge")
        self._items: dict[str, KnowledgeItem] = {}
        self.reload()

    def reload(self) -> None:
        self._items.clear()
        if not self.knowledge_dir.exists():
            logger.warning("Knowledge directory does not exist: %s", self.knowledge_dir)
            return

        for yaml_path in sorted(self.knowledge_dir.glob("*.yaml")):
            raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8")) or {}
            raw_items = raw.get("items", []) if isinstance(raw, dict) else []
            if not raw_items:
                continue
            parsed_items = _KNOWLEDGE_LIST_ADAPTER.validate_python(raw_items)
            for item in parsed_items:
                if item.knowledge_id in self._items:
                    raise ValueError(f"Duplicate knowledge_id '{item.knowledge_id}' in {yaml_path.name}")
                self._items[item.knowledge_id] = item

    def count(self) -> int:
        return len(self._items)

    def get_by_id(self, knowledge_id: str) -> KnowledgeItem | None:
        return self._items.get(knowledge_id)

    def filter(
        self,
        domain: MarketingDomain | None = None,
        knowledge_type: KnowledgeType | None = None,
        reliability_level: ReliabilityLevel | None = None,
        origin_category: KnowledgeOriginCategory | None = None,
        verified_only: bool = False,
    ) -> list[KnowledgeItem]:
        results: list[KnowledgeItem] = []
        for item in self._items.values():
            if domain is not None and item.domain != domain:
                continue
            if knowledge_type is not None and item.knowledge_type != knowledge_type:
                continue
            if reliability_level is not None and item.reliability_level != reliability_level:
                continue
            if origin_category is not None and item.origin_category != origin_category:
                continue
            if verified_only and item.verification_status != VerificationStatus.VERIFIED:
                continue
            results.append(item)
        return results

    def list_concepts_and_terms(self, domain: MarketingDomain | None = None) -> list[KnowledgeItem]:
        allowed = {KnowledgeType.CONCEPT, KnowledgeType.PRINCIPLE, KnowledgeType.TERMINOLOGY}
        return [
            item
            for item in self.filter(domain=domain)
            if item.knowledge_type in allowed
        ]

    def get_framework(self, knowledge_id: str) -> FrameworkKnowledge | None:
        item = self._items.get(knowledge_id)
        return item if isinstance(item, FrameworkKnowledge) else None

    def list_frameworks(self, domain: MarketingDomain | None = None) -> list[FrameworkKnowledge]:
        return [
            item
            for item in self.filter(domain=domain, knowledge_type=KnowledgeType.FRAMEWORK)
            if isinstance(item, FrameworkKnowledge)
        ]

    def get_formula(self, knowledge_id: str) -> FormulaKnowledge | None:
        item = self._items.get(knowledge_id)
        return item if isinstance(item, FormulaKnowledge) else None

    def resolve_formula_for_metric(self, metric_key: str) -> FormulaKnowledge | None:
        for item in self._items.values():
            if isinstance(item, FormulaKnowledge) and item.deterministic_metric_key == metric_key:
                return item
        return None

    def evaluate_formula(self, formula_id: str, variables: dict[str, Any]) -> dict[str, Any]:
        formula = self.get_formula(formula_id)
        if formula is None:
            return {"ok": False, "value": None, "status": "not_found", "error": f"Unknown formula: {formula_id}"}

        missing = [var for var in formula.required_variables if variables.get(var) is None]
        if missing:
            return {
                "ok": False,
                "value": None,
                "status": "missing_inputs",
                "missing_variables": missing,
                "behavior": formula.missing_data_behavior,
            }

        expr = formula.expression.strip()
        value: float | None = None
        if expr == "revenue / units_sold":
            denom = float(variables["units_sold"])
            value = float(variables["revenue"]) / denom if denom > 0 else None
        elif expr == "revenue / budget":
            denom = float(variables["budget"])
            value = float(variables["revenue"]) / denom if denom > 0 else None
        elif expr == "revenue - budget":
            value = float(variables["revenue"]) - float(variables["budget"])
        elif expr == "(revenue - budget) / budget":
            denom = float(variables["budget"])
            value = (float(variables["revenue"]) - denom) / denom if denom > 0 else None
        elif expr == "budget / conversions":
            denom = float(variables["conversions"])
            value = float(variables["budget"]) / denom if denom > 0 else None
        elif expr == "conversions / reach":
            denom = float(variables["reach"])
            value = float(variables["conversions"]) / denom if denom > 0 else None
        else:
            return {
                "ok": False,
                "value": None,
                "status": "unsupported_expression",
                "error": f"No deterministic evaluator registered for '{expr}'",
            }

        return {
            "ok": value is not None,
            "value": value,
            "status": "ok" if value is not None else "zero_denominator",
            "units": formula.units,
            "grain": formula.calculation_grain,
        }

    def get_metric(self, knowledge_id: str) -> MetricKnowledge | None:
        item = self._items.get(knowledge_id)
        return item if isinstance(item, MetricKnowledge) else None

    def get_metric_availability(self, metric_key: str) -> DataAvailabilityStatus:
        for item in self._items.values():
            if isinstance(item, MetricKnowledge) and (
                item.knowledge_id == metric_key or item.knowledge_id == f"metric.{metric_key}" or item.name.lower() == metric_key.lower()
            ):
                return item.data_availability
        return DataAvailabilityStatus.UNSUPPORTED

    def list_metrics(self, availability: DataAvailabilityStatus | None = None) -> list[MetricKnowledge]:
        metrics = [item for item in self._items.values() if isinstance(item, MetricKnowledge)]
        if availability is not None:
            metrics = [m for m in metrics if m.data_availability == availability]
        return metrics

    def list_rules(self, domain: MarketingDomain | None = None) -> list[DecisionRuleKnowledge]:
        return [
            item
            for item in self.filter(domain=domain, knowledge_type=KnowledgeType.DECISION_RULE)
            if isinstance(item, DecisionRuleKnowledge)
        ]

    def list_benchmarks(self, channel: str | None = None, market: str | None = None) -> list[BenchmarkKnowledge]:
        benchmarks = [item for item in self._items.values() if isinstance(item, BenchmarkKnowledge)]
        if channel is not None:
            benchmarks = [b for b in benchmarks if b.channel.lower() == channel.lower()]
        if market is not None:
            benchmarks = [b for b in benchmarks if b.market.lower() == market.lower()]
        return benchmarks

    def validate_prerequisites(self, knowledge_id: str, available_fields: set[str]) -> tuple[bool, list[str]]:
        item = self._items.get(knowledge_id)
        if item is None:
            return False, [f"Unknown knowledge_id: {knowledge_id}"]
        required: list[str] = []
        if isinstance(item, FormulaKnowledge):
            required = item.required_variables
        elif isinstance(item, MetricKnowledge):
            required = item.required_source_fields
        missing = [field for field in required if field not in available_fields]
        return len(missing) == 0, missing

    def evaluate(self, response_payload: dict[str, Any], available_fields: set[str]) -> DomainEvaluationResult:
        """Phase 1 interface stub; full evaluation logic implemented in Phase 4."""
        return DomainEvaluationResult(
            notes=["Phase 1 DomainEvaluationInterface stub; full evaluation suite scheduled for Phase 4."]
        )

    @staticmethod
    def classify_query_domain(user_query: str) -> MarketingDomain:
        """Deterministically map a marketing query to its primary MarketingDomain."""
        q = (user_query or "").lower()
        domain_keywords: list[tuple[MarketingDomain, tuple[str, ...]]] = [
            (MarketingDomain.PRICING_STRATEGY, ("asp", "price", "giá bán", "gia ban", "pricing", "discount", "margin")),
            (
                MarketingDomain.ADVERTISING_PROMOTION,
                ("campaign", "chiến dịch", "chien dich", "budget", "ngân sách", "ngan sach", "roas", "cpa", "ads", "quảng cáo", "tiktok", "facebook"),
            ),
            (
                MarketingDomain.SEGMENTATION_TARGETING_POSITIONING,
                ("stp", "segment", "phân khúc", "phan khuc", "target", "tệp khách hàng", "positioning", "định vị", "audience", "gen z"),
            ),
            (
                MarketingDomain.MARKETING_STRATEGY_PLANNING,
                ("swot", "strategy", "chiến lược", "chien luoc", "comprehensive", "toàn diện", "marketing plan", "action plan"),
            ),
            (
                MarketingDomain.DIGITAL_SOCIAL_MARKETING,
                ("ctr", "cpc", "cpm", "social", "sentiment", "cảm xúc", "mentions"),
            ),
            (
                MarketingDomain.PRODUCT_MANAGEMENT,
                ("sku", "product", "sản phẩm", "san pham", "portfolio", "danh mục", "flagship"),
            ),
            (
                MarketingDomain.CONTENT_MARKETING,
                ("brief", "kịch bản", "kich ban", "script", "hook", "creative", "brand guideline", "tone of voice", "tone-of-voice", "content"),
            ),
        ]
        for domain, keywords in domain_keywords:
            if any(kw in q for kw in keywords):
                return domain
        return MarketingDomain.MARKETING_ANALYTICS_MEASUREMENT

    def build_runtime_domain_context(
        self,
        user_query: str,
        metrics: dict[str, Any] | None = None,
        *,
        is_simple_lookup: bool = False,
        has_external_evidence: bool = False,
    ) -> dict[str, Any]:
        """Build verified domain intelligence, metric availability, decision rules, and selective framework context."""
        q = (user_query or "").lower()
        primary_domain = self.classify_query_domain(user_query)

        all_metrics = self.list_metrics()
        metric_availability = {item.knowledge_id: item.data_availability.value for item in all_metrics}

        unsupported_triggers: list[tuple[str, tuple[str, ...]]] = [
            ("metric.aov", ("aov", "average order value", "giá trị đơn hàng")),
            ("metric.ctr", ("ctr", "click-through", "click through")),
            ("metric.cpc", ("cpc", "cost per click")),
            ("metric.true_roi", ("true roi", "net profit", "lợi nhuận ròng", "loi nhuan rong", "cogs", "giá vốn")),
            ("metric.actual_cpa", ("cpa", "cac", "customer acquisition cost")),
        ]
        unsupported_requested: list[dict[str, Any]] = []
        for metric_id, keywords in unsupported_triggers:
            if any(kw in q for kw in keywords):
                item = self.get_metric(metric_id)
                if item is not None:
                    unsupported_requested.append(
                        {
                            "knowledge_id": item.knowledge_id,
                            "name": item.name,
                            "status": item.data_availability.value,
                            "limitation": item.limitations[0] if item.limitations else item.description,
                            "caveat": item.caveats[0] if item.caveats else "",
                        }
                    )

        applicable_rules: list[dict[str, str]] = []
        for rule in self.list_rules():
            if rule.knowledge_id == "rule.missing_click_metrics_abstention":
                if unsupported_requested or primary_domain == MarketingDomain.MARKETING_ANALYTICS_MEASUREMENT or any(
                    term in q for term in ("kpi", "metric", "roi", "roas", "ctr", "cpc", "aov", "asp")
                ):
                    applicable_rules.append(
                        {
                            "knowledge_id": rule.knowledge_id,
                            "action": rule.recommended_action,
                        }
                    )
            elif rule.knowledge_id == "rule.budget_reallocation_caution":
                if any(
                    term in q
                    for term in ("budget", "ngân sách", "campaign", "chiến dịch", "roas", "roi", "strategy", "chiến lược", "channel", "kênh", "allocation")
                ):
                    applicable_rules.append(
                        {
                            "knowledge_id": rule.knowledge_id,
                            "action": rule.recommended_action,
                        }
                    )

        applicable_frameworks: list[dict[str, Any]] = []
        omitted_frameworks: list[dict[str, str]] = []
        for fw in self.list_frameworks():
            if is_simple_lookup:
                omitted_frameworks.append(
                    {
                        "knowledge_id": fw.knowledge_id,
                        "reason": "Simple KPI lookup — do not apply strategic frameworks mechanically.",
                    }
                )
                continue
            if fw.knowledge_id == "framework.swot":
                if any(term in q for term in ("swot", "strategy", "chiến lược", "comprehensive", "toàn diện", "report", "báo cáo", "tổng hợp")):
                    note = (
                        "External Opportunities/Threats rely on available search signals."
                        if has_external_evidence
                        else "No live external search signals in this run; flag external Opportunities/Threats as evidence-limited."
                    )
                    applicable_frameworks.append(
                        {
                            "knowledge_id": fw.knowledge_id,
                            "name": fw.name,
                            "steps": fw.steps,
                            "limitations": [*fw.limitations, note],
                        }
                    )
                else:
                    omitted_frameworks.append(
                        {
                            "knowledge_id": fw.knowledge_id,
                            "reason": "Query does not request multi-faceted strategic synthesis.",
                        }
                    )
            elif fw.knowledge_id == "framework.stp":
                if any(
                    term in q
                    for term in ("stp", "segment", "phân khúc", "target", "audience", "tệp", "creative", "brief", "product", "sản phẩm", "tiktok", "strategy", "chiến lược")
                ):
                    applicable_frameworks.append(
                        {
                            "knowledge_id": fw.knowledge_id,
                            "name": fw.name,
                            "steps": fw.steps,
                            "limitations": fw.limitations,
                        }
                    )
                else:
                    omitted_frameworks.append(
                        {
                            "knowledge_id": fw.knowledge_id,
                            "reason": "Query does not require audience segmentation or positioning.",
                        }
                    )

        benchmarks = self.list_benchmarks()
        benchmark_guardrail = (
            f"{len(benchmarks)} verified benchmarks available."
            if benchmarks
            else "No verified external industry benchmarks are registered in BenchmarkRegistry; do NOT invent or assume industry benchmarks."
        )

        lines = [
            f"Primary MarketingDomain: {primary_domain.value}",
            f"Benchmark Guardrail: {benchmark_guardrail}",
            "Metric Availability Policy: ASP (revenue/units_sold) is SUPPORTED; AOV, CTR, CPC, true_profit/true_roi, actual_cpa are UNSUPPORTED; ROAS/ROI/budget_per_conversion/conversion_to_reach_ratio are PARTIALLY_SUPPORTED proxies.",
        ]
        if unsupported_requested:
            lines.append(
                "Unsupported Metrics Mentioned in Query: "
                + "; ".join(f"{item['knowledge_id']} ({item['limitation']})" for item in unsupported_requested)
            )
        if applicable_rules:
            lines.append(
                "Applicable Decision Rules: "
                + "; ".join(f"{r['knowledge_id']}: {r['action']}" for r in applicable_rules)
            )
        if applicable_frameworks:
            lines.append(
                "Selected Frameworks: "
                + ", ".join(fw["knowledge_id"] for fw in applicable_frameworks)
            )
        elif omitted_frameworks:
            lines.append(
                "Omitted Frameworks (anti-mechanical): "
                + "; ".join(f"{fw['knowledge_id']} ({fw['reason']})" for fw in omitted_frameworks)
            )

        return {
            "primary_domain": primary_domain.value,
            "metric_availability": metric_availability,
            "unsupported_requested_metrics": unsupported_requested,
            "applicable_decision_rules": applicable_rules,
            "applicable_frameworks": applicable_frameworks,
            "omitted_frameworks": omitted_frameworks,
            "benchmark_guardrail": benchmark_guardrail,
            "has_metrics_snapshot": metrics is not None,
            "prompt_block": "\n".join(lines),
        }


KnowledgeRegistry = MarketingDomainIntelligenceLayer
