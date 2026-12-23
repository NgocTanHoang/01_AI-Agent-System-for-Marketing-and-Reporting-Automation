import { useMemo } from "react"
import { BookOpen, Bot, CheckCircle2, ChevronDown, Database, MinusCircle, Wrench, X } from "lucide-react"
import EvidenceViewer from "./EvidenceViewer"
import { sanitizeTelemetryMessage } from "../utils/textSanitizers"

function extractVectorSources(vectorEvidence) {
  return (vectorEvidence || "")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.includes("Nguồn:") || line.includes("Nguon:") || line.includes("Source:"))
    .map((line) => line.replace(/^---\s*/, "").replace(/---$/, "").trim())
}

function bulletLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean)
}

function formatRouteLabel(route) {
  if (route === "sql") return "SQL Metrics"
  if (route === "vector") return "Knowledge RAG"
  if (route === "hybrid") return "Hybrid (SQL + RAG)"
  return route || "Chưa xác định"
}

function buildProcessSteps(status, routeTrace) {
  const currentStatus = status?.status || "IDLE"
  const agents = status?.agent_status || []
  const route = routeTrace?.route
  const hasAnySession = Boolean(status || route)

  if (!hasAnySession) {
    return [
      { key: "planning", label: "Planning", percent: 0, state: "pending" },
      { key: "retrieving", label: "Retrieving", percent: 0, state: "pending" },
      { key: "calculating", label: "Calculating", percent: 0, state: "pending" },
      { key: "analyzing", label: "Analyzing", percent: 0, state: "pending" },
      { key: "synthesizing", label: "Synthesizing", percent: 0, state: "pending" },
      { key: "completed", label: "Completed", percent: 0, state: "pending" },
    ]
  }

  const routeDone = Boolean(route)
  const evidenceReady = Boolean(routeTrace?.sql_evidence || routeTrace?.vector_evidence)
  const hasMetricsTool = Boolean(routeTrace?.tool_executions?.some((t) => t.tool_name === "compute_metrics" && t.ok))
  const calcSkipped = route === "vector" && !hasMetricsTool && !routeTrace?.sql_evidence
  const calcDone = !calcSkipped && (hasMetricsTool || Boolean(routeTrace?.sql_evidence))

  const synthAgent = agents.find((a) => a.name === "Insight Synthesizer Agent")
  const analysisAgents = agents.filter((a) => a.name !== "Insight Synthesizer Agent")
  const nonSkippedAnalysis = analysisAgents.filter((a) => a.status !== "skipped")
  const completedAnalysis = nonSkippedAnalysis.filter((a) => a.status === "completed")
  const runningAnalysis = nonSkippedAnalysis.filter((a) => a.status === "running")
  const allAnalysisSkipped = analysisAgents.length > 0 && nonSkippedAnalysis.length === 0

  let analyzingStep
  if (allAnalysisSkipped) {
    analyzingStep = { key: "analyzing", label: "Analyzing", percent: 0, state: "skipped" }
  } else if (
    (nonSkippedAnalysis.length > 0 && completedAnalysis.length === nonSkippedAnalysis.length) ||
    synthAgent?.status === "running" ||
    synthAgent?.status === "completed" ||
    currentStatus === "COMPLETED"
  ) {
    analyzingStep = { key: "analyzing", label: "Analyzing", percent: 100, state: "completed" }
  } else if (runningAnalysis.length > 0 || completedAnalysis.length > 0) {
    const ratio = nonSkippedAnalysis.length > 0 ? Math.round((completedAnalysis.length / nonSkippedAnalysis.length) * 100) : 50
    analyzingStep = { key: "analyzing", label: "Analyzing", percent: Math.max(35, Math.min(90, ratio)), state: "running" }
  } else {
    analyzingStep = { key: "analyzing", label: "Analyzing", percent: 0, state: "pending" }
  }

  let calcStep
  if (calcSkipped) {
    calcStep = { key: "calculating", label: "Calculating", percent: 0, state: "skipped" }
  } else if (calcDone) {
    calcStep = { key: "calculating", label: "Calculating", percent: 100, state: "completed" }
  } else if (evidenceReady && currentStatus === "RUNNING") {
    calcStep = { key: "calculating", label: "Calculating", percent: 45, state: "running" }
  } else {
    calcStep = { key: "calculating", label: "Calculating", percent: 0, state: "pending" }
  }

  const synthDone = synthAgent?.status === "completed" || currentStatus === "COMPLETED"
  const synthRunning = !synthDone && synthAgent?.status === "running"
  const synthStep = synthDone
    ? { key: "synthesizing", label: "Synthesizing", percent: 100, state: "completed" }
    : synthRunning
      ? { key: "synthesizing", label: "Synthesizing", percent: 50, state: "running" }
      : { key: "synthesizing", label: "Synthesizing", percent: 0, state: "pending" }

  const completedStep =
    currentStatus === "COMPLETED"
      ? { key: "completed", label: "Completed", percent: 100, state: "completed" }
      : currentStatus === "FAILED"
        ? { key: "completed", label: "Failed", percent: 100, state: "failed" }
        : { key: "completed", label: "Completed", percent: 0, state: "pending" }

  return [
    {
      key: "planning",
      label: "Planning",
      percent: routeDone ? 100 : currentStatus === "RUNNING" ? 30 : 0,
      state: routeDone ? "completed" : currentStatus === "RUNNING" ? "running" : "pending",
    },
    {
      key: "retrieving",
      label: "Retrieving",
      percent: evidenceReady ? 100 : routeDone && currentStatus === "RUNNING" ? 50 : 0,
      state: evidenceReady ? "completed" : routeDone && currentStatus === "RUNNING" ? "running" : "pending",
    },
    calcStep,
    analyzingStep,
    synthStep,
    completedStep,
  ]
}

