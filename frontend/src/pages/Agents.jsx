import { useOutletContext } from "react-router-dom"
import EvidenceViewer from "../components/EvidenceViewer"
import AbstentionBanner from "../components/AbstentionBanner"
import { sanitizeTelemetryMessage } from "../utils/textSanitizers"

function bulletLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean)
}

function formatDate(value) {
  if (!value) return "Chưa có"
  return new Date(value).toLocaleString("vi-VN")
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

  return (
    <div className="mt-4 space-y-3 rounded-lg border border-line bg-surface p-3.5 text-xs text-ink-secondary">
      {observations.length ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-tone-success-text">Verified Observations</p>
          <ul className="mt-1.5 list-disc space-y-1 pl-4">
            {observations.slice(0, 5).map((obs) => (
              <li key={obs}>{obs}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {Object.keys(metrics).length ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-accent-text">Calculated Metrics</p>
          <div className="mt-1.5 flex flex-wrap gap-2">
            {Object.entries(metrics).map(([k, v]) => (
              <span key={k} className="rounded-md border border-line bg-elevated px-2.5 py-1">
                {k}: <strong className="text-ink-primary">{v ?? "N/A"}</strong>
              </span>
            ))}
          </div>
        </div>
      ) : null}

      {frameworks.length || rationale ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-ink-primary">Applied Frameworks</p>
          {frameworks.length ? <p className="mt-1 text-ink-primary">{frameworks.join(", ")}</p> : null}
          {rationale ? <p className="mt-1 text-ink-muted">Rationale: {rationale}</p> : null}
        </div>
      ) : null}

      {assumptions.length ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-ink-muted">Assumptions</p>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-ink-muted">
            {assumptions.map((a) => (
              <li key={a}>{a}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {missing.length ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-tone-warning-text">Missing Information</p>
          <p className="mt-1 text-tone-warning-text">{missing.join("; ")}</p>
        </div>
      ) : null}

      {recommendations.length ? (
        <div>
          <p className="font-semibold uppercase tracking-wider text-accent-text">Recommendations</p>
          <ul className="mt-1 list-disc space-y-1 pl-4">
            {recommendations.slice(0, 4).map((rec) => (
              <li key={rec}>{rec}</li>
            ))}
          </ul>
        </div>
      ) : null}

      {citationIds.length ? (
        <div className="flex flex-wrap gap-1.5 pt-1">
          {citationIds.map((cid) => (
            <span key={cid} className="rounded bg-accent-soft px-2 py-0.5 font-mono text-[11px] text-accent-text">
              {cid}
            </span>
          ))}
        </div>
      ) : null}
    </div>
  )
}

function Agents() {
  const { dashboard, logs, status, runHistory, reopenRun } = useOutletContext()
  const agents = dashboard?.agent_status || status?.agent_status || []
  const isLive = status?.status === "RUNNING"
  const routeTrace = dashboard?.route_trace || status?.route_trace || {}
  const toolExecutions = routeTrace?.tool_executions || []
  const citations = dashboard?.citations || status?.citations || []
  const abstention = dashboard?.abstention || status?.abstention || null
  const retrievalTrace = dashboard?.retrieval_trace || status?.retrieval_trace || null

  return (
    <div className="grid gap-6 xl:grid-cols-[0.95fr_1.05fr]">
      <section className="rounded-xl border border-line bg-surface p-5" data-screen="agent-status">
        <div className="flex items-center justify-between gap-4">
          <h2 className="text-lg font-semibold text-ink-primary">Giám sát tác nhân AI</h2>
          <span
            className={`rounded-full border px-3 py-0.5 text-[11px] font-semibold uppercase tracking-wider ${
              isLive
                ? "border-tone-success/30 bg-tone-success-soft text-tone-success-text"
                : "border-line bg-elevated text-ink-muted"
            }`}
          >
            {isLive ? "SSE live" : "Persisted run"}
          </span>
        </div>

        <div className="mt-4 space-y-4">
          <AbstentionBanner abstention={abstention} />
          <EvidenceViewer citations={citations} retrievalTrace={retrievalTrace} />
        </div>

        <div className="mt-5 space-y-3">
          {agents.length ? (
            agents.map((agent) => (
              <div key={agent.name} className="rounded-lg border border-line bg-elevated p-4">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <p className="text-sm font-semibold text-ink-primary">{agent.name}</p>
                    <p className="mt-0.5 text-[11px] uppercase tracking-wider text-ink-muted">
                      {agent.provider || "n/a"} / {agent.model || "n/a"}
                    </p>
                  </div>
                  <span className="self-start rounded-full bg-accent-soft px-2.5 py-0.5 text-[11px] font-semibold uppercase text-accent-text">
                    {agent.status}
                  </span>
                </div>
                {bulletLines(agent.summary).length ? (
                  <ul className="mt-3 space-y-1.5 text-xs leading-relaxed text-ink-secondary">
                    {bulletLines(agent.summary).map((line) => (
                      <li key={line} className="rounded-md border border-line bg-surface px-3 py-2">
                        {line}
                      </li>
                    ))}
                  </ul>
                ) : null}
                <StructuredAgentDetails structured={agent.structured_data} />
                <p className="mt-3 text-[11px] text-ink-muted tabular-nums">
                  Latency: {agent.latency_ms ?? 0} ms {agent.error ? `| Ghi chú: ${agent.error}` : ""}
                </p>
              </div>
            ))
          ) : (
            <div className="rounded-lg border border-dashed border-line bg-elevated p-6 text-sm text-ink-muted">
              Chưa có dữ liệu chạy tác nhân. Hãy chạy Pipeline để kiểm tra chi tiết.
            </div>
          )}
        </div>
      </section>

      <section className="space-y-6">
        <div className="rounded-xl border border-line bg-surface p-5" data-screen="tool-executions">
          <h2 className="text-lg font-semibold text-ink-primary">Công cụ đã thực thi</h2>
          <div className="mt-4 space-y-2">
            {toolExecutions.length ? (
              toolExecutions.map((tool, idx) => (
                <div
                  key={`${tool.tool_name}-${idx}`}
                  className="flex items-center justify-between rounded-lg border border-line bg-elevated px-3.5 py-2.5 text-xs"
                >
                  <div>
                    <span className="font-semibold text-ink-primary">{tool.tool_name}</span>
                    <span className="ml-2 text-ink-muted">({tool.permission || "tool"})</span>
                  </div>
                  <div className="flex items-center gap-3">
                    <span className="text-ink-muted tabular-nums">{tool.latency_ms ?? 0} ms</span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 font-semibold ${
                        tool.ok
                          ? "bg-tone-success-soft text-tone-success-text"
                          : "bg-tone-danger-soft text-tone-danger-text"
                      }`}
                    >
                      {tool.ok ? "OK" : tool.error_type || "ERROR"}
                    </span>
                  </div>
                </div>
              ))
            ) : (
              <p className="text-sm text-ink-muted">Chưa có telemetry thực thi công cụ cho phiên này.</p>
            )}
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-5" data-screen="agent-timeline">
          <h2 className="text-lg font-semibold text-ink-primary">Lịch sử Run Timeline</h2>
          <div className="mt-4 space-y-3">
            {runHistory.map((run) => (
              <div key={run.run_id} className="rounded-lg border border-line bg-elevated p-3.5">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <p className="font-mono text-sm font-semibold text-ink-primary">Run {run.run_id}</p>
                  <div className="flex items-center gap-2">
                    <span className="rounded-full border border-line bg-surface px-2.5 py-0.5 text-[11px] font-semibold uppercase text-ink-secondary">
                      {run.status}
                    </span>
                    {reopenRun ? (
                      <button
                        type="button"
                        onClick={() => reopenRun(run.run_id)}
                        className="rounded-md border border-accent/30 bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-text hover:bg-accent/15"
                      >
                        Mở lại
                      </button>
                    ) : null}
                  </div>
                </div>
                <p className="mt-2 text-xs text-ink-muted tabular-nums">Bắt đầu: {formatDate(run.started_at)}</p>
                <p className="mt-0.5 text-xs text-ink-muted tabular-nums">Hoàn tất: {formatDate(run.completed_at)}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-5" data-screen="route-trace">
          <h2 className="text-lg font-semibold text-ink-primary">Route Trace</h2>
          <div className="mt-4 space-y-3 text-xs text-ink-secondary">
            <div className="rounded-lg border border-line bg-elevated p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Luồng đã chọn</p>
              <p className="mt-1.5 font-semibold text-ink-primary">{routeTrace.route || "Chưa xác định"}</p>
            </div>
            <div className="rounded-lg border border-line bg-elevated p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">SQL Evidence</p>
              <pre className="mt-1.5 overflow-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-ink-secondary">
                {routeTrace.sql_evidence || routeTrace.sql_query || "Không có SQL evidence."}
              </pre>
            </div>
            <div className="rounded-lg border border-line bg-elevated p-3.5">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Vector Evidence</p>
              <pre className="mt-1.5 overflow-auto whitespace-pre-wrap font-mono text-xs leading-relaxed text-ink-secondary">
                {sanitizeTelemetryMessage(routeTrace.vector_evidence) || "Không có Vector evidence."}
              </pre>
            </div>
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-5" data-screen="agent-log-stream">
          <h2 className="text-lg font-semibold text-ink-primary">Nhật ký thực thi (Execution Log Stream)</h2>
          <div className="mt-4 max-h-[460px] space-y-2.5 overflow-auto pr-1">
            {logs.map((log, index) => (
              <div key={`${log.timestamp}-${index}`} className="rounded-lg border border-line bg-elevated p-3.5">
                <div className="flex items-center justify-between gap-4">
                  <p className="text-xs font-semibold text-ink-primary">{log.agent_name}</p>
                  <span className="text-[11px] text-ink-muted tabular-nums">
                    {new Date(log.timestamp).toLocaleString("vi-VN")}
                  </span>
                </div>
                <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary break-words">
                  {sanitizeTelemetryMessage(log.message)}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  )
}

export default Agents
