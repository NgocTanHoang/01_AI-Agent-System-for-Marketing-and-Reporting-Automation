const dateTime = new Intl.DateTimeFormat("vi-VN", {
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hourCycle: "h23",
})

export function formatLocalDateTime(value) {
  if (!value) return ""
  // Run artifacts and SQLite CURRENT_TIMESTAMP values use UTC even when no offset is stored.
  const iso = value.trim().replace(" ", "T")
  const needsOffset = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?$/.test(iso)
  const date = new Date(needsOffset ? iso + "Z" : iso)
  return Number.isFinite(date.getTime()) ? dateTime.format(date) : ""
}
