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

function ensureBlankLineAfterLists(text) {
  const lines = String(text ?? "").split("\n")
  const out = []
  const listLineRe = /^\s*(?:[-*+]|\d+\.)\s+\S/
  const nonBreakNextRe = /^(?:\s*(?:[-*+]|\d+\.)\s+\S|\s*#{1,6}\s|\s*>|\s*\||\s*[-*_]{3,}\s*$|\s*```|\s*$|\s{2,})/

  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i]
    out.push(line)
    if (i < lines.length - 1 && listLineRe.test(line)) {
      const nextLine = lines[i + 1]
      if (nextLine && !nonBreakNextRe.test(nextLine)) {
        out.push("")
      }
    }
  }
  return out.join("\n")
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
  const cleaned = cleanDisplayText(markdown)
    .replace(/^(Tác vụ đã hoàn tất\.|Luồng xử lý:).*?(?:\n+|$)/, "")
    .trim()
  return ensureBlankLineAfterLists(cleaned)
}

function escapeHtmlAttr(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/"/g, "&quot;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
}

export function replaceCitationMarkersInHtml(html, citations = []) {
  const rawHtml = String(html ?? "")
  if (!rawHtml) return ""

  const indexMap = new Map()
  ;(citations || []).forEach((cit, idx) => {
    const cid = String(cit?.citation_id || "").trim()
    if (cid && !indexMap.has(cid)) {
      indexMap.set(cid, idx + 1)
    }
  })
  let nextSeq = indexMap.size + 1

  return rawHtml.replace(/\[CIT:\s*([^\]]+)\]/gi, (_full, inner) => {
    const ids = String(inner || "")
      .split(/[,;]+/)
      .map((part) => part.replace(/^CIT:\s*/i, "").trim())
      .filter(Boolean)

    if (!ids.length) return ""

    return ids
      .map((cid) => {
        let num = indexMap.get(cid)
        if (!num) {
          num = nextSeq
          indexMap.set(cid, num)
          nextSeq += 1
        }
        const safeId = escapeHtmlAttr(cid)
        return `<button type="button" data-citation-id="${safeId}" title="Xem nguồn trích dẫn [${num}]" class="inline-flex items-center justify-center align-baseline mx-0.5 px-1.5 py-0.2 rounded bg-accent-soft text-accent-text border border-accent/25 font-mono text-[11px] font-semibold hover:bg-accent/15 cursor-pointer">[${num}]</button>`
      })
      .join("")
  })
}

export function stripMarkdownToPlainText(value) {
  return cleanDisplayText(value)
    .replace(/\[CIT:\s*[^\]]+\]/gi, "")
    .replace(/```[\s\S]*?```/g, "")
    .replace(/^\s*#{1,6}\s+/gm, "")
    .replace(/^\s*[-*+]\s+/gm, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/\*([^*]+)\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/\[([^\]]+)\]\([^)]+\)/g, "$1")
    .replace(/\s{2,}/g, " ")
    .trim()
}

export function localizeConfidenceLevel(level) {
  const raw = String(level || "").trim()
  const lower = raw.toLowerCase()
  if (!raw) return "Trung bình"
  if (lower === "high") return "Cao"
  if (lower === "medium-high" || lower === "medium high") return "Trung bình - Cao"
  if (lower === "medium") return "Trung bình"
  if (lower === "low") return "Thấp"
  return raw
}

export function localizeStrategicHighlight(line) {
  const plain = stripMarkdownToPlainText(line)
  if (!plain) return ""
  const scaleMatch = plain.match(/^Scale\s+(.+?)\s+as the hero SKU\b(.*)$/i)
  if (scaleMatch) {
    const sku = scaleMatch[1].trim()
    return `Đẩy mạnh ${sku} làm SKU chủ lực cho chu kỳ tăng trưởng tiếp theo; tối ưu chuyển đổi nhóm sản phẩm bán chậm bằng gói ưu đãi giá và phân bổ kênh phù hợp.`
  }
  if (/^Prioritize high-scoring\b/i.test(plain)) {
    return "Ưu tiên phân bổ ngân sách cho các chiến dịch có điểm hiệu quả cao trên YouTube và Google Search, đồng thời rà soát lại các chiến dịch hiệu suất thấp."
  }
  return plain
}

