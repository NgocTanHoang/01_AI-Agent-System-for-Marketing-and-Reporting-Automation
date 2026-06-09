import { useEffect, useMemo, useRef, useState } from "react"
import { marked } from "marked"
import { api, buildStreamUrl } from "./api/api"
import ChartPanel from "./components/ChartPanel"

marked.setOptions({
  breaks: true,
  gfm: true,
})

const PROMPT_CHIPS = [
  {
    icon: "📊",
    label: "Phân tích KPI & Ngân sách",
    prompt: "Phân tích KPI chiến dịch có ROI cao nhất và đề xuất tái phân bổ ngân sách.",
  },
  {
    icon: "📑",
    label: "Tra cứu Cẩm nang Thương hiệu",
    prompt: "Tra cứu brand guideline cho campaign flagship và gợi ý messaging phù hợp.",
  },
  {
    icon: "💡",
    label: "Lập Brief Marketing",
    prompt: "Kết hợp dữ liệu doanh thu với insight nội bộ để viết brief marketing bằng tiếng Việt.",
  },
]

const TOOL_LABELS = {
  vector: ["Tra cứu vector", "Kiểm soát SQL (An toàn)", "DuckDuckGo"],
  sql: ["Kiểm soát SQL (An toàn)", "DuckDuckGo"],
  hybrid: ["Tra cứu vector", "Kiểm soát SQL (An toàn)", "DuckDuckGo"],
}

const CHAT_PLACEHOLDER = "Nhập yêu cầu phân tích chiến dịch, tra cứu guideline hoặc tạo báo cáo marketing."

function parseMarkdown(content) {
  return marked.parse(content || "")
}

function buildProcessSteps(status, routeTrace) {
  const currentStatus = status?.status || "IDLE"
  const agents = status?.agent_status || []
  const completedAgents = agents.filter((agent) => agent.status === "completed").length
  const routeDone = Boolean(routeTrace?.route)
  const evidenceReady = Boolean(routeTrace?.sql_evidence || routeTrace?.vector_evidence)
  const synthesisReady = completedAgents >= 5
  const reportReady = currentStatus === "COMPLETED"

  return [
    {
      key: "routing",
      label: "Định tuyến yêu cầu",
      percent: routeDone ? 25 : currentStatus === "RUNNING" ? 10 : 0,
      state: routeDone ? "done" : currentStatus === "RUNNING" ? "active" : "idle",
    },
    {
      key: "retrieval",
      label: "Truy xuất dữ liệu RAG",
      percent: evidenceReady ? 50 : routeDone ? 32 : 0,
      state: evidenceReady ? "done" : routeDone ? "active" : "idle",
    },
    {
      key: "synthesis",
      label: "Tổng hợp đa tác nhân",
      percent: synthesisReady ? 75 : completedAgents > 0 ? 57 : 0,
      state: synthesisReady ? "done" : completedAgents > 0 ? "active" : "idle",
    },
    {
      key: "done",
      label: "Hoàn tất báo cáo",
      percent: reportReady ? 100 : currentStatus === "RUNNING" ? 84 : 0,
      state: reportReady ? "done" : currentStatus === "RUNNING" ? "active" : "idle",
    },
  ]
}

function collectSearchSources(artifact, routeTrace) {
  const sources = []
  const reportContent = artifact?.report?.content || ""
  const urlMatches = reportContent.match(/https?:\/\/[^\s)]+/g) || []

  for (const url of urlMatches) {
    if (!sources.includes(url)) {
      sources.push(url)
    }
  }

  if (routeTrace?.sql_query) {
    sources.push(`SQL: ${routeTrace.sql_query}`)
  }

  const vectorEvidence = routeTrace?.vector_evidence || ""
  vectorEvidence
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.includes("Nguồn:") || line.includes("Source:"))
    .forEach((line) => {
      const normalized = line.replace("Nguồn:", "").replace("Source:", "").trim()
      if (normalized && !sources.includes(normalized)) {
        sources.push(normalized)
      }
    })

  return sources.slice(0, 10)
}

