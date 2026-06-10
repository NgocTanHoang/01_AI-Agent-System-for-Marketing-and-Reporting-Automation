import { useEffect, useMemo, useRef, useState } from "react"
import { marked } from "marked"
import { api, buildStreamUrl } from "./api/api"
import TelemetryPanel from "./components/TelemetryPanel"

marked.setOptions({
  breaks: true,
  gfm: true,
})

const PROMPT_CHIPS = [
  {
    icon: "📊",
    label: "Phan tich KPI va ngan sach",
    prompt: "Phan tich KPI chien dich co ROI cao nhat va de xuat tai phan bo ngan sach.",
  },
  {
    icon: "📑",
    label: "Tra cuu cam nang thuong hieu",
    prompt: "Tra cuu brand guideline cho campaign flagship va goi y messaging phu hop.",
  },
  {
    icon: "💡",
    label: "Lap brief marketing",
    prompt: "Ket hop du lieu doanh thu voi insight noi bo de viet brief marketing bang tieng Viet.",
  },
]

const TOOL_LABELS = {
  vector: ["Tra cuu vector", "Kiem soat SQL (An toan)", "DuckDuckGo"],
  sql: ["Kiem soat SQL (An toan)", "DuckDuckGo"],
  hybrid: ["Tra cuu vector", "Kiem soat SQL (An toan)", "DuckDuckGo"],
}

const CHAT_PLACEHOLDER =
  "Nhap yeu cau phan tich chien dich, tra cuu guideline hoac tao brief marketing."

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
      label: "Dinh tuyen yeu cau",
      percent: routeDone ? 25 : currentStatus === "RUNNING" ? 10 : 0,
      state: routeDone ? "done" : currentStatus === "RUNNING" ? "active" : "idle",
    },
    {
      key: "retrieval",
      label: "Truy xuat du lieu",
      percent: evidenceReady ? 50 : routeDone ? 32 : 0,
      state: evidenceReady ? "done" : routeDone ? "active" : "idle",
    },
    {
      key: "synthesis",
      label: "Tong hop da tac nhan",
      percent: synthesisReady ? 75 : completedAgents > 0 ? 57 : 0,
      state: synthesisReady ? "done" : completedAgents > 0 ? "active" : "idle",
    },
    {
      key: "done",
      label: "Hoan tat",
      percent: reportReady ? 100 : currentStatus === "RUNNING" ? 84 : 0,
      state: reportReady ? "done" : currentStatus === "RUNNING" ? "active" : "idle",
    },
  ]
}

function collectSearchSources(routeTrace) {
  const sources = []

  if (routeTrace?.sql_query) {
    sources.push(`SQL: ${routeTrace.sql_query}`)
  }

  const vectorEvidence = routeTrace?.vector_evidence || ""
  vectorEvidence
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.includes("Nguon:") || line.includes("Source:") || line.includes("Ngu"))
    .forEach((line) => {
      const normalized = line.replace("Nguon:", "").replace("Source:", "").trim()
      if (normalized && !sources.includes(normalized)) {
        sources.push(normalized)
      }
    })

  return sources.slice(0, 10)
}

function summarizeCompletion(routeTrace) {
  const routeLabel = routeTrace?.route ? `Luong xu ly: ${routeTrace.route}.` : ""
  return `Tac vu da hoan tat. ${routeLabel} Theo doi telemetry o panel ben phai va tiep tuc dua lenh neu can.`
}

