import { AlertTriangle, ShieldAlert } from "lucide-react"

export default function AbstentionBanner({ abstention }) {
  if (!abstention) return null
  const isBlocked = abstention.can_answer === false && !abstention.hybrid_sql_preserved
  const isHybridCaveat = Boolean(abstention.hybrid_sql_preserved)
  if (!isBlocked && !isHybridCaveat && abstention.status === "SUFFICIENT_EVIDENCE") {
    return null
  }

  const wrapperClass = isBlocked
    ? "border-tone-danger/30 bg-tone-danger-soft text-tone-danger-text"
    : "border-tone-warning/30 bg-tone-warning-soft text-tone-warning-text"

  const Icon = isBlocked ? ShieldAlert : AlertTriangle

  return (
    <div className={`rounded-xl border p-4 text-sm ${wrapperClass}`} role="alert">
      <div className="flex items-start gap-3">
        <Icon className="mt-0.5 h-5 w-5 shrink-0" />
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">
              {isBlocked
                ? "Không đủ bằng chứng xác thực để kết luận"
                : "Cảnh báo thiếu tài liệu tri thức (Đã giữ phân tích SQL/Metrics)"}
            </span>
            <span className="rounded-full border border-current/30 px-2.5 py-0.5 text-[11px] font-semibold uppercase tracking-wide">
              {abstention.status || "INSUFFICIENT_EVIDENCE"}
            </span>
          </div>

          {abstention.reason_codes?.length ? (
            <div className="flex flex-wrap gap-1.5">
              {abstention.reason_codes.map((code) => (
                <span
                  key={code}
                  className="rounded-md border border-current/20 bg-surface/60 px-2 py-0.5 font-mono text-[11px]"
                >
                  {code}
                </span>
              ))}
            </div>
          ) : null}

          {abstention.missing_information?.length ? (
            <ul className="list-disc space-y-1 pl-5 text-xs">
              {abstention.missing_information.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          ) : null}

          {abstention.recommended_next_action ? (
            <p className="text-xs font-medium">
              Khuyến nghị: {abstention.recommended_next_action}
            </p>
          ) : null}
        </div>
      </div>
    </div>
  )
}