function summarizeCompletion(routeTrace) {
  const routeLabel = routeTrace?.route ? `Luồng xử lý: ${routeTrace.route}.` : ""
  return `Báo cáo marketing đã sẵn sàng. ${routeLabel} Mời bạn xem chi tiết ở khung báo cáo bên phải và tiếp tục trò chuyện để tinh chỉnh.`
}

function ThemeToggle({ theme, onToggle }) {
  return (
    <button type="button" className="icon-toggle" onClick={onToggle} aria-label="Chuyển chế độ giao diện">
      <span>{theme === "light" ? "🌙" : "☀️"}</span>
    </button>
  )
}

function ChatBubble({ message }) {
  const rendered = useMemo(() => parseMarkdown(message.markdown), [message.markdown])

  return (
    <article className={`message-row ${message.role === "user" ? "message-user" : "message-assistant"}`}>
      <div className="message-card">
        {message.text ? <p className="message-text">{message.text}</p> : null}
        {message.markdown ? (
          <div className="report-preview chat-markdown" dangerouslySetInnerHTML={{ __html: rendered }} />
        ) : null}
      </div>
    </article>
  )
}

function ArtifactWidget({ artifact }) {
  const reportHtml = useMemo(() => parseMarkdown(artifact.report?.content || ""), [artifact.report?.content])
  const charts = Object.entries(artifact.dashboard?.charts || {}).map(([key, chart]) => {
    if (chart?.chart_type !== "bar") {
      return [key, chart]
    }

    return [
      key,
      {
        ...chart,
        datasets: (chart.datasets || []).map((dataset) => ({
          ...dataset,
          borderRadius: 8,
          borderSkipped: false,
          maxBarThickness: 18,
        })),
      },
    ]
  })

  return (
    <section className="artifact-shell">
      <div className="artifact-header">
        <div>
          <p className="artifact-kicker">Báo cáo chi tiết</p>
          <h2 className="artifact-title">BÁO CÁO CHI TIẾT</h2>
        </div>
        <p className="artifact-run">Lượt chạy {artifact.runId}</p>
      </div>

      {artifact.dashboard?.kpi_cards?.length ? (
        <div className="kpi-strip">
          {artifact.dashboard.kpi_cards.slice(0, 4).map((card) => (
            <div key={card.key} className="kpi-chip">
              <span>{card.label}</span>
              <strong>{card.display_value}</strong>
            </div>
          ))}
        </div>
      ) : null}

      {artifact.report?.content ? (
        <div className="artifact-report report-preview chat-markdown" dangerouslySetInnerHTML={{ __html: reportHtml }} />
      ) : (
        <div className="artifact-empty">Báo cáo sẽ xuất hiện tại đây sau khi trợ lý AI hoàn tất phân tích.</div>
      )}

      {charts.length ? (
        <div className="artifact-charts">
          {charts.slice(0, 4).map(([key, chart]) => (
            <div key={key} className="artifact-chart-card">
              <ChartPanel chart={chart} />
            </div>
          ))}
        </div>
      ) : null}
    </section>
  )
}

