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

  const formatTickLabel = (value, index) => {
    const label = chart?.labels?.[index] ?? value
    const normalized = String(label)
    return normalized.length > 15 ? `${normalized.slice(0, 15)}...` : normalized
  }

  const Component = CHART_COMPONENTS[chart.chart_type] || CHART_COMPONENTS.bar
  const data = {
    labels: chart.labels,
    datasets: chart.datasets,
  }

  return (
    <div className="chart-card">
      <div className="chart-card-head">
        <div>
          <p>Biểu đồ</p>
          <h3>{chart.title}</h3>
        </div>
        <span className="chart-type">{chart.chart_type}</span>
      </div>
	      <div className="chart-surface">
	        <Component
	          data={data}
	          options={{
	            responsive: true,
	            maintainAspectRatio: false,
            layout: {
              padding: {
                bottom: 20,
              },
            },
	            interaction: {
	              mode: "index",
	              intersect: false,
            },
            plugins: {
              legend: {
                labels: { color: "#94a3b8", boxWidth: 12, boxHeight: 12 },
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
	                    x: {
                        ticks: {
                          color: "#94a3b8",
                          minRotation: 45,
                          maxRotation: 45,
                          callback: formatTickLabel,
                        },
                        grid: { color: "rgba(148,163,184,0.08)" },
                      },
	                    y: { ticks: { color: "#94a3b8" }, grid: { color: "rgba(148,163,184,0.08)" } },
	                  },
          }}
        />
      </div>
    </div>
  )
}

export default ChartPanel
