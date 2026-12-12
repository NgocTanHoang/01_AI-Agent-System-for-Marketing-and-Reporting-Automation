import { AlertTriangle, CheckCircle2, Info, X, XCircle } from "lucide-react"

const TONE_STYLES = {
  success: "border-tone-success/30 bg-surface text-ink-primary",
  error: "border-tone-danger/30 bg-surface text-ink-primary",
  warning: "border-tone-warning/30 bg-surface text-ink-primary",
  info: "border-accent/30 bg-surface text-ink-primary",
}

const TONE_ICON_COLORS = {
  success: "text-tone-success-text",
  error: "text-tone-danger-text",
  warning: "text-tone-warning-text",
  info: "text-accent-text",
}

const TONE_ICONS = {
  success: CheckCircle2,
  error: XCircle,
  warning: AlertTriangle,
  info: Info,
}

export default function ToastContainer({ toasts = [], onDismiss }) {
  if (!toasts.length) return null

  return (
    <div
      className="fixed bottom-5 right-5 z-50 flex max-w-sm flex-col gap-2.5"
      role="status"
      aria-live="polite"
    >
      {toasts.map((toast) => {
        const tone = toast.tone || toast.type || "info"
        const Icon = TONE_ICONS[tone] || Info
        const style = TONE_STYLES[tone] || TONE_STYLES.info
        const iconColor = TONE_ICON_COLORS[tone] || TONE_ICON_COLORS.info
        return (
          <div
            key={toast.id}
            className={`flex items-start gap-3 rounded-xl border px-4 py-3 text-sm shadow-md ${style}`}
          >
            <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${iconColor}`} />
            <div className="min-w-0 flex-1">
              {toast.title ? <p className="font-semibold text-ink-primary">{toast.title}</p> : null}
              <p className="text-xs leading-5 text-ink-secondary">{toast.message}</p>
            </div>
            {onDismiss ? (
              <button
                type="button"
                onClick={() => onDismiss(toast.id)}
                aria-label="Đóng thông báo"
                className="rounded-md p-1 text-ink-muted hover:bg-elevated hover:text-ink-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            ) : null}
          </div>
        )
      })}
    </div>
  )
}