const CAMPAIGN_NAME_VI_MAP = {
  "ai growth sprint": "Chiến dịch Tăng trưởng Chủ lực (AI Growth Sprint)",
  "recovery sprint": "Chiến dịch Phục hồi SKU (Recovery Sprint)",
  "retention loop": "Vòng lặp Giữ chân & Chuyển đổi (Retention Loop)",
}

export function localizeDashboardRecommendation(rec) {
  if (!rec || typeof rec !== "object") return null
  const rawName = stripMarkdownToPlainText(rec.campaign_name || "")
  const campaignName = CAMPAIGN_NAME_VI_MAP[rawName.toLowerCase()] || rawName

  let budget = stripMarkdownToPlainText(rec.budget_suggestion || "")
  const reallocMatch = budget.match(/^Reallocate\s+([0-9–-]+%)\s+of\s+(?:budget|spend)\s+(?:into|toward)\s+(.+)$/i)
  if (reallocMatch) {
    budget = `Tái phân bổ ${reallocMatch[1]} ngân sách sang kênh ${reallocMatch[2]}`
  } else if (/^Use a tightly scoped test budget/i.test(budget)) {
    budget = "Thử nghiệm ngân sách giới hạn kèm gói ưu đãi thu cũ đổi mới hoặc trả góp 0%"
  } else if (/^Reserve\s+([0-9–-]+%)\s+of budget/i.test(budget)) {
    budget = budget.replace(/^Reserve\s+([0-9–-]+%)\s+of budget.*$/i, "Dành $1 ngân sách cho bám đuổi và chăm sóc chuyển đổi qua CRM")
  }

  let rationale = stripMarkdownToPlainText(rec.rationale || "")
  if (/^The best-selling SKU already (?:shows proven|has) demand/i.test(rationale)) {
    rationale = "SKU bán chạy nhất đã chứng minh được sức hút nhu cầu thực tế, nên tập trung ngân sách khuếch đại dòng sản phẩm đang có hiệu suất tốt."
  } else if (/^The weakest SKU needs a controlled test/i.test(rationale)) {
    rationale = "SKU yếu nhất cần thử nghiệm có kiểm soát thay vì dồn ngân sách dàn trải, giúp tách bạch vấn đề nằm ở ưu đãi, thông điệp hay tệp khách hàng."
  } else if (/^The leading SKU is already moving well/i.test(rationale)) {
    rationale = "SKU dẫn đầu đang có tốc độ tiêu thụ tốt, vì vậy tối ưu bám đuổi và giữ chân sẽ mang lại chi phí chuyển đổi hiệu quả hơn."
  }

  let expectedImpact = stripMarkdownToPlainText(rec.expected_impact || "")
  if (/^Improves revenue concentration behind the strongest SKU/i.test(expectedImpact)) {
    expectedImpact = "Gia tăng tỷ trọng doanh thu cho SKU chủ lực và kỳ vọng nâng doanh thu phân bổ thêm 8–12% nếu giữ được hiệu quả kênh."
  } else if (/^Quickly tests whether the weakest SKU/i.test(expectedImpact)) {
    expectedImpact = "Kiểm chứng nhanh khả năng phục hồi của SKU yếu nhất thông qua điều chỉnh ưu đãi trước khi cam kết ngân sách lớn."
  } else if (/^Captures existing warm demand/i.test(expectedImpact)) {
    expectedImpact = "Khai thác hiệu quả nhóm khách hàng đã có nhu cầu ấm trước khi mở rộng chi phí tiếp cận khách hàng lạnh."
  }

  return {
    ...rec,
    campaign_name: campaignName,
    budget_suggestion: budget,
    rationale,
    expected_impact: expectedImpact,
    confidence_level: localizeConfidenceLevel(rec.confidence_level),
  }
}
