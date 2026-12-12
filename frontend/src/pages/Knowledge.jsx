import { useEffect, useState } from "react"
import { useOutletContext } from "react-router-dom"
import {
  AlertTriangle,
  Archive,
  CheckCircle2,
  Database,
  FileUp,
  RefreshCw,
  RotateCcw,
  Search,
  Send,
  ShieldAlert,
  Trash2,
  UploadCloud,
} from "lucide-react"
import { api } from "../api/api"

const ALLOWED_EXTENSIONS = [".txt", ".md", ".csv", ".xlsx", ".docx", ".yaml"]

const DOMAIN_OPTIONS = [
  { value: "", label: "Tự động nhận diện" },
  { value: "brand_management", label: "brand_management" },
  { value: "marketing_analytics_measurement", label: "marketing_analytics_measurement" },
  { value: "marketing_strategy_planning", label: "marketing_strategy_planning" },
  { value: "digital_social_marketing", label: "digital_social_marketing" },
  { value: "case_studies_best_practices", label: "case_studies_best_practices" },
  { value: "product_management", label: "product_management" },
  { value: "pricing_strategy", label: "pricing_strategy" },
  { value: "consumer_behavior", label: "consumer_behavior" },
]

const KNOWLEDGE_TYPE_OPTIONS = [
  { value: "", label: "Tự động nhận diện" },
  { value: "CONCEPT", label: "CONCEPT" },
  { value: "FRAMEWORK", label: "FRAMEWORK" },
  { value: "METRIC", label: "METRIC" },
  { value: "FORMULA", label: "FORMULA" },
  { value: "METHODOLOGY", label: "METHODOLOGY" },
  { value: "CASE_STUDY", label: "CASE_STUDY" },
  { value: "BEST_PRACTICE", label: "BEST_PRACTICE" },
  { value: "DECISION_RULE", label: "DECISION_RULE" },
  { value: "BENCHMARK", label: "BENCHMARK" },
]

const LIFECYCLE_OPTIONS = [
  "DRAFT",
  "UNDER_REVIEW",
  "VERIFIED",
  "PUBLISHED",
  "DEPRECATED",
  "ARCHIVED",
  "SOFT_DELETED",
  "QUARANTINED",
]

const STATUS_BADGE = {
  PUBLISHED: "bg-tone-success-soft text-tone-success-text border-tone-success/30",
  VERIFIED: "bg-tone-success-soft text-tone-success-text border-tone-success/30",
  UNDER_REVIEW: "bg-accent-soft text-accent-text border-accent/30",
  DRAFT: "bg-tone-warning-soft text-tone-warning-text border-tone-warning/30",
  DEPRECATED: "bg-elevated text-ink-secondary border-line",
  ARCHIVED: "bg-elevated text-ink-muted border-line",
  SOFT_DELETED: "bg-tone-danger-soft text-tone-danger-text border-tone-danger/30",
  QUARANTINED: "bg-tone-danger-soft text-tone-danger-text border-tone-danger/40",
}

