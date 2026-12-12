import { chromium } from "playwright"
import { mkdir } from "node:fs/promises"
import path from "node:path"

const base = process.argv[2]
if (process.env.ENABLE_MOCK_LLM !== "true" || !/^http:\/\/127\.0\.0\.1:\d+$/.test(base)) {
  throw new Error("Use npm run capture:docs to start an isolated mock server")
}
const output = path.resolve("../docs/assets")
await mkdir(output, { recursive: true })

async function api(route, data) {
  const response = await fetch(base + "/api/" + route, data && {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data),
  })
  if (!response.ok) throw new Error(`${route} returned ${response.status}`)
  return response.json()
}

const health = await api("health")
if (!health.mock_mode || !health.frontend_dist_ready) throw new Error("Expected mock mode and a built SPA")
const run = await api("run-pipeline", {
  user_query: "Tổng hợp hiệu quả kinh doanh và đề xuất chiến lược marketing",
  analysis_mode: "full", data_source: "sql",
})
const browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || undefined })
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, locale: "vi-VN", timezoneId: "Asia/Ho_Chi_Minh", reducedMotion: "reduce" })
  const errors = []
  page.on("pageerror", error => errors.push(error.message))
  page.on("response", res => {
    if (res.url().startsWith(base + "/api/") && res.status() >= 400) errors.push(res.status() + " " + res.url())
  })
  await page.route("**/*", route => route.request().url().startsWith(base + "/") ? route.continue() : route.abort())
  const deadline = Date.now() + 90000
  while (true) {
    const state = await api("pipeline-status")
    if (state.status === "FAILED") throw new Error("Demo pipeline failed")
    if (state.run_id === run.run_id && state.status === "COMPLETED") break
    if (Date.now() > deadline) throw new Error("Demo pipeline timed out")
    await new Promise(resolve => setTimeout(resolve, 500))
  }

  for (const [name, route, selector] of [
    ["workspace_business", "/", '[aria-label="Tác vụ nghiệp vụ mẫu"] button'],
    ["executive_dashboard", "/dashboard/overview", '[data-screen="region-channel-charts"] canvas'],
    ["executive_reports", "/dashboard/reports", ".report-preview h1"],
    ["admin_knowledge", "/dashboard/knowledge", "text=Mock Campaign Guideline"],
  ]) {
    await page.goto(base + route)
    await page.locator(selector).first().waitFor({ timeout: 15000 })
    if (name === "executive_dashboard") {
      // Keep the first chart row and its axes visible in the 900px viewport.
      await page.locator('[data-screen="region-channel-charts"] canvas').first().evaluate(canvas => {
        canvas.closest("main").scrollTop += canvas.getBoundingClientRect().bottom - innerHeight + 16
      })
    }
    await page.waitForTimeout(1200) // Chart.js paints on canvas after the DOM is ready.
    const invalid = await page.evaluate(() => document.documentElement.scrollWidth > innerWidth ||
      /[A-Z]:[\\/]|nvapi-|gsk_|sk-or-|Traceback \(/i.test(document.body.innerText))
    if (invalid || errors.length) throw new Error(`Review ${name} before publishing. ${errors.join(", ")}`)
    await page.screenshot({ path: path.join(output, name + ".png"), animations: "disabled" })
    console.log(name)
  }
} finally {
  await browser.close()
}
