import { useEffect, useMemo, useState } from "react"
import {
  ArcElement,
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Filler,
  Legend,
  LineElement,
  LinearScale,
  PointElement,
  RadialLinearScale,
  Title,
  Tooltip,
} from "chart.js"
import { Bar, Doughnut, Line, Radar, Scatter } from "react-chartjs-2"
import { BarChart2, Maximize2, Table2, X } from "lucide-react"
import { useTheme } from "../hooks/useTheme"
import { formatCompactAxisTick, formatCompactCurrency } from "../utils/formatters"
import { buildQuadrantScatterData, normalizeRadarChartData, prepareBarChartSlice } from "../utils/chartHelpers"

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  BarElement,
  ArcElement,
  RadialLinearScale,
  Tooltip,
  Legend,
  Title,
  Filler,
)

const CHART_COMPONENTS = {
  bar: Bar,
  line: Line,
  doughnut: Doughnut,
  radar: Radar,
  scatter: Scatter,
}

const VI_NUMBER = new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 })

const quadrantScatterPlugin = {
  id: "quadrantScatterPlugin",
  afterDatasetsDraw(chart, _args, pluginOptions) {
    const opts = pluginOptions?.enabled ? pluginOptions : chart.options?.plugins?.quadrantScatter
    if (!opts?.enabled) return
    const { ctx, chartArea, scales } = chart
    const xScale = scales.x
    const yScale = scales.y
    if (!xScale || !yScale || !chartArea) return

    const medX = opts.medX
    const medY = opts.medY
    const lineColor = opts.lineColor || "rgba(100, 116, 139, 0.45)"
    const textColor = opts.textColor || "#334155"

    ctx.save()
    if (Number.isFinite(medX)) {
      const xPx = xScale.getPixelForValue(medX)
      if (xPx >= chartArea.left && xPx <= chartArea.right) {
        ctx.beginPath()
        ctx.setLineDash([5, 5])
        ctx.strokeStyle = lineColor
        ctx.lineWidth = 1.2
        ctx.moveTo(xPx, chartArea.top)
        ctx.lineTo(xPx, chartArea.bottom)
        ctx.stroke()
      }
    }
    if (Number.isFinite(medY)) {
      const yPx = yScale.getPixelForValue(medY)
      if (yPx >= chartArea.top && yPx <= chartArea.bottom) {
        ctx.beginPath()
        ctx.setLineDash([5, 5])
        ctx.strokeStyle = lineColor
        ctx.lineWidth = 1.2
        ctx.moveTo(chartArea.left, yPx)
        ctx.lineTo(chartArea.right, yPx)
        ctx.stroke()
      }
    }

    if ((opts.pointCount || 0) <= 20) {
      ctx.setLineDash([])
      ctx.font = opts.isExpanded ? "600 11px sans-serif" : "600 10px sans-serif"
      ctx.fillStyle = textColor
      ctx.textBaseline = "middle"

      const placedBoxes = []
      const overlaps = (b1, b2) =>
        !(b1.right < b2.left || b1.left > b2.right || b1.bottom < b2.top || b1.top > b2.bottom)

      chart.data.datasets.forEach((ds, dsIdx) => {
        const meta = chart.getDatasetMeta(dsIdx)
        if (!meta || meta.hidden) return
        meta.data.forEach((elem, ptIdx) => {
          const rawPt = ds.data?.[ptIdx]
          const label = String(rawPt?.label || "").trim()
          if (!label) return
          const w = ctx.measureText(label).width
          const h = 13
          const px = elem.x
          const py = elem.y
          const offsets = [
            { dx: 10, dy: -2 },
            { dx: 10, dy: -14 },
            { dx: -w - 10, dy: -2 },
            { dx: 8, dy: 13 },
            { dx: -w - 8, dy: 13 },
          ]

          let chosen = null
          for (const off of offsets) {
            const left = Math.max(chartArea.left + 2, Math.min(px + off.dx, chartArea.right - w - 2))
            const top = Math.max(chartArea.top + 4, Math.min(py + off.dy - h / 2, chartArea.bottom - h - 2))
            const box = { left: left - 2, top: top - 1, right: left + w + 2, bottom: top + h + 1 }
            if (!placedBoxes.some((b) => overlaps(b, box))) {
              chosen = { left, top, box }
              break
            }
          }
          if (!chosen) {
            const left = Math.max(chartArea.left + 2, Math.min(px + 10, chartArea.right - w - 2))
            const top = Math.max(chartArea.top + 4, Math.min(py - h / 2, chartArea.bottom - h - 2))
            chosen = { left, top, box: { left, top, right: left + w, bottom: top + h } }
          }
          placedBoxes.push(chosen.box)
          ctx.fillText(label, chosen.left, chosen.top + h / 2)
        })
      })
    }
    ctx.restore()
  },
}

