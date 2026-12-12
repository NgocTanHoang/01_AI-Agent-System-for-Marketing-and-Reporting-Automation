import { useOutletContext } from "react-router-dom"
import AbstentionBanner from "../components/AbstentionBanner"
import EvidenceViewer from "../components/EvidenceViewer"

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
      <section className="rounded-xl border border-line bg-surface p-6">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-accent-text">Nghiên cứu thị trường</p>
        <h2 className="mt-1.5 text-2xl font-semibold tracking-tight text-ink-primary">
          Tín hiệu thị trường & Đề xuất chiến lược
        </h2>
        <p className="mt-2 max-w-3xl text-sm leading-relaxed text-ink-secondary">
          Tín hiệu thị trường được kết hợp với ngữ cảnh KPI và hiệu suất danh mục sản phẩm để tạo ra hành động chiến dịch cụ thể.
        </p>
      </section>

      <AbstentionBanner abstention={dashboard?.abstention} />
      {(dashboard?.citations?.length > 0 || dashboard?.retrieval_trace) && (
        <EvidenceViewer
          citations={dashboard?.citations}
          retrievalTrace={dashboard?.retrieval_trace}
        />
      )}

      <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
        <section className="rounded-xl border border-line bg-surface p-5" data-screen="market-signals">
          <h3 className="text-lg font-semibold text-ink-primary">Ảnh chụp tín hiệu thị trường</h3>
          <div className="mt-4 space-y-3">
            {signalCards.length ? (
              signalCards.map((item) => (
                <div
                  key={item}
                  className="rounded-lg border border-line bg-elevated p-3.5 text-xs leading-relaxed text-ink-secondary"
                >
                  {item}
                </div>
              ))
            ) : (
              <div className="rounded-lg border border-dashed border-line bg-elevated p-4 text-xs leading-relaxed text-ink-muted">
                Chưa có tín hiệu thị trường ngoài cho phiên chạy đã chọn.
              </div>
            )}
          </div>
          <div className="mt-4 rounded-lg border border-accent/25 bg-accent-soft p-3.5 text-xs text-accent-text">
            {modelInfo?.router?.mock_mode
              ? "Đang bật Mock mode: tín hiệu DDGS bên ngoài được thay thế bằng dữ liệu tóm tắt xác định."
              : "Đang bật Live mode: tín hiệu thị trường sử dụng model router và luồng tìm kiếm DDGS khi khả dụng."}
          </div>
        </section>

        <section className="rounded-xl border border-line bg-surface p-5" data-screen="recommendations">
          <h3 className="text-lg font-semibold text-ink-primary">Công cụ đề xuất chiến dịch</h3>
          <div className="mt-4 space-y-4">
            {(dashboard?.recommendations || []).length ? (
              (dashboard?.recommendations || []).map((item) => (
                <div key={item.campaign_name} className="rounded-lg border border-line bg-elevated p-4">
                  <div className="flex flex-col gap-2 lg:flex-row lg:items-start lg:justify-between">
                    <div>
                      <p className="text-base font-semibold text-ink-primary">{item.campaign_name}</p>
                      <p className="mt-1.5 text-xs leading-relaxed text-ink-secondary">{item.rationale}</p>
                    </div>
                    <span className="self-start rounded-full border border-line bg-surface px-2.5 py-0.5 text-[11px] font-semibold uppercase text-ink-secondary">
                      {item.confidence_level}
                    </span>
                  </div>
                  <div className="mt-3.5 grid gap-3 md:grid-cols-2">
                    <div className="rounded-lg border border-line bg-surface p-3 text-xs text-ink-secondary">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Kế hoạch thực thi</p>
                      <ul className="mt-2 space-y-1.5">
                        <li>Đối tượng: {item.target_audience}</li>
                        <li>Sản phẩm: {item.product_focus}</li>
                        <li>Kênh: {item.channel}</li>
                        <li>Ngân sách: {item.budget_suggestion}</li>
                      </ul>
                    </div>
                    <div className="rounded-lg border border-line bg-surface p-3 text-xs text-ink-secondary">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Kết quả kỳ vọng</p>
                      <p className="mt-2">KPI mục tiêu: {item.kpi_target}</p>
                      <p className="mt-1.5">Tác động: {item.expected_impact}</p>
                      <p className="mt-1.5 text-tone-danger-text">Rủi ro: {item.risk}</p>
                    </div>
                  </div>
                  {item.action_items?.length ? (
                    <div className="mt-3 rounded-lg border border-line bg-surface p-3">
                      <p className="text-[10px] font-semibold uppercase tracking-wider text-ink-muted">Hạng mục hành động</p>
                      <ul className="mt-2 list-disc space-y-1 pl-5 text-xs leading-relaxed text-ink-secondary">
                        {item.action_items.map((action) => (
                          <li key={action}>{action}</li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                </div>
              ))
            ) : (
              <div className="rounded-lg border border-dashed border-line bg-elevated p-4 text-xs leading-relaxed text-ink-muted">
                Chưa có đề xuất nào được tạo. Hãy chạy Pipeline để kích hoạt công cụ chiến lược.
              </div>
            )}
          </div>
        </section>
      </div>
    </div>
  )
}

export default Research
