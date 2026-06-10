import { useCallback, useEffect, useMemo, useState } from "react"
import { NavLink, Outlet } from "react-router-dom"
import { api, buildStreamUrl } from "../api/api"

const NAV_ITEMS = [
  { to: "/overview", label: "Overview", icon: "OV" },
  { to: "/analytics", label: "Analytics", icon: "AN" },
  { to: "/agents", label: "Agent Runs", icon: "AR" },
  { to: "/research", label: "Market Signals", icon: "MS" },
  { to: "/reports", label: "Reports", icon: "RP" },
]

function Layout() {
  const [health, setHealth] = useState(null)
  const [modelInfo, setModelInfo] = useState(null)
  const [status, setStatus] = useState(null)
  const [dashboard, setDashboard] = useState(null)
  const [reports, setReports] = useState([])
  const [runHistory, setRunHistory] = useState([])
  const [logs, setLogs] = useState([])
  const [activeReport, setActiveReport] = useState(null)
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const runId = status?.run_id || dashboard?.last_run?.run_id || runHistory?.[0]?.run_id || ""

  const loadAll = useCallback(async () => {
    setLoading(true)
    setError("")
    try {
      const [healthData, modelData, statusData, dashboardData, reportData, historyData] = await Promise.all([
        api.health(),
        api.modelInfo(),
        api.pipelineStatus(),
        api.dashboardData(),
        api.reports(),
        api.runHistory(8),
      ])
      const effectiveRunId = statusData?.run_id || dashboardData?.last_run?.run_id || historyData?.runs?.[0]?.run_id || ""
      const logData = await api.agentLogs(effectiveRunId)

      setHealth(healthData)
      setModelInfo(modelData)
      setStatus(statusData)
      setDashboard(dashboardData)
      setReports(reportData.reports || [])
      setRunHistory(historyData.runs || [])
      setLogs(logData.logs || [])
    } catch (loadError) {
      console.error(loadError)
      setError(loadError.message || "Failed to load dashboard data.")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadAll().catch(console.error)
    }, 0)
    return () => window.clearTimeout(timer)
  }, [loadAll])

  useEffect(() => {
    if (reports.length === 0) {
      if (activeReport) {
        setActiveReport(null)
      }
      return
    }
    if (!activeReport || !reports.some((report) => report.id === activeReport.id) || activeReport.id !== reports[0].id) {
      api.report(reports[0].id).then(setActiveReport).catch(console.error)
    }
  }, [reports, activeReport, setActiveReport])

  useEffect(() => {
    if (!status || status.status !== "RUNNING") {
      return undefined
    }

    const statusSource = new EventSource(buildStreamUrl("/api/stream/pipeline-status"))
    const logsSource = new EventSource(buildStreamUrl(`/api/stream/agent-logs${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`))

    statusSource.onmessage = (event) => {
      const payload = JSON.parse(event.data)
      setStatus(payload)
      if (payload.status !== "RUNNING") {
        loadAll().catch(console.error)
      }
    }
    logsSource.onmessage = (event) => {
      const payload = JSON.parse(event.data)
      setLogs(payload.logs || [])
    }
    statusSource.onerror = () => statusSource.close()
    logsSource.onerror = () => logsSource.close()

    return () => {
      statusSource.close()
      logsSource.close()
    }
  }, [loadAll, runId, status])

  const runPipeline = useCallback(async () => {
    setBusy(true)
    setError("")
    try {
      await api.runPipeline()
      await loadAll()
    } catch (runError) {
      console.error(runError)
      setError(runError.message || "Failed to start the pipeline.")
      window.alert(runError.message)
    } finally {
      setBusy(false)
    }
  }, [loadAll])

  const modeLabel = modelInfo?.router?.mock_mode ? "Mock mode" : "Live mode"
  const activeModel = modelInfo?.primary_model?.name || "Not configured"

  const context = useMemo(
    () => ({
      health,
      modelInfo,
      status,
      dashboard,
      reports,
      runHistory,
      logs,
      activeReport,
      setActiveReport,
      refresh: loadAll,
      runPipeline,
      busy,
      loading,
      error,
    }),
    [health, modelInfo, status, dashboard, reports, runHistory, logs, activeReport, loadAll, runPipeline, busy, loading, error],
  )

  return (
    <div className="min-h-screen bg-[#080a10] text-white">
      <div className="mx-auto flex min-h-screen max-w-[1600px]">
        <aside className="hidden w-80 border-r border-white/10 bg-white/5 p-6 backdrop-blur-xl lg:block">
          <div className="mb-10 rounded-3xl border border-white/10 bg-gradient-to-br from-slate-900/70 to-slate-950/70 p-5 shadow-[0_0_40px_rgba(37,99,235,0.12)]">
            <p className="font-headline text-3xl font-bold text-white">AI Marketing Intelligence</p>
            <p className="mt-2 text-sm text-slate-400">AI marketing intelligence command center for KPI diagnostics, agent orchestration, and executive reporting.</p>
          </div>

          <nav className="space-y-3">
            {NAV_ITEMS.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-2xl px-4 py-3 text-sm transition ${isActive ? "bg-gradient-to-r from-blue-500/25 to-violet-500/25 text-white shadow-[0_0_20px_rgba(99,102,241,0.25)]" : "text-slate-300 hover:bg-white/5"}`
                }
              >
                <span className="flex h-8 w-8 items-center justify-center rounded-full border border-white/10 text-[11px] font-semibold">{item.icon}</span>
                <span>{item.label}</span>
              </NavLink>
            ))}
          </nav>

          <div className="mt-8 space-y-4 rounded-3xl border border-white/10 bg-[#0f1220] p-5">
            <div>
              <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Runtime mode</p>
              <p className="mt-2 text-sm font-semibold text-white">{modeLabel}</p>
            </div>
            <div>
              <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Primary model</p>
              <p className="mt-2 text-sm font-semibold text-white">{activeModel}</p>
            </div>
            <div>
              <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Latest run</p>
              <p className="mt-2 text-sm font-semibold text-white">{runId || "No completed run yet"}</p>
            </div>
          </div>
        </aside>

        <div className="flex-1">
          <header className="sticky top-0 z-20 border-b border-white/10 bg-[#080a10]/80 px-4 py-4 backdrop-blur-xl md:px-8">
            <div className="flex flex-col gap-4 xl:flex-row xl:items-center xl:justify-between">
              <div>
                <h1 className="font-headline text-2xl font-bold tracking-tight text-white">AI Marketing Intelligence Dashboard</h1>
                <p className="text-sm text-slate-400">Multi-agent analytics, market signals, and executive reporting in one production-style MVP.</p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <div className="rounded-full border border-emerald-400/20 bg-emerald-500/10 px-4 py-2 text-xs text-emerald-100">
                  {modeLabel}
                </div>
                <div className="rounded-full border border-blue-400/30 bg-blue-500/10 px-4 py-2 text-xs text-blue-100">
                  Pipeline: {status?.status || "IDLE"}
                </div>
                <button
                  type="button"
                  onClick={runPipeline}
                  disabled={busy || status?.status === "RUNNING"}
                  className="rounded-2xl bg-gradient-to-r from-blue-500 to-violet-500 px-5 py-3 text-sm font-semibold text-white shadow-[0_0_30px_rgba(79,70,229,0.35)] disabled:cursor-not-allowed disabled:opacity-60"
                >
                  {busy || status?.status === "RUNNING" ? "Pipeline Running..." : "Run Intelligence Pipeline"}
                </button>
              </div>
            </div>
            {error ? (
              <div className="mt-4 rounded-2xl border border-rose-400/20 bg-rose-500/10 px-4 py-3 text-sm text-rose-100">{error}</div>
            ) : null}
          </header>

          <main className="px-4 pb-28 pt-6 md:px-8">
            <Outlet context={context} />
          </main>

          <nav className="fixed bottom-0 left-0 right-0 z-30 border-t border-white/10 bg-[#080a10]/95 px-3 py-2 backdrop-blur-xl lg:hidden">
            <div className="mx-auto flex max-w-xl justify-between gap-2 overflow-x-auto">
              {NAV_ITEMS.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) =>
                    `flex min-w-[72px] flex-col items-center gap-1 rounded-2xl px-3 py-2 text-[11px] ${isActive ? "text-blue-300" : "text-slate-400"}`
                  }
                >
                  <span className="font-semibold">{item.icon}</span>
                  <span className="text-center">{item.label}</span>
                </NavLink>
              ))}
            </div>
          </nav>
        </div>
      </div>
    </div>
  )
}

export default Layout
