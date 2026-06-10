function extractVectorSources(vectorEvidence) {
  return (vectorEvidence || "")
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.includes("Nguon:") || line.includes("Source:") || line.includes("Ngu"))
    .map((line) => line.replace(/^---\s*/, "").replace(/---$/, "").trim())
}

function countVectorChunks(vectorEvidence) {
  return ((vectorEvidence || "").match(/Ket qua #|K.t qu. #|Kết quả #/g) || []).length
}

function formatRouteLabel(route) {
  if (route === "sql") return "SQL"
  if (route === "vector") return "Vector"
  if (route === "hybrid") return "Hybrid"
  return route || "Chua xac dinh"
}

function TelemetryPanel({ runId, status, routeTrace, logs, busy }) {
  const reasoningLogs = (logs || []).filter((entry) => entry.status === "reasoning")
  const toolLogs = (logs || []).filter((entry) => entry.status === "completed" && entry.agent_name !== "Pipeline")
  const vectorSources = extractVectorSources(routeTrace?.vector_evidence)
  const vectorChunkCount = countVectorChunks(routeTrace?.vector_evidence)

  return (
    <aside className="telemetry-panel">
      <div className="telemetry-shell">
        <div className="telemetry-header">
          <div>
            <p className="artifact-kicker">Telemetry trace</p>
            <h2 className="artifact-title">QUY TRINH THUC THI</h2>
          </div>
          <p className="artifact-run">Run {runId || "N/A"}</p>
        </div>

        <section className="telemetry-section">
          <div className="telemetry-section-head">
            <h3>Dinh tuyen</h3>
            <span>{busy ? "Dang chay" : status?.status || "IDLE"}</span>
          </div>
          <div className="telemetry-card">
            <span className="telemetry-label">Luong</span>
            <strong>{formatRouteLabel(routeTrace?.route)}</strong>
          </div>
        </section>

        <section className="telemetry-section">
          <div className="telemetry-section-head">
            <h3>Thuc thi cong cu</h3>
          </div>
          {routeTrace?.sql_query ? (
            <div className="telemetry-card">
              <span className="telemetry-label">SQL Query</span>
              <pre className="telemetry-code">{routeTrace.sql_query}</pre>
              <span className="telemetry-status success">Success</span>
            </div>
          ) : null}

          {routeTrace?.vector_evidence ? (
            <div className="telemetry-card">
              <span className="telemetry-label">Vector Search</span>
              <strong>{vectorChunkCount || "N/A"} chunks</strong>
              {vectorSources.length ? (
                <ul className="telemetry-list">
                  {vectorSources.slice(0, 5).map((source) => (
                    <li key={source}>{source}</li>
                  ))}
                </ul>
              ) : (
                <p className="telemetry-empty">Khong co file nguon du dieu kien hien thi.</p>
              )}
            </div>
          ) : null}

          {!routeTrace?.sql_query && !routeTrace?.vector_evidence ? (
            <div className="telemetry-card">
              <p className="telemetry-empty">Tool calls se xuat hien o day ngay khi Router hoan tat.</p>
            </div>
          ) : null}
        </section>

        <section className="telemetry-section">
          <div className="telemetry-section-head">
            <h3>Reasoning Trace</h3>
            <span>{reasoningLogs.length} buoc</span>
          </div>
          {reasoningLogs.length ? (
            <div className="telemetry-timeline">
              {reasoningLogs.map((entry, index) => (
                <article key={`${entry.agent_name}-${entry.timestamp}-${index}`} className="telemetry-event">
                  <div className="telemetry-event-marker" aria-hidden="true" />
                  <div className="telemetry-event-body">
                    <strong>{entry.agent_name}</strong>
                    <p>{entry.message}</p>
                  </div>
                </article>
              ))}
            </div>
          ) : (
            <div className="telemetry-card">
              <p className="telemetry-empty">Luong reasoning se hien thi theo thoi gian thuc khi mo hinh phan hoi.</p>
            </div>
          )}
        </section>

        <section className="telemetry-section">
          <div className="telemetry-section-head">
            <h3>Nhat ky tac nhan</h3>
            <span>{toolLogs.length} su kien</span>
          </div>
          <div className="telemetry-timeline compact">
            {toolLogs.length ? (
              toolLogs.slice(-8).map((entry, index) => (
                <article key={`${entry.agent_name}-${entry.timestamp}-${index}`} className="telemetry-event">
                  <div className="telemetry-event-marker" aria-hidden="true" />
                  <div className="telemetry-event-body">
                    <strong>{entry.agent_name}</strong>
                    <p>{entry.message}</p>
                  </div>
                </article>
              ))
            ) : (
              <div className="telemetry-card">
                <p className="telemetry-empty">Chua co event log nao de hien thi.</p>
              </div>
            )}
          </div>
        </section>
      </div>
    </aside>
  )
}

export default TelemetryPanel