function StructuredAgentDetails({ structured }) {
  if (!structured || typeof structured !== "object") return null

  const observations = structured.verified_observations || structured.key_findings || []
  const metrics = structured.calculated_metrics || {}
  const frameworks = structured.applied_frameworks || []
  const rationale = structured.framework_applicability_rationale
  const assumptions = structured.assumptions || []
  const missing = structured.missing_information || []
  const recommendations =
    structured.recommendations || structured.budget_recommendations || structured.portfolio_actions || []
  const citationIds = structured.citation_ids || []

  const hasContent =
    observations.length ||
    Object.keys(metrics).length ||
    frameworks.length ||
    rationale ||
    assumptions.length ||
    missing.length ||
    recommendations.length ||
    citationIds.length

  if (!hasContent) return null

  return (
    <details className="mt-2.5 rounded-lg border border-line bg-surface p-2.5 text-xs text-ink-secondary">
      <summary className="cursor-pointer font-medium text-ink-primary select-none flex items-center justify-between gap-2">
        <span>Đầu ra có cấu trúc (Structured Output)</span>
        <ChevronDown className="w-3.5 h-3.5 text-ink-muted shrink-0" />
      </summary>
      <div className="mt-2.5 space-y-2.5 border-t border-line pt-2.5">
        {observations.length ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-tone-success-text">
              verified_observations
            </p>
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {observations.slice(0, 5).map((obs) => (
                <li key={obs} className="break-words">
                  {obs}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {Object.keys(metrics).length ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-accent-text">calculated_metrics</p>
            <div className="mt-1 flex flex-wrap gap-1.5">
              {Object.entries(metrics).map(([k, v]) => (
                <span key={k} className="rounded border border-line bg-elevated px-2 py-0.5 text-[11px]">
                  {k}: <strong className="text-ink-primary">{v ?? "N/A"}</strong>
                </span>
              ))}
            </div>
          </div>
        ) : null}

        {frameworks.length || rationale ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-primary">applied_frameworks</p>
            {frameworks.length ? <p className="mt-1 text-ink-primary">{frameworks.join(", ")}</p> : null}
            {rationale ? <p className="mt-1 text-ink-muted">Rationale: {rationale}</p> : null}
          </div>
        ) : null}

        {assumptions.length ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">assumptions</p>
            <ul className="mt-1 list-disc space-y-1 pl-4 text-ink-muted">
              {assumptions.map((a) => (
                <li key={a} className="break-words">
                  {a}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {missing.length ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-tone-warning-text">
              missing_information
            </p>
            <p className="mt-1 text-tone-warning-text break-words">{missing.join("; ")}</p>
          </div>
        ) : null}

        {recommendations.length ? (
          <div>
            <p className="text-[10px] font-semibold uppercase tracking-wider text-accent-text">recommendations</p>
            <ul className="mt-1 list-disc space-y-1 pl-4">
              {recommendations.slice(0, 4).map((rec) => (
                <li key={rec} className="break-words">
                  {typeof rec === "string" ? rec : JSON.stringify(rec)}
                </li>
              ))}
            </ul>
          </div>
        ) : null}

        {citationIds.length ? (
          <div className="flex flex-wrap gap-1.5 pt-1">
            {citationIds.map((cid) => (
              <span key={cid} className="rounded bg-accent-soft px-2 py-0.5 font-mono text-[10px] text-accent-text">
                {cid}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </details>
  )
}

function TelemetryPanel({
  runId,
  status,
  routeTrace,
  logs,
  citations = [],
  retrievalTrace = null,
  highlightedCitationId = "",
  busy,
  width,
  activeTab = "citations",
  onTabChange,
  onClose,
}) {
  const processSteps = useMemo(() => buildProcessSteps(status, routeTrace), [status, routeTrace])
  const activeSteps = processSteps.filter((step) => step.state !== "skipped")
  const progressPercent = activeSteps.length
    ? Math.round(activeSteps.reduce((sum, step) => sum + step.percent, 0) / activeSteps.length)
    : 0
  const agents = status?.agent_status || []
  const toolExecutions = routeTrace?.tool_executions || []
  const reasoningLogs = (logs || []).filter((entry) => entry.status === "reasoning")
  const toolLogs = (logs || []).filter((entry) => entry.status === "completed" && entry.agent_name !== "Pipeline")
  const vectorSources = extractVectorSources(routeTrace?.vector_evidence)
  const currentState = busy ? "Đang chạy" : status?.status || "IDLE"

  return (
    <aside
      style={width ? { width: `${width}px` } : undefined}
      className="hidden lg:flex lg:flex-col shrink-0 h-full border-l border-line bg-surface overflow-hidden"
      aria-label="Kiểm chứng & Nhật ký AI"
    >
      <div className="p-4 border-b border-line shrink-0 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="text-xs font-semibold uppercase tracking-wide text-ink-primary truncate">
              Kiểm chứng & Nhật ký AI
            </h2>
            <p className="text-[11px] text-ink-muted truncate mt-0.5">
              {runId ? `Phiên #${runId} • ${currentState}` : "Chưa có phiên chạy"}
            </p>
          </div>
          {onClose ? (
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng ngăn kiểm chứng"
              className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-line bg-elevated text-ink-secondary hover:text-ink-primary"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          ) : null}
        </div>

        <div className="grid grid-cols-2 gap-1.5 rounded-lg border border-line bg-elevated p-1" role="tablist">
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "citations"}
            onClick={() => onTabChange?.("citations")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium whitespace-nowrap transition-colors motion-reduce:transition-none ${
              activeTab === "citations"
                ? "bg-surface text-ink-primary shadow-sm border border-line"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <BookOpen className="w-3.5 h-3.5 shrink-0" />
            <span>Nguồn</span>
            {citations.length > 0 ? (
              <span className="rounded-full bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-accent-text tabular-nums">
                {citations.length}
              </span>
            ) : null}
          </button>

          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "agents"}
            onClick={() => onTabChange?.("agents")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-md px-2 py-1.5 text-xs font-medium whitespace-nowrap transition-colors motion-reduce:transition-none ${
              activeTab === "agents"
                ? "bg-surface text-ink-primary shadow-sm border border-line"
                : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <Bot className="w-3.5 h-3.5 shrink-0" />
            <span>Tác nhân</span>
          </button>
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-4">
        {activeTab === "citations" ? (
          <>
            <div className="rounded-lg border border-line bg-elevated px-3 py-2 flex items-center justify-between gap-2 text-xs">
              <span className="text-ink-muted shrink-0">Luồng xử lý</span>
              <span className="font-semibold text-ink-primary truncate">{formatRouteLabel(routeTrace?.route)}</span>
            </div>

            {citations.length > 0 || retrievalTrace ? (
              <EvidenceViewer
                citations={citations}
                retrievalTrace={retrievalTrace}
                highlightedCitationId={highlightedCitationId}
              />
            ) : null}

            {routeTrace?.sql_query ? (
              <details className="rounded-xl border border-line bg-surface p-3.5 text-xs">
                <summary className="cursor-pointer font-semibold text-ink-primary flex items-center justify-between gap-2 select-none">
                  <span className="inline-flex items-center gap-2">
                    <Database className="w-3.5 h-3.5 text-accent-text" />
                    Truy vấn SQL đã thực thi
                  </span>
                  <ChevronDown className="w-3.5 h-3.5 text-ink-muted" />
                </summary>
                <pre className="mt-2.5 rounded-lg border border-line bg-elevated p-3 font-mono text-[11px] leading-relaxed text-ink-secondary whitespace-pre-wrap break-words">
                  {routeTrace.sql_query}
                </pre>
              </details>
            ) : null}

            {!citations.length && vectorSources.length > 0 ? (
              <section className="rounded-xl border border-line bg-surface p-3.5 space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-primary">
                  Nguồn tài liệu tham chiếu
                </h3>
                <ul className="space-y-1.5 text-xs text-ink-secondary">
                  {vectorSources.slice(0, 5).map((source) => (
                    <li
                      key={source}
                      className="rounded-md border border-line bg-elevated px-2.5 py-1.5 text-[11px] break-words"
                    >
                      {source}
                    </li>
                  ))}
                </ul>
              </section>
            ) : null}

            {!citations.length && !retrievalTrace && !routeTrace?.sql_query && !vectorSources.length ? (
              <div className="rounded-xl border border-dashed border-line bg-elevated/50 p-5 text-center text-xs text-ink-muted leading-relaxed">
                Gửi câu hỏi hoặc chọn một phiên phân tích để kiểm tra nguồn tài liệu, trích dẫn và thời gian truy xuất.
              </div>
            ) : null}
          </>
        ) : (
          <>
            <section className="rounded-xl border border-line bg-elevated/50 p-3.5 space-y-3">
              <div className="flex items-center justify-between">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Tiến trình 6 bước SSE</h3>
                <span className="text-xs font-semibold text-ink-primary tabular-nums">{progressPercent}%</span>
              </div>
              <div className="space-y-2.5">
                {processSteps.map((step, idx) => (
                  <div key={step.key} data-process-step={step.key} data-step-state={step.state}>
                    <div className="flex items-center justify-between mb-1">
                      <span
                        className={`text-xs font-medium flex items-center gap-2 ${
                          step.state === "skipped" ? "text-ink-muted" : "text-ink-secondary"
                        }`}
                      >
                        {step.state === "completed" ? (
                          <CheckCircle2 className="w-3.5 h-3.5 text-tone-success" />
                        ) : step.state === "skipped" ? (
                          <MinusCircle className="w-3.5 h-3.5 text-ink-muted" />
                        ) : (
                          <span className="text-[10px] text-ink-muted font-semibold w-3.5 text-center tabular-nums">
                            {idx + 1}
                          </span>
                        )}
                        {step.label}
                      </span>
                      <span className="text-[11px] font-medium text-ink-muted tabular-nums">
                        {step.state === "skipped" ? "Bỏ qua" : `${step.percent}%`}
                      </span>
                    </div>
                    <div className="w-full bg-elevated h-1.5 rounded-full overflow-hidden">
                      <div
                        className={`h-full transition-all duration-300 rounded-full motion-reduce:transition-none ${
                          step.state === "completed"
                            ? "bg-tone-success"
                            : step.state === "failed"
                              ? "bg-tone-danger"
                              : step.state === "skipped"
                                ? "bg-line"
                                : "bg-accent"
                        }`}
                        style={{ width: step.state === "skipped" ? "100%" : `${step.percent}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-primary flex items-center gap-1.5">
                  <Wrench className="w-3.5 h-3.5 text-accent-text" />
                  Công cụ đã gọi
                </h3>
                <span className="text-[11px] text-ink-muted tabular-nums">{toolExecutions.length}</span>
              </div>
              {toolExecutions.length ? (
                <div className="space-y-1.5">
                  {toolExecutions.map((tool, idx) => (
                    <div
                      key={`${tool.tool_name}-${idx}`}
                      className="flex items-center justify-between gap-2 rounded-lg border border-line bg-elevated px-3 py-2 text-xs"
                    >
                      <div className="min-w-0 truncate">
                        <span className="font-semibold text-ink-primary">{tool.tool_name}</span>
                        <span className="ml-1.5 text-[11px] text-ink-muted">({tool.permission || "tool"})</span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className="text-[11px] text-ink-muted tabular-nums">{tool.latency_ms ?? 0} ms</span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            tool.ok
                              ? "bg-tone-success-soft text-tone-success-text"
                              : "bg-tone-danger-soft text-tone-danger-text"
                          }`}
                        >
                          {tool.ok ? "OK" : tool.error_type || "ERROR"}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-ink-muted">Chưa có telemetry thực thi công cụ cho phiên này.</p>
              )}
            </section>

            <section className="space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-primary">
                  Tác nhân Multi-Agent (6+1)
                </h3>
                <span className="text-[11px] text-ink-muted tabular-nums">{agents.length}</span>
              </div>
              {agents.length ? (
                <div className="space-y-2.5">
                  {agents.map((agent) => (
                    <div key={agent.name} className="rounded-lg border border-line bg-elevated p-3 space-y-2">
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-xs font-semibold text-ink-primary truncate">{agent.name}</p>
                          <p className="text-[10px] uppercase tracking-wider text-ink-muted truncate">
                            {agent.provider || "n/a"} / {agent.model || "n/a"} • {agent.latency_ms ?? 0} ms
                          </p>
                        </div>
                        <span
                          className={`shrink-0 rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                            agent.status === "skipped"
                              ? "bg-elevated border border-line text-ink-muted"
                              : agent.status === "completed"
                                ? "bg-tone-success-soft text-tone-success-text"
                                : agent.status === "running"
                                  ? "bg-tone-warning-soft text-tone-warning-text"
                                  : agent.status === "failed"
                                    ? "bg-tone-danger-soft text-tone-danger-text"
                                    : "bg-accent-soft text-accent-text"
                          }`}
                        >
                          {agent.status === "skipped" ? "SKIPPED · Bỏ qua" : agent.status}
                        </span>
                      </div>
                      {bulletLines(agent.summary).length ? (
                        <ul className="space-y-1 text-xs leading-relaxed text-ink-secondary">
                          {bulletLines(agent.summary)
                            .slice(0, 3)
                            .map((line) => (
                              <li key={line} className="rounded border border-line bg-surface px-2.5 py-1.5 break-words">
                                {sanitizeTelemetryMessage(line)}
                              </li>
                            ))}
                        </ul>
                      ) : null}
                      <StructuredAgentDetails structured={agent.structured_data} />
                    </div>
                  ))}
                </div>
              ) : (
                <p className="text-xs text-ink-muted">Chưa có dữ liệu tác nhân cho phiên này.</p>
              )}
            </section>

            {reasoningLogs.length > 0 || toolLogs.length > 0 ? (
              <section className="space-y-2.5 pt-2 border-t border-line">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-ink-primary">
                  Luồng suy nghĩ & Sự kiện
                </h3>
                <div className="space-y-2">
                  {[...reasoningLogs, ...toolLogs].slice(-10).map((entry, index) => (
                    <article
                      key={`${entry.agent_name}-${entry.timestamp}-${index}`}
                      className="rounded-lg border border-line bg-elevated p-2.5 space-y-1"
                    >
                      <p className="text-xs font-semibold text-ink-primary">{entry.agent_name}</p>
                      <p className="text-xs leading-relaxed text-ink-secondary break-words">
                        {sanitizeTelemetryMessage(entry.message)}
                      </p>
                    </article>
                  ))}
                </div>
              </section>
            ) : null}
          </>
        )}
      </div>
    </aside>
  )
}

export default TelemetryPanel
