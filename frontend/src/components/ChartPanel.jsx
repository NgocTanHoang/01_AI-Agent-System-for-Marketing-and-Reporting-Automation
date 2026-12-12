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
import { useTheme } from "../hooks/useTheme"
import { formatCompactAxisTick } from "../utils/formatters"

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

const VI_NUMBER = new Intl.NumberFormat("vi-VN")

function ChartPanel({ chart, dualAxis = false, normalizeRadar = false }) {
  const { isDark } = useTheme()

  if (!chart) {
    return null
  }

  const tickColor = isDark ? "#94a3b8" : "#475569"
  const gridColor = isDark ? "rgba(148, 163, 184, 0.12)" : "rgba(15, 23, 42, 0.08)"
  const tooltipBg = isDark ? "#11141c" : "#ffffff"
  const tooltipBorder = isDark ? "#384256" : "#cbd5e1"
  const tooltipTitle = isDark ? "#f1f5f9" : "#0f172a"
  const tooltipBody = isDark ? "#cbd5e1" : "#334155"

  const formatTickLabel = (value, index) => {
    if (chart.chart_type === "scatter") {
      return formatCompactAxisTick(value)
    }
    const label = chart?.labels?.[index] ?? value
    const normalized = String(label)
    return normalized.length > 16 ? `${normalized.slice(0, 16)}...` : normalized
  }

  const Component = CHART_COMPONENTS[chart.chart_type] || CHART_COMPONENTS.bar
  const data = {
    labels: chart.labels,
    datasets: chart.datasets.map((dataset, index) => {
      if (dualAxis) return { ...dataset, yAxisID: index === 1 ? "units" : "y" }
      if (!normalizeRadar) return dataset

      const values = dataset.data.filter(Number.isFinite)
      const min = Math.min(0, ...values)
      const max = Math.max(0, ...values)
      return {
        ...dataset,
        data: dataset.data.map(value => {
          if (!Number.isFinite(value)) return null
          return max === min ? 0 : 100 * (value - min) / (max - min)
        }),
      }
    }),
  }

  return (
    <div className="flex flex-col gap-3 rounded-xl border border-line bg-surface p-5">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-muted">Biểu đồ</p>
          <h3 className="mt-1 text-base font-semibold text-ink-primary leading-snug">{chart.title}</h3>
          {normalizeRadar && (
            <p className="mt-1 text-xs text-ink-muted">Thang 0–100 riêng cho từng chỉ số. Di chuột để xem giá trị thực.</p>
          )}
        </div>
        <span className="shrink-0 rounded-full border border-line bg-elevated px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-ink-muted">
          {chart.chart_type}
        </span>
      </div>

      <div className="h-[260px] pt-1">
        <Component
          data={data}
          options={{
            responsive: true,
            maintainAspectRatio: false,
            layout: {
              padding: {
                bottom: 8,
              },
            },
            interaction: {
              mode: "index",
              intersect: false,
            },
            plugins: {
              legend: {
                labels: { color: tickColor, boxWidth: 12, boxHeight: 12 },
              },
              tooltip: {
                backgroundColor: tooltipBg,
                borderColor: tooltipBorder,
                borderWidth: 1,
                titleColor: tooltipTitle,
                bodyColor: tooltipBody,
                padding: 10,
                callbacks: {
                  label: (ctx) => {
                    const dsLabel = ctx.dataset?.label ? `${ctx.dataset.label}: ` : ""
                    if (normalizeRadar) {
                      const actual = chart.datasets[ctx.datasetIndex].data[ctx.dataIndex]
                      return dsLabel + (Number.isFinite(actual) ? VI_NUMBER.format(actual) : "—")
                    }
                    if (chart.chart_type === "scatter" && ctx.raw && typeof ctx.raw === "object") {
                      const xVal = VI_NUMBER.format(Number(ctx.raw.x ?? 0))
                      const yVal = VI_NUMBER.format(Number(ctx.raw.y ?? 0))
                      return `${dsLabel}(${xVal}, ${yVal})`
                    }
                    const num = typeof ctx.parsed?.y === "number" ? ctx.parsed.y : ctx.parsed
                    if (typeof num === "number" && Number.isFinite(num)) {
                      return `${dsLabel}${VI_NUMBER.format(num)}`
                    }
                    return `${dsLabel}${ctx.formattedValue}`
                  },
                },
              },
            },
            scales:
              chart.chart_type === "radar" || chart.chart_type === "doughnut"
                ? chart.chart_type === "radar"
                  ? {
                      r: {
                        ...(normalizeRadar && { min: 0, max: 100 }),
                        ticks: { color: tickColor, backdropColor: "transparent" },
                        grid: { color: gridColor },
                        angleLines: { color: gridColor },
                        pointLabels: { color: tickColor, font: { size: 11 } },
                      },
                    }
                  : undefined
                : {
                    x: {
                      ticks: {
                        color: tickColor,
                        maxRotation: 35,
                        minRotation: 0,
                        callback: formatTickLabel,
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
                      ...(dualAxis && {
                        position: "left",
                        beginAtZero: true,
                        title: { display: true, text: "Doanh thu (VND)", color: tickColor },
                      }),
                      ticks: {
                        color: tickColor,
                        callback: (value) => formatCompactAxisTick(value),
                      },
                      grid: { color: gridColor },
                    },
                  },
          }}
        />
      </div>
    </div>
  )
}

export default ChartPanel