const REGION_WRAP_MAP = {
  "Đồng bằng sông Hồng": ["Đồng bằng", "sông Hồng"],
  "Bắc Trung Bộ và Duyên hải miền Trung": ["Bắc Trung Bộ &", "DH miền Trung"],
  "Đồng bằng sông Cửu Long": ["Đồng bằng", "sông Cửu Long"],
  "Trung du và miền núi phía Bắc": ["Trung du &", "MN phía Bắc"],
}

function wrapAxisLabel(rawLabel, isExpanded) {
  const label = String(rawLabel ?? "")
  if (isExpanded) {
    if (label.length <= 26 || !label.includes(" ")) return label
    const mid = Math.floor(label.length / 2)
    const splitIdx = label.indexOf(" ", Math.max(0, mid - 5))
    if (splitIdx > 0) return [label.slice(0, splitIdx), label.slice(splitIdx + 1)]
    return label
  }
  if (REGION_WRAP_MAP[label]) {
    return REGION_WRAP_MAP[label]
  }
  if (label.length <= 16) return label
  if (label.includes(" ")) {
    const words = label.split(/\s+/)
    let line1 = ""
    let line2 = ""
    for (const w of words) {
      if ((line1 + " " + w).trim().length <= 15) {
        line1 = (line1 + " " + w).trim()
      } else {
        line2 = (line2 + " " + w).trim()
      }
    }
    if (line1 && line2) {
      return [line1, line2.length > 16 ? `${line2.slice(0, 15)}…` : line2]
    }
  }
  return `${label.slice(0, 15)}…`
}

function inferValueAxisTitle(chart) {
  const dsLabel = String(chart?.datasets?.[0]?.label || "")
  if (/số lượng|units/i.test(dsLabel)) return "Số lượng bán (máy)"
  if (/doanh thu|revenue/i.test(dsLabel)) return "Doanh thu (VND)"
  if (/điểm|score/i.test(dsLabel)) return "Điểm hiệu quả (0–100)"
  return dsLabel || ""
}

