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

function ChartPanel({ chart }) {
  if (!chart) {
    return null
  }

  const Component = CHART_COMPONENTS[chart.chart_type] || CHART_COMPONENTS.bar
  const data = {
    labels: chart.labels,
    datasets: chart.datasets,
  }

  return (
    <div className="rounded-3xl border border-white/10 bg-white/5 p-5 backdrop-blur-xl">
      <div className="mb-5 flex items-start justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-[0.2em] text-slate-500">Chart</p>
          <h3 className="mt-2 text-lg font-semibold text-white">{chart.title}</h3>
        </div>
        <span className="rounded-full border border-white/10 bg-[#0f1220] px-3 py-1 text-[11px] uppercase tracking-[0.18em] text-slate-400">{chart.chart_type}</span>
      </div>
      <div className="h-[320px] rounded-2xl border border-white/10 bg-[#0f1220] p-4">
        <Component
          data={data}
          options={{
            responsive: true,
            maintainAspectRatio: false,
            interaction: {
              mode: "index",
              intersect: false,
            },
            plugins: {
              legend: {
                labels: { color: "#cbd5e1", boxWidth: 14, boxHeight: 14 },
              },
              tooltip: {
                backgroundColor: "rgba(15, 18, 32, 0.96)",
                borderColor: "rgba(148, 163, 184, 0.2)",
                borderWidth: 1,
                titleColor: "#ffffff",
                bodyColor: "#cbd5e1",
                padding: 12,
              },
            },
            scales:
              chart.chart_type === "radar" || chart.chart_type === "doughnut"
                ? undefined
                : {
                    x: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
                    y: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
                  },
          }}
        />
      </div>
    </div>
  )
}

export default ChartPanel
