from __future__ import annotations

import concurrent.futures
import logging
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any, Callable, Literal

from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger("tool_registry")


class ToolPermission(str, Enum):
    READ_ONLY_DB = "read_only_db"
    VECTOR_READ = "vector_read"
    EXTERNAL_NETWORK = "external_network"
    COMPUTE = "compute"
    ARTIFACT_WRITE = "artifact_write"


class ToolExecutionResult(BaseModel):
    tool_name: str
    ok: bool
    data: Any = None
    error: str | None = None
    error_type: str | None = None
    latency_ms: int = 0
    metadata: dict[str, Any] = Field(default_factory=dict)


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: type[BaseModel]
    output_schema: type[BaseModel] | None
    permission: ToolPermission
    timeout_seconds: float
    handler: Callable[[BaseModel], Any]


class SQLQueryInput(BaseModel):
    query: str = Field(..., min_length=1)
    output_format: str | None = None


class VectorSearchInput(BaseModel):
    query: str = Field(..., min_length=1)
    n_results: int = Field(default=3, ge=1, le=10)
    score_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    where: dict[str, Any] | None = None
    ensure_fresh: bool = False


class KnowledgeSearchInput(BaseModel):
    query: str = Field(..., min_length=1)
    knowledge_types: list[str] | None = None
    domains: list[str] | None = None
    retrieval_mode: Literal["hybrid", "dense", "bm25"] | None = None
    is_simple_lookup: bool = False
    available_data_fields: list[str] | None = None
    benchmark_context: dict[str, str] = Field(default_factory=dict)
    claims: list[str] | None = None
    top_k: int | None = Field(default=None, ge=1, le=20)
    max_tokens: int = Field(default=1200, ge=100, le=8000)


class WebSearchInput(BaseModel):
    query: str = Field(..., min_length=1)
    max_results: int = Field(default=5, ge=1, le=10)


class ComputeMetricsInput(BaseModel):
    snapshot: dict[str, Any]


class EvaluateFormulaInput(BaseModel):
    formula_id: str = Field(..., min_length=1)
    variables: dict[str, Any]


class ExportReportInput(BaseModel):
    run_id: str = Field(..., min_length=1)
    metrics: dict[str, Any]
    agent_outputs: dict[str, str]
    search_results: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[Any] = Field(default_factory=list)
    structured_outputs: dict[str, Any] | None = None
    citations: list[dict[str, Any]] | None = None
    abstention: dict[str, Any] | None = None


