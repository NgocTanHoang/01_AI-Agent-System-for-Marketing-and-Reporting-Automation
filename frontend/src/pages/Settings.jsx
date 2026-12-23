import { useEffect, useState } from "react"
import { useOutletContext } from "react-router-dom"
import { CheckCircle2, KeyRound, Save, ShieldCheck, SlidersHorizontal, XCircle } from "lucide-react"
import { api } from "../api/api"

export default function Settings() {
  const outlet = useOutletContext() || {}
  const notify = outlet.notify
  const refresh = outlet.refresh
  const resolvedModel = outlet.resolvedModel

  const [form, setForm] = useState({
    mock_mode: true,
    rag_v2_enabled: false,
    retrieval_mode: "hybrid",
    top_k: 5,
    default_language: "vi",
    market_topic: "",
  })
  const [providers, setProviders] = useState(null)
  const [lastRunModel, setLastRunModel] = useState(null)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    async function loadSettings() {
      try {
        const res = await api.getSettings()
        if (!active) return
        setForm({
          mock_mode: Boolean(res.mock_mode),
          rag_v2_enabled: Boolean(res.rag_v2_enabled),
          retrieval_mode: res.retrieval_mode || "hybrid",
          top_k: Number(res.top_k || 5),
          default_language: res.default_language || "vi",
          market_topic: res.market_topic || "",
        })
        setProviders(res.providers || null)
        setLastRunModel(res.last_run_model || null)
        setError("")
      } catch (err) {
        if (!active) return
        setError(err.message || "Không thể tải cấu hình hệ thống.")
      } finally {
        if (active) setLoading(false)
      }
    }
    loadSettings()
    return () => {
      active = false
    }
  }, [])

  const handleSave = async (e) => {
    e.preventDefault()
    setSaving(true)
    try {
      const payload = {
        mock_mode: form.mock_mode,
        rag_v2_enabled: form.rag_v2_enabled,
        retrieval_mode: form.retrieval_mode,
        top_k: Math.max(1, Math.min(20, Number(form.top_k) || 5)),
        default_language: form.default_language,
        market_topic: form.market_topic.trim() || undefined,
      }
      const updated = await api.updateSettings(payload)
      setProviders(updated.providers || providers)
      setLastRunModel(updated.last_run_model || lastRunModel)
      notify?.("success", "Đã cập nhật cấu hình runtime thành công.")
      refresh?.()
    } catch (err) {
      notify?.("error", err.message || "Lưu cấu hình thất bại.")
    } finally {
      setSaving(false)
    }
  }

  if (loading) {
    return (
      <div className="space-y-4">
        <div className="h-24 animate-pulse rounded-xl bg-elevated" />
        <div className="h-64 animate-pulse rounded-xl bg-elevated" />
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-2xl font-semibold tracking-tight text-ink-primary">Cài đặt Runtime & Tình trạng Provider</h2>
        <p className="mt-1 text-sm text-ink-secondary">
          Cấu hình chế độ chạy (Mock/Live), feature flag RAG v2, tham số truy xuất và trạng thái kết nối nhà cung cấp LLM.
        </p>
      </div>

      {error && (
        <div className="rounded-xl border border-tone-danger/30 bg-tone-danger-soft px-4 py-3 text-sm text-tone-danger-text">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
        {["primary", "backup"].map((key) => {
          const info = providers?.[key]
          const configured = Boolean(info?.api_key_configured)
          const providerLabel = info?.provider || (key === "primary" ? "NVIDIA NIM" : "OpenRouter")
          const configuredModel =
            key === "primary" ? info?.model || info?.name || "N/A" : info?.model || null
          const activeRunModel =
            key === "primary" ? lastRunModel || (resolvedModel?.isFromLatestRun ? resolvedModel.modelName : null) : null
          return (
            <div key={key} className="rounded-xl border border-line bg-surface p-5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-ink-muted">
                  <KeyRound className="h-3.5 w-3.5 text-accent-text" />
                  <span>
                    {key === "primary"
                      ? "Nhà cung cấp chính (Primary Provider)"
                      : "Nhà cung cấp dự phòng (Backup Provider)"}
                  </span>
                </div>
                <span
                  className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-[11px] font-semibold ${
                    configured
                      ? "border-tone-success/30 bg-tone-success-soft text-tone-success-text"
                      : "border-tone-warning/30 bg-tone-warning-soft text-tone-warning-text"
                  }`}
                >
                  {configured ? <CheckCircle2 className="h-3 w-3" /> : <XCircle className="h-3 w-3" />}
                  {configured ? "Đã cấu hình" : "Chưa cấu hình"}
                </span>
              </div>
              <div className="text-base font-semibold text-ink-primary">{providerLabel}</div>
              <dl className="space-y-1 text-xs text-ink-secondary">
                <div className="flex items-center justify-between gap-2">
                  <dt className="text-ink-muted shrink-0">Mô hình cấu hình mặc định:</dt>
                  <dd
                    className={`font-mono truncate ${
                      configuredModel ? "font-medium text-ink-primary" : "text-ink-muted italic"
                    }`}
                  >
                    {configuredModel || "Chưa cấu hình model riêng"}
                  </dd>
                </div>
                {activeRunModel ? (
                  <div className="flex items-center justify-between gap-2">
                    <dt className="text-ink-muted shrink-0">Mô hình phiên gần nhất:</dt>
                    <dd className="font-mono font-medium text-accent-text truncate">{activeRunModel}</dd>
                  </div>
                ) : null}
              </dl>
            </div>
          )
        })}
      </div>

      {providers?.fallbacks?.length ? (
        <div className="rounded-xl border border-line bg-surface px-4 py-3 text-xs flex flex-wrap items-center gap-2">
          <span className="font-semibold text-ink-muted uppercase tracking-wider text-[11px]">
            Chuỗi dự phòng đang bật:
          </span>
          {providers.fallbacks.map((fb, idx) => (
            <span
              key={`${fb.provider}-${fb.model || idx}`}
              className="inline-flex items-center gap-1.5 rounded-md border border-line bg-elevated px-2.5 py-1 text-ink-primary"
            >
              <span className="h-1.5 w-1.5 rounded-full bg-tone-success" />
              <span>{fb.provider}</span>
              {fb.model ? <span className="font-mono text-ink-muted">({fb.model})</span> : null}
            </span>
          ))}
        </div>
      ) : null}

      <div className="flex items-center gap-2 rounded-xl border border-tone-success/30 bg-tone-success-soft px-4 py-2.5 text-xs text-tone-success-text">
        <ShieldCheck className="h-4 w-4 shrink-0" />
        <span>
          Bảo mật: API keys chỉ được kiểm tra trạng thái cấu hình (boolean) ở backend, không bao giờ hiển thị hoặc truyền ra trình duyệt.
        </span>
      </div>

      <form onSubmit={handleSave} className="rounded-xl border border-line bg-surface p-6 space-y-5">
        <div className="flex items-center gap-2 text-sm font-semibold text-ink-primary">
          <SlidersHorizontal className="h-4 w-4 text-accent-text" />
          <span>Cấu hình Pipeline & RAG v2</span>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <label className="flex items-center justify-between rounded-lg border border-line bg-elevated p-4 cursor-pointer">
            <div>
              <div className="text-sm font-semibold text-ink-primary">Mock Mode (Deterministic)</div>
              <div className="text-xs text-ink-muted mt-0.5">Chạy an toàn không tiêu tốn token API ngoài.</div>
            </div>
            <input
              type="checkbox"
              checked={form.mock_mode}
              onChange={(e) => setForm((prev) => ({ ...prev, mock_mode: e.target.checked }))}
              className="h-4 w-4 accent-accent"
            />
          </label>

          <label className="flex items-center justify-between rounded-lg border border-line bg-elevated p-4 cursor-pointer">
            <div>
              <div className="text-sm font-semibold text-ink-primary">RAG v2 Feature Flag</div>
              <div className="text-xs text-ink-muted mt-0.5">Bật truy xuất Hybrid Dense + BM25 & Citation Audit.</div>
            </div>
            <input
              type="checkbox"
              checked={form.rag_v2_enabled}
              onChange={(e) => setForm((prev) => ({ ...prev, rag_v2_enabled: e.target.checked }))}
              className="h-4 w-4 accent-accent"
            />
          </label>
        </div>

        <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1.5">Retrieval Mode</label>
            <select
              value={form.retrieval_mode}
              onChange={(e) => setForm((prev) => ({ ...prev, retrieval_mode: e.target.value }))}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink-primary focus:border-accent focus:outline-none"
            >
              <option value="hybrid">hybrid (Dense + BM25 RRF)</option>
              <option value="dense">dense</option>
              <option value="bm25">bm25</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1.5">Final Top-K (1–20)</label>
            <input
              type="number"
              min={1}
              max={20}
              value={form.top_k}
              onChange={(e) => setForm((prev) => ({ ...prev, top_k: Number(e.target.value) }))}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink-primary tabular-nums focus:border-accent focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-medium text-ink-muted mb-1.5">Ngôn ngữ mặc định</label>
            <select
              value={form.default_language}
              onChange={(e) => setForm((prev) => ({ ...prev, default_language: e.target.value }))}
              className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink-primary focus:border-accent focus:outline-none"
            >
              <option value="vi">Tiếng Việt (vi)</option>
              <option value="en">English (en)</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block text-xs font-medium text-ink-muted mb-1.5">Chủ đề thị trường mặc định</label>
          <input
            type="text"
            value={form.market_topic}
            onChange={(e) => setForm((prev) => ({ ...prev, market_topic: e.target.value }))}
            placeholder="VD: Chiến dịch marketing smartphone tại Việt Nam"
            className="w-full rounded-lg border border-line bg-canvas px-3 py-2 text-sm text-ink-primary placeholder:text-ink-muted focus:border-accent focus:outline-none"
          />
        </div>

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={saving}
            className="inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-accent-hover disabled:opacity-50 motion-reduce:transition-none"
          >
            <Save className="h-4 w-4" />
            {saving ? "Đang lưu..." : "Lưu cấu hình"}
          </button>
        </div>
      </form>
    </div>
  )
}
