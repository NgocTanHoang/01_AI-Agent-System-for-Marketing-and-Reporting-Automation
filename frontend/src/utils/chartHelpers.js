function localizeChartLabel(label, fallbackMap) {
  const raw = String(label ?? "").trim()
  return fallbackMap[raw.toLowerCase()] || raw
}

const TITLE_MAP = {
  "channel performance": "Hiệu quả kênh",
  "channel performance (all channels)": "Hiệu quả kênh (Toàn bộ kênh)",
}

const DATASET_LABEL_MAP = {
  roi: "ROI (Proxy)",
  conversions: "Chuyển đổi",
  revenue: "Doanh thu",
  units: "Số lượng bán",
}

function isAverageMetricDataset(label) {
  return /(?:roi|roas|rate|ratio|score|tỷ lệ|điểm)/i.test(String(label || ""))
}

export function normalizeRadarChartData(chart) {
  if (!chart || chart.chart_type !== "radar") return chart

  const localizedTitle = localizeChartLabel(chart.title, TITLE_MAP)
  const rawLabels = Array.isArray(chart.labels) ? chart.labels : []
  const rawDatasets = Array.isArray(chart.datasets) ? chart.datasets : []

  const uniqueLabels = []
  const indexGroups = new Map()
  rawLabels.forEach((lbl, idx) => {
    const key = String(lbl ?? "").trim()
    if (!key) return
    if (!indexGroups.has(key)) {
      indexGroups.set(key, [])
      uniqueLabels.push(key)
    }
    indexGroups.get(key).push(idx)
  })

  const aggregatedDatasets = rawDatasets.map((ds) => {
    const dsLabel = localizeChartLabel(ds?.label, DATASET_LABEL_MAP)
    const useAvg = isAverageMetricDataset(dsLabel)
    const rawData = Array.isArray(ds?.data) ? ds.data : []

    const nextData = uniqueLabels.map((lbl) => {
      const indices = indexGroups.get(lbl) || []
      const nums = indices
        .map((i) => Number(rawData[i]))
        .filter((n) => Number.isFinite(n))
      if (!nums.length) return 0
      const total = nums.reduce((acc, n) => acc + n, 0)
      return useAvg ? Number((total / nums.length).toFixed(2)) : total
    })

    return {
      ...ds,
      label: dsLabel,
      data: nextData,
    }
  })

  return {
    ...chart,
    title: localizedTitle,
    labels: uniqueLabels,
    datasets: aggregatedDatasets,
  }
}

export function prepareBarChartSlice(chart, viewMode = "top12") {
  if (!chart || chart.chart_type !== "bar") return { chart, isHorizontal: false, totalCount: chart?.labels?.length || 0 }
  const rawLabels = Array.isArray(chart.labels) ? chart.labels : []
  const rawDatasets = Array.isArray(chart.datasets) ? chart.datasets : []
  const totalCount = rawLabels.length
  if (totalCount <= 12) {
    return { chart, isHorizontal: false, totalCount }
  }

  const primaryData = Array.isArray(rawDatasets[0]?.data) ? rawDatasets[0].data : []
  const indexed = rawLabels.map((label, idx) => ({
    label,
    idx,
    val: Number(primaryData[idx] ?? 0),
  }))

  if (viewMode === "bottom12") {
    indexed.sort((a, b) => a.val - b.val)
  } else {
    indexed.sort((a, b) => b.val - a.val)
  }

  const sliced = viewMode === "all" ? indexed : indexed.slice(0, 12)
  const nextLabels = sliced.map((item) => item.label)
  const nextDatasets = rawDatasets.map((ds) => ({
    ...ds,
    data: sliced.map((item) => ds.data?.[item.idx]),
  }))

  return {
    chart: {
      ...chart,
      labels: nextLabels,
      datasets: nextDatasets,
    },
    isHorizontal: true,
    totalCount,
  }
}

function computeMedian(values) {
  if (!values.length) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const mid = Math.floor(sorted.length / 2)
  return sorted.length % 2 === 0 ? (sorted[mid - 1] + sorted[mid]) / 2 : sorted[mid]
}

export function buildQuadrantScatterData(chart) {
  if (!chart || chart.chart_type !== "scatter") return null
  const rawPoints = Array.isArray(chart.datasets?.[0]?.data) ? chart.datasets[0].data : []
  const points = rawPoints
    .filter((pt) => pt && Number.isFinite(Number(pt.x)) && Number.isFinite(Number(pt.y)))
    .map((pt, idx) => ({
      x: Number(pt.x),
      y: Number(pt.y),
      label: String(pt.label || chart.labels?.[idx] || `SKU ${idx + 1}`),
    }))

  const medX = computeMedian(points.map((p) => p.x))
  const medY = computeMedian(points.map((p) => p.y))

  const groups = [
    { key: "star", label: "Chủ lực", color: "#10b981", points: [] },
    { key: "potential", label: "Tiềm năng", color: "#3b82f6", points: [] },
    { key: "volume", label: "Khối lượng cao", color: "#f59e0b", points: [] },
    { key: "improve", label: "Cần cải thiện", color: "#ef4444", points: [] },
  ]

  for (const pt of points) {
    if (pt.x >= medX && pt.y >= medY) groups[0].points.push(pt)
    else if (pt.x < medX && pt.y >= medY) groups[1].points.push(pt)
    else if (pt.x >= medX && pt.y < medY) groups[2].points.push(pt)
    else groups[3].points.push(pt)
  }

  return {
    labels: chart.labels || points.map((p) => p.label),
    datasets: groups.map((g) => ({
      label: g.label,
      data: g.points,
      backgroundColor: g.color,
      borderColor: "#ffffff",
      borderWidth: 1.5,
      pointHoverBorderWidth: 2,
    })),
    medians: { x: medX, y: medY },
    pointCount: points.length,
  }
}
