import { chromium, devices } from "playwright"
import { mkdir } from "node:fs/promises"
import path from "node:path"
import { pathToFileURL } from "node:url"

const frontendRoot = process.cwd()
const repoRoot = path.resolve(frontendRoot, "..")
const screenshotsDir = path.join(repoRoot, "docs", "screenshots")
const examplesDir = path.join(repoRoot, "docs", "examples")
const baseUrl = process.env.DOCS_BASE_URL || "http://127.0.0.1:5173"

async function ensureDirs() {
  await mkdir(screenshotsDir, { recursive: true })
  await mkdir(examplesDir, { recursive: true })
}

async function gotoAndSettle(page, route) {
  await page.goto(`${baseUrl}${route}`, { waitUntil: "networkidle" })
  await page.waitForTimeout(1800)
}

async function captureDesktop(browser) {
  const page = await browser.newPage({ viewport: { width: 1600, height: 1200 } })

  await gotoAndSettle(page, "/overview")
  await page.screenshot({ path: path.join(screenshotsDir, "overview-page.png"), fullPage: true })
  await page.locator('[data-screen="kpi-cards"]').screenshot({ path: path.join(screenshotsDir, "kpi-cards.png") })

  await gotoAndSettle(page, "/analytics")
  await page.screenshot({ path: path.join(screenshotsDir, "analytics-dashboard.png"), fullPage: true })
  await page.locator('[data-screen="campaign-charts"]').screenshot({ path: path.join(screenshotsDir, "campaign-performance-charts.png") })
  await page.locator('[data-screen="product-charts"]').screenshot({ path: path.join(screenshotsDir, "product-performance-charts.png") })

  await gotoAndSettle(page, "/research")
  await page.locator('[data-screen="recommendations"]').screenshot({ path: path.join(screenshotsDir, "ai-recommendations.png") })
  await page.locator('[data-screen="market-signals"]').screenshot({ path: path.join(screenshotsDir, "research-market-signals.png") })

  await gotoAndSettle(page, "/agents")
  await page.screenshot({ path: path.join(screenshotsDir, "agent-orchestration-run-timeline.png"), fullPage: true })

  await gotoAndSettle(page, "/reports")
  await page.screenshot({ path: path.join(screenshotsDir, "reports-page.png"), fullPage: true })
  await page.locator('[data-screen="report-preview"]').screenshot({ path: path.join(screenshotsDir, "executive-report-preview.png") })

  await page.close()
}

async function captureMobile(browser) {
  const context = await browser.newContext({ ...devices["iPhone 13"] })
  const page = await context.newPage()
  await gotoAndSettle(page, "/overview")
  await page.screenshot({ path: path.join(screenshotsDir, "mobile-overview.png"), fullPage: true })
  await context.close()
}

async function exportPdf(browser) {
  const page = await browser.newPage({ viewport: { width: 1400, height: 1100 } })
  const htmlPath = path.join(examplesDir, "obsidian_intelligence_report_sample.html")
  await page.goto(pathToFileURL(htmlPath).href, { waitUntil: "load" })
  await page.pdf({ path: path.join(examplesDir, "obsidian_intelligence_report_sample.pdf"), printBackground: true, format: "A4", margin: { top: "18mm", right: "14mm", bottom: "18mm", left: "14mm" } })
  await page.close()
}

const browser = await chromium.launch({ headless: true })
try {
  await ensureDirs()
  await captureDesktop(browser)
  await captureMobile(browser)
  await exportPdf(browser)
} finally {
  await browser.close()
}
