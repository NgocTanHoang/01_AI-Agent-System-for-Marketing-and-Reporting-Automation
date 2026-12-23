import { useCallback, useEffect, useMemo, useState } from "react"
import { NavLink, Outlet, useLocation } from "react-router-dom"
import {
  BookOpen,
  FileText,
  LayoutDashboard,
  MessageSquare,
  PanelLeftClose,
  PanelLeftOpen,
  Play,
  Settings as SettingsIcon,
} from "lucide-react"
import { api, buildStreamUrl } from "../api/api"
import { formatLocalDateTime } from "../utils/dates"
import { resolveActualModelInfo } from "../utils/formatters"
import ThemeToggleButton from "../components/ThemeToggleButton"
import ToastContainer from "../components/ToastContainer"

const NAV_STORAGE_KEY = "aimi_nav_sidebar_collapsed"

const BUSINESS_NAV_ITEMS = [
  { to: "/", label: "AI Workspace", shortLabel: "Workspace", icon: MessageSquare, end: true },
  { to: "/dashboard/overview", label: "Bảng điều hành KPI", shortLabel: "Điều hành", icon: LayoutDashboard },
  { to: "/dashboard/reports", label: "Thư viện Báo cáo", shortLabel: "Báo cáo", icon: FileText },
]

const ADMIN_NAV_ITEMS = [
  { to: "/dashboard/knowledge", label: "Kho tri thức", shortLabel: "Tri thức", icon: BookOpen },
  { to: "/dashboard/settings", label: "Cài đặt Hệ thống", shortLabel: "Cài đặt", icon: SettingsIcon },
]

const ALL_NAV_ITEMS = [...BUSINESS_NAV_ITEMS, ...ADMIN_NAV_ITEMS]

const PAGE_TITLES = {
  "/dashboard/overview": "Bảng điều hành Marketing & Kinh doanh",
  "/dashboard/reports": "Thư viện Báo cáo Điều hành",
  "/dashboard/knowledge": "Quản trị Kho tri thức",
  "/dashboard/settings": "Cài đặt Hệ thống",
}

function readNavCollapsed() {
  try {
    const raw = window.localStorage.getItem(NAV_STORAGE_KEY)
    if (raw !== null) return raw === "true"
  } catch {
    // ignore storage errors
  }
  const vw = typeof window !== "undefined" ? window.innerWidth : 1440
  const isRoot = typeof window !== "undefined" && window.location.pathname === "/"
  return isRoot && vw < 1280
}