class ToolRegistry:
    """Centralized registry enforcing input schemas, permissions, timeouts, and structured results."""

    def __init__(self, allowed_permissions: set[ToolPermission] | None = None) -> None:
        self._tools: dict[str, ToolSpec] = {}
        self.allowed_permissions = allowed_permissions or set(ToolPermission)
        self.execution_log: list[dict[str, Any]] = []

    def _record_execution(self, result: ToolExecutionResult, permission: str | None = None) -> None:
        self.execution_log.append(
            {
                "tool_name": result.tool_name,
                "ok": result.ok,
                "error_type": result.error_type,
                "latency_ms": result.latency_ms,
                "permission": permission,
            }
        )
        if len(self.execution_log) > 200:
            self.execution_log = self.execution_log[-200:]

    def register(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec:
        if name not in self._tools:
            raise KeyError(f"Tool not registered: '{name}'")
        return self._tools[name]

    def list_tools(self) -> list[str]:
        return sorted(self._tools.keys())

    def execute(
        self,
        name: str,
        payload: dict[str, Any],
        *,
        caller_permissions: set[ToolPermission] | None = None,
    ) -> ToolExecutionResult:
        start = time.perf_counter()
        if name not in self._tools:
            res = ToolExecutionResult(
                tool_name=name,
                ok=False,
                error=f"Tool '{name}' is not registered.",
                error_type="unknown_tool",
            )
            self._record_execution(res)
            return res

        spec = self._tools[name]
        effective_perms = caller_permissions if caller_permissions is not None else self.allowed_permissions
        if spec.permission not in effective_perms:
            res = ToolExecutionResult(
                tool_name=name,
                ok=False,
                error=f"Permission denied: tool '{name}' requires {spec.permission.value}.",
                error_type="permission_denied",
            )
            self._record_execution(res, spec.permission.value)
            return res

        try:
            validated_input = spec.input_schema.model_validate(payload)
        except ValidationError as exc:
            res = ToolExecutionResult(
                tool_name=name,
                ok=False,
                error=f"Invalid tool input: {exc}",
                error_type="validation_error",
            )
            self._record_execution(res, spec.permission.value)
            return res

        executor = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        future = executor.submit(spec.handler, validated_input)
        try:
            raw_output = future.result(timeout=spec.timeout_seconds)
            if spec.output_schema is not None and isinstance(raw_output, dict):
                raw_output = spec.output_schema.model_validate(raw_output).model_dump(mode="json")
            latency_ms = int((time.perf_counter() - start) * 1000)
            logger.info("Tool %s succeeded in %d ms", name, latency_ms)
            res = ToolExecutionResult(
                tool_name=name,
                ok=True,
                data=raw_output,
                latency_ms=latency_ms,
                metadata={"permission": spec.permission.value},
            )
            self._record_execution(res, spec.permission.value)
            return res
        except concurrent.futures.TimeoutError:
            future.cancel()
            latency_ms = int((time.perf_counter() - start) * 1000)
            res = ToolExecutionResult(
                tool_name=name,
                ok=False,
                error=f"Tool '{name}' timed out after {spec.timeout_seconds}s.",
                error_type="timeout_error",
                latency_ms=latency_ms,
            )
            self._record_execution(res, spec.permission.value)
            return res
        except Exception as exc:
            latency_ms = int((time.perf_counter() - start) * 1000)
            logger.warning("Tool %s failed: %s", name, exc)
            res = ToolExecutionResult(
                tool_name=name,
                ok=False,
                error=str(exc),
                error_type="execution_error",
                latency_ms=latency_ms,
            )
            self._record_execution(res, spec.permission.value)
            return res
        finally:
            executor.shutdown(wait=False, cancel_futures=True)


def build_default_tool_registry(
    *,
    repository: Any = None,
    knowledge_layer: Any = None,
    search_tool: Any = None,
    metrics_tool: Any = None,
    report_exporter: Any = None,
    vector_db: Any = None,
    data_tools_getter: Callable[[], Any] | None = None,
    vector_db_getter: Callable[[], Any] | None = None,
    retrieval_gateway: Any = None,
) -> ToolRegistry:
    """Create a ToolRegistry wired to the core deterministic and retrieval tools."""
    from src.core.knowledge import MarketingDomainIntelligenceLayer
    from src.core.metrics import MetricsTool
    from src.core.reporting import ReportExportTool
    from src.core.repository import DatabaseTool
    from src.core.search import DDGSSearchTool

    repo = repository or DatabaseTool()
    kb_layer = knowledge_layer or MarketingDomainIntelligenceLayer()
    ddgs = search_tool or DDGSSearchTool()
    metrics = metrics_tool or MetricsTool(knowledge_layer=kb_layer)
    exporter = report_exporter or ReportExportTool()

    def _run_sql(inp: SQLQueryInput) -> Any:
        if inp.output_format == "markdown" and data_tools_getter is not None:
            dt = data_tools_getter()
            if dt is not None:
                return dt.query_marketing_db(inp.query)
        return repo.execute_safe_query(inp.query)

    def _run_vector(inp: VectorSearchInput) -> Any:
        if retrieval_gateway is not None:
            bundle = retrieval_gateway.retrieve(
                inp.query,
                top_k=inp.n_results,
                where=inp.where,
                score_threshold=inp.score_threshold,
                ensure_fresh=inp.ensure_fresh,
            )
            return bundle.formatted_context
        db = vector_db_getter() if vector_db_getter is not None else vector_db
        if db is None:
            raise RuntimeError("Vector DB is not initialized.")
        if inp.ensure_fresh and hasattr(db, "ensure_brand_knowledge_fresh"):
            db.ensure_brand_knowledge_fresh()
        return db.search(
            inp.query,
            n_results=inp.n_results,
            score_threshold=inp.score_threshold,
            where=inp.where,
        )

    def _run_knowledge_search(inp: KnowledgeSearchInput) -> Any:
        if retrieval_gateway is None:
            raise RuntimeError("RetrievalGateway is not configured for knowledge_search.")
        bundle = retrieval_gateway.retrieve(
            inp.query,
            knowledge_types=inp.knowledge_types,
            domains=inp.domains,
            retrieval_mode=inp.retrieval_mode,
            is_simple_lookup=inp.is_simple_lookup,
            available_data_fields=inp.available_data_fields,
            benchmark_context=inp.benchmark_context,
            claims=inp.claims,
            top_k=inp.top_k,
            max_tokens=inp.max_tokens,
        )
        return bundle.model_dump(mode="json")

    registry = ToolRegistry()
    registry.register(
        ToolSpec(
            name="sql_query",
            description="Execute read-only SQLite SELECT queries with strict guardrails.",
            input_schema=SQLQueryInput,
            output_schema=None,
            permission=ToolPermission.READ_ONLY_DB,
            timeout_seconds=15.0,
            handler=_run_sql,
        )
    )
    registry.register(
        ToolSpec(
            name="compute_metrics",
            description="Compute deterministic marketing KPIs from a database snapshot.",
            input_schema=ComputeMetricsInput,
            output_schema=None,
            permission=ToolPermission.COMPUTE,
            timeout_seconds=15.0,
            handler=lambda inp: metrics.compute(inp.snapshot),
        )
    )
    registry.register(
        ToolSpec(
            name="evaluate_formula",
            description="Deterministically evaluate a registered FormulaKnowledge definition.",
            input_schema=EvaluateFormulaInput,
            output_schema=None,
            permission=ToolPermission.COMPUTE,
            timeout_seconds=5.0,
            handler=lambda inp: kb_layer.evaluate_formula(inp.formula_id, inp.variables),
        )
    )
    registry.register(
        ToolSpec(
            name="web_search",
            description="Search external market signals via DuckDuckGo when enabled.",
            input_schema=WebSearchInput,
            output_schema=None,
            permission=ToolPermission.EXTERNAL_NETWORK,
            timeout_seconds=20.0,
            handler=lambda inp: ddgs.search(inp.query, max_results=inp.max_results),
        )
    )
    registry.register(
        ToolSpec(
            name="export_report",
            description="Generate deterministic 11-section executive markdown report.",
            input_schema=ExportReportInput,
            output_schema=None,
            permission=ToolPermission.ARTIFACT_WRITE,
            timeout_seconds=10.0,
            handler=lambda inp: exporter.sanitize_report_markdown(
                exporter.build_report(
                    run_id=inp.run_id,
                    metrics=inp.metrics,
                    agent_outputs=inp.agent_outputs,
                    search_results=inp.search_results,
                    recommendations=inp.recommendations,
                    structured_outputs=inp.structured_outputs,
                    citations=inp.citations,
                    abstention=inp.abstention,
                )
            ),
        )
    )
    if vector_db is not None or vector_db_getter is not None or retrieval_gateway is not None:
        registry.register(
            ToolSpec(
                name="vector_search",
                description="Retrieve internal brand knowledge chunks from ChromaDB.",
                input_schema=VectorSearchInput,
                output_schema=None,
                permission=ToolPermission.VECTOR_READ,
                timeout_seconds=15.0,
                handler=_run_vector,
            )
        )
    if retrieval_gateway is not None:
        registry.register(
            ToolSpec(
                name="knowledge_search",
                description="Retrieve citation-grounded marketing knowledge via RetrievalGateway (RAG v1/v2).",
                input_schema=KnowledgeSearchInput,
                output_schema=None,
                permission=ToolPermission.VECTOR_READ,
                timeout_seconds=20.0,
                handler=_run_knowledge_search,
            )
        )
    return registry
