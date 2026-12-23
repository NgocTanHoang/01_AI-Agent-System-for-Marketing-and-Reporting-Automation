import { useState } from "react"
import { BookOpen, ChevronDown, ChevronRight, ShieldCheck, AlertCircle } from "lucide-react"

export default function EvidenceViewer({ citations = [], retrievalTrace = null, highlightedCitationId = "" }) {
  const [expandedId, setExpandedId] = useState(null)
  const [showAll, setShowAll] = useState(false)

  if (!citations.length && !retrievalTrace) {
    return null
  }

  const highlightedIndex = highlightedCitationId
    ? citations.findIndex((c) => c.citation_id === highlightedCitationId)
    : -1
  const effectiveShowAll = showAll || highlightedIndex >= 5
  const activeExpandedId = expandedId !== null ? expandedId : highlightedCitationId || null
  const visibleCitations = effectiveShowAll ? citations : citations.slice(0, 5)

  return (
    <section
      className="rounded-xl border border-line bg-surface p-4 text-ink-primary"
      aria-label="Evidence and Citations"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <BookOpen className="h-4 w-4 text-accent-text" />
          <h4 className="text-xs font-semibold uppercase tracking-wider text-ink-primary">
            Verified Evidence & Citations ({citations.length})
          </h4>
        </div>
        {retrievalTrace ? (
          <div className="flex flex-wrap items-center gap-2 text-[11px] text-ink-muted">
            <span className="rounded-full border border-line bg-elevated px-2.5 py-0.5">
              Mode: {retrievalTrace.retrieval_mode || "hybrid"}
            </span>
            {retrievalTrace.execution_duration_ms !== undefined ? (
              <span className="rounded-full border border-line bg-elevated px-2.5 py-0.5 tabular-nums">
                {retrievalTrace.execution_duration_ms} ms
              </span>
            ) : null}
            {retrievalTrace.degraded ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-tone-warning-soft px-2.5 py-0.5 text-tone-warning-text font-medium">
                <AlertCircle className="h-3 w-3" /> Degraded
              </span>
            ) : null}
          </div>
        ) : null}
      </div>

      {citations.length ? (
        <div className="mt-3 space-y-2">
          {visibleCitations.map((cit, idx) => {
            const isOpen = activeExpandedId === cit.citation_id
            const isHighlighted = Boolean(highlightedCitationId && cit.citation_id === highlightedCitationId)
            return (
              <div
                key={cit.citation_id}
                data-citation-card={cit.citation_id}
                className={`rounded-lg border p-3 transition-colors motion-reduce:transition-none ${
                  isHighlighted
                    ? "border-accent bg-accent-soft/40 ring-1 ring-accent/30"
                    : "border-line bg-elevated"
                }`}
              >
                <button
                  type="button"
                  onClick={() => setExpandedId(isOpen ? "" : cit.citation_id)}
                  className="flex w-full items-center justify-between gap-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent rounded-md"
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-accent-soft px-1.5 py-0.5 font-mono text-[10px] font-semibold text-accent-text">
                        [{idx + 1}]
                      </span>
                      <span className="font-mono text-[11px] font-semibold text-accent-text">
                        {cit.citation_id}
                      </span>
                      <span className="truncate text-xs font-semibold text-ink-primary">
                        {cit.source_title || cit.source_id}
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap gap-1.5 text-[10px] text-ink-muted">
                      <span className="inline-flex items-center gap-1 rounded bg-tone-success-soft px-1.5 py-0.5 font-semibold text-tone-success-text">
                        <ShieldCheck className="h-3 w-3" />
                        {cit.verification_status || "verified"}
                      </span>
                      <span className="rounded border border-line bg-surface px-1.5 py-0.5 text-ink-secondary">
                        {cit.source_type}
                      </span>
                      <span className="rounded bg-accent-soft px-1.5 py-0.5 text-accent-text font-medium">
                        {cit.retrieval_method}
                      </span>
                    </div>
                  </div>
                  {isOpen ? (
                    <ChevronDown className="h-4 w-4 shrink-0 text-ink-muted" />
                  ) : (
                    <ChevronRight className="h-4 w-4 shrink-0 text-ink-muted" />
                  )}
                </button>
                {isOpen ? (
                  <div className="mt-2.5 border-t border-line pt-2.5 text-xs space-y-1 text-ink-secondary">
                    <p>
                      <span className="font-semibold text-ink-primary">Source ID:</span> {cit.source_id}
                    </p>
                    <p>
                      <span className="font-semibold text-ink-primary">Chunk ID:</span> {cit.chunk_id}
                    </p>
                    <p>
                      <span className="font-semibold text-ink-primary">Origin:</span>{" "}
                      {cit.evidence_origin || "background_knowledge"}
                    </p>
                    {cit.retrieval_rank ? (
                      <p>
                        <span className="font-semibold text-ink-primary">Rank:</span> #{cit.retrieval_rank}
                      </p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            )
          })}
          {citations.length > 5 ? (
            <button
              type="button"
              onClick={() => setShowAll((prev) => !prev)}
              className="w-full rounded-lg border border-line bg-elevated px-3 py-2 text-xs font-medium text-ink-secondary transition-colors hover:bg-surface hover:text-ink-primary motion-reduce:transition-none"
            >
              {effectiveShowAll ? "Thu gọn danh sách trích dẫn" : `Xem thêm ${citations.length - 5} trích dẫn`}
            </button>
          ) : null}
        </div>
      ) : (
        <p className="mt-2 text-xs text-ink-muted">Không có citation nào được trích xuất cho lượt chạy này.</p>
      )}
    </section>
  )
}
