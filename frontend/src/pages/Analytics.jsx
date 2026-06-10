import { useOutletContext } from "react-router-dom"
import ChartPanel from "../components/ChartPanel"

const PRIMARY_CHARTS = ["revenue_by_campaign", "campaign_roi", "sales_trend"]
const SECONDARY_CHARTS = ["product_sales_ranking", "product_matrix", "channel_performance"]

function Analytics() {
  const { dashboard } = useOutletContext()
  const charts = dashboard?.charts || {}
  const revenueCard = dashboard?.kpi_cards?.find((item) => item.key === "revenue")
  const roasCard = dashboard?.kpi_cards?.find((item) => item.key === "roas")

  return (
    <div className="space-y-6">
      <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Analytics</p>
            <h2 className="mt-3 font-headline text-3xl font-bold text-white">Deterministic KPI engine with executive visuals</h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
              Campaign, product, and channel performance are computed from the SQLite snapshot before agent reasoning begins. The charts below are grounded in persisted KPI artifacts from the latest pipeline run.
            </p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="rounded-2xl border border-white/10 bg-[#0f1220] px-4 py-3">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Revenue</p>
              <p className="mt-2 text-lg font-semibold text-white">{revenueCard?.display_value || "N/A"}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-[#0f1220] px-4 py-3">
              <p className="text-xs uppercase tracking-[0.18em] text-slate-500">ROAS</p>
              <p className="mt-2 text-lg font-semibold text-white">{roasCard?.display_value || "N/A"}</p>
            </div>
          </div>
        </div>
      </section>

      <section data-screen="campaign-charts">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h3 className="font-headline text-2xl font-bold text-white">Campaign and revenue diagnostics</h3>
          <span className="text-xs uppercase tracking-[0.18em] text-slate-500">Latest pipeline output</span>
        </div>
        {Object.keys(charts).length ? (
          <div className="grid gap-6 xl:grid-cols-2">
            {PRIMARY_CHARTS.map((key) => (
              <ChartPanel key={key} chart={charts[key]} />
            ))}
          </div>
        ) : (
          <div className="rounded-2xl border border-dashed border-white/10 bg-[#0f1220] p-6 text-sm text-slate-400">
            No persisted chart payload is available yet. Run the pipeline to generate deterministic dashboard visuals.
          </div>
        )}
      </section>

      <section data-screen="product-charts">
        <div className="mb-4 flex items-center justify-between gap-4">
          <h3 className="font-headline text-2xl font-bold text-white">Product and channel intelligence</h3>
          <span className="text-xs uppercase tracking-[0.18em] text-slate-500">Portfolio view</span>
        </div>
        {Object.keys(charts).length ? (
          <div className="grid gap-6 xl:grid-cols-2">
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
