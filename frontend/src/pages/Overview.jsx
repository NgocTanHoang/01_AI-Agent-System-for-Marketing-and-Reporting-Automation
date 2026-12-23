import { formatLocalDateTime } from "../utils/dates"
import { useMemo } from "react"
import { Link, useOutletContext } from "react-router-dom"
import { ArrowRight, Info } from "lucide-react"
import ChartPanel from "../components/ChartPanel"
import { formatCompactCurrency, formatKpiCardValue } from "../utils/formatters"
import { localizeDashboardRecommendation, localizeStrategicHighlight } from "../utils/textSanitizers"

const PRIMARY_KPI_ORDER = ["revenue", "units_sold", "profit", "roas", "roi", "conversion_rate"]

const KPI_META = {
  revenue: {
    tag: "Xác thực",
    formula: "SUM(sales.revenue) trên toàn chuỗi trong 2 năm (07/2024–07/2026), tính trực tiếp từ SQLite.",
  },
  units_sold: {
    tag: "ASP • Xác thực",
    formula: "SUM(sales.units_sold); ASP = Tổng doanh thu / Tổng số máy bán ra.",
  },
  profit: {
    tag: "Ước lượng Proxy",
    formula: "Doanh thu toàn chuỗi - Ngân sách MKT (chưa trừ giá vốn COGS ~88–92%, không phải lợi nhuận ròng).",
  },
  roas: {
    tag: "Ước lượng Proxy",
    formula: "Doanh thu phân bổ đơn chạm (campaign_id IS NOT NULL) / Tổng ngân sách chiến dịch.",
  },
  roi: {
    tag: "Ước lượng Proxy",
    formula: "(Doanh thu phân bổ đơn chạm - Ngân sách) / Ngân sách (chưa tính giá vốn COGS).",
  },
  conversion_rate: {
    tag: "Ước lượng Proxy",
    formula: "Tỷ lệ conversions / cumulative reach (khác với click CVR hoặc session CVR).",
  },
}

function bulletLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean)
}