function ChartPanel({ chart, dualAxis = false, normalizeRadar = false }) {
  const { isDark } = useTheme()
  const [modalOpen, setModalOpen] = useState(false)
  const [modalView, setModalView] = useState("chart") // "chart" | "table"
  const [barViewMode, setBarViewMode] = useState("top12") // "top12" | "bottom12" | "all"

  useEffect(() => {
    if (!modalOpen) return undefined
    const onKeyDown = (event) => {
      if (event.key === "Escape") {
        setModalOpen(false)
      }
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [modalOpen])

  const normalizedChart = useMemo(
    () => (chart?.chart_type === "radar" ? normalizeRadarChartData(chart) : chart),
    [chart],
  )

  const barSlice = useMemo(
    () => prepareBarChartSlice(normalizedChart, barViewMode),
    [normalizedChart, barViewMode],
  )
  const isDenseBar = normalizedChart?.chart_type === "bar" && barSlice.totalCount > 12
  const isHorizontalBar = isDenseBar && barSlice.isHorizontal

  const scatterQuadrant = useMemo(
    () => (normalizedChart?.chart_type === "scatter" ? buildQuadrantScatterData(normalizedChart) : null),
    [normalizedChart],
  )

  const data = useMemo(() => {
    if (!normalizedChart) return null
    if (normalizedChart.chart_type === "scatter" && scatterQuadrant) {
      return {
        labels: scatterQuadrant.labels,
        datasets: scatterQuadrant.datasets,
      }
    }
    const activeChart = isDenseBar ? barSlice.chart : normalizedChart
    return {
      labels: activeChart.labels,
      datasets: (activeChart.datasets || []).map((dataset, index) => {
        if (dualAxis) return { ...dataset, yAxisID: index === 1 ? "units" : "y" }
        if (!normalizeRadar) return dataset

        const values = (dataset.data || []).filter(Number.isFinite)
        const min = Math.min(0, ...values)
        const max = Math.max(0, ...values)
        return {
          ...dataset,
          data: (dataset.data || []).map((value) => {
            if (!Number.isFinite(value)) return null
            return max === min ? 0 : (100 * (value - min)) / (max - min)
          }),
        }
      }),
    }
  }, [normalizedChart, barSlice, isDenseBar, scatterQuadrant, dualAxis, normalizeRadar])

  if (!normalizedChart || !data) {
    return null
  }

  const activeChart = isDenseBar ? barSlice.chart : normalizedChart
  const valueAxisTitle = inferValueAxisTitle(activeChart)

  const tickColor = isDark ? "#94a3b8" : "#475569"
  const gridColor = isDark ? "rgba(148, 163, 184, 0.12)" : "rgba(15, 23, 42, 0.08)"
  const tooltipBg = isDark ? "#11141c" : "#ffffff"
  const tooltipBorder = isDark ? "#384256" : "#cbd5e1"
  const tooltipTitle = isDark ? "#f1f5f9" : "#0f172a"
  const tooltipBody = isDark ? "#cbd5e1" : "#334155"

  const Component = CHART_COMPONENTS[normalizedChart.chart_type] || CHART_COMPONENTS.bar

  const buildOptions = (isExpanded) => {
    const isScatter = normalizedChart.chart_type === "scatter"
    const chartDataForRender = isScatter
      ? {
          ...data,
          datasets: data.datasets.map((ds) => ({
            ...ds,
            pointRadius: isExpanded ? 9 : 7,
            pointHoverRadius: isExpanded ? 11 : 9,
          })),
        }
      : data

    const options = {
      responsive: true,
      maintainAspectRatio: false,
      ...(isHorizontalBar && { indexAxis: "y" }),
      layout: {
        padding: {
          bottom: 8,
          right: isScatter ? 16 : 6,
        },
      },
      interaction: {
        mode: isScatter ? "nearest" : "index",
        intersect: isScatter,
      },
      plugins: {
        legend: {
          labels: { color: tickColor, boxWidth: 12, boxHeight: 12 },
        },
        ...(isScatter && scatterQuadrant
          ? {
              quadrantScatter: {
                enabled: true,
                medX: scatterQuadrant.medians.x,
                medY: scatterQuadrant.medians.y,
                pointCount: scatterQuadrant.pointCount,
                isExpanded,
                lineColor: isDark ? "rgba(148, 163, 184, 0.45)" : "rgba(100, 116, 139, 0.45)",
                textColor: isDark ? "#e2e8f0" : "#1e293b",
              },
            }
          : {}),
        tooltip: {
          backgroundColor: tooltipBg,
          borderColor: tooltipBorder,
          borderWidth: 1,
          titleColor: tooltipTitle,
          bodyColor: tooltipBody,
          padding: 10,
          callbacks: {
            ...(isScatter && {
              title: (items) => {
                const raw = items?.[0]?.raw
                return raw?.label ? String(raw.label) : ""
              },
            }),
            label: (ctx) => {
              const dsLabel = ctx.dataset?.label ? `${ctx.dataset.label}: ` : ""
              if (normalizeRadar) {
                const actual = normalizedChart.datasets[ctx.datasetIndex]?.data?.[ctx.dataIndex]
                return dsLabel + (Number.isFinite(actual) ? VI_NUMBER.format(actual) : "—")
              }
              if (isScatter && ctx.raw && typeof ctx.raw === "object") {
                const xVal = VI_NUMBER.format(Number(ctx.raw.x ?? 0))
                const yVal = formatCompactCurrency(Number(ctx.raw.y ?? 0), { unit: "VND" }).short
                return `${dsLabel}${xVal} máy • ${yVal}`
              }
              const val = isHorizontalBar ? ctx.parsed?.x : ctx.parsed?.y
              const num = typeof val === "number" ? val : ctx.parsed
              if (typeof num === "number" && Number.isFinite(num)) {
                return `${dsLabel}${VI_NUMBER.format(num)}`
              }
              return `${dsLabel}${ctx.formattedValue}`
            },
          },
        },
      },
      scales:
        normalizedChart.chart_type === "radar" || normalizedChart.chart_type === "doughnut"
          ? normalizedChart.chart_type === "radar"
            ? {
                r: {
                  ...(normalizeRadar && { min: 0, max: 100 }),
                  ticks: { color: tickColor, backdropColor: "transparent" },
                  grid: { color: gridColor },
                  angleLines: { color: gridColor },
                  pointLabels: { color: tickColor, font: { size: isExpanded ? 12 : 11 } },
                },
              }
            : undefined
          : isScatter
            ? {
                x: {
                  type: "linear",
                  grace: "10%",
                  title: { display: true, text: "Sản lượng bán (máy)", color: tickColor, font: { size: 11, weight: "600" } },
                  ticks: { color: tickColor, callback: (value) => formatCompactAxisTick(value) },
                  grid: { color: gridColor },
                },
                y: {
                  type: "linear",
                  grace: "10%",
                  title: { display: true, text: "Doanh thu (VND)", color: tickColor, font: { size: 11, weight: "600" } },
                  ticks: { color: tickColor, callback: (value) => formatCompactAxisTick(value) },
                  grid: { color: gridColor },
                },
              }
            : isHorizontalBar
              ? {
                  x: {
                    beginAtZero: true,
                    grace: "10%",
                    title: valueAxisTitle ? { display: true, text: valueAxisTitle, color: tickColor, font: { size: 11 } } : { display: false },
                    ticks: { color: tickColor, callback: (value) => formatCompactAxisTick(value) },
                    grid: { color: gridColor },
                  },
                  y: {
                    ticks: {
                      color: tickColor,
                      autoSkip: false,
                      font: { size: isExpanded ? 11.5 : 10.5 },
                      callback: (_value, index) => {
                        const raw = activeChart?.labels?.[index] ?? ""
                        return isExpanded ? String(raw) : wrapAxisLabel(raw, false)
                      },
                    },
                    grid: { color: gridColor },
                  },
                }
              : {
                  x: {
                    ticks: {
                      color: tickColor,
                      maxRotation: isExpanded ? 20 : 25,
                      minRotation: 0,
                      autoSkip: !isExpanded,
                      font: { size: isExpanded ? 12 : 11 },
                      callback: (value, index) => {
                        const label = activeChart?.labels?.[index] ?? value
                        return wrapAxisLabel(label, isExpanded)
                      },
                    },
                    grid: { color: gridColor },
                  },
                  ...(dualAxis && {
                    units: {
                      type: "linear",
                      position: "right",
                      beginAtZero: true,
                      title: { display: true, text: "Số lượng bán", color: tickColor },
                      ticks: { color: tickColor, callback: (value) => formatCompactAxisTick(value) },
                      grid: { drawOnChartArea: false },
                    },
                  }),
                  y: {
                    beginAtZero: true,
                    grace: "10%",
                    ...(dualAxis
                      ? {
                          position: "left",
                          title: { display: true, text: "Doanh thu (VND)", color: tickColor },
                        }
                      : valueAxisTitle
                        ? {
                            title: { display: true, text: valueAxisTitle, color: tickColor, font: { size: 11 } },
                          }
                        : {}),
                    ticks: {
                      color: tickColor,
                      callback: (value) => formatCompactAxisTick(value),
                    },
                    grid: { color: gridColor },
                  },
                },
    }

    return { options, chartDataForRender }
  }

  const cardRender = buildOptions(false)
  const modalRender = buildOptions(true)
  const allBarHeightPx = isDenseBar && barViewMode === "all" ? Math.max(380, activeChart.labels.length * 28) : null

  const renderDenseBarToggle = (compact = false) =>
    isDenseBar ? (
      <div
        className={`inline-flex rounded-lg border border-line bg-elevated p-0.5 ${compact ? "text-[10px]" : "text-xs"}`}
        role="group"
        aria-label="Chế độ hiển thị biểu đồ"
      >
        {[
          { key: "top12", label: "Top 12" },
          { key: "bottom12", label: "Thấp nhất 12" },
          { key: "all", label: `Tất cả (${barSlice.totalCount})` },
        ].map((item) => (
          <button
            key={item.key}
            type="button"
            onClick={() => setBarViewMode(item.key)}
            className={`rounded-md px-2 py-0.5 font-medium whitespace-nowrap transition-colors ${
              barViewMode === item.key ? "bg-surface text-ink-primary shadow-sm" : "text-ink-secondary hover:text-ink-primary"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>
    ) : null

  return (
    <>
      <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Biểu đồ</p>
            <h3 className="mt-1 text-base font-semibold text-ink-primary leading-snug">{normalizedChart.title}</h3>
            {normalizeRadar ? (
              <p className="mt-1 text-xs text-ink-muted">
                Thang 0–100 riêng cho từng chỉ số. Di chuột để xem giá trị thực.
              </p>
            ) : null}
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            <span className="rounded-full border border-line bg-elevated px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
              {normalizedChart.chart_type}
            </span>
            <button
              type="button"
              onClick={() => {
                setModalView("chart")
                setModalOpen(true)
              }}
              aria-label={`Phóng to biểu đồ ${normalizedChart.title}`}
              title="Phóng to"
              className="inline-flex items-center gap-1 rounded-lg border border-line bg-elevated px-2 py-1 text-[11px] font-medium text-ink-secondary hover:text-ink-primary hover:border-accent/40 transition-colors motion-reduce:transition-none"
            >
              <Maximize2 className="w-3 h-3" />
              <span className="hidden sm:inline">Phóng to</span>
            </button>
          </div>
        </div>

        {isDenseBar ? <div className="flex items-center justify-between gap-2">{renderDenseBarToggle(true)}</div> : null}

        <div className={allBarHeightPx ? "h-[260px] overflow-y-auto pt-1 pr-1" : "h-[260px] pt-1"}>
          <div style={allBarHeightPx ? { height: `${Math.max(260, activeChart.labels.length * 24)}px` } : { height: "100%" }}>
            <Component
              data={cardRender.chartDataForRender}
              options={cardRender.options}
              plugins={normalizedChart.chart_type === "scatter" ? [quadrantScatterPlugin] : undefined}
            />
          </div>
        </div>
      </div>

      {modalOpen ? (
        <div
          className="fixed inset-0 z-50 bg-black/55 flex items-center justify-center p-4"
          role="dialog"
          aria-modal="true"
          aria-label={normalizedChart.title}
          onClick={() => setModalOpen(false)}
        >
          <div
            className="w-[90vw] max-w-6xl h-[85vh] max-h-[820px] rounded-xl border border-line bg-surface shadow-2xl flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-3.5 border-b border-line flex flex-wrap items-center justify-between gap-3 shrink-0">
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                  Chế độ xem mở rộng • {normalizedChart.chart_type}
                </p>
                <h3 className="text-base font-semibold text-ink-primary truncate">{normalizedChart.title}</h3>
                {normalizeRadar ? (
                  <p className="mt-0.5 text-xs text-ink-muted">
                    Thang 0–100 riêng cho từng chỉ số. Di chuột để xem giá trị thực.
                  </p>
                ) : null}
              </div>
              <div className="flex flex-wrap items-center gap-2 shrink-0">
                {modalView === "chart" ? renderDenseBarToggle(false) : null}
                <div className="inline-flex rounded-lg border border-line bg-elevated p-0.5 text-xs">
                  <button
                    type="button"
                    onClick={() => setModalView("chart")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors ${
                      modalView === "chart" ? "bg-surface text-ink-primary shadow-sm" : "text-ink-secondary"
                    }`}
                  >
                    <BarChart2 className="w-3.5 h-3.5" />
                    <span>Biểu đồ</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setModalView("table")}
                    className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-medium transition-colors ${
                      modalView === "table" ? "bg-surface text-ink-primary shadow-sm" : "text-ink-secondary"
                    }`}
                  >
                    <Table2 className="w-3.5 h-3.5" />
                    <span>Bảng số liệu</span>
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => setModalOpen(false)}
                  aria-label="Đóng biểu đồ phóng to"
                  className="inline-flex h-8 w-8 items-center justify-center rounded-lg border border-line bg-elevated text-ink-secondary hover:text-ink-primary"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 min-h-0 p-5 overflow-auto">
              {modalView === "chart" ? (
                <div
                  className="w-full"
                  style={allBarHeightPx ? { height: `${allBarHeightPx}px` } : { height: "100%", minHeight: "380px" }}
                >
                  <Component
                    data={modalRender.chartDataForRender}
                    options={modalRender.options}
                    plugins={normalizedChart.chart_type === "scatter" ? [quadrantScatterPlugin] : undefined}
                  />
                </div>
              ) : (
                <div className="overflow-auto border border-line rounded-lg">
                  <table className="min-w-full text-left text-xs text-ink-secondary">
                    <thead>
                      <tr className="border-b border-line bg-elevated text-[11px] font-semibold uppercase tracking-wider text-ink-muted">
                        <th className="px-3.5 py-2.5">Nhãn / Danh mục</th>
                        {(normalizedChart.datasets || []).map((ds) => (
                          <th key={ds.label || "val"} className="px-3.5 py-2.5 text-right">
                            {ds.label || "Giá trị"}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {(normalizedChart.labels || []).map((lbl, rowIdx) => (
                        <tr key={`${lbl}-${rowIdx}`} className="border-b border-line/60 hover:bg-elevated/50">
                          <td className="px-3.5 py-2 font-medium text-ink-primary">{lbl}</td>
                          {(normalizedChart.datasets || []).map((ds, dsIdx) => {
                            const rawVal = ds.data?.[rowIdx]
                            const formatted =
                              typeof rawVal === "number" && Number.isFinite(rawVal)
                                ? VI_NUMBER.format(rawVal)
                                : rawVal && typeof rawVal === "object"
                                  ? `(${VI_NUMBER.format(Number(rawVal.x ?? 0))}, ${VI_NUMBER.format(Number(rawVal.y ?? 0))})`
                                  : String(rawVal ?? "—")
                            return (
                              <td key={`${dsIdx}-${rowIdx}`} className="px-3.5 py-2 text-right tabular-nums">
                                {formatted}
                              </td>
                            )
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </div>
        </div>
      ) : null}
    </>
  )
}

export default ChartPanel
