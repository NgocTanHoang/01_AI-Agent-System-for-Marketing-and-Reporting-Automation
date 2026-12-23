import { useEffect, useMemo, useRef, useState } from "react"
import { useLocation } from "react-router-dom"
import { marked } from "marked"
import {
  Activity,
  BarChart3,
  BookOpen,
  Bot,
  ChevronLeft,
  History,
  PanelRight,
  PenTool,
  Pin,
  PinOff,
  Plus,
  RotateCcw,
  Search,
  Send,
  Target,
  TrendingUp,
} from "lucide-react"
import { api, buildStreamUrl } from "./api/api"
import { sanitizeHtml } from "./utils/sanitizeHtml"
import { resolveActualModelInfo } from "./utils/formatters"
import { cleanAssistantMarkdown, replaceCitationMarkersInHtml } from "./utils/textSanitizers"
import {
  LEFT_MAX_WIDTH,
  LEFT_MIN_WIDTH,
  RIGHT_MAX_WIDTH,
  RIGHT_MIN_WIDTH,
  useResizablePanels,
} from "./hooks/useResizablePanels"
import TelemetryPanel from "./components/TelemetryPanel"
import AbstentionBanner from "./components/AbstentionBanner"
import ToastContainer from "./components/ToastContainer"
import ThemeToggleButton from "./components/ThemeToggleButton"
import ResizeHandle from "./components/ResizeHandle"

marked.setOptions({
  breaks: true,
  gfm: true,
})

const BUSINESS_TASK_CARDS = [
  {
    title: "Chẩn đoán Doanh thu & Kênh",
    description: "Phân tích doanh thu, ASP theo vùng và hiệu quả ngân sách các kênh truyền thông.",
    prompt: "Phân tích doanh thu, ASP theo vùng và hiệu quả ngân sách các kênh truyền thông.",
    icon: TrendingUp,
  },
  {
    title: "Định vị & Cạnh tranh Flagship",
    description: "So sánh giá bán, điểm mạnh yếu của các dòng flagship hiện tại với đối thủ và đề xuất chiến thuật.",
    prompt: "So sánh giá bán, điểm mạnh yếu của các dòng flagship hiện tại với đối thủ và đề xuất chiến thuật.",
    icon: Target,
  },
  {
    title: "Lập Campaign Brief & Messaging",
    description: "Tra cứu brand guideline cho chiến dịch flagship và gợi ý 3 thông điệp truyền thông phù hợp.",
    prompt: "Tra cứu brand guideline cho chiến dịch flagship và gợi ý 3 thông điệp truyền thông phù hợp.",
    icon: PenTool,
  },
  {
    title: "Báo cáo Điều hành Tổng hợp",
    description: "Tổng hợp tình hình kinh doanh, tín hiệu thị trường và đề xuất phân bổ ngân sách quý tới.",
    prompt: "Tổng hợp tình hình kinh doanh, tín hiệu thị trường và đề xuất phân bổ ngân sách quý tới.",
    icon: BarChart3,
  },
]

const CHAT_PLACEHOLDER =
  "Đặt câu hỏi kinh doanh, tra cứu brand guideline hoặc yêu cầu lập báo cáo..."

function formatCompactRunTime(value) {
  if (!value) return ""
  const raw = String(value).trim()
  let parsed
  if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:\.\d+)?$/.test(raw)) {
    parsed = new Date(`${raw.replace(" ", "T")}Z`)
  } else {
    parsed = new Date(raw)
  }
  if (Number.isNaN(parsed.getTime())) return ""
  return parsed.toLocaleString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    hourCycle: "h23",
  })
}


function parseMarkdown(content, citations = []) {
  const cleaned = cleanAssistantMarkdown(content)
  if (!cleaned) return ""
  const html = sanitizeHtml(marked.parse(cleaned))
  return replaceCitationMarkersInHtml(html, citations)
}


