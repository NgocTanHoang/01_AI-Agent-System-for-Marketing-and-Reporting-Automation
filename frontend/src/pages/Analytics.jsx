import { useOutletContext } from "react-router-dom"
import ChartPanel from "../components/ChartPanel"
import { formatCompactCurrency, formatKpiCardValue } from "../utils/formatters"

const PRIMARY_CHARTS = ["revenue_by_campaign", "campaign_roi", "sales_trend"]
const SECONDARY_CHARTS = ["product_sales_ranking", "product_matrix", "channel_performance", "region_breakdown"]

function Analytics() {
  const { dashboard } = useOutletContext()
  const charts = dashboard?.charts || {}
  const revenueCard = dashboard?.kpi_cards?.find((item) => item.key === "revenue")
  const aspDisplay = charts?.product_matrix?.meta?.asp_display
  const roasCard = dashboard?.kpi_cards?.find((item) => item.key === "roas")
  const aovStatus = charts?.product_matrix?.meta?.aov_status || "UNSUPPORTED"

  const revenueFmt = formatKpiCardValue(revenueCard)
  const aspFmt = formatCompactCurrency(aspDisplay, { unit: "VND", fallback: aspDisplay || "N/A" })
  const roasFmt = formatKpiCardValue(roasCard)

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-line bg-surface p-6">
        <div className="space-y-4">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-text">Phân tích định lượng</p>
            <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink-primary">
              Hệ thống tính toán KPI xác định & Biểu đồ điều hành
            </h2>
            <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-secondary">
              Hiệu suất chiến dịch, sản phẩm và kênh bán hàng được tính toán trực tiếp từ SQLite trước khi tác nhân AI suy luận.
            </p>
          </div>

          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            <div className="rounded-lg border border-line bg-elevated px-4 py-3 min-w-0" title={revenueFmt.full}>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Doanh thu (Supported)</p>
              <p className="mt-1.5 text-lg font-bold text-ink-primary tabular-nums truncate">{revenueFmt.short}</p>
            </div>
            <div className="rounded-lg border border-line bg-elevated px-4 py-3 min-w-0" title={aspFmt.full}>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">ASP (Supported)</p>
              <p className="mt-1.5 text-lg font-bold text-tone-success-text tabular-nums truncate">{aspFmt.short}</p>
            </div>
            <div className="rounded-lg border border-line bg-elevated px-4 py-3 min-w-0" title={roasFmt.full}>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">ROAS (Proxy)</p>
              <p className="mt-1.5 text-lg font-bold text-tone-warning-text tabular-nums truncate">{roasFmt.short}</p>
            </div>
            <div className="rounded-lg border border-line bg-elevated px-4 py-3 min-w-0">
              <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">AOV ({aovStatus})</p>
              <p className="mt-1.5 text-lg font-bold text-tone-danger-text truncate">N/A (Unsupported)</p>
            </div>
          </div>
        </div>
      </section>

      <section data-screen="campaign-charts">
        <div className="mb-3 flex items-center justify-between gap-4">
          <h3 className="text-lg font-semibold text-ink-primary">Chẩn đoán chiến dịch và doanh thu</h3>
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Latest pipeline output</span>
        </div>
        {Object.keys(charts).length ? (
          <div className="grid gap-5 xl:grid-cols-2">
            {PRIMARY_CHARTS.map((key) => (
              <ChartPanel key={key} chart={charts[key]} />
            ))}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-line bg-surface p-6 text-sm text-ink-muted">
            Chưa có dữ liệu biểu đồ. Hãy chạy Pipeline để tạo trực quan hóa KPI.
          </div>
        )}
      </section>

      <section data-screen="product-charts">
        <div className="mb-3 flex items-center justify-between gap-4">
          <h3 className="text-lg font-semibold text-ink-primary">Hiệu suất sản phẩm và kênh bán hàng</h3>
          <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Portfolio view</span>
        </div>
        {Object.keys(charts).length ? (
          <div className="grid gap-5 xl:grid-cols-2">
            {SECONDARY_CHARTS.map((key) => (
              <ChartPanel key={key} chart={charts[key]} />
            ))}
          </div>
        ) : null}
      </section>
    </div>
  )
}

export default Analytics
