import { useOutletContext } from "react-router-dom"

function bulletLines(text) {
  return String(text || "")
    .split("\n")
    .map((line) => line.replace(/^[-*]\s*/, "").trim())
    .filter(Boolean)
}

function Research() {
  const { dashboard, modelInfo } = useOutletContext()
  const agentStatus = dashboard?.agent_status || []
  const marketAgent = agentStatus.find((item) => item.name === "Market Research Agent")
  const insightAgent = agentStatus.find((item) => item.name === "Insight Synthesizer Agent")
  const signalCards = [
    ...bulletLines(marketAgent?.summary),
    ...bulletLines(insightAgent?.summary),
  ].slice(0, 5)

  return (
    <div className="space-y-6">
      <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl">
        <p className="text-xs uppercase tracking-[0.22em] text-slate-500">Research</p>
        <h2 className="mt-3 font-headline text-3xl font-bold text-white">Market signals and strategic recommendations</h2>
        <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
          External signals are combined with deterministic KPI context and portfolio performance to produce focused campaign actions. In mock mode, the same report structure is preserved while market evidence falls back to deterministic summaries.
        </p>
      </section>

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
        <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="market-signals">
          <h2 className="font-headline text-2xl font-bold text-white">Market Signal Snapshot</h2>
          <div className="mt-6 space-y-4">
            {signalCards.length ? (
              signalCards.map((item) => (
                <div key={item} className="rounded-2xl border border-white/10 bg-[#0f1220] p-4 text-sm leading-6 text-slate-300">
                  {item}
                </div>
              ))
            ) : (
              <div className="rounded-2xl border border-dashed border-white/10 bg-[#0f1220] p-4 text-sm leading-6 text-slate-400">
                No external market signal is available for the selected run. This is expected in mock mode or when DDGS returns no result.
              </div>
            )}
          </div>
          <div className="mt-5 rounded-2xl border border-blue-400/20 bg-blue-500/10 p-4 text-sm text-blue-100">
            {modelInfo?.router?.mock_mode
              ? "Mock mode is active. Market research remains dashboard-complete, but external DDGS evidence is replaced with deterministic guidance."
              : "Live provider mode is active. Market signals use the configured model router and DDGS research path when credentials are available."}
          </div>
        </section>

        <section className="rounded-3xl border border-white/10 bg-white/5 p-6 backdrop-blur-xl" data-screen="recommendations">
          <h2 className="font-headline text-2xl font-bold text-white">Recommendation Engine</h2>
          <div className="mt-6 space-y-4">
            {(dashboard?.recommendations || []).length ? (
              (dashboard?.recommendations || []).map((item) => (
                <div key={item.campaign_name} className="rounded-2xl border border-white/10 bg-[#0f1220] p-5">
                  <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
                    <div>
                      <p className="text-lg font-semibold text-white">{item.campaign_name}</p>
                      <p className="mt-2 text-sm leading-7 text-slate-300">{item.rationale}</p>
                    </div>
                    <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs uppercase tracking-[0.18em] text-slate-300">{item.confidence_level}</span>
                  </div>
                  <div className="mt-4 grid gap-3 md:grid-cols-2">
                    <div className="rounded-2xl border border-white/10 bg-white/5 p-4 text-sm text-slate-300">
                      <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Execution plan</p>
                      <ul className="mt-3 space-y-2">
                        <li>Audience: {item.target_audience}</li>
                        <li>Product: {item.product_focus}</li>
                        <li>Channel: {item.channel}</li>
                        <li>Budget: {item.budget_suggestion}</li>
                      </ul>
                    </div>
                    <div className="rounded-2xl border border-white/10 bg-white/5 p-4 text-sm text-slate-300">
                      <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Expected result</p>
                      <p className="mt-3">KPI target: {item.kpi_target}</p>
                      <p className="mt-2">Impact: {item.expected_impact}</p>
                      <p className="mt-2 text-rose-200">Risk: {item.risk}</p>
                    </div>
                  </div>
                  {item.action_items?.length ? (
                    <div className="mt-4 rounded-2xl border border-white/10 bg-white/5 p-4">
                      <p className="text-xs uppercase tracking-[0.18em] text-slate-500">Action items</p>
                      <ul className="mt-3 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-300">
                        {item.action_items.map((action) => (
                          <li key={action}>{action}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              ))
            ) : (
              <div className="rounded-2xl border border-dashed border-white/10 bg-[#0f1220] p-4 text-sm leading-6 text-slate-400">
                No recommendation has been generated yet. Run the pipeline to populate the strategy engine.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}

export default Research
