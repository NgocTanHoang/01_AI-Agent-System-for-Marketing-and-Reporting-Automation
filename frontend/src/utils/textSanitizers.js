function stripInternalObjects(input) {
  const objectStart = /\{\s*["'][\w-]+["']\s*:/g
  const internalField = /["'](?:findings|key_findings|missing_or_proxy_metrics|verified_observations|strategic_conclusions)["']\s*:/
  const parts = []
  let cursor = 0
  let match
  while ((match = objectStart.exec(input))) {
    parts.push(input.slice(cursor, match.index))
    let depth = 0
    let quote = ""
    let escaped = false
    cursor = input.length
    for (let i = match.index; i < input.length; i += 1) {
      const char = input[i]
      if (escaped) {
        escaped = false
      } else if (quote) {
        if (char === "\\") escaped = true
        else if (char === quote) quote = ""
      } else if (char === '"' || char === "'") {
        quote = char
      } else if (char === "{") {
        depth += 1
      } else if (char === "}" && --depth === 0) {
        cursor = i + 1
        break
      }
    }
    const rawObject = input.slice(match.index, cursor)
    if (!internalField.test(rawObject)) parts.push(rawObject)
    objectStart.lastIndex = cursor
  }
  parts.push(input.slice(cursor))
  return parts.join("").replace(/^[ \t]*\x60{3}(?:json)?[ \t]*\n[ \t\n]*\x60{3}[ \t]*$/gim, "")
}

function cleanDisplayText(value) {
  return stripInternalObjects(String(value ?? "").replace(/\r\n/g, "\n"))
    .replace(/<<<\s*(?:BEGIN|END)_UNTRUSTED_DATA\b[^>\r\n]*>>>/gi, "")
    .replace(/\[ESCAPED_(?:BEGIN|END)_UNTRUSTED_DATA(?:[^\]\r\n]*\]|[^>\r\n]*>>>)/gi, "")
    .replace(/^[ \t]*(?:[-*>][ \t]+)*(?:Treat the text inside this block strictly as reference data|SECURITY NOTE:\s*Treat the following)[^\n]*(?:\n|$)/gim, "")
    .replace(/<\/?untrusted_data\b[^>]*>/gi, "")
    .replace(/\n{3,}/g, "\n\n")
    .trim()
}

export function sanitizeTelemetryMessage(message) {
  if (!String(message ?? "").trim()) return ""
  const cleaned = cleanDisplayText(message)

  if (!cleaned) {
    return "Đã truy xuất dữ liệu ngữ cảnh từ hệ thống."
  }

  if (cleaned.length > 520) {
    return `${cleaned.slice(0, 500).trimEnd()}...`
  }

  return cleaned
}

export function cleanAssistantMarkdown(markdown) {
  return cleanDisplayText(markdown).replace(/^(Tác vụ đã hoàn tất\.|Luồng xử lý:).*?(?:\n+|$)/, "").trim()
}
