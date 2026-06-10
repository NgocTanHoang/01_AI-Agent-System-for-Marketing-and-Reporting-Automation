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

function Agents() {
  const { dashboard, logs, status, runHistory } = useOutletContext()
  const agents = dashboard?.agent_status || status?.agent_status || []
  const isLive = status?.status === "RUNNING"
  const routeTrace = dashboard?.route_trace || status?.route_trace || {}

  return (
    <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
      <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="agent-status">
        <div className="flex items-center justify-between gap-4">
          <h2 className="font-headline text-2xl font-bold text-white">Agent Responsibilities</h2>
          <span className={`rounded-full px-3 py-1 text-xs uppercase tracking-[0.18em] ${isLive ? "border border-emerald-400/20 bg-emerald-500/10 text-emerald-100" : "border border-white/10 bg-white/5 text-slate-400"}`}>
            {isLive ? "SSE live" : "Persisted run"}
          </span>
        </div>
        <div className="mt-6 space-y-4">
          {agents.map((agent) => (
            <div key={agent.name} className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className="font-semibold text-white">{agent.name}</p>
                  <p className="mt-1 text-xs uppercase tracking-[0.18em] text-slate-500">{agent.provider || "n/a"} / {agent.model || "n/a"}</p>
                </div>
                <span className="rounded-full bg-blue-500/15 px-3 py-1 text-xs uppercase tracking-[0.2em] text-blue-200">{agent.status}</span>
              </div>
              <ul className="mt-4 space-y-2 text-sm leading-6 text-slate-300">
                {bulletLines(agent.summary).map((line) => (
                  <li key={line} className="rounded-xl border border-white/5 bg-white/5 px-3 py-2">{line}</li>
                ))}
              </ul>
              <p className="mt-3 text-xs text-slate-500">Latency: {agent.latency_ms ?? 0} ms {agent.error ? `| Note: ${agent.error}` : ""}</p>
            </div>
          ))}
        </div>
      </section>

      <section className="space-y-6">
        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="agent-timeline">
          <h2 className="font-headline text-2xl font-bold text-white">Run Timeline</h2>
          <div className="mt-6 space-y-4">
            {runHistory.map((run) => (
              <div key={run.run_id} className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                  <p className="font-semibold text-white">Run {run.run_id}</p>
                  <span className="rounded-full bg-white/5 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">{run.status}</span>
                </div>
                <p className="mt-3 text-sm text-slate-400">Started: {formatDate(run.started_at)}</p>
                <p className="mt-1 text-sm text-slate-400">Completed: {formatDate(run.completed_at)}</p>
              </div>
            ))}
          </div>
        </div>

        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="route-trace">
          <h2 className="font-headline text-2xl font-bold text-white">Route Trace</h2>
          <div className="mt-5 space-y-3 text-sm text-slate-300">
            <div className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Selected route</p>
              <p className="mt-2 font-semibold text-white">{routeTrace.route || "Not available"}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">SQL evidence</p>
              <pre className="mt-2 overflow-auto whitespace-pre-wrap text-sm leading-6 text-slate-300">{routeTrace.sql_evidence || routeTrace.sql_query || "No SQL evidence captured for this run."}</pre>
            </div>
            <div className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Vector evidence</p>
              <pre className="mt-2 overflow-auto whitespace-pre-wrap text-sm leading-6 text-slate-300">{routeTrace.vector_evidence || "No vector evidence captured for this run."}</pre>
            </div>
          </div>
        </div>

        <div className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="agent-log-stream">
          <h2 className="font-headline text-2xl font-bold text-white">Execution Log Stream</h2>
          <div className="mt-6 max-h-[520px] space-y-3 overflow-auto pr-2">
            {logs.map((log, index) => (
              <div key={`${log.timestamp}-${index}`} className="rounded-2xl border border-white/10 bg-[#0f1220] p-4">
                <div className="flex items-center justify-between gap-4">
                  <p className="text-sm font-semibold text-white">{log.agent_name}</p>
                  <span className="text-xs text-slate-500">{new Date(log.timestamp).toLocaleString()}</span>
                </div>
                <p className="mt-2 text-sm leading-6 text-slate-300">{log.message}</p>
              </div>
            ))}
          </div>
        </div>
      </section>
    </div>
  )
}

export default Agents