function Overview() {
  const {
    dashboard,
    health,
    runHistory,
    reopenRun,
    latestCompletedRunId,
    activeRunningRunId,
    reportCount,
    resolvedModel,
  } = useOutletContext()
  const coreCards = useMemo(() => {
    const cards = dashboard?.kpi_cards || []
    const byKey = new Map(cards.map((c) => [String(c.key || "").toLowerCase(), c]))
    return PRIMARY_KPI_ORDER.map((k) => byKey.get(k)).filter(Boolean)
  }, [dashboard?.kpi_cards])
  const charts = dashboard?.charts || {}
  const agentList = dashboard?.agent_status || []
  const dataAgent = agentList.find((item) => item.name === "Data Analyst Agent")
  const insightAgent = agentList.find((item) => item.name === "Insight Synthesizer Agent")
  const highlights = Array.from(
    new Set(
      [...bulletLines(dataAgent?.summary), ...bulletLines(insightAgent?.summary)]
        .map(localizeStrategicHighlight)
        .filter(Boolean),
    ),
  ).slice(0, 4)
  const recommendation = localizeDashboardRecommendation(dashboard?.recommendations?.[0])
  const latestRunId = latestCompletedRunId || dashboard?.last_run?.run_id || runHistory?.[0]?.run_id || "N/A"
  const effectiveReportCount = reportCount ?? health?.processed_reports ?? 0
  const aspDisplay = charts?.product_matrix?.meta?.asp_display
  const aspFormatted = aspDisplay
    ? formatCompactCurrency(aspDisplay, { unit: "VND", fallback: aspDisplay })
    : null

  const hasCharts = Object.keys(charts).length > 0

  return (
    <div className="space-y-6 min-w-0">
      <section
        className="rounded-xl border border-line bg-surface px-4 py-3.5 flex flex-wrap items-center justify-between gap-3"
        data-screen="overview-hero"
      >
        <div className="flex flex-wrap items-center gap-x-5 gap-y-1.5 text-xs text-ink-secondary min-w-0">
          <span>
            <span className="text-ink-muted">Phiên hoàn tất:</span>{" "}
            <strong className="font-mono text-ink-primary" data-overview-run-id={latestRunId}>#{latestRunId}</strong>
          </span>
          {activeRunningRunId && activeRunningRunId !== latestRunId ? (
            <span>
              <span className="text-ink-muted">Đang chạy:</span>{" "}
              <strong className="font-mono text-tone-warning-text">#{activeRunningRunId}</strong>
            </span>
          ) : null}
          {resolvedModel?.modelName ? (
            <span className="truncate">
              <span className="text-ink-muted">Mô hình:</span>{" "}
              <strong className="text-ink-primary">{resolvedModel.modelName}</strong>
            </span>
          ) : null}
          <span>
            <span className="text-ink-muted">Báo cáo lưu trữ:</span>{" "}
            <strong className="text-ink-primary tabular-nums" data-overview-report-count={effectiveReportCount}>
              {effectiveReportCount}
            </strong>
          </span>
        </div>

        <Link
          to="/dashboard/reports"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-accent-text hover:underline whitespace-nowrap shrink-0"
        >
          <span>Mở Thư viện Báo cáo</span>
          <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </section>

      <section className="space-y-3" data-screen="kpi-cards">
        {coreCards.length ? (
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {coreCards.map((card) => {
              const key = String(card.key || "").toLowerCase()
              const formatted = formatKpiCardValue(card)
              const meta = KPI_META[key] || { tag: "Xác thực", formula: card.description }
              const displayLabel = key === "units_sold" ? "Số lượng bán & ASP" : card.label
              const tooltipText = `${meta.formula}${card.description ? ` — ${card.description}` : ""}`

              return (
                <div
                  key={card.key}
                  className="rounded-xl border border-line bg-surface p-5 min-w-0 flex flex-col justify-between"
                >
                  <div className="flex items-center justify-between gap-2">
                    <p className="text-xs font-semibold uppercase tracking-wider text-ink-muted break-words min-w-0">
                      {displayLabel}
                    </p>
                    <div className="flex items-center gap-1.5 shrink-0">
                      <span className="text-[11px] font-medium text-ink-muted whitespace-nowrap">
                        {meta.tag}
                      </span>
                      <div className="relative group">
                        <button
                          type="button"
                          aria-label={`Giải thích công thức ${displayLabel}`}
                          className="inline-flex items-center justify-center rounded-full p-0.5 text-ink-muted hover:text-ink-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
                        >
                          <Info className="w-3.5 h-3.5" />
                        </button>
                        <div
                          role="tooltip"
                          className="pointer-events-none opacity-0 group-hover:opacity-100 group-focus-within:opacity-100 transition-opacity duration-150 absolute right-0 bottom-full mb-2 z-50 w-64 rounded-lg border border-line bg-surface p-2.5 text-[11px] leading-relaxed text-ink-secondary shadow-lg"
                        >
                          {tooltipText}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="mt-3">
                    <p
                      data-kpi-value={key}
                      className="break-words text-xl 2xl:text-2xl font-bold tracking-tight text-ink-primary tabular-nums"
                      title={formatted.full}
                    >
                      {formatted.short}
                    </p>
                    {key === "units_sold" && aspFormatted ? (
                      <p className="mt-1 text-xs font-medium text-ink-secondary tabular-nums">
                        ASP trung bình: <span className="text-ink-primary font-semibold">{aspFormatted.short}</span>
                      </p>
                    ) : null}
                  </div>

                  <p className="mt-2 text-xs leading-relaxed text-ink-muted line-clamp-2">{card.description}</p>
                </div>
              )
            })}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-line bg-surface p-5 text-sm text-ink-muted">
            Chưa có dữ liệu KPI. Hãy bấm <strong>Cập nhật phân tích</strong> để tạo số liệu điều hành.
          </div>
        )}

        <div className="rounded-xl border border-line bg-elevated/70 px-4 py-2.5 text-xs text-ink-secondary">
          <span className="font-semibold text-ink-primary">Chỉ số chưa khả dụng (N/A):</span>{" "}
          <code>AOV</code>, <code>CTR</code>, <code>CPC</code>, <code>true_profit</code>, <code>true_roi</code> và{" "}
          <code>actual_cpa</code> không được tính do dữ liệu SQLite hiện tại chưa có cột cấp đơn hàng/lượt nhấn (
          <code>order_id</code>, <code>clicks</code>, <code>impressions</code>, <code>COGS</code>).
        </div>
      </section>

      <section className="space-y-3 min-w-0" data-screen="region-channel-charts">
        <div className="flex items-center justify-between gap-4">
          <div>
            <h2 className="text-base font-semibold text-ink-primary">Hiệu suất theo Khu vực & Kênh</h2>
            <p className="text-xs text-ink-muted">Phân bổ doanh thu theo vùng kinh tế, kênh truyền thông và xu hướng theo tháng.</p>
          </div>
        </div>
        {hasCharts ? (
          <div className="space-y-5">
            <div className="grid gap-5 xl:grid-cols-2">
              <div className="min-w-0">
                <ChartPanel chart={charts.region_breakdown} dualAxis />
              </div>
              <div className="min-w-0">
                <ChartPanel chart={charts.channel_performance} normalizeRadar />
              </div>
            </div>
            {charts.sales_trend ? (
              <div className="min-w-0">
                <ChartPanel chart={charts.sales_trend} />
              </div>
            ) : null}
          </div>
        ) : (
          <div className="rounded-xl border border-dashed border-line bg-surface p-6 text-sm text-ink-muted">
            Chưa có dữ liệu biểu đồ. Hãy bấm <strong>Cập nhật phân tích</strong> để tạo trực quan hóa KPI.
          </div>
        )}
      </section>

      <section className="space-y-3 min-w-0" data-screen="campaign-product-charts">
        <div>
          <h2 className="text-base font-semibold text-ink-primary">Hiệu suất Chiến dịch & Danh mục Sản phẩm</h2>
          <p className="text-xs text-ink-muted">Top chiến dịch theo doanh thu/điểm hiệu quả và cơ cấu sản phẩm chủ lực.</p>
        </div>
        {hasCharts ? (
          <div className="grid gap-5 xl:grid-cols-2">
            <div className="min-w-0">
              <ChartPanel chart={charts.revenue_by_campaign} />
            </div>
            <div className="min-w-0">
              <ChartPanel chart={charts.campaign_roi} />
            </div>
            <div className="min-w-0">
              <ChartPanel chart={charts.product_sales_ranking} />
            </div>
            <div className="min-w-0">
              <ChartPanel chart={charts.product_matrix} />
            </div>
          </div>
        ) : null}
      </section>

      <section className="grid gap-6 xl:grid-cols-2" data-screen="overview-details">
        <div className="rounded-xl border border-line bg-surface p-5 min-w-0">
          <h3 className="text-base font-semibold text-ink-primary">Điểm nhấn chiến lược</h3>
          <div className="mt-4 space-y-2.5">
            {highlights.length ? (
              highlights.map((item) => (
                <div
                  key={item}
                  className="rounded-lg border border-line bg-elevated p-3.5 text-xs leading-relaxed text-ink-secondary"
                >
                  {item}
                </div>
              ))
            ) : (
              <p className="text-xs text-ink-muted">Chưa có tóm tắt chiến lược.</p>
            )}
          </div>
        </div>

        <div className="rounded-xl border border-line bg-surface p-5 min-w-0">
          <h3 className="text-base font-semibold text-ink-primary">Đề xuất ưu tiên</h3>
          {recommendation ? (
            <div className="mt-4 rounded-lg border border-accent/25 bg-accent-soft p-4">
              <p className="text-base font-semibold text-ink-primary">{recommendation.campaign_name}</p>
              <p className="mt-2 text-xs leading-relaxed text-ink-secondary">{recommendation.rationale}</p>
              <div className="mt-3.5 grid gap-3 sm:grid-cols-2">
                <div className="rounded-lg border border-line bg-surface p-3 text-xs text-ink-secondary">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Thực thi</p>
                  <p className="mt-1.5 font-medium text-ink-primary">{recommendation.channel}</p>
                  <p className="mt-1">{recommendation.budget_suggestion}</p>
                </div>
                <div className="rounded-lg border border-line bg-surface p-3 text-xs text-ink-secondary">
                  <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Tác động kỳ vọng</p>
                  <p className="mt-1.5 font-medium text-ink-primary">{recommendation.expected_impact}</p>
                  <p className="mt-1 text-ink-muted">Độ tin cậy: {recommendation.confidence_level}</p>
                </div>
              </div>
            </div>
          ) : (
            <p className="mt-4 text-xs text-ink-muted">Chạy phân tích để tạo đề xuất chiến lược.</p>
          )}
        </div>
      </section>

      <section className="rounded-xl border border-line bg-surface p-5 min-w-0" data-screen="run-history">
        <div className="flex items-center justify-between gap-4">
          <h3 className="text-base font-semibold text-ink-primary">Lịch sử cập nhật gần đây</h3>
          <span className="text-[11px] font-medium text-ink-muted">{runHistory.length} phiên gần nhất</span>
        </div>
        <div className="mt-4 overflow-x-auto">
          <table className="min-w-full text-left text-xs text-ink-secondary">
            <thead>
              <tr className="border-b border-line text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                <th className="px-3 py-2.5">Mã phiên</th>
                <th className="px-3 py-2.5">Trạng thái</th>
                <th className="px-3 py-2.5">Bắt đầu</th>
                <th className="px-3 py-2.5">Hoàn tất</th>
                <th className="px-3 py-2.5">Báo cáo</th>
                <th className="px-3 py-2.5 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {runHistory.map((run) => (
                <tr key={run.run_id} className="border-b border-line/60 hover:bg-elevated/60">
                  <td className="px-3 py-2.5 font-mono font-semibold text-ink-primary">#{run.run_id}</td>
                  <td className="px-3 py-2.5">{run.status}</td>
                  <td className="px-3 py-2.5 tabular-nums">{formatLocalDateTime(run.started_at) || "—"}</td>
                  <td className="px-3 py-2.5 tabular-nums">{formatLocalDateTime(run.completed_at) || "—"}</td>
                  <td className="px-3 py-2.5">{run.report_exists ? "Có sẵn" : "Thiếu"}</td>
                  <td className="px-3 py-2.5 text-right">
                    {reopenRun ? (
                      <button
                        type="button"
                        onClick={() => reopenRun(run.run_id)}
                        className="rounded-md border border-accent/30 bg-accent-soft px-2.5 py-1 text-xs font-medium text-accent-text hover:bg-accent/15 transition-colors motion-reduce:transition-none"
                      >
                        Mở lại
                      </button>
                    ) : null}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  )
}

export default Overview