function Layout() {
  const location = useLocation()
  const isWorkspace = location.pathname === "/"
  const [navCollapsed, setNavCollapsed] = useState(readNavCollapsed)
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
  const [toasts, setToasts] = useState([])

  const latestCompletedRunId =
    dashboard?.last_run?.run_id ||
    (status?.status === "COMPLETED" ? status?.run_id : "") ||
    runHistory?.[0]?.run_id ||
    ""
  const activeRunningRunId = status?.status === "RUNNING" ? status?.run_id || "" : ""
  const runId = activeRunningRunId || latestCompletedRunId
  const reportCount = Math.max(reports.length, Number(health?.processed_reports ?? 0))

  const toggleNavCollapsed = useCallback(() => {
    setNavCollapsed((prev) => {
      const next = !prev
      try {
        window.localStorage.setItem(NAV_STORAGE_KEY, String(next))
      } catch {
        // ignore
      }
      return next
    })
  }, [])

  const dismissToast = useCallback((id) => {
    setToasts((prev) => prev.filter((item) => item.id !== id))
  }, [])

  const notify = useCallback((type, message) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
    setToasts((prev) => [...prev, { id, type, message }])
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((item) => item.id !== id))
    }, 4500)
  }, [])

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
      const nextReports = reportData.reports || []

      setHealth(healthData)
      setModelInfo(modelData)
      setStatus(statusData)
      setDashboard(dashboardData)
      setReports(nextReports)
      setRunHistory(historyData.runs || [])
      setLogs(logData.logs || [])

      if (nextReports.length === 0) {
        setActiveReport(null)
      } else {
        setActiveReport((prev) => {
          const stillExists = prev && nextReports.some((report) => report.id === prev.id)
          if (stillExists) {
            return prev
          }
          api.report(nextReports[0].id).then(setActiveReport).catch(() => null)
          return prev
        })
      }
    } catch (loadError) {
      setError(loadError.message || "Không thể tải dữ liệu Dashboard.")
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      loadAll().catch(() => null)
    }, 0)
    return () => window.clearTimeout(timer)
  }, [loadAll])

  const isRunning = status?.status === "RUNNING"

  useEffect(() => {
    if (!isRunning) {
      return undefined
    }

    const statusUrl = buildStreamUrl(`/api/stream/pipeline-status${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`)
    const logsUrl = buildStreamUrl(`/api/stream/agent-logs${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`)
    const statusSource = new EventSource(statusUrl)
    const logsSource = new EventSource(logsUrl)

    statusSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data)
        setStatus(payload)
        if (payload.status !== "RUNNING") {
          loadAll().catch(() => null)
          if (payload.status === "COMPLETED") {
            notify("success", "Đã cập nhật phân tích hoàn tất.")
          }
        }
      } catch {
        // Ignore malformed SSE frame
      }
    }
    logsSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data)
        setLogs(payload.logs || [])
      } catch {
        // Ignore malformed SSE frame
      }
    }
    statusSource.onerror = () => {
      statusSource.close()
      loadAll().catch(() => null)
    }
    logsSource.onerror = () => logsSource.close()

    return () => {
      statusSource.close()
      logsSource.close()
    }
  }, [isRunning, runId, loadAll, notify])

  const runPipeline = useCallback(async () => {
    setBusy(true)
    setError("")
    try {
      await api.runPipeline()
      await loadAll()
      notify("info", "Đã khởi chạy cập nhật phân tích...")
    } catch (runError) {
      setError(runError.message || "Không thể khởi chạy pipeline.")
      notify("error", runError.message || "Không thể khởi chạy pipeline.")
    } finally {
      setBusy(false)
    }
  }, [loadAll, notify])

  const reopenRun = useCallback(
    async (targetRunId) => {
      if (!targetRunId) return
      try {
        const detail = await api.runDetail(targetRunId)
        if (detail.dashboard_data && Object.keys(detail.dashboard_data).length > 0) {
          setDashboard(detail.dashboard_data)
        }
        if (Array.isArray(detail.agent_logs)) {
          setLogs(detail.agent_logs)
        }
        if (detail.report_markdown) {
          setActiveReport({
            id: targetRunId,
            run_id: targetRunId,
            filename: `${targetRunId}.md`,
            content: detail.report_markdown,
            created_at: detail.dashboard_data?.last_run?.completed_at || new Date().toISOString(),
          })
        }
        notify("success", `Đã mở lại phiên ${targetRunId}.`)
      } catch (err) {
        notify("error", err.message || `Không thể mở lại phiên ${targetRunId}.`)
      }
    },
    [notify],
  )

  const modeLabel = modelInfo?.router?.mock_mode ? "Mock mode" : "Live mode"
  const resolvedModel = useMemo(
    () => resolveActualModelInfo(dashboard, status, modelInfo),
    [dashboard, status, modelInfo],
  )
  const pageTitle = PAGE_TITLES[location.pathname] || "Bảng điều hành Marketing & Kinh doanh"
  const completedLabel = formatLocalDateTime(dashboard?.last_run?.completed_at || status?.completed_at)
  const pipelineStatusLabel = status?.status || dashboard?.last_run?.status || "IDLE"

  const context = useMemo(
    () => ({
      health,
      modelInfo,
      status,
      dashboard,
      reports,
      reportCount,
      latestCompletedRunId,
      activeRunningRunId,
      resolvedModel,
      runHistory,
      logs,
      activeReport,
      setActiveReport,
      refresh: loadAll,
      runPipeline,
      reopenRun,
      notify,
      busy,
      loading,
      error,
    }),
    [
      health,
      modelInfo,
      status,
      dashboard,
      reports,
      reportCount,
      latestCompletedRunId,
      activeRunningRunId,
      resolvedModel,
      runHistory,
      logs,
      activeReport,
      loadAll,
      runPipeline,
      reopenRun,
      notify,
      busy,
      loading,
      error,
    ],
  )

  const renderNavLink = (item) => {
    const Icon = item.icon
    return (
      <NavLink
        key={item.to}
        to={item.to}
        end={Boolean(item.end)}
        title={navCollapsed ? item.label : undefined}
        aria-label={item.label}
        className={({ isActive }) =>
          `flex items-center ${navCollapsed ? "justify-center w-10 h-10 mx-auto" : "gap-2.5 px-3 py-2"} rounded-lg text-sm font-medium transition-colors motion-reduce:transition-none ${
            isActive
              ? "bg-accent-soft text-accent-text border border-accent/25"
              : "text-ink-secondary border border-transparent hover:bg-elevated hover:text-ink-primary"
          }`
        }
      >
        <Icon className="w-4 h-4 shrink-0" />
        {!navCollapsed ? <span className="truncate">{item.label}</span> : null}
      </NavLink>
    )
  }

  return (
    <div className="h-dvh w-full max-w-full overflow-hidden flex bg-canvas text-ink-primary print:h-auto print:overflow-visible">
      <aside
        data-nav-collapsed={navCollapsed ? "true" : "false"}
        className={`hidden lg:flex lg:flex-col shrink-0 h-full border-r border-line bg-surface transition-[width] duration-150 print:hidden ${
          navCollapsed ? "w-16" : "w-60 xl:w-64"
        }`}
        aria-label="Điều hướng chính"
      >
        <div
          className={`h-14 border-b border-line shrink-0 flex items-center ${
            navCollapsed ? "justify-center px-2" : "justify-between px-4"
          }`}
        >
          {!navCollapsed ? (
            <div className="min-w-0">
              <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted truncate">
                Di Động Việt Retail
              </p>
              <p className="text-sm font-semibold text-ink-primary truncate">AI Marketing Intelligence</p>
            </div>
          ) : null}
          <button
            type="button"
            onClick={toggleNavCollapsed}
            aria-label={navCollapsed ? "Mở rộng điều hướng" : "Thu gọn điều hướng"}
            title={navCollapsed ? "Mở rộng thanh điều hướng" : "Thu gọn thanh điều hướng"}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-elevated text-ink-secondary hover:text-ink-primary transition-colors motion-reduce:transition-none"
          >
            {navCollapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
          </button>
        </div>

        <nav className={`flex-1 min-h-0 overflow-y-auto ${navCollapsed ? "px-1.5 py-3" : "px-3 py-3"}`} aria-label="Menu điều hướng chính">
          <div>
            {!navCollapsed ? (
              <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Nghiệp vụ</p>
            ) : null}
            <div className="space-y-1">{BUSINESS_NAV_ITEMS.map(renderNavLink)}</div>
          </div>

          <div className="my-3 border-t border-line" />

          <div>
            {!navCollapsed ? (
              <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
                Quản trị & Hệ thống
              </p>
            ) : null}
            <div className="space-y-1">{ADMIN_NAV_ITEMS.map(renderNavLink)}</div>
          </div>
        </nav>

        {!navCollapsed ? (
          <div className="px-4 py-2.5 border-t border-line bg-elevated/50 shrink-0 text-xs flex items-center justify-between gap-2">
            <span className="text-ink-muted shrink-0">Chế độ</span>
            <span className="font-medium text-ink-primary truncate">{modeLabel}</span>
          </div>
        ) : (
          <div className="py-2.5 border-t border-line bg-elevated/50 shrink-0 flex justify-center">
            <span
              title={`Chế độ: ${modeLabel}`}
              aria-label={`Chế độ: ${modeLabel}`}
              className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-surface"
            >
              <span
                className={`h-2.5 w-2.5 rounded-full ${
                  modelInfo?.router?.mock_mode ? "bg-tone-warning" : "bg-tone-success"
                }`}
              />
            </span>
          </div>
        )}
      </aside>

      <div className="flex-1 min-w-0 h-full flex flex-col overflow-hidden">
        {!isWorkspace ? (
          <header className="w-full min-w-0 shrink-0 border-b border-line bg-surface px-4 py-2.5 xl:px-6 xl:py-3 print:hidden">
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-2 min-w-0">
              <div className="min-w-0 flex-1">
                <h1 className="text-base xl:text-lg font-semibold tracking-tight text-ink-primary truncate">
                  {pageTitle}
                </h1>
                <p className="text-xs text-ink-muted truncate mt-0.5" data-header-meta="true">
                  {completedLabel ? `Cập nhật lúc ${completedLabel}` : "Chưa có dữ liệu chạy"}
                  {activeRunningRunId && activeRunningRunId !== latestCompletedRunId
                    ? ` • Đang chạy #${activeRunningRunId}`
                    : ""}
                </p>
              </div>

              <div className="flex items-center gap-1.5 xl:gap-2 min-w-0 shrink-0">
                <span className="hidden sm:inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 rounded-full border border-line bg-elevated px-2.5 py-1 text-[11px] font-medium text-ink-secondary">
                  <span
                    className={`h-1.5 w-1.5 rounded-full ${
                      pipelineStatusLabel === "RUNNING"
                        ? "bg-tone-warning"
                        : pipelineStatusLabel === "FAILED"
                          ? "bg-tone-danger"
                          : "bg-tone-success"
                    }`}
                  />
                  {modeLabel} • {pipelineStatusLabel}
                </span>
                <ThemeToggleButton className="whitespace-nowrap shrink-0" />
                <button
                  type="button"
                  onClick={runPipeline}
                  disabled={busy || isRunning}
                  className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 text-xs font-semibold text-white hover:bg-accent-hover transition-colors disabled:cursor-not-allowed disabled:opacity-60 motion-reduce:transition-none"
                >
                  <Play className="w-3.5 h-3.5" />
                  <span>{busy || isRunning ? "Đang cập nhật..." : "Cập nhật phân tích"}</span>
                </button>
              </div>
            </div>

            {error ? (
              <div className="mt-3 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-tone-danger/30 bg-tone-danger-soft px-3.5 py-2 text-xs text-tone-danger-text">
                <span>Lỗi kết nối Backend: {error}</span>
                <button
                  type="button"
                  onClick={() => loadAll()}
                  className="rounded-md border border-current/30 bg-surface/60 px-2.5 py-1 font-semibold hover:bg-surface"
                >
                  Thử lại
                </button>
              </div>
            ) : null}
          </header>
        ) : null}

        <main
          className={
            isWorkspace
              ? "flex-1 min-h-0 flex flex-col overflow-hidden p-0"
              : "flex-1 overflow-y-auto px-4 pb-24 pt-5 md:px-6 lg:pb-6 print:overflow-visible print:p-0"
          }
        >
          <Outlet context={context} />
        </main>

        <ToastContainer toasts={toasts} onDismiss={dismissToast} />

        <nav
          className="fixed bottom-0 left-0 right-0 z-30 border-t border-line bg-surface px-2 py-1.5 lg:hidden print:hidden"
          aria-label="Menu di động"
        >
          <div className="mx-auto flex max-w-xl justify-between gap-1 overflow-x-auto">
            {ALL_NAV_ITEMS.map((item) => {
              const Icon = item.icon
              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={Boolean(item.end)}
                  className={({ isActive }) =>
                    `flex min-w-[64px] flex-col items-center gap-1 rounded-lg px-2 py-1.5 text-[11px] font-medium ${
                      isActive ? "text-accent-text bg-accent-soft" : "text-ink-muted"
                    }`
                  }
                >
                  <Icon className="w-4 h-4" />
                  <span className="truncate max-w-[64px]">{item.shortLabel}</span>
                </NavLink>
              )
            })}
          </div>
        </nav>
      </div>
    </div>
  )
}

export default Layout