function ThemeToggle({ theme, onToggle }) {
  return (
    <button type="button" className="icon-toggle" onClick={onToggle} aria-label="Chuyen che do giao dien">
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

function ProcessPanel({ status, routeTrace }) {
  const processSteps = useMemo(() => buildProcessSteps(status, routeTrace), [status, routeTrace])
  const progressPercent = processSteps.reduce((max, step) => Math.max(max, step.percent), 0)

  return (
    <section className="sidebar-section">
      <div className="sidebar-section-head">
        <h3>Tien do xu ly</h3>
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
    return { label: "Loi / Dang fallback...", tone: "error" }
  }
  if (busy || status?.status === "RUNNING") {
    return { label: "Dang xu ly cuoc goi (SSE)...", tone: "warning" }
  }
  const providerReady = modelInfo?.primary_model?.api_connected || modelInfo?.backup_provider?.api_connected
  if (providerReady || status?.status === "COMPLETED" || status?.status === "IDLE") {
    return { label: "San sang", tone: "ready" }
  }
  return { label: "Cho cau hinh mo hinh", tone: "warning" }
}

function ControlSidebar({ status, routeTrace, modelInfo, health, busy, error }) {
  const completedAgents = (status?.agent_status || []).filter((agent) => agent.status === "completed")
  const lastAgent = completedAgents[completedAgents.length - 1]
  const latencyMs = lastAgent?.latency_ms ?? null
  const activeTools = TOOL_LABELS[routeTrace?.route] || ["Kiem soat SQL (An toan)", "DuckDuckGo"]
  const sources = useMemo(() => collectSearchSources(routeTrace), [routeTrace])
  const vectorDb = health?.vector_db || {}
  const sqliteStatus = health?.sqlite || {}
  const callStatus = buildCallStatus({ busy, error, status, modelInfo })
  const modelProvider =
    lastAgent?.provider || modelInfo?.primary_model?.provider || modelInfo?.backup_provider?.provider || "Fallback"
  const modelName =
    lastAgent?.model || modelInfo?.primary_model?.name || modelInfo?.backup_provider?.name || "Chua cau hinh"

  return (
    <aside className="control-sidebar">
      <div className="sidebar-header">
        <div className="sidebar-header-copy">
          <p className="sidebar-kicker">Giam sat he thong</p>
          <h2>GIAM SAT HE THONG</h2>
        </div>
      </div>

      <div className="sidebar-scroll">
        <section className="sidebar-section">
          <div className="sidebar-section-head">
            <h3>Tinh trang co so du lieu</h3>
          </div>
          <div className="status-grid">
            <div className="status-card">
              <span>SQLite</span>
              <strong>{health?.checks?.database_exists ? "San sang" : "Khong kha dung"}</strong>
              <p>{sqliteStatus.read_only ? "Che do chi doc dang bat" : "Che do ghi dang bat"}</p>
            </div>
            <div className="status-card">
              <span>Trang thai ghi WAL</span>
              <strong>{sqliteStatus.wal_active ? "Dang hoat dong" : "Chua bat"}</strong>
              <p>{sqliteStatus.journal_mode || "Khong xac dinh"}</p>
            </div>
            <div className="status-card">
              <span>Tri thuc thuong hieu</span>
              <strong>{vectorDb.brand_knowledge ?? "N/A"}</strong>
              <p>So ban ghi trong kho tri thuc thuong hieu</p>
            </div>
            <div className="status-card">
              <span>Mau bao cao tot</span>
              <strong>{vectorDb.good_reports ?? "N/A"}</strong>
              <p>So bao cao mau chat luong cao</p>
            </div>
          </div>
        </section>

        <ProcessPanel status={status} routeTrace={routeTrace} />

        <section className="sidebar-section">
          <div className="sidebar-section-head">
            <h3>Trang thai mo hinh</h3>
          </div>
          <div className="telemetry-block">
            <div className="telemetry-row">
              <span>Nguon</span>
              <strong>{modelProvider}</strong>
            </div>
            <div className="telemetry-row">
              <span>Mo hinh</span>
              <strong title={modelName}>{modelName}</strong>
            </div>
            <div className="telemetry-row telemetry-row-call-status">
              <span>Trang thai cuoc goi</span>
              <strong className={`status-badge status-${callStatus.tone}`} title={callStatus.label}>
                <span className="status-dot" aria-hidden="true" />
                <span className="status-text">{callStatus.label}</span>
              </strong>
            </div>
            <div className="telemetry-row">
              <span>Do tre gan nhat</span>
              <strong>{latencyMs !== null ? `${latencyMs} ms` : "N/A"}</strong>
            </div>
            <div className="telemetry-row">
              <span>RPM cau hinh</span>
              <strong>{modelInfo?.router?.nvidia_rpm_limit || 40}</strong>
            </div>
          </div>
        </section>

        <section className="sidebar-section">
          <div className="sidebar-section-head">
            <h3>Cong cu dang chay</h3>
          </div>
          <div className="telemetry-block">
            <div className="telemetry-row">
              <span>Tong cong cu</span>
              <strong>{activeTools.length}</strong>
            </div>
            <div className="telemetry-row telemetry-row-tools">
              <span>Danh sach</span>
              <div className="telemetry-value-block">
                <strong title={activeTools.join(" · ")}>{activeTools.join(" · ")}</strong>
              </div>
            </div>
          </div>
        </section>

        <section className="sidebar-section">
          <div className="sidebar-section-head">
            <h3>Nguon da tim kiem</h3>
          </div>
          <div className="source-list">
            {sources.length ? (
              sources.map((source) => (
                <div key={source} className="source-item">
                  {source}
                </div>
              ))
            ) : (
              <div className="source-empty">Nguon du lieu se hien thi tai day sau khi he thong truy xuat evidence.</div>
            )}
          </div>
        </section>
      </div>
    </aside>
  )
}

function App() {
  const [input, setInput] = useState("")
  const [messages, setMessages] = useState([])
  const [busy, setBusy] = useState(false)
  const [activeRunId, setActiveRunId] = useState("")
  const [lastStatus, setLastStatus] = useState(null)
  const [routeTrace, setRouteTrace] = useState({})
  const [telemetryLogs, setTelemetryLogs] = useState([])
  const [error, setError] = useState("")
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false)
  const [isTelemetryOpen, setIsTelemetryOpen] = useState(false)
  const [theme, setTheme] = useState(() => localStorage.getItem("ai-marketing-theme") || "dark")
  const [health, setHealth] = useState(null)
  const [modelInfo, setModelInfo] = useState(null)
  const endRef = useRef(null)
  const isSidebarOpen = !sidebarCollapsed

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    localStorage.setItem("ai-marketing-theme", theme)
  }, [theme])

  useEffect(() => {
    api.health().then(setHealth).catch(() => null)
    api.modelInfo().then(setModelInfo).catch(() => null)
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
  }, [messages])

  useEffect(() => {
    if (busy) {
      setIsTelemetryOpen(true)
    }
  }, [busy])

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
        setBusy(false)
        setMessages((current) => [
          ...current.filter((item) => item.id !== `thinking-${activeRunId}`),
          {
            id: `answer-${activeRunId}`,
            role: "assistant",
            text: summarizeCompletion(payload.route_trace || {}),
          },
        ])
        api.health().then(setHealth).catch(() => null)
        statusSource.close()
        logsSource.close()
      }

      if (payload.status === "FAILED") {
        setBusy(false)
        setError(payload.error || "Khong the hoan tat pipeline.")
        statusSource.close()
        logsSource.close()
      }
    }

    logsSource.onmessage = (event) => {
      const payload = JSON.parse(event.data)
      setTelemetryLogs(payload.logs || [])
    }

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
    setTelemetryLogs([])
    setRouteTrace({})
    setIsTelemetryOpen(true)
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
          text: "Tro ly AI dang phan tich yeu cau, truy xuat du lieu va tong hop ket qua.",
        },
      ])
    } catch (submitError) {
      setError(submitError.message || "Khong the kich hoat pipeline.")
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
      className={`app-shell app-container ${isSidebarOpen ? "sidebar-visible" : "sidebar-hidden"} ${isTelemetryOpen ? "telemetry-visible" : "telemetry-hidden"}`}
    >
      <div className="workspace-shell">
        <ControlSidebar status={lastStatus} routeTrace={routeTrace} modelInfo={modelInfo} health={health} busy={busy} error={error} />

        <section className="chat-stage">
          <button
            type="button"
            className="sidebar-toggle-btn"
            onClick={() => setSidebarCollapsed((current) => !current)}
            aria-label={isSidebarOpen ? "Thu nho sidebar giam sat" : "Mo rong sidebar giam sat"}
          >
            <span>{isSidebarOpen ? "◀" : "▶"}</span>
          </button>
          <button
            type="button"
            className="telemetry-toggle-btn"
            onClick={() => setIsTelemetryOpen((current) => !current)}
            aria-label={isTelemetryOpen ? "Thu nho panel telemetry" : "Mo rong panel telemetry"}
          >
            <span>{isTelemetryOpen ? "▶" : "◀"}</span>
          </button>

          <div className="chat-toolbar">
            <div className="workspace-titlebar">
              <span className="workspace-title">AI Marketing Workspace</span>
            </div>
            <ThemeToggle theme={theme} onToggle={() => setTheme((current) => (current === "dark" ? "light" : "dark"))} />
          </div>

          <main className="chat-thread">
            {!messages.length ? (
              <section className="prompt-chip-row" aria-label="Goi y cau lenh">
                {PROMPT_CHIPS.map((chip) => (
                  <button key={chip.label} type="button" className="prompt-chip" onClick={() => handlePromptChip(chip.prompt)}>
                    <span aria-hidden="true">{chip.icon}</span>
                    <span>{chip.label}</span>
                  </button>
                ))}
              </section>
            ) : null}

            {!messages.length ? (
              <div className="chat-empty-state">
                Dat cau hoi de truy van SQL an toan, goi tool, va theo doi telemetry thuc thi theo thoi gian thuc.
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
                  {busy ? "Dang xu ly..." : "Gui"}
                </button>
              </div>
            </form>
          </footer>
        </section>

        <TelemetryPanel runId={activeRunId} status={lastStatus} routeTrace={routeTrace} logs={telemetryLogs} busy={busy} />
      </div>
    </div>
  )
}

export default App
