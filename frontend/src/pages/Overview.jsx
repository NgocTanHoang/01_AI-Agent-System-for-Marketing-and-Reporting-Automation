import { useOutletContext } from "react-router-dom"

function bulletLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean)
}

function formatDate(value) {
  if (!value) return "Not available"
  return new Date(value).toLocaleString()
}

function Overview() {
  const { dashboard, health, modelInfo, runHistory, activeReport, loading } = useOutletContext()
  const cards = dashboard?.kpi_cards || []
  const topCards = cards.slice(0, 6)
  const highlights = [
    ...bulletLines(dashboard?.agent_status?.[0]?.summary),
    ...bulletLines(dashboard?.agent_status?.[4]?.summary),
  ].slice(0, 4)
  const recommendation = dashboard?.recommendations?.[0]
  const reportPreview = String(activeReport?.content || "").split("\n").slice(0, 18).join("\n")

  return (
    <div className="space-y-6">
      <section className="grid gap-6 xl:grid-cols-[1.2fr_0.8fr]" data-screen="overview-hero">
        <div className="rounded-[28px] border border-white/10 bg-gradient-to-br from-blue-500/20 via-slate-900/80 to-violet-500/10 p-7 shadow-[0_0_50px_rgba(37,99,235,0.16)]">
          <p className="text-xs uppercase tracking-[0.24em] text-blue-200">Overview</p>
          <h2 className="mt-4 font-headline text-4xl font-bold text-white">Executive-ready AI marketing intelligence</h2>
          <p className="mt-4 max-w-3xl text-sm leading-7 text-slate-300">
            The system combines deterministic KPI computation, agent-based strategy analysis, market-signal research, and automated executive reporting.
            Each pipeline run persists analytics artifacts, recommendations, and reports for inspection from the dashboard.
          </p>
          <div className="mt-6 grid gap-4 sm:grid-cols-3">
            <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Pipeline status</p>
              <p className="mt-2 text-lg font-semibold text-white">{dashboard?.last_run?.status || health?.pipeline_status || "IDLE"}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Latest run</p>
              <p className="mt-2 text-lg font-semibold text-white">{dashboard?.last_run?.run_id || runHistory?.[0]?.run_id || "N/A"}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Mode</p>
              <p className="mt-2 text-lg font-semibold text-white">{modelInfo?.router?.mock_mode ? "Deterministic mock" : "Live providers"}</p>
            </div>
          </div>
        </div>

        <div className="rounded-[28px] border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
          <p className="text-xs uppercase tracking-[0.22em] text-slate-400">Latest run facts</p>
          <dl className="mt-5 space-y-4 text-sm text-slate-300">
            <div className="flex justify-between gap-4">
              <dt>Completed at</dt>
              <dd className="text-right">{formatDate(dashboard?.last_run?.completed_at)}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt>Saved reports</dt>
              <dd>{health?.processed_reports ?? 0}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt>Primary model</dt>
              <dd className="text-right">{modelInfo?.primary_model?.name || "N/A"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt>Fallback provider</dt>
              <dd className="text-right">{modelInfo?.backup_provider?.name || "N/A"}</dd>
            </div>
            <div className="flex justify-between gap-4">
              <dt>Latest report</dt>
              <dd className="max-w-[220px] truncate text-right">{health?.latest_report || "None"}</dd>
            </div>
          </dl>
          <div className="mt-6 rounded-2xl border border-emerald-400/20 bg-emerald-500/10 p-4 text-sm text-emerald-100">
            {loading ? "Loading current intelligence snapshot..." : "Dashboard data, run history, and report artifacts are loaded from persisted pipeline outputs."}
          </div>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-3" data-screen="kpi-cards">
        {topCards.length ? (
          topCards.map((card) => (
            <div key={card.key} className="rounded-3xl border border-white/10 bg-white/5 p-5 backdrop-blur-xl">
              <p className="text-xs uppercase tracking-[0.2em] text-slate-400">{card.label}</p>
              <p className="mt-3 font-headline text-3xl font-bold text-white">{card.display_value}</p>
              <p className={`mt-2 text-sm ${card.status === "missing" ? "text-amber-300" : "text-slate-400"}`}>{card.description}</p>
            </div>
          ))
        ) : (
          <div className="rounded-3xl border border-dashed border-white/10 bg-white/5 p-5 text-sm text-slate-400">
            No KPI snapshot is available yet. Run the pipeline to populate the executive dashboard.
          </div>
        )}
      </section>

      <section className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr_1fr]" data-screen="overview-details">
        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
          <h3 className="font-headline text-2xl font-bold text-white">Strategic Highlights</h3>
          <div className="mt-5 space-y-3">
            {highlights.map((item) => (
              <div key={item} className="rounded-2xl border border-white/10 bg-[#0f1220] p-4 text-sm leading-6 text-slate-300">
                {item}
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
          <h3 className="font-headline text-2xl font-bold text-white">Priority Recommendation</h3>
          {recommendation ? (
            <div className="mt-5 rounded-2xl border border-blue-400/20 bg-blue-500/10 p-5">
              <p className="text-lg font-semibold text-white">{recommendation.campaign_name}</p>
              <p className="mt-3 text-sm leading-7 text-slate-200">{recommendation.rationale}</p>
              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div className="rounded-2xl bg-[#0f1220] p-4 text-sm text-slate-300">
                  <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Execution</p>
                  <p className="mt-2">{recommendation.channel}</p>
                  <p className="mt-2">{recommendation.budget_suggestion}</p>
                </div>
                <div className="rounded-2xl bg-[#0f1220] p-4 text-sm text-slate-300">
                  <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Expected impact</p>
                  <p className="mt-2">{recommendation.expected_impact}</p>
                  <p className="mt-2 text-slate-400">Confidence: {recommendation.confidence_level}</p>
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-5 text-sm text-slate-400">Run the pipeline to generate strategic recommendations.</p>
          )}
        </div>

        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
          <h3 className="font-headline text-2xl font-bold text-white">Latest Report Preview</h3>
          <pre className="mt-5 max-h-[420px] overflow-auto whitespace-pre-wrap rounded-2xl border border-white/10 bg-[#0f1220] p-4 text-sm leading-6 text-slate-300">
            {reportPreview || "Select or generate a report to preview the executive output."}
          </pre>
        </div>
      </section>

      <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="run-history">
        <div className="flex items-center justify-between gap-4">
          <h3 className="font-headline text-2xl font-bold text-white">Recent Pipeline Runs</h3>
          <span className="text-xs uppercase tracking-[0.2em] text-slate-500">Persisted artifacts</span>
        </div>
        <div className="mt-5 overflow-x-auto">
          <table className="min-w-full text-left text-sm text-slate-300">
            <thead>
              <tr className="border-b border-white/10 text-xs uppercase tracking-[0.18em] text-slate-500">
                <th className="px-3 py-3">Run ID</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3">Started</th>
                <th className="px-3 py-3">Completed</th>
                <th className="px-3 py-3">Report</th>
              </tr>
            </thead>
            <tbody>
              {runHistory.map((run) => (
                <tr key={run.run_id} className="border-b border-white/5">
                  <td className="px-3 py-3 font-semibold text-white">{run.run_id}</td>
                  <td className="px-3 py-3">{run.status}</td>
                  <td className="px-3 py-3">{formatDate(run.started_at)}</td>
                  <td className="px-3 py-3">{formatDate(run.completed_at)}</td>
                  <td className="px-3 py-3">{run.report_exists ? "Available" : "Missing"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

export default Overview
