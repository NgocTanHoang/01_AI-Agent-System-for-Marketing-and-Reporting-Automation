import { formatLocalDateTime } from "../utils/dates"
import { useEffect, useMemo, useState } from "react"
import { marked } from "marked"
import { BookOpen, ChevronDown, Download, Pin, PinOff, Printer, RefreshCw, Search } from "lucide-react"
import { useOutletContext } from "react-router-dom"
import { api } from "../api/api"
import { sanitizeHtml } from "../utils/sanitizeHtml"
import { cleanAssistantMarkdown, replaceCitationMarkersInHtml } from "../utils/textSanitizers"
import EvidenceViewer from "../components/EvidenceViewer"
import AbstentionBanner from "../components/AbstentionBanner"

function Reports() {
  const { reports, activeReport, setActiveReport, refresh, dashboard, notify } = useOutletContext()
  const [filterMode, setFilterMode] = useState("all") // all | pinned
  const [searchQuery, setSearchQuery] = useState("")
  const [pinnedRunIds, setPinnedRunIds] = useState(new Set())
  const [runQueryById, setRunQueryById] = useState(new Map())
  const [pinning, setPinning] = useState(false)
  const [exportingPdf, setExportingPdf] = useState(false)
  const [pinReloadKey, setPinReloadKey] = useState(0)
  const [runEvidence, setRunEvidence] = useState({ citations: [], abstention: null })

  useEffect(() => {
    let active = true
    async function fetchRunMetadata() {
      try {
        const res = await api.runs({ limit: 100 })
        if (!active) return
        const rows = res.runs || []
        setPinnedRunIds(new Set(rows.filter((r) => Boolean(r.pinned)).map((r) => r.run_id)))
        const nextQueryMap = new Map()
        rows.forEach((r) => {
          const text = String(r.user_query || r.market_topic || "").trim()
          if (r.run_id && text) {
            nextQueryMap.set(r.run_id, text)
          }
        })
        setRunQueryById(nextQueryMap)
      } catch {
        // ignore if runs endpoint unavailable
      }
    }
    fetchRunMetadata()
    return () => {
      active = false
    }
  }, [reports, pinReloadKey])

  useEffect(() => {
    let active = true
    async function loadRunDetail() {
      if (!activeReport?.run_id) {
        setRunEvidence({
          citations: dashboard?.citations || [],
          abstention: dashboard?.abstention || null,
        })
        return
      }
      try {
        const detail = await api.runDetail(activeReport.run_id)
        if (!active) return
        setRunEvidence({
          citations: detail.citations || detail.dashboard_data?.citations || [],
          abstention: detail.abstention || detail.dashboard_data?.abstention || null,
        })
      } catch {
        if (!active) return
        setRunEvidence({
          citations: dashboard?.citations || [],
          abstention: dashboard?.abstention || null,
        })
      }
    }
    loadRunDetail()
    return () => {
      active = false
    }
  }, [activeReport, dashboard])

  const renderedReport = useMemo(() => {
    if (!activeReport?.content) return ""
    const html = sanitizeHtml(marked.parse(cleanAssistantMarkdown(activeReport.content)))
    return replaceCitationMarkersInHtml(html, runEvidence.citations || [])
  }, [activeReport, runEvidence.citations])

  const resolveReportTitle = (report) => {
    if (!report) return ""
    const directQuery = String(report.user_query || "").trim()
    if (directQuery) return directQuery
    const rawTitle = String(report.title || "").trim()
    if (rawTitle && rawTitle !== "AI Marketing Intelligence Report") return rawTitle
    const mappedQuery = report.run_id ? runQueryById.get(report.run_id) : ""
    return mappedQuery || rawTitle || "AI Marketing Intelligence Report"
  }

  const filteredReports = useMemo(() => {
    const base =
      filterMode === "pinned"
        ? (reports || []).filter((r) => pinnedRunIds.has(r.run_id))
        : reports || []
    const q = searchQuery.trim().toLowerCase()
    if (!q) return base
    return base.filter((r) => {
      const displayTitle = String(
        r.user_query ||
          (r.title && r.title !== "AI Marketing Intelligence Report" ? r.title : runQueryById.get(r.run_id)) ||
          r.title ||
          "",
      ).toLowerCase()
      return (
        displayTitle.includes(q) ||
        String(r.run_id || "").toLowerCase().includes(q) ||
        String(r.filename || "").toLowerCase().includes(q)
      )
    })
  }, [reports, filterMode, pinnedRunIds, searchQuery, runQueryById])

  const handleSelect = async (report) => {
    try {
      const payload = await api.report(report.id)
      setActiveReport(payload)
    } catch (err) {
      notify?.("error", err.message || "Không thể tải báo cáo.")
    }
  }

  const handleTogglePin = async (runId) => {
    if (!runId) return
    setPinning(true)
    const nextPinned = !pinnedRunIds.has(runId)
    try {
      await api.pinRun(runId, nextPinned)
      setPinnedRunIds((prev) => {
        const next = new Set(prev)
        if (nextPinned) next.add(runId)
        else next.delete(runId)
        return next
      })
      notify?.("success", nextPinned ? `Đã ghim phiên ${runId}` : `Đã bỏ ghim phiên ${runId}`)
    } catch (err) {
      notify?.("error", err.message || "Không thể cập nhật trạng thái ghim.")
    } finally {
      setPinning(false)
    }
  }

  const handleExportMd = () => {
    if (!activeReport?.content) return
    const blob = new Blob([activeReport.content], { type: "text/markdown;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = activeReport.filename || `report_${activeReport.run_id || "export"}.md`
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    URL.revokeObjectURL(url)
    notify?.("success", "Đã xuất tệp Markdown.")
  }

  const handleExportPdf = async () => {
    if (!activeReport?.id || exportingPdf) return
    setExportingPdf(true)
    try {
      const { blob, filename } = await api.downloadReportPdf(activeReport.id)
      const url = URL.createObjectURL(blob)
      const link = document.createElement("a")
      link.href = url
      link.download = filename
      document.body.appendChild(link)
      link.click()
      document.body.removeChild(link)
      URL.revokeObjectURL(url)
      notify?.("success", "Đã xuất báo cáo PDF điều hành.")
    } catch (err) {
      notify?.("error", err.message || "Không thể xuất báo cáo PDF.")
    } finally {
      setExportingPdf(false)
    }
  }

  const handlePrint = () => {
    window.print()
  }

  const activePinned = activeReport?.run_id ? pinnedRunIds.has(activeReport.run_id) : false
  const citationCount = runEvidence.citations?.length || 0

  return (
    <div className="grid gap-5 xl:grid-cols-[300px_minmax(0,1fr)] min-w-0">
      <section className="rounded-xl border border-line bg-surface p-4 xl:p-5 print:hidden min-w-0" data-screen="reports-list">
        <div className="flex items-center justify-between gap-2 min-w-0">
          <div className="min-w-0 flex-1">
            <h2 className="text-base font-semibold text-ink-primary truncate">Danh sách báo cáo</h2>
            <p className="mt-0.5 text-xs text-ink-muted truncate">Báo cáo điều hành đã lưu trữ.</p>
          </div>
          <button
            type="button"
            onClick={() => {
              refresh()
              setPinReloadKey((k) => k + 1)
            }}
            className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-secondary hover:text-ink-primary transition-colors motion-reduce:transition-none"
          >
            <RefreshCw className="h-3.5 w-3.5 shrink-0" />
            <span>Làm mới</span>
          </button>
        </div>

        <div className="relative mt-3">
          <Search className="w-3.5 h-3.5 text-ink-muted absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            type="search"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Tìm báo cáo theo tên hoặc mã..."
            aria-label="Tìm báo cáo"
            className="w-full rounded-lg border border-line bg-canvas pl-8 pr-2.5 py-1.5 text-xs text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </div>

        <div className="mt-3 flex gap-2">
          <button
            type="button"
            onClick={() => setFilterMode("all")}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors motion-reduce:transition-none ${
              filterMode === "all"
                ? "bg-accent text-white"
                : "border border-line bg-elevated text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Tất cả ({reports?.length || 0})
          </button>
          <button
            type="button"
            onClick={() => setFilterMode("pinned")}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition-colors motion-reduce:transition-none ${
              filterMode === "pinned"
                ? "bg-accent text-white"
                : "border border-line bg-elevated text-ink-secondary hover:text-ink-primary"
            }`}
          >
            Đã ghim ({pinnedRunIds.size})
          </button>
        </div>

        <div className="mt-4 max-h-[640px] overflow-y-auto pr-1 space-y-2">
          {filteredReports.length ? (
            filteredReports.map((report) => {
              const isPinned = pinnedRunIds.has(report.run_id)
              const isSelected = activeReport?.id === report.id
              return (
                <button
                  type="button"
                  key={report.id}
                  onClick={() => handleSelect(report)}
                  className={`w-full rounded-lg border p-3 text-left transition-colors motion-reduce:transition-none ${
                    isSelected
                      ? "border-accent/50 bg-accent-soft"
                      : "border-line bg-elevated/70 hover:border-line-strong hover:bg-elevated"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <p className="text-sm font-semibold text-ink-primary leading-snug line-clamp-2">
                      {resolveReportTitle(report)}
                    </p>
                    {isPinned ? <Pin className="h-3.5 w-3.5 shrink-0 text-tone-warning-text mt-0.5" /> : null}
                  </div>
                  <div className="mt-2 flex items-center justify-between gap-2 text-[11px] text-ink-muted tabular-nums">
                    <span className="font-mono font-medium text-ink-secondary">#{report.run_id}</span>
                    <span>{formatLocalDateTime(report.created_at)}</span>
                  </div>
                </button>
              )
            })
          ) : (
            <div className="rounded-lg border border-dashed border-line bg-elevated p-5 text-xs text-ink-muted text-center">
              {searchQuery
                ? "Không tìm thấy báo cáo phù hợp."
                : filterMode === "pinned"
                  ? "Chưa có báo cáo nào được ghim."
                  : "Chưa có báo cáo nào được lưu."}
            </div>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-line bg-surface p-4 xl:p-5 min-w-0" data-screen="report-preview">
        <div className="flex flex-wrap xl:flex-nowrap items-center justify-between gap-3 border-b border-line pb-4 min-w-0">
          <div className="min-w-0 flex-1">
            <h2 className="text-base xl:text-lg font-semibold text-ink-primary truncate">
              {activeReport ? resolveReportTitle(activeReport) : "Nội dung báo cáo chi tiết"}
            </h2>
            <p className="mt-0.5 text-xs text-ink-muted truncate">
              {activeReport
                ? `Mã phiên #${activeReport.run_id || "N/A"} • ${formatLocalDateTime(activeReport.created_at)}`
                : "Chọn một báo cáo ở danh sách bên trái để đọc."}
            </p>
          </div>
          {activeReport ? (
            <div className="flex flex-nowrap items-center gap-1.5 shrink-0 print:hidden">
              <button
                type="button"
                disabled={pinning || !activeReport.run_id}
                onClick={() => handleTogglePin(activeReport.run_id)}
                className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary hover:border-line-strong disabled:opacity-40 transition-colors motion-reduce:transition-none"
              >
                {activePinned ? <PinOff className="h-3.5 w-3.5 text-tone-warning-text" /> : <Pin className="h-3.5 w-3.5" />}
                <span>{activePinned ? "Bỏ ghim" : "Ghim"}</span>
              </button>
              <button
                type="button"
                onClick={handleExportMd}
                className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary hover:border-line-strong transition-colors motion-reduce:transition-none"
              >
                <Download className="h-3.5 w-3.5" />
                <span>Xuất .md</span>
              </button>
              <button
                type="button"
                onClick={handlePrint}
                className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary hover:border-line-strong transition-colors motion-reduce:transition-none"
              >
                <Printer className="h-3.5 w-3.5" />
                <span>In trang</span>
              </button>
              <button
                type="button"
                disabled={exportingPdf}
                onClick={handleExportPdf}
                className="whitespace-nowrap shrink-0 inline-flex items-center gap-1.5 rounded-lg bg-accent px-2.5 py-1.5 text-xs font-medium text-white hover:bg-accent-hover disabled:opacity-50 transition-colors motion-reduce:transition-none"
              >
                <Download className="h-3.5 w-3.5" />
                <span>{exportingPdf ? "Đang tạo PDF..." : "Xuất PDF"}</span>
              </button>
            </div>
          ) : null}
        </div>

        {activeReport ? (
          <div className="mt-5 space-y-5">
            <AbstentionBanner abstention={runEvidence.abstention} />
            <article
              className="report-preview markdown-prose max-h-[700px] overflow-auto rounded-xl border border-line bg-canvas p-6 print:max-h-none print:border-0 print:bg-white print:text-black"
              dangerouslySetInnerHTML={{ __html: renderedReport }}
            />
            <details className="rounded-xl border border-line bg-elevated/50 p-4 print:hidden">
              <summary className="cursor-pointer select-none flex items-center justify-between gap-2 text-xs font-semibold text-ink-primary">
                <span className="inline-flex items-center gap-2">
                  <BookOpen className="w-4 h-4 text-accent-text" />
                  <span>Tài liệu tham chiếu & Giới hạn phân tích</span>
                  {citationCount > 0 ? (
                    <span className="rounded-full bg-accent-soft px-2 py-0.5 text-[10px] font-semibold text-accent-text tabular-nums">
                      {citationCount} nguồn
                    </span>
                  ) : null}
                </span>
                <ChevronDown className="w-4 h-4 text-ink-muted shrink-0" />
              </summary>
              <div className="mt-3 space-y-3 border-t border-line pt-3">
                <p className="text-xs leading-relaxed text-ink-secondary">
                  Báo cáo sử dụng các chỉ số xác thực từ SQLite (doanh thu, sản lượng, ASP) và chỉ số ước lượng Proxy
                  (ROAS/ROI đơn chạm, chưa trừ giá vốn COGS). Các chỉ số cấp đơn hàng/click (AOV, CTR, CPC) không được
                  suy diễn do schema hiện tại chưa có cột <code>order_id</code>, <code>clicks</code>,{" "}
                  <code>impressions</code>.
                </p>
                {citationCount > 0 ? <EvidenceViewer citations={runEvidence.citations} /> : null}
              </div>
            </details>
          </div>
        ) : (
          <p className="mt-5 text-sm text-ink-muted">Chọn một báo cáo ở danh sách bên trái để xem nội dung.</p>
        )}
      </section>
    </div>
  )
}

export default Reports