export default function Knowledge() {
  const outlet = useOutletContext() || {}
  const notify = outlet.notify

  const [statusInfo, setStatusInfo] = useState(null)
  const [items, setItems] = useState([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [reloadKey, setReloadKey] = useState(0)

  const [selectedId, setSelectedId] = useState(null)
  const [detail, setDetail] = useState(null)
  const [detailLoading, setDetailLoading] = useState(false)

  const [query, setQuery] = useState("")
  const [domain, setDomain] = useState("")
  const [knowledgeType, setKnowledgeType] = useState("")
  const [lifecycleStatus, setLifecycleStatus] = useState("")
  const [verificationStatus, setVerificationStatus] = useState("")
  const [offset, setOffset] = useState(0)
  const limit = 20

  const [dragActive, setDragActive] = useState(false)
  const [uploadFile, setUploadFile] = useState(null)
  const [uploadTitle, setUploadTitle] = useState("")
  const [uploadDomain, setUploadDomain] = useState("")
  const [uploadType, setUploadType] = useState("")
  const [uploading, setUploading] = useState(false)
  const [reindexing, setReindexing] = useState(false)
  const [transitionReason, setTransitionReason] = useState("")
  const [acting, setActing] = useState(false)

  useEffect(() => {
    let active = true
    async function fetchKnowledge() {
      try {
        const [st, listRes] = await Promise.all([
          api.knowledgeStatus(),
          api.knowledgeItems({
            q: query,
            domain,
            knowledge_type: knowledgeType,
            lifecycle_status: lifecycleStatus,
            verification_status: verificationStatus,
            limit,
            offset,
          }),
        ])
        if (!active) return
        setStatusInfo(st)
        setItems(listRes.items || [])
        setTotal(listRes.total || 0)
        setError("")
      } catch (err) {
        if (!active) return
        setError(err.message || "Không thể tải danh sách tri thức.")
      } finally {
        if (active) setLoading(false)
      }
    }
    fetchKnowledge()
    return () => {
      active = false
    }
  }, [query, domain, knowledgeType, lifecycleStatus, verificationStatus, offset, reloadKey])

  const triggerReload = () => {
    setLoading(true)
    setReloadKey((k) => k + 1)
  }

  const openDetail = async (sourceId) => {
    setSelectedId(sourceId)
    setDetailLoading(true)
    try {
      const res = await api.knowledgeItem(sourceId)
      setDetail(res)
    } catch (err) {
      notify?.("error", err.message || "Không thể tải chi tiết tài liệu.")
    } finally {
      setDetailLoading(false)
    }
  }

  const handleFileSelect = (file) => {
    if (!file) return
    const ext = `.${(file.name.split(".").pop() || "").toLowerCase()}`
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      notify?.("error", `Định dạng không hỗ trợ (${ext}). Chỉ chấp nhận: ${ALLOWED_EXTENSIONS.join(", ")}`)
      return
    }
    setUploadFile(file)
    if (!uploadTitle) {
      setUploadTitle(file.name.replace(/\.[^.]+$/, ""))
    }
  }

  const handleUpload = async (e) => {
    e.preventDefault()
    if (!uploadFile) {
      notify?.("warning", "Vui lòng chọn tệp tài liệu để tải lên.")
      return
    }
    setUploading(true)
    try {
      const formData = new FormData()
      formData.append("file", uploadFile)
      if (uploadTitle.trim()) formData.append("title", uploadTitle.trim())
      if (uploadDomain) formData.append("domain", uploadDomain)
      if (uploadType) formData.append("knowledge_type", uploadType)
      formData.append("actor", "web_operator")

      const res = await api.uploadKnowledge(formData)
      notify?.(
        res.warnings?.length ? "warning" : "success",
        `Đã nạp ${res.source_id} (${res.chunk_count} chunks) ở trạng thái ${res.lifecycle_status}.`,
      )
      setUploadFile(null)
      setUploadTitle("")
      triggerReload()
      if (res.source_id) {
        openDetail(res.source_id)
      }
    } catch (err) {
      notify?.("error", err.message || "Tải lên tài liệu thất bại.")
    } finally {
      setUploading(false)
    }
  }

  const handleTransition = async (action) => {
    if (!selectedId) return
    setActing(true)
    try {
      const res = await api.transitionKnowledge(selectedId, {
        action,
        actor: "web_operator",
        reason: transitionReason || `Web UI action: ${action}`,
      })
      notify?.("success", `Đã chuyển trạng thái ${res.source_id} -> ${res.lifecycle_status}`)
      setTransitionReason("")
      triggerReload()
      await openDetail(selectedId)
    } catch (err) {
      notify?.("error", err.message || `Không thể thực hiện ${action}.`)
    } finally {
      setActing(false)
    }
  }

  const handleReindex = async () => {
    setReindexing(true)
    try {
      const res = await api.reindexKnowledge()
      notify?.("success", `Re-index hoàn tất: ${res.status || "synced"}`)
      triggerReload()
    } catch (err) {
      notify?.("error", err.message || "Re-index thất bại.")
    } finally {
      setReindexing(false)
    }
  }

  const totalPages = Math.max(1, Math.ceil(total / limit))
  const currentPage = Math.floor(offset / limit) + 1

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-ink-primary">Kho tri thức & Vòng đời tài liệu</h2>
          <p className="mt-1 text-sm text-ink-secondary">
            Quản lý tri thức doanh nghiệp, kiểm duyệt trạng thái DRAFT → PENDING_REVIEW → VERIFIED → PUBLISHED và đồng bộ Dense/BM25.
          </p>
        </div>

        <button
          type="button"
          onClick={handleReindex}
          disabled={reindexing}
          className="inline-flex items-center gap-2 rounded-lg border border-accent/30 bg-accent-soft px-3.5 py-2 text-xs font-semibold text-accent-text transition-colors hover:bg-accent/15 disabled:opacity-50 motion-reduce:transition-none"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${reindexing ? "animate-spin" : ""}`} />
          {reindexing ? "Đang Re-index..." : "Re-index BM25 & Vector"}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="rounded-xl border border-line bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">RAG v2 Engine</div>
          <div className="mt-2">
            <span
              className={`inline-flex rounded-full border px-2.5 py-0.5 text-xs font-semibold ${
                statusInfo?.rag_v2_enabled
                  ? "border-tone-success/30 bg-tone-success-soft text-tone-success-text"
                  : "border-tone-warning/30 bg-tone-warning-soft text-tone-warning-text"
              }`}
            >
              {statusInfo?.rag_v2_enabled ? "ENABLED" : "DISABLED"}
            </span>
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Tổng nguồn tri thức</div>
          <div className="mt-1.5 text-2xl font-bold text-ink-primary tabular-nums">{statusInfo?.total_sources ?? 0}</div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Published Chunks</div>
          <div className="mt-1.5 text-2xl font-bold text-tone-success-text tabular-nums">
            {statusInfo?.published_chunks ?? 0}
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-4">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Dense / BM25 Sync</div>
          <div className="mt-2 text-xs font-semibold uppercase text-ink-primary">
            {statusInfo?.dense_bm25_sync_status || "uninitialized"}
          </div>
        </div>
      </div>

      <form
        onSubmit={handleUpload}
        onDragOver={(e) => {
          e.preventDefault()
          setDragActive(true)
        }}
        onDragLeave={() => setDragActive(false)}
        onDrop={(e) => {
          e.preventDefault()
          setDragActive(false)
          const dropped = e.dataTransfer?.files?.[0]
          if (dropped) handleFileSelect(dropped)
        }}
        className={`rounded-xl border p-5 transition-colors motion-reduce:transition-none ${
          dragActive ? "border-accent bg-accent-soft" : "border-line bg-surface"
        }`}
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-ink-primary">
            <UploadCloud className="h-4 w-4 text-accent-text" />
            <span>Nạp tài liệu mới vào Lifecycle Store</span>
          </div>
          <span className="text-xs text-ink-muted">Hỗ trợ: {ALLOWED_EXTENSIONS.join(", ")} (Tối đa 10 MB)</span>
        </div>

        <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-12">
          <label className="md:col-span-4 flex cursor-pointer items-center gap-2 rounded-lg border border-dashed border-line-strong bg-elevated px-3 py-2 text-xs text-ink-secondary hover:border-accent">
            <FileUp className="h-4 w-4 shrink-0 text-accent-text" />
            <span className="truncate">{uploadFile ? uploadFile.name : "Kéo thả hoặc chọn tệp..."}</span>
            <input
              type="file"
              accept={ALLOWED_EXTENSIONS.join(",")}
              className="hidden"
              onChange={(e) => handleFileSelect(e.target.files?.[0])}
            />
          </label>

          <input
            type="text"
            value={uploadTitle}
            onChange={(e) => setUploadTitle(e.target.value)}
            placeholder="Tiêu đề tài liệu"
            className="md:col-span-3 rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />

          <select
            value={uploadDomain}
            onChange={(e) => setUploadDomain(e.target.value)}
            className="md:col-span-2 rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
          >
            {DOMAIN_OPTIONS.map((opt) => (
              <option key={opt.value || "auto"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <select
            value={uploadType}
            onChange={(e) => setUploadType(e.target.value)}
            className="md:col-span-2 rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
          >
            {KNOWLEDGE_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value || "auto"} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>

          <button
            type="submit"
            disabled={uploading || !uploadFile}
            className="md:col-span-1 rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-40 motion-reduce:transition-none"
          >
            {uploading ? "..." : "Tải lên"}
          </button>
        </div>
      </form>

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-line bg-surface p-4">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-3 top-2.5 h-3.5 w-3.5 text-ink-muted" />
          <input
            type="text"
            value={query}
            onChange={(e) => {
              setLoading(true)
              setOffset(0)
              setQuery(e.target.value)
            }}
            placeholder="Tìm theo tiêu đề hoặc source_id..."
            className="w-full rounded-lg border border-line bg-canvas pl-9 pr-3 py-2 text-xs text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </div>

        <select
          value={domain}
          onChange={(e) => {
            setLoading(true)
            setOffset(0)
            setDomain(e.target.value)
          }}
          className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
        >
          <option value="">Tất cả Domain</option>
          {DOMAIN_OPTIONS.filter((o) => o.value).map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <select
          value={knowledgeType}
          onChange={(e) => {
            setLoading(true)
            setOffset(0)
            setKnowledgeType(e.target.value)
          }}
          className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
        >
          <option value="">Tất cả Loại</option>
          {KNOWLEDGE_TYPE_OPTIONS.filter((o) => o.value).map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>

        <select
          value={lifecycleStatus}
          onChange={(e) => {
            setLoading(true)
            setOffset(0)
            setLifecycleStatus(e.target.value)
          }}
          className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
        >
          <option value="">Tất cả Lifecycle</option>
          {LIFECYCLE_OPTIONS.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>

        <select
          value={verificationStatus}
          onChange={(e) => {
            setLoading(true)
            setOffset(0)
            setVerificationStatus(e.target.value)
          }}
          className="rounded-lg border border-line bg-canvas px-3 py-2 text-xs text-ink-primary focus:border-accent focus:outline-none"
        >
          <option value="">Tất cả Quarantine</option>
          <option value="QUARANTINED">QUARANTINED</option>
          <option value="PUBLISHED">PUBLISHED</option>
          <option value="VERIFIED">VERIFIED</option>
          <option value="DRAFT">DRAFT</option>
        </select>
      </div>

      {error ? (
        <div className="rounded-xl border border-tone-danger/30 bg-tone-danger-soft p-5 text-sm text-tone-danger-text">
          <div className="flex items-center justify-between gap-3">
            <span>{error}</span>
            <button
              type="button"
              onClick={triggerReload}
              className="rounded-lg border border-current/30 px-3 py-1 text-xs font-semibold hover:bg-surface/60"
            >
              Thử lại
            </button>
          </div>
        </div>
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="lg:col-span-7 rounded-xl border border-line bg-surface p-5">
            <div className="mb-3 flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold text-ink-primary">Danh sách nguồn tri thức ({total})</h3>
              <div className="flex items-center gap-2 text-xs text-ink-muted">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => {
                    setLoading(true)
                    setOffset(Math.max(0, offset - limit))
                  }}
                  className="rounded-md border border-line bg-elevated px-2.5 py-1 text-ink-primary disabled:opacity-40"
                >
                  Trước
                </button>
                <span className="tabular-nums">
                  Trang {currentPage}/{totalPages}
                </span>
                <button
                  type="button"
                  disabled={offset + limit >= total}
                  onClick={() => {
                    setLoading(true)
                    setOffset(offset + limit)
                  }}
                  className="rounded-md border border-line bg-elevated px-2.5 py-1 text-ink-primary disabled:opacity-40"
                >
                  Sau
                </button>
              </div>
            </div>

            {loading ? (
              <div className="space-y-2 py-6">
                {[1, 2, 3].map((i) => (
                  <div key={i} className="h-14 animate-pulse rounded-lg bg-elevated" />
                ))}
              </div>
            ) : items.length === 0 ? (
              <div className="py-12 text-center text-sm text-ink-muted">
                <Database className="mx-auto mb-2 h-6 w-6 text-ink-muted" />
                Chưa có nguồn tri thức nào khớp bộ lọc. Hãy tải lên tài liệu mới ở phía trên.
              </div>
            ) : (
              <div className="space-y-2">
                {items.map((item) => {
                  const isQuarantined = Boolean(item.is_quarantined) || item.source_tier === "LLM_GENERATED"
                  return (
                    <button
                      key={item.source_id}
                      type="button"
                      onClick={() => openDetail(item.source_id)}
                      className={`w-full rounded-lg border p-3.5 text-left transition-colors motion-reduce:transition-none ${
                        selectedId === item.source_id
                          ? "border-accent/50 bg-accent-soft"
                          : "border-line bg-elevated hover:border-line-strong"
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-sm font-semibold text-ink-primary">{item.title || item.source_id}</span>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${
                              STATUS_BADGE[item.lifecycle_status] || STATUS_BADGE.DRAFT
                            }`}
                          >
                            {item.lifecycle_status}
                          </span>
                          {isQuarantined ? (
                            <span className="rounded-full border border-tone-danger/30 bg-tone-danger-soft px-2 py-0.5 text-[10px] font-semibold text-tone-danger-text">
                              QUARANTINED
                            </span>
                          ) : (
                            <span className="rounded-full border border-line bg-surface px-2 py-0.5 text-[10px] font-medium text-ink-secondary">
                              {item.reliability_level || item.source_tier}
                            </span>
                          )}
                        </div>
                      </div>
                      <div className="mt-1.5 flex flex-wrap gap-3 text-[11px] text-ink-muted">
                        <span className="font-mono">ID: {item.source_id}</span>
                        <span>Domain: {item.domain}</span>
                        <span>Type: {item.knowledge_type}</span>
                        <span>v{item.active_version || 1}</span>
                      </div>
                    </button>
                  )
                })}
              </div>
            )}
          </div>

          <div className="lg:col-span-5 rounded-xl border border-line bg-surface p-5">
            {!selectedId ? (
              <div className="py-16 text-center text-sm text-ink-muted">
                Chọn một nguồn tri thức để xem chunks, lịch sử phiên bản và thực hiện chuyển trạng thái lifecycle.
              </div>
            ) : detailLoading ? (
              <div className="py-12 text-center text-sm text-ink-muted">Đang tải chi tiết...</div>
            ) : detail?.source ? (
              <div className="space-y-4">
                <div>
                  <h3 className="text-base font-semibold text-ink-primary">{detail.source.title}</h3>
                  <div className="mt-1 text-xs text-ink-muted">
                    {detail.source.source_id} • {detail.source.domain} • {detail.source.knowledge_type}
                  </div>
                </div>

                {(detail.source.lifecycle_status === "QUARANTINED" ||
                  detail.source.source_tier === "LLM_GENERATED") && (
                  <div className="flex items-start gap-2 rounded-lg border border-tone-danger/30 bg-tone-danger-soft p-3 text-xs text-tone-danger-text">
                    <ShieldAlert className="h-4 w-4 shrink-0" />
                    <span>
                      Tài liệu thuộc diện QUARANTINED / LLM_GENERATED — bị chặn xuất bản trực tiếp khi chưa được xác minh.
                    </span>
                  </div>
                )}

                <div className="space-y-2.5 rounded-lg border border-line bg-elevated p-3.5">
                  <div className="text-xs font-semibold text-ink-primary">Chuyển trạng thái Lifecycle</div>
                  <input
                    type="text"
                    value={transitionReason}
                    onChange={(e) => setTransitionReason(e.target.value)}
                    placeholder="Lý do chuyển trạng thái (tùy chọn)..."
                    className="w-full rounded-lg border border-line bg-canvas px-2.5 py-1.5 text-xs text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
                  />
                  <div className="flex flex-wrap gap-1.5">
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("submit_for_review")}
                      className="inline-flex items-center gap-1 rounded-md border border-accent/30 bg-accent-soft px-2.5 py-1 text-[11px] font-medium text-accent-text hover:bg-accent/15 disabled:opacity-40"
                    >
                      <Send className="h-3 w-3" /> Submit
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("verify")}
                      className="inline-flex items-center gap-1 rounded-md border border-tone-success/30 bg-tone-success-soft px-2.5 py-1 text-[11px] font-medium text-tone-success-text hover:opacity-90 disabled:opacity-40"
                    >
                      <CheckCircle2 className="h-3 w-3" /> Verify
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("publish")}
                      className="inline-flex items-center gap-1 rounded-md bg-accent px-2.5 py-1 text-[11px] font-medium text-white hover:bg-accent-hover disabled:opacity-40"
                    >
                      <CheckCircle2 className="h-3 w-3" /> Publish
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("deprecate")}
                      className="inline-flex items-center gap-1 rounded-md border border-tone-warning/30 bg-tone-warning-soft px-2.5 py-1 text-[11px] font-medium text-tone-warning-text hover:opacity-90 disabled:opacity-40"
                    >
                      <AlertTriangle className="h-3 w-3" /> Deprecate
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("archive")}
                      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink-secondary hover:text-ink-primary disabled:opacity-40"
                    >
                      <Archive className="h-3 w-3" /> Archive
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("soft_delete")}
                      className="inline-flex items-center gap-1 rounded-md border border-tone-danger/30 bg-tone-danger-soft px-2.5 py-1 text-[11px] font-medium text-tone-danger-text hover:opacity-90 disabled:opacity-40"
                    >
                      <Trash2 className="h-3 w-3" /> Soft Delete
                    </button>
                    <button
                      type="button"
                      disabled={acting}
                      onClick={() => handleTransition("restore")}
                      className="inline-flex items-center gap-1 rounded-md border border-line bg-surface px-2.5 py-1 text-[11px] font-medium text-ink-primary hover:border-line-strong disabled:opacity-40"
                    >
                      <RotateCcw className="h-3 w-3" /> Restore
                    </button>
                  </div>
                </div>

                <div>
                  <div className="mb-2 text-xs font-semibold text-ink-primary">
                    Chunks ({detail.chunks?.length || 0})
                  </div>
                  <div className="max-h-56 space-y-2 overflow-y-auto pr-1">
                    {(detail.chunks || []).map((chunk, idx) => (
                      <div
                        key={chunk.chunk_id || idx}
                        className="rounded-lg border border-line bg-elevated p-3 text-xs text-ink-secondary"
                      >
                        <div className="mb-1 flex items-center justify-between text-[10px] font-mono text-ink-muted">
                          <span>{chunk.chunk_id || `chunk-${idx + 1}`}</span>
                          <span>{chunk.section_title || chunk.section || "Section"}</span>
                        </div>
                        <p className="whitespace-pre-wrap leading-relaxed">{chunk.text || chunk.content || ""}</p>
                      </div>
                    ))}
                  </div>
                </div>

                {detail.audit_logs?.length > 0 && (
                  <div>
                    <div className="mb-1.5 text-xs font-semibold text-ink-primary">
                      Audit Logs ({detail.audit_logs.length})
                    </div>
                    <div className="max-h-36 space-y-1 overflow-y-auto text-[11px] text-ink-muted">
                      {detail.audit_logs.map((log, idx) => (
                        <div key={idx} className="rounded-md border border-line bg-elevated px-2.5 py-1.5">
                          <span className="font-semibold text-ink-primary">{log.action}</span> — {log.actor || "system"}
                          {log.reason ? `: ${log.reason}` : ""}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : null}
          </div>
        </div>
      )}
    </div>
  )
}