function ChatBubble({ message, onOpenCitations, onOpenAgents }) {
  const rendered = useMemo(
    () => parseMarkdown(message.markdown, message.citations),
    [message.markdown, message.citations],
  )

  const handleMarkdownClick = (event) => {
    const btn = event.target?.closest?.("button[data-citation-id]")
    if (!btn) return
    const cid = btn.getAttribute("data-citation-id") || ""
    onOpenCitations?.(message, cid)
  }

  if (message.role === "user") {
    return (
      <article className="flex w-full justify-end">
        <div className="max-w-[78%] rounded-xl border border-accent/30 bg-accent-soft px-4 py-2.5 text-sm leading-relaxed text-ink-primary">
          <p className="whitespace-pre-wrap">{message.text}</p>
        </div>
      </article>
    )
  }

  const isThinking = message.id?.startsWith("thinking-")
  const citationCount = message.citations?.length || 0

  return (
    <article className="flex w-full justify-start">
      <div className="w-full max-w-[92%] rounded-xl border border-line bg-surface p-4 space-y-3">
        {message.text ? (
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm leading-relaxed text-ink-secondary whitespace-pre-wrap">{message.text}</p>
            {isThinking ? (
              <button
                type="button"
                onClick={onOpenAgents}
                className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs font-medium text-ink-primary hover:border-accent/40 transition-colors motion-reduce:transition-none"
              >
                <Bot className="w-3.5 h-3.5 text-accent-text" />
                <span>Xem tiến trình AI</span>
              </button>
            ) : null}
          </div>
        ) : null}

        {message.abstention ? <AbstentionBanner abstention={message.abstention} /> : null}

        {rendered ? (
          <div
            className="report-preview markdown-prose"
            onClick={handleMarkdownClick}
            dangerouslySetInnerHTML={{ __html: rendered }}
          />
        ) : null}

        {!isThinking ? (
          <div className="pt-2 border-t border-line flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => onOpenCitations?.(message)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs font-medium text-ink-secondary hover:text-ink-primary hover:border-accent/40 transition-colors motion-reduce:transition-none"
            >
              <BookOpen className="w-3.5 h-3.5 text-accent-text" />
              <span>Nguồn & Trích dẫn ({citationCount})</span>
            </button>
            <button
              type="button"
              onClick={() => onOpenAgents?.()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1 text-xs font-medium text-ink-secondary hover:text-ink-primary hover:border-accent/40 transition-colors motion-reduce:transition-none"
            >
              <Bot className="w-3.5 h-3.5 text-accent-text" />
              <span>Nhật ký Tác nhân</span>
            </button>
          </div>
        ) : null}
      </div>
    </article>
  )
}

function SessionSidebar({
  width,
  recentRuns = [],
  loading = false,
  activeRunId,
  onNewSession,
  onReopenRun,
  onTogglePin,
  onClose,
}) {
  const [searchQuery, setSearchQuery] = useState("")

  const filteredRuns = useMemo(() => {
    const q = searchQuery.trim().toLowerCase()
    if (!q) return recentRuns
    return recentRuns.filter(
      (run) =>
        String(run.user_query || "").toLowerCase().includes(q) ||
        String(run.run_id || "").toLowerCase().includes(q),
    )
  }, [recentRuns, searchQuery])

  const pinnedRuns = useMemo(() => filteredRuns.filter((r) => Boolean(r.pinned)), [filteredRuns])
  const regularRuns = useMemo(() => filteredRuns.filter((r) => !r.pinned), [filteredRuns])

  const renderRunItem = (run) => {
    const isActive = activeRunId && activeRunId === run.run_id
    const title = run.user_query?.trim() || `Phiên phân tích #${run.run_id}`
    const timeLabel = formatCompactRunTime(run.timestamp || run.completed_at || run.started_at)

    return (
      <div
        key={run.run_id}
        className={`group flex items-start gap-1.5 rounded-lg border p-2 transition-colors motion-reduce:transition-none ${
          isActive
            ? "border-accent/40 bg-accent-soft"
            : "border-line bg-elevated/70 hover:border-accent/30 hover:bg-elevated"
        }`}
      >
        <button
          type="button"
          onClick={() => onReopenRun?.(run.run_id)}
          className="flex-1 min-w-0 text-left"
        >
          <p className="text-xs font-medium text-ink-primary line-clamp-2 leading-snug">{title}</p>
          <div className="mt-1 flex items-center gap-1.5 text-[10px] text-ink-muted tabular-nums whitespace-nowrap overflow-hidden">
            <span className="font-mono shrink-0">#{run.run_id}</span>
            {timeLabel ? <span className="truncate">• {timeLabel}</span> : null}
          </div>
        </button>
        <button
          type="button"
          onClick={(e) => {
            e.stopPropagation()
            onTogglePin?.(run.run_id, !run.pinned)
          }}
          aria-label={run.pinned ? "Bỏ ghim phiên" : "Ghim phiên"}
          title={run.pinned ? "Bỏ ghim" : "Ghim phiên"}
          className={`shrink-0 rounded p-1 transition-colors ${
            run.pinned
              ? "text-tone-warning-text hover:bg-surface"
              : "text-ink-muted opacity-0 group-hover:opacity-100 focus:opacity-100 hover:bg-surface hover:text-ink-primary"
          }`}
        >
          {run.pinned ? <PinOff className="w-3 h-3" /> : <Pin className="w-3 h-3" />}
        </button>
      </div>
    )
  }

  return (
    <aside
      style={{ width: `${width}px` }}
      className="hidden lg:flex lg:flex-col shrink-0 h-full border-r border-line bg-surface overflow-hidden"
      aria-label="Lịch sử phiên phân tích"
    >
      <div className="p-3.5 border-b border-line space-y-2.5 shrink-0">
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onNewSession}
            className="flex-1 inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-white hover:bg-accent-hover transition-colors motion-reduce:transition-none"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Phân tích mới</span>
          </button>
          {onClose ? (
            <button
              type="button"
              onClick={onClose}
              aria-label="Đóng cột Phiên gần đây"
              title="Thu gọn cột Phiên gần đây"
              className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-line bg-elevated text-ink-secondary hover:text-ink-primary transition-colors motion-reduce:transition-none"
            >
              <ChevronLeft className="w-4 h-4" />
            </button>
          ) : null}
        </div>

        <div className="relative">
          <Search className="w-3.5 h-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Tìm phiên phân tích..."
            aria-label="Tìm phiên phân tích"
            className="w-full rounded-lg border border-line bg-canvas pl-8 pr-2.5 py-1.5 text-xs text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-4">
        {pinnedRuns.length > 0 ? (
          <div className="space-y-1.5">
            <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Đã ghim</p>
            <div className="space-y-1.5">{pinnedRuns.map(renderRunItem)}</div>
          </div>
        ) : null}

        <div className="space-y-1.5">
          <p className="px-1 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Phiên gần đây</p>
          {loading && regularRuns.length === 0 ? (
            <div className="space-y-1.5" aria-label="Đang tải phiên gần đây">
              {[0, 1, 2].map((idx) => (
                <div key={idx} className="h-12 rounded-lg border border-line bg-elevated/60 animate-pulse" />
              ))}
            </div>
          ) : regularRuns.length > 0 ? (
            <div className="space-y-1.5">{regularRuns.map(renderRunItem)}</div>
          ) : (
            <p className="px-1 text-xs text-ink-muted">
              {searchQuery ? "Không tìm thấy phiên phù hợp." : "Chưa có phiên phân tích nào được lưu."}
            </p>
          )}
        </div>
      </div>
    </aside>
  )
}