function ProcessPanel({ status, routeTrace }) {
  const processSteps = useMemo(() => buildProcessSteps(status, routeTrace), [status, routeTrace])
  const progressPercent = processSteps.reduce((max, step) => Math.max(max, step.percent), 0)

  return (
    <section className="sidebar-section">
      <div className="sidebar-section-head">
        <h3>Tiến độ xử lý</h3>
        <span>{progressPercent}%</span>
      </div>
      <div className="progress-rail">
        <span style={{ width: `${progressPercent}%` }} />
      </div>
      <div className="process-steps">
        {processSteps.map((step) => (
          <div key={step.key} className={`process-step process-${step.state}`}>
            <div className="process-step-top">
              <span>{step.label}</span>
              <strong>{step.percent}%</strong>
            </div>
            <div className="process-step-bar">
              <span style={{ width: `${step.percent}%` }} />
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

function buildCallStatus({ busy, error, status, modelInfo }) {
  if (error || status?.status === "FAILED") {
    return { label: "🔴 Lỗi / Đang fallback...", tone: "error" }
  }
  if (busy || status?.status === "RUNNING") {
    return { label: "🟡 Đang xử lý cuộc gọi (SSE)...", tone: "warning" }
  }
  const providerReady = modelInfo?.primary_model?.api_connected || modelInfo?.backup_provider?.api_connected
  if (providerReady || status?.status === "COMPLETED" || status?.status === "IDLE") {
    return { label: "🟢 Sẵn sàng", tone: "ready" }
  }
  return { label: "🟡 Chờ cấu hình mô hình", tone: "warning" }
}

function ControlSidebar({ collapsed, onToggle, status, routeTrace, artifact, modelInfo, health, busy, error }) {
  const completedAgents = (status?.agent_status || []).filter((agent) => agent.status === "completed")
  const lastAgent = completedAgents[completedAgents.length - 1]
  const latencyMs = lastAgent?.latency_ms ?? null
  const activeTools = TOOL_LABELS[routeTrace?.route] || ["Kiểm soát SQL (An toàn)", "DuckDuckGo"]
  const sources = useMemo(() => collectSearchSources(artifact, routeTrace), [artifact, routeTrace])
  const vectorDb = health?.vector_db || {}
  const sqliteStatus = health?.sqlite || {}
  const callStatus = buildCallStatus({ busy, error, status, modelInfo })
  const modelProvider = lastAgent?.provider || modelInfo?.primary_model?.provider || modelInfo?.backup_provider?.provider || "Fallback"
  const modelName = lastAgent?.model || modelInfo?.primary_model?.name || modelInfo?.backup_provider?.name || "Chưa cấu hình"

  return (
    <aside className={`control-sidebar ${collapsed ? "is-collapsed" : ""}`}>
      <div className="sidebar-header">
        <div className="sidebar-header-copy">
          <p className="sidebar-kicker">Giám sát hệ thống</p>
          {!collapsed ? <h2>GIÁM SÁT HỆ THỐNG</h2> : null}
        </div>
        <button
          type="button"
          className="icon-toggle"
          onClick={onToggle}
          aria-label={collapsed ? "Mở bảng điều khiển" : "Thu gọn bảng điều khiển"}
        >
          <span>{collapsed ? "📊" : "⟨"}</span>
        </button>
      </div>

      {!collapsed ? (
        <div className="sidebar-scroll">
          <section className="sidebar-section">
            <div className="sidebar-section-head">
              <h3>Tình trạng cơ sở dữ liệu</h3>
            </div>
            <div className="status-grid">
              <div className="status-card">
                <span>SQLite</span>
                <strong>{health?.checks?.database_exists ? "Sẵn sàng" : "Không khả dụng"}</strong>
                <p>{sqliteStatus.read_only ? "Chế độ chỉ đọc đang bật" : "Chế độ ghi đang bật"}</p>
              </div>
              <div className="status-card">
                <span>Trạng thái ghi WAL</span>
                <strong>{sqliteStatus.wal_active ? "Đang hoạt động" : "Chưa bật"}</strong>
                <p>{sqliteStatus.journal_mode || "Không xác định"}</p>
              </div>
              <div className="status-card">
                <span>Tri thức thương hiệu</span>
                <strong>{vectorDb.brand_knowledge ?? "N/A"}</strong>
                <p>Số bản ghi trong kho tri thức thương hiệu</p>
              </div>
              <div className="status-card">
                <span>Mẫu báo cáo tốt</span>
                <strong>{vectorDb.good_reports ?? "N/A"}</strong>
                <p>Số báo cáo mẫu chất lượng cao</p>
              </div>
            </div>
          </section>

          <ProcessPanel status={status} routeTrace={routeTrace} />

          <section className="sidebar-section">
            <div className="sidebar-section-head">
              <h3>Trạng thái mô hình</h3>
            </div>
            <div className="telemetry-block">
              <div className="telemetry-row">
                <span>Nguồn</span>
                <strong>{modelProvider}</strong>
              </div>
              <div className="telemetry-row">
                <span>Mô hình</span>
                <strong title={modelName}>{modelName}</strong>
              </div>
              <div className="telemetry-row">
                <span>Trạng thái cuộc gọi</span>
                <strong className={`status-badge status-${callStatus.tone}`}>{callStatus.label}</strong>
              </div>
              <div className="telemetry-row">
                <span>Độ trễ gần nhất</span>
                <strong>{latencyMs !== null ? `${latencyMs} ms` : "N/A"}</strong>
              </div>
              <div className="telemetry-row">
                <span>RPM cấu hình</span>
                <strong>{modelInfo?.router?.nvidia_rpm_limit || 40}</strong>
              </div>
            </div>
          </section>

          <section className="sidebar-section">
            <div className="sidebar-section-head">
              <h3>Công cụ đang chạy</h3>
            </div>
            <div className="telemetry-block">
              <div className="telemetry-row">
                <span>Tổng công cụ</span>
                <strong>{activeTools.length}</strong>
              </div>
              <div className="telemetry-row">
                <span>Danh sách</span>
                <strong>{activeTools.join(" · ")}</strong>
              </div>
            </div>
          </section>

          <section className="sidebar-section">
            <div className="sidebar-section-head">
              <h3>Nguồn đã tìm kiếm</h3>
            </div>
            <div className="source-list">
              {sources.length ? (
                sources.map((source) => (
                  <div key={source} className="source-item">
                    {source}
                  </div>
                ))
              ) : (
                <div className="source-empty">
                  Nguồn dữ liệu web hoặc tài liệu sẽ hiển thị tại đây sau khi hệ thống truy xuất evidence.
                </div>
              )}
            </div>
          </section>
        </div>
      ) : (
        <div className="sidebar-rail">
          <span className="rail-chip">{health?.checks?.database_exists ? "DB" : "!"}</span>
          <span className="rail-chip">{routeTrace?.route ? routeTrace.route.toUpperCase() : "AI"}</span>
          <span className="rail-chip">{modelInfo?.primary_model?.provider?.slice(0, 3)?.toUpperCase() || "LLM"}</span>
        </div>
      )}
    </aside>
  )
}

function App() {
  const [input, setInput] = useState("")
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const [activeRunId, setActiveRunId] = useState("")
  const [lastStatus, setLastStatus] = useState(null)
  const [latestArtifact, setLatestArtifact] = useState(null)
  const [routeTrace, setRouteTrace] = useState({})
  const [error, setError] = useState("")
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [theme, setTheme] = useState(() => localStorage.getItem("obsidian-theme") || "dark")
  const [health, setHealth] = useState(null)
  const [modelInfo, setModelInfo] = useState(null)
  const endRef = useRef(null)
  const isSidebarOpen = !sidebarCollapsed
  const hasArtifact = Boolean(latestArtifact)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem("obsidian-theme", theme)
  }, [theme])

  useEffect(() => {
    api.health().then(setHealth).catch(() => null)
    api.modelInfo().then(setModelInfo).catch(() => null)
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  useEffect(() => {
    if (!busy || !activeRunId) {
      return undefined
    }

    const statusSource = new EventSource(buildStreamUrl("/api/stream/pipeline-status"))
    const logsSource = new EventSource(buildStreamUrl(`/api/stream/agent-logs?run_id=${encodeURIComponent(activeRunId)}`))

    statusSource.onmessage = async (event) => {
      const payload = JSON.parse(event.data)
      if (payload.run_id !== activeRunId) {
        return
      }

      setLastStatus(payload)
      setRouteTrace(payload.route_trace || {})

      if (payload.status === "COMPLETED") {
        const [dashboard, reports, latestHealth] = await Promise.all([
          api.dashboardData(activeRunId),
          api.reports(),
          api.health().catch(() => null),
        ])

        const matchedReport = (reports.reports || []).find((item) => item.run_id === activeRunId)
        const report = matchedReport ? await api.report(matchedReport.id) : null
        const artifact = {
          runId: activeRunId,
          dashboard,
          report,
        }

        if (latestHealth) {
          setHealth(latestHealth)
        }

        setLatestArtifact(artifact)
        setMessages((current) => [
          ...current.filter((item) => item.id !== `thinking-${activeRunId}`),
          {
            id: `answer-${activeRunId}`,
            role: "assistant",
            text: summarizeCompletion(payload.route_trace || {}),
          },
        ])
        setBusy(false)
        statusSource.close()
        logsSource.close()
      }

      if (payload.status === "FAILED") {
        setBusy(false)
        setError(payload.error || "Không thể hoàn tất pipeline.")
        statusSource.close()
        logsSource.close()
      }
    }

    logsSource.onmessage = () => {}
    statusSource.onerror = () => statusSource.close()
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
    setMessages((current) => [...current, { id: `user-${Date.now()}`, role: "user", text: normalizedQuery }])
    setInput("")

    try {
      const response = await api.runPipeline(normalizedQuery)
      setActiveRunId(response.run_id)
      setBusy(true)
      setMessages((current) => [
        ...current,
        {
          id: `thinking-${response.run_id}`,
          role: "assistant",
          text: "Trợ lý AI đang phân tích yêu cầu, truy xuất dữ liệu và biên soạn báo cáo marketing.",
        },
      ])
    } catch (submitError) {
      setError(submitError.message || "Không thể kích hoạt pipeline.")
    }
  }

  async function handleSubmit(event) {
    event.preventDefault()
    await submitPrompt(input)
  }

  async function handlePromptChip(prompt) {
    setInput(prompt)
    await submitPrompt(prompt)
  }

  return (
    <div
      className={`app-shell app-container ${isSidebarOpen ? "sidebar-visible" : "sidebar-hidden"} ${hasArtifact ? "artifact-visible" : "artifact-hidden"}`}
    >
      <div className="workspace-shell">
        <ControlSidebar
          collapsed={sidebarCollapsed}
          onToggle={() => setSidebarCollapsed((current) => !current)}
          status={lastStatus}
          routeTrace={routeTrace}
          artifact={latestArtifact}
          modelInfo={modelInfo}
          health={health}
          busy={busy}
          error={error}
        />

        <section className="chat-stage">
          <header className="chat-header">
            <div className="hero-copy">
              <p className="hero-kicker">Obsidian Marketing Intelligence</p>
              <h1>OBSIDIAN MARKETING INTELLIGENCE</h1>
              <p className="hero-subtitle">Ra lệnh bằng trò chuyện, nhận phân tích, báo cáo và biểu đồ trong một không gian làm việc thống nhất.</p>
            </div>
            <ThemeToggle theme={theme} onToggle={() => setTheme((current) => (current === "dark" ? "light" : "dark"))} />
          </header>

          <section className="prompt-chip-row" aria-label="Gợi ý câu lệnh">
            {PROMPT_CHIPS.map((chip) => (
              <button key={chip.label} type="button" className="prompt-chip" onClick={() => handlePromptChip(chip.prompt)}>
                <span aria-hidden="true">{chip.icon}</span>
                <span>{chip.label}</span>
              </button>
            ))}
          </section>

          <main className="chat-thread">
            {!messages.length ? (
              <div className="chat-empty-state">
                Bắt đầu bằng một câu lệnh ngắn để phân tích KPI, tra cứu tài liệu thương hiệu hoặc dựng báo cáo chiến dịch.
              </div>
            ) : null}
            {messages.map((message) => (
              <ChatBubble key={message.id} message={message} />
            ))}
            <div ref={endRef} />
          </main>

          <footer className="chat-composer-wrap">
            {error ? <div className="chat-error">{error}</div> : null}
            <form className="chat-composer" onSubmit={handleSubmit}>
              <div className="composer-row">
                <textarea
                  id="chat-prompt"
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  placeholder={CHAT_PLACEHOLDER}
                  rows={3}
                />
                <button type="submit" disabled={busy}>
                  {busy ? "Đang xử lý..." : "Gửi"}
                </button>
              </div>
            </form>
          </footer>
        </section>

        {latestArtifact ? (
          <aside className="artifact-panel">
            <ArtifactWidget artifact={latestArtifact} />
          </aside>
        ) : null}
      </div>
    </div>
  )
}

export default App
