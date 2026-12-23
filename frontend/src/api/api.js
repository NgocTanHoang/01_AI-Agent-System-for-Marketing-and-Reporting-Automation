const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/$/, "")

export function buildUrl(path) {
  if (import.meta.env.PROD) {
    return path
  }
  return API_BASE_URL ? `${API_BASE_URL}${path}` : path
}

export function buildStreamUrl(path) {
  return buildUrl(path)
}

async function fetchJson(path, options = {}) {
  const response = await fetch(buildUrl(path), options)
  const payload = await response.json().catch(() => ({}))

  if (!response.ok) {
    throw new Error(payload.detail || payload.message || `Request failed: ${response.status}`)
  }

  return payload
}

function buildQuery(params = {}) {
  const search = new URLSearchParams()
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      search.set(key, String(val))
    }
  })
  const qs = search.toString()
  return qs ? `?${qs}` : ""
}

export const api = {
  health: () => fetchJson("/api/health"),
  modelInfo: () => fetchJson("/api/model-info"),
  runPipeline: (userQuery, options = {}) =>
    fetchJson("/api/run-pipeline", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        force: Boolean(options.force),
        user_query: userQuery,
        analysis_mode: options.analysis_mode || "auto",
        data_source: options.data_source || "auto",
      }),
    }),
  pipelineStatus: () => fetchJson("/api/pipeline-status"),
  agentLogs: (runId = "") => fetchJson(`/api/agent-logs${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`),
  dashboardData: (runId = "") => fetchJson(`/api/dashboard-data${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`),
  runHistory: (limit = 10) => fetchJson(`/api/run-history?limit=${encodeURIComponent(limit)}`),
  reports: () => fetchJson("/api/reports"),
  report: (id) => fetchJson(`/api/report/${encodeURIComponent(id)}`),
  downloadReportPdf: async (id) => {
    const response = await fetch(buildUrl(`/api/report/${encodeURIComponent(id)}/pdf`))
    if (!response.ok) {
      const errPayload = await response.json().catch(() => ({}))
      throw new Error(errPayload.detail || `Không thể tạo PDF (${response.status})`)
    }
    const blob = await response.blob()
    const disposition = response.headers.get("content-disposition") || ""
    const match = disposition.match(/filename="?([^"]+)"?/i)
    return {
      blob,
      filename: match?.[1] || `bao-cao-${id}.pdf`,
    }
  },

  // Stage 1 Knowledge Management APIs
  knowledgeStatus: () => fetchJson("/api/knowledge/status"),
  knowledgeItems: (params = {}) => fetchJson(`/api/knowledge/items${buildQuery(params)}`),
  knowledgeItem: (sourceId) => fetchJson(`/api/knowledge/items/${encodeURIComponent(sourceId)}`),
  uploadKnowledge: (formData) =>
    fetchJson("/api/knowledge/upload", {
      method: "POST",
      body: formData,
    }),
  transitionKnowledge: (sourceId, payload) =>
    fetchJson(`/api/knowledge/items/${encodeURIComponent(sourceId)}/transition`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  reindexKnowledge: () =>
    fetchJson("/api/knowledge/reindex", {
      method: "POST",
    }),

  // Run History & Pinning APIs
  runs: (params = {}) => fetchJson(`/api/runs${buildQuery(params)}`),
  runDetail: (runId) => fetchJson(`/api/runs/${encodeURIComponent(runId)}`),
  pinRun: (runId, pinned) =>
    fetchJson(`/api/runs/${encodeURIComponent(runId)}/pin`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ pinned: Boolean(pinned) }),
    }),

  // Settings APIs
  getSettings: () => fetchJson("/api/settings"),
  updateSettings: (payload) =>
    fetchJson("/api/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
}