function App() {
  const location = useLocation()
  const [input, setInput] = useState("")
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const [activeRunId, setActiveRunId] = useState("")
  const [lastStatus, setLastStatus] = useState(null)
  const [routeTrace, setRouteTrace] = useState({})
  const [telemetryLogs, setTelemetryLogs] = useState([])
  const [activeCitations, setActiveCitations] = useState([])
  const [activeRetrievalTrace, setActiveRetrievalTrace] = useState(null)
  const [selectedCitationId, setSelectedCitationId] = useState("")
  const [drawerTab, setDrawerTab] = useState("citations")
  const [statusPopoverOpen, setStatusPopoverOpen] = useState(false)
  const [error, setError] = useState("")
  const [health, setHealth] = useState(null)
  const [modelInfo, setModelInfo] = useState(null)
  const [knowledgeStatus, setKnowledgeStatus] = useState(null)
  const [analysisMode, setAnalysisMode] = useState("auto")
  const [dataSource, setDataSource] = useState("auto")
  const [recentRuns, setRecentRuns] = useState([])
  const [runsLoading, setRunsLoading] = useState(true)
  const [loadingRun, setLoadingRun] = useState(false)
  const [lastPrompt, setLastPrompt] = useState("")
  const [toasts, setToasts] = useState([])
  const endRef = useRef(null)
  const popoverRef = useRef(null)

  const {
    leftWidth,
    rightWidth,
    isLeftOpen,
    isRightOpen,
    draggingSide,
    setLeftWidth,
    setRightWidth,
    toggleLeft,
    toggleRight,
    openRight,
    closeRight,
    resetLeftWidth,
    resetRightWidth,
    startResize,
  } = useResizablePanels()

  const pushToast = (tone, title, message) => {
    const id = `${Date.now()}-${Math.random().toString(16).slice(2, 6)}`
    setToasts((curr) => [...curr.slice(-3), { id, tone, title, message }])
    window.setTimeout(() => {
      setToasts((curr) => curr.filter((t) => t.id !== id))
    }, 4500)
  }

  useEffect(() => {
    const handleKeyDown = (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "[") {
        event.preventDefault()
        toggleLeft()
      } else if ((event.ctrlKey || event.metaKey) && event.key === "]") {
        event.preventDefault()
        toggleRight()
      } else if (event.key === "Escape") {
        setStatusPopoverOpen(false)
      }
    }
    window.addEventListener("keydown", handleKeyDown)
    return () => window.removeEventListener("keydown", handleKeyDown)
  }, [toggleLeft, toggleRight])

  useEffect(() => {
    if (!statusPopoverOpen) return undefined
    const handlePointerDown = (event) => {
      if (popoverRef.current && !popoverRef.current.contains(event.target)) {
        setStatusPopoverOpen(false)
      }
    }
    window.addEventListener("pointerdown", handlePointerDown)
    return () => window.removeEventListener("pointerdown", handlePointerDown)
  }, [statusPopoverOpen])

  useEffect(() => {
    api.health().then(setHealth).catch(() => null)
    api.modelInfo().then(setModelInfo).catch(() => null)
    api.knowledgeStatus().then(setKnowledgeStatus).catch(() => null)
    api.runs({ limit: 30 })
      .then((d) => setRecentRuns(d.runs || []))
      .catch(() => null)
      .finally(() => setRunsLoading(false))
  }, [])

  useEffect(() => {
    if (location.state?.openDrawerTab !== "agents") {
      return undefined
    }
    const timer = window.setTimeout(async () => {
      setDrawerTab("agents")
      openRight()
      try {
        const dash = await api.dashboardData()
        if (dash && Object.keys(dash).length > 0) {
          setLastStatus((prev) => prev || { status: dash?.last_run?.status || "COMPLETED", ...dash })
          if (dash.route_trace) setRouteTrace(dash.route_trace)
          if (dash.citations) setActiveCitations(dash.citations)
          if (dash.retrieval_trace) setActiveRetrievalTrace(dash.retrieval_trace)
          const rid = dash?.last_run?.run_id
          if (rid) {
            setActiveRunId((prev) => prev || rid)
            const logData = await api.agentLogs(rid).catch(() => null)
            if (logData?.logs) setTelemetryLogs(logData.logs)
          }
        }
      } catch {
        // ignore
      }
    }, 0)
    return () => window.clearTimeout(timer)
  }, [location.state, openRight])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  useEffect(() => {
    if (!busy || !activeRunId) {
      return undefined
    }

    const statusSource = new EventSource(
      buildStreamUrl(`/api/stream/pipeline-status?run_id=${encodeURIComponent(activeRunId)}`),
    )
    const logsSource = new EventSource(
      buildStreamUrl(`/api/stream/agent-logs?run_id=${encodeURIComponent(activeRunId)}`),
    )

    statusSource.onmessage = async (event) => {
      let payload
      try {
        payload = JSON.parse(event.data)
      } catch {
        return
      }
      if (payload.run_id !== activeRunId) {
        return
      }

      setLastStatus(payload)
      setRouteTrace(payload.route_trace || {})

      if (payload.status === "COMPLETED") {
        setBusy(false)
        const fallbackText = "Không thể truy xuất chi tiết báo cáo từ backend. Vui lòng xem Nhật ký Tác nhân."
        const rawMarkdown = payload.response_markdown || payload.route_trace?.response_markdown || fallbackText
        const cleanMarkdown = cleanAssistantMarkdown(rawMarkdown)
        const msgCitations = payload.citations || []
        const msgTrace = payload.retrieval_trace || null

        setActiveCitations(msgCitations)
        setActiveRetrievalTrace(msgTrace)
        setMessages((current) => [
          ...current.filter((item) => item.id !== `thinking-${activeRunId}`),
          {
            id: `answer-${activeRunId}`,
            role: "assistant",
            text: "",
            markdown: cleanMarkdown,
            citations: msgCitations,
            abstention: payload.abstention || null,
            retrievalTrace: msgTrace,
          },
        ])

        const hasStructured = (payload.agent_status || []).some((a) => a.structured_data)
        if (!hasStructured) {
          api
            .runDetail(activeRunId)
            .then((detail) => {
              if (detail?.dashboard_data?.agent_status) {
                setLastStatus((prev) => ({ ...(prev || {}), ...detail.dashboard_data, status: "COMPLETED" }))
              }
              if (detail?.agent_logs) {
                setTelemetryLogs(detail.agent_logs)
              }
            })
            .catch(() => null)
        }

        api.health().then(setHealth).catch(() => null)
        api.runs({ limit: 30 })
      .then((d) => setRecentRuns(d.runs || []))
      .catch(() => null)
      .finally(() => setRunsLoading(false))
        pushToast("success", "Hoàn tất phân tích", `Phiên #${activeRunId} đã hoàn thành.`)
        statusSource.close()
        logsSource.close()
      }

      if (payload.status === "FAILED") {
        setBusy(false)
        setMessages((current) => current.filter((item) => item.id !== `thinking-${activeRunId}`))
        setError(payload.error || "Không thể hoàn tất pipeline.")
        statusSource.close()
        logsSource.close()
      }
    }

    logsSource.onmessage = (event) => {
      try {
        const payload = JSON.parse(event.data)
        setTelemetryLogs(payload.logs || [])
      } catch {
        // Ignore malformed SSE frame
      }
    }

    statusSource.onerror = async () => {
      statusSource.close()
      logsSource.close()
      try {
        const latest = await api.pipelineStatus()
        if (latest.run_id === activeRunId && latest.status === "COMPLETED") {
          setLastStatus(latest)
          setRouteTrace(latest.route_trace || {})
          setActiveCitations(latest.citations || [])
          setActiveRetrievalTrace(latest.retrieval_trace || null)
          setBusy(false)
          const rawMarkdown = latest.response_markdown || ""
          setMessages((current) => [
            ...current.filter((item) => item.id !== `thinking-${activeRunId}`),
            {
              id: `answer-${activeRunId}`,
              role: "assistant",
              text: "",
              markdown: cleanAssistantMarkdown(rawMarkdown),
              citations: latest.citations || [],
              abstention: latest.abstention || null,
              retrievalTrace: latest.retrieval_trace || null,
            },
          ])
          return
        }
        if (latest.run_id === activeRunId && latest.status === "FAILED") {
          setBusy(false)
          setMessages((current) => current.filter((item) => item.id !== `thinking-${activeRunId}`))
          setError(latest.error || "Không thể hoàn tất pipeline.")
          return
        }
      } catch {
        // Backend unreachable
      }
      setBusy(false)
      setMessages((current) => current.filter((item) => item.id !== `thinking-${activeRunId}`))
      setError("Mất kết nối SSE với backend.")
    }
    logsSource.onerror = () => logsSource.close()

    return () => {
      statusSource.close()
      logsSource.close()
    }
  }, [activeRunId, busy])

  async function submitPrompt(userQuery) {
    const normalizedQuery = userQuery.trim()
    if (!normalizedQuery || busy) {
      return
    }

    setError("")
    setLastPrompt(normalizedQuery)
    setLastStatus(null)
    setActiveRunId("")
    setTelemetryLogs([])
    setRouteTrace({})
    setActiveCitations([])
    setActiveRetrievalTrace(null)
    setSelectedCitationId("")
    setMessages((current) => [
      ...current,
      { id: `user-${Date.now()}`, role: "user", text: normalizedQuery },
      {
        id: "thinking-pending",
        role: "assistant",
        text: "Đang phân tích dữ liệu, truy xuất tri thức và tổng hợp kết quả...",
      },
    ])
    setInput("")

    try {
      const response = await api.runPipeline(normalizedQuery, {
        analysis_mode: analysisMode,
        data_source: dataSource,
      })
      setActiveRunId(response.run_id)
      setBusy(true)
      setMessages((current) =>
        current.map((item) =>
          item.id === "thinking-pending" ? { ...item, id: `thinking-${response.run_id}` } : item,
        ),
      )
    } catch (submitError) {
      setMessages((current) => current.filter((item) => item.id !== "thinking-pending"))
      setError(submitError.message || "Không thể kích hoạt pipeline.")
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    await submitPrompt(input)
  }

  async function handleTaskCard(prompt) {
    setInput(prompt)
    await submitPrompt(prompt)
  }

  function handleNewSession() {
    if (busy) return
    setMessages([])
    setActiveRunId("")
    setLastStatus(null)
    setRouteTrace({})
    setTelemetryLogs([])
    setActiveCitations([])
    setActiveRetrievalTrace(null)
    setSelectedCitationId("")
    setDrawerTab("citations")
    setError("")
    closeRight()
  }

  async function handleTogglePin(runId, nextPinned) {
    try {
      await api.pinRun(runId, nextPinned)
      setRecentRuns((prev) =>
        prev.map((r) => (r.run_id === runId ? { ...r, pinned: nextPinned } : r)),
      )
      pushToast("info", nextPinned ? "Đã ghim phiên" : "Đã bỏ ghim", `Phiên #${runId}`)
    } catch (pinErr) {
      pushToast("error", "Không thể cập nhật ghim", pinErr.message)
    }
  }

  async function handleReopenRun(runId) {
    setLoadingRun(true)
    setSelectedCitationId("")
    try {
      const detail = await api.runDetail(runId)
      const dash = detail.dashboard_data || {}
      setActiveRunId(detail.run_id)
      setLastStatus(Object.keys(dash).length ? { status: "COMPLETED", ...dash } : null)
      setRouteTrace(dash.route_trace || {})
      setTelemetryLogs(detail.agent_logs || [])
      setActiveCitations(detail.citations || dash.citations || [])
      setActiveRetrievalTrace(detail.retrieval_trace || dash.retrieval_trace || null)
      setMessages([
        ...(detail.user_query ? [{ id: `reopen-u-${runId}`, role: "user", text: detail.user_query }] : []),
        {
          id: `reopen-a-${runId}`,
          role: "assistant",
          text: "",
          markdown: cleanAssistantMarkdown(
            detail.response_markdown || detail.report_markdown || "Đã nạp lại kết quả lưu trữ.",
          ),
          citations: detail.citations || dash.citations || [],
          abstention: detail.abstention || dash.abstention || null,
          retrievalTrace: detail.retrieval_trace || dash.retrieval_trace || null,
        },
      ])
      pushToast("info", "Đã nạp lại phiên chạy", `Phiên #${runId} đã sẵn sàng trên Workspace.`)
    } catch (reopenErr) {
      pushToast("error", "Không thể mở lại phiên", reopenErr.message)
    } finally {
      setLoadingRun(false)
    }
  }

  function handleOpenCitations(message, citationId = "") {
    if (message) {
      setActiveCitations(message.citations || [])
      setActiveRetrievalTrace(message.retrievalTrace || null)
    }
    setSelectedCitationId(citationId || "")
    setDrawerTab("citations")
    openRight()
  }

  function handleOpenAgents() {
    setDrawerTab("agents")
    openRight()
  }

  const resolvedModel = useMemo(() => resolveActualModelInfo(null, lastStatus, modelInfo), [lastStatus, modelInfo])
  const isMockMode = Boolean(modelInfo?.router?.mock_mode ?? health?.mock_mode ?? true)
  const sqliteStatus = health?.sqlite || {}
  const backendDegraded = health?.status === "degraded" || health?.database_ok === false
  const statusLabel = busy ? "Đang xử lý" : backendDegraded ? "Cần kiểm tra" : health ? "Sẵn sàng" : "Đang kiểm tra"

  return (
    <div className="flex-1 min-h-0 w-full max-w-full overflow-hidden flex flex-col bg-canvas text-ink-primary">
      <header className="h-14 w-full min-w-0 shrink-0 border-b border-line bg-surface px-3 xl:px-4 flex items-center justify-between gap-2 relative z-20">
        <div className="flex items-center gap-1.5 xl:gap-2 min-w-0 flex-1">
          <button
            type="button"
            onClick={toggleLeft}
            aria-label={isLeftOpen ? "Thu gọn lịch sử phiên" : "Mở lịch sử phiên"}
            title={isLeftOpen ? "Thu gọn cột Phiên gần đây (Ctrl+[)" : "Mở cột Phiên gần đây (Ctrl+[)"}
            className={`hidden lg:inline-flex shrink-0 items-center gap-1.5 h-8 px-2.5 rounded-lg border text-xs font-medium transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              isLeftOpen
                ? "border-accent/30 bg-accent-soft text-accent-text"
                : "border-line bg-elevated text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <History className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Lịch sử</span>
          </button>

          <span className="text-sm font-semibold tracking-tight text-ink-primary truncate">
            AI Workspace
          </span>
        </div>

        <div className="flex items-center gap-1.5 xl:gap-2 shrink-0">
          <div className="relative" ref={popoverRef}>
            <button
              type="button"
              onClick={() => setStatusPopoverOpen((v) => !v)}
              aria-expanded={statusPopoverOpen}
              aria-label="Thông số kỹ thuật hệ thống"
              className="inline-flex items-center gap-1.5 whitespace-nowrap shrink-0 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink-primary transition-colors motion-reduce:transition-none"
            >
              <span
                className={`h-2 w-2 rounded-full ${
                  error || backendDegraded ? "bg-tone-danger" : busy || !health ? "bg-tone-warning" : "bg-tone-success"
                }`}
              />
              <span className="hidden md:inline">{statusLabel}</span>
            </button>

            {statusPopoverOpen ? (
              <div
                role="dialog"
                aria-label="Thông số kỹ thuật"
                className="absolute right-0 mt-2 w-72 rounded-xl border border-line bg-surface p-3.5 shadow-lg z-40 text-xs space-y-2.5"
              >
                <div className="flex items-center justify-between border-b border-line pb-2">
                  <span className="font-semibold text-ink-primary flex items-center gap-1.5">
                    <Activity className="w-3.5 h-3.5 text-accent-text" />
                    Trạng thái kỹ thuật
                  </span>
                  <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] font-medium text-ink-muted">
                    {isMockMode ? "Mock Mode" : "Live Mode"}
                  </span>
                </div>
                <dl className="space-y-1.5 text-ink-secondary">
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-muted">SQLite Storage:</dt>
                    <dd className="font-medium text-ink-primary">
                      {health?.database_ok ? "Sẵn sàng" : "Chưa sẵn sàng"} (WAL:{" "}
                      {sqliteStatus.wal_active ? "Bật" : "Tắt"})
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-muted">Kho tri thức:</dt>
                    <dd className="font-medium text-ink-primary">
                      {knowledgeStatus?.lifecycle_db_exists
                        ? `${knowledgeStatus.total_sources} nguồn • ${knowledgeStatus.published_chunks} chunks`
                        : "Chưa đồng bộ"}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-muted">Nhà cung cấp:</dt>
                    <dd className="font-medium text-ink-primary truncate">{resolvedModel.providerName}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-ink-muted">Mô hình:</dt>
                    <dd className="font-medium text-ink-primary truncate">{resolvedModel.modelName}</dd>
                  </div>
                </dl>
              </div>
            ) : null}
          </div>

          <ThemeToggleButton className="whitespace-nowrap shrink-0" />

          <button
            type="button"
            onClick={toggleRight}
            aria-label={isRightOpen ? "Thu gọn ngăn kiểm chứng" : "Mở ngăn kiểm chứng"}
            title={isRightOpen ? "Thu gọn Kiểm chứng & Nhật ký AI (Ctrl+])" : "Mở Kiểm chứng & Nhật ký AI (Ctrl+])"}
            className={`hidden lg:inline-flex shrink-0 items-center gap-1.5 h-8 px-2.5 rounded-lg border text-xs font-medium transition-colors motion-reduce:transition-none focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent ${
              isRightOpen
                ? "border-accent/30 bg-accent-soft text-accent-text"
                : "border-line bg-elevated text-ink-secondary hover:text-ink-primary"
            }`}
          >
            <PanelRight className="w-4 h-4" />
            <span className="hidden xl:inline">Kiểm chứng</span>
            {activeCitations.length > 0 ? (
              <span className="rounded-full bg-surface border border-line px-1.5 text-[10px] font-semibold tabular-nums">
                {activeCitations.length}
              </span>
            ) : null}
          </button>
        </div>
      </header>

      <div className="flex-1 flex min-h-0 min-w-0 overflow-hidden bg-canvas">
        {isLeftOpen ? (
          <>
            <SessionSidebar
              width={leftWidth}
              recentRuns={recentRuns}
              loading={runsLoading}
              activeRunId={activeRunId}
              onNewSession={handleNewSession}
              onReopenRun={handleReopenRun}
              onTogglePin={handleTogglePin}
              onClose={toggleLeft}
            />
            <ResizeHandle
              side="left"
              value={leftWidth}
              min={LEFT_MIN_WIDTH}
              max={LEFT_MAX_WIDTH}
              isDragging={draggingSide === "left"}
              onPointerDown={startResize("left")}
              onDoubleClick={resetLeftWidth}
              onStep={(delta) => setLeftWidth(leftWidth + delta)}
              onReset={resetLeftWidth}
            />
          </>
        ) : null}

        <section className="flex-1 min-w-0 min-h-0 h-full flex flex-col overflow-hidden bg-canvas">
          <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4 xl:px-6 xl:py-5">
            <div className="max-w-4xl mx-auto w-full space-y-4">
              {!messages.length && !busy && !loadingRun ? (
                <div className="space-y-4 pt-1">
                  <div>
                    <h1 className="text-xl xl:text-2xl font-semibold text-ink-primary tracking-tight">
                      Trung tâm Phân tích Marketing & Kinh doanh
                    </h1>
                    <p className="text-xs xl:text-sm text-ink-muted mt-1 leading-relaxed">
                      Chọn một tác vụ nghiệp vụ bên dưới hoặc đặt câu hỏi trực tiếp để phân tích số liệu bán hàng, tra cứu brand guideline và lập báo cáo điều hành.
                    </p>
                  </div>

                  <section className="grid grid-cols-1 md:grid-cols-2 gap-3" aria-label="Tác vụ nghiệp vụ mẫu">
                    {BUSINESS_TASK_CARDS.map((card) => {
                      const CardIcon = card.icon
                      return (
                        <button
                          key={card.title}
                          type="button"
                          onClick={() => handleTaskCard(card.prompt)}
                          className="flex items-start gap-3 p-3.5 text-left border border-line bg-surface rounded-xl hover:border-accent/40 hover:bg-elevated transition-colors motion-reduce:transition-none group"
                        >
                          <div className="p-2 rounded-lg bg-accent-soft text-accent-text shrink-0 mt-0.5">
                            <CardIcon className="w-4 h-4" />
                          </div>
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-ink-primary leading-snug">{card.title}</p>
                            <p className="text-xs text-ink-muted mt-1 leading-relaxed line-clamp-2">
                              {card.description}
                            </p>
                          </div>
                        </button>
                      )
                    })}
                  </section>
                </div>
              ) : null}

              {loadingRun && !messages.length ? (
                <div className="rounded-xl border border-line bg-surface p-6 text-center text-xs text-ink-muted animate-pulse">
                  Đang tải phiên phân tích...
                </div>
              ) : null}

              {messages.map((message) => (
                <ChatBubble
                  key={message.id}
                  message={message}
                  onOpenCitations={handleOpenCitations}
                  onOpenAgents={handleOpenAgents}
                />
              ))}
              <div ref={endRef} />
            </div>
          </div>

          <footer className="shrink-0 border-t border-line bg-surface px-4 py-2.5 xl:px-6 xl:py-3">
            <div className="max-w-4xl mx-auto w-full">
              {error ? (
                <div className="mb-2 flex items-center justify-between gap-3 rounded-lg border border-tone-danger/30 bg-tone-danger-soft px-3 py-2 text-xs text-tone-danger-text">
                  <span>{error}</span>
                  {lastPrompt ? (
                    <button
                      type="button"
                      onClick={() => submitPrompt(lastPrompt)}
                      className="inline-flex items-center gap-1 rounded-md border border-current/30 px-2.5 py-1 text-xs font-semibold hover:bg-surface/60"
                    >
                      <RotateCcw className="h-3 w-3" /> Thử lại
                    </button>
                  ) : null}
                </div>
              ) : null}

              <div className="mb-2 flex flex-wrap items-center gap-2 text-xs">
                <label className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1 text-ink-secondary">
                  <span className="font-medium text-ink-muted">Chế độ:</span>
                  <select
                    aria-label="Chế độ phân tích"
                    value={analysisMode}
                    onChange={(e) => setAnalysisMode(e.target.value)}
                    disabled={busy}
                    className="bg-transparent font-semibold text-ink-primary outline-none"
                  >
                    <option value="auto" className="bg-surface text-ink-primary">Auto</option>
                    <option value="fast" className="bg-surface text-ink-primary">Fast-track</option>
                    <option value="full" className="bg-surface text-ink-primary">Full Strategy</option>
                  </select>
                </label>

                <label className="inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1 text-ink-secondary">
                  <span className="font-medium text-ink-muted">Nguồn:</span>
                  <select
                    aria-label="Nguồn dữ liệu"
                    value={dataSource}
                    onChange={(e) => setDataSource(e.target.value)}
                    disabled={busy}
                    className="bg-transparent font-semibold text-ink-primary outline-none"
                  >
                    <option value="auto" className="bg-surface text-ink-primary">Auto</option>
                    <option value="sql" className="bg-surface text-ink-primary">SQL Metrics</option>
                    <option value="vector" className="bg-surface text-ink-primary">Knowledge</option>
                    <option value="hybrid" className="bg-surface text-ink-primary">Hybrid</option>
                  </select>
                </label>
              </div>

              <form
                className="relative flex items-center bg-canvas border border-line rounded-xl focus-within:border-accent focus-within:ring-2 focus-within:ring-accent/20 transition-colors p-1.5 pl-3.5"
                onSubmit={handleSubmit}
              >
                <input
                  id="chat-prompt"
                  type="text"
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  placeholder={CHAT_PLACEHOLDER}
                  className="w-full text-sm text-ink-primary placeholder:text-ink-muted bg-transparent border-0 focus:ring-0 outline-none pr-12 py-1.5"
                  disabled={busy}
                />
                <button
                  type="submit"
                  disabled={busy}
                  aria-label="Gửi yêu cầu"
                  className="absolute right-1.5 p-2 bg-accent text-white rounded-lg hover:bg-accent-hover transition-colors disabled:opacity-50 motion-reduce:transition-none"
                >
                  <Send className="w-4 h-4" />
                </button>
              </form>
            </div>
          </footer>
        </section>

        {isRightOpen ? (
          <>
            <ResizeHandle
              side="right"
              value={rightWidth}
              min={RIGHT_MIN_WIDTH}
              max={RIGHT_MAX_WIDTH}
              isDragging={draggingSide === "right"}
              onPointerDown={startResize("right")}
              onDoubleClick={resetRightWidth}
              onStep={(delta) => setRightWidth(rightWidth + delta)}
              onReset={resetRightWidth}
            />
            <TelemetryPanel
              width={rightWidth}
              runId={activeRunId}
              status={lastStatus}
              routeTrace={routeTrace}
              logs={telemetryLogs}
              citations={activeCitations}
              retrievalTrace={activeRetrievalTrace}
              highlightedCitationId={selectedCitationId}
              busy={busy}
              activeTab={drawerTab}
              onTabChange={setDrawerTab}
              onClose={closeRight}
            />
          </>
        ) : null}
      </div>

      <ToastContainer toasts={toasts} onDismiss={(id) => setToasts((curr) => curr.filter((t) => t.id !== id))} />
    </div>
  )
}

export default App
