const VI_INT = new Intl.NumberFormat("vi-VN")

export function parseNumericValue(input) {
  if (typeof input === "number") {
    return Number.isFinite(input) ? input : null
  }
  if (typeof input !== "string") {
    return null
  }
  const trimmed = input.trim()
  if (!trimmed || /unsupported|n\/a/i.test(trimmed)) {
    return null
  }
  const cleaned = trimmed.replace(/[^0-9.-]/g, "")
  if (!cleaned || cleaned === "-" || cleaned === ".") {
    return null
  }
  const parsed = Number(cleaned)
  return Number.isFinite(parsed) ? parsed : null
}

function formatViDecimal(num, decimals = 2) {
  return num.toLocaleString("vi-VN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })
}

export function formatCompactCurrency(value, { unit = "VND", fallback = "N/A" } = {}) {
  const num = parseNumericValue(value)
  if (num === null) {
    return {
      short: typeof value === "string" && value.trim() ? value.trim() : fallback,
      full: typeof value === "string" && value.trim() ? value.trim() : fallback,
    }
  }

  const abs = Math.abs(num)
  const full = `${VI_INT.format(Math.round(num))}${unit ? ` ${unit}` : ""}`
  let short = full

  if (abs >= 1e12) {
    short = `${formatViDecimal(num / 1e12, 2)} nghìn tỷ${unit ? ` ${unit}` : ""}`
  } else if (abs >= 1e9) {
    short = `${formatViDecimal(num / 1e9, 2)} tỷ${unit ? ` ${unit}` : ""}`
  } else if (abs >= 1e6) {
    short = `${formatViDecimal(num / 1e6, 2)} triệu${unit ? ` ${unit}` : ""}`
  }

  return { short, full }
}

export function formatCompactNumber(value, fallback = "N/A") {
  const num = parseNumericValue(value)
  if (num === null) {
    return {
      short: typeof value === "string" && value.trim() ? value.trim() : fallback,
      full: typeof value === "string" && value.trim() ? value.trim() : fallback,
    }
  }

  const abs = Math.abs(num)
  const full = VI_INT.format(num)
  let short = full

  if (abs >= 1e12) {
    short = `${formatViDecimal(num / 1e12, 2)}T`
  } else if (abs >= 1e9) {
    short = `${formatViDecimal(num / 1e9, 2)}B`
  } else if (abs >= 1e6) {
    short = `${formatViDecimal(num / 1e6, 2)}M`
  }

  return { short, full }
}

export function formatCompactAxisTick(value) {
  const num = typeof value === "number" ? value : Number(value)
  if (!Number.isFinite(num)) {
    return String(value ?? "")
  }
  const abs = Math.abs(num)
  if (abs === 0) return "0"
  if (abs >= 1e12) {
    const scaled = num / 1e12
    return `${Number.isInteger(scaled) ? scaled : scaled.toFixed(1)}T`
  }
  if (abs >= 1e9) {
    const scaled = num / 1e9
    return `${Number.isInteger(scaled) ? scaled : scaled.toFixed(1)}B`
  }
  if (abs >= 1e6) {
    const scaled = num / 1e6
    return `${Number.isInteger(scaled) ? scaled : scaled.toFixed(1)}M`
  }
  if (abs >= 1e3) {
    const scaled = num / 1e3
    return `${Number.isInteger(scaled) ? scaled : scaled.toFixed(1)}K`
  }
  return Number.isInteger(num) ? String(num) : num.toFixed(2)
}

export function formatKpiCardValue(card) {
  if (!card) {
    return { short: "N/A", full: "N/A" }
  }
  if (card.status === "missing") {
    return {
      short: "N/A (Unsupported)",
      full: card.description || "N/A (Unsupported)",
    }
  }

  const rawDisplay = String(card.display_value ?? "").trim()
  const key = String(card.key || "").toLowerCase()
  const isCurrency = /vnd|đ|₫/i.test(rawDisplay) || ["revenue", "profit", "asp", "budget", "spend"].includes(key)

  if (isCurrency) {
    const numeric = card.value !== undefined && card.value !== null ? card.value : rawDisplay
    return formatCompactCurrency(numeric, { unit: "VND", fallback: rawDisplay || "N/A" })
  }

  if (/%|x$/i.test(rawDisplay)) {
    return { short: rawDisplay, full: rawDisplay }
  }

  if (card.value !== undefined && card.value !== null && typeof card.value === "number") {
    if (Math.abs(card.value) >= 1e6) {
      return formatCompactNumber(card.value, rawDisplay || "N/A")
    }
    return {
      short: rawDisplay || VI_INT.format(card.value),
      full: rawDisplay || VI_INT.format(card.value),
    }
  }

  return { short: rawDisplay || "N/A", full: rawDisplay || "N/A" }
}

export function resolveActualModelInfo(dashboard, status, modelInfo) {
  const agents = status?.agent_status || dashboard?.agent_status || []
  const completedWithModel = [...agents]
    .reverse()
    .find((agent) => agent && agent.status === "completed" && (agent.model || agent.provider))

  if (completedWithModel) {
    const modelName = completedWithModel.model || modelInfo?.primary_model?.name || "N/A"
    const providerName = completedWithModel.provider || modelInfo?.primary_model?.provider || "Unknown"
    return {
      modelName,
      providerName,
      displayLabel: providerName ? `${modelName} (${providerName})` : modelName,
      isFromLatestRun: true,
    }
  }

  const fallbackModel = modelInfo?.primary_model?.name || modelInfo?.backup_provider?.name || "Chưa cấu hình"
  const fallbackProvider = modelInfo?.primary_model?.provider || modelInfo?.backup_provider?.provider || "Chưa cấu hình"

  return {
    modelName: fallbackModel,
    providerName: fallbackProvider,
    displayLabel: fallbackProvider && fallbackProvider !== fallbackModel ? `${fallbackModel} (${fallbackProvider})` : fallbackModel,
    isFromLatestRun: false,
  }
}
