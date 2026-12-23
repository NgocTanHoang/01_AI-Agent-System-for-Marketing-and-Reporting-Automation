import { useCallback, useEffect, useMemo, useState } from "react"

const STORAGE_KEY = "aimi_workspace_layout_v2"

export const LEFT_MIN_WIDTH = 220
export const LEFT_MAX_WIDTH = 380
export const LEFT_DEFAULT_WIDTH = 260

export const RIGHT_MIN_WIDTH = 260
export const RIGHT_MAX_WIDTH = 480
export const RIGHT_DEFAULT_WIDTH = 340

export const CENTER_MIN_WIDTH = 420

function clamp(value, min, max) {
  return Math.min(Math.max(value, min), max)
}

function getViewportWidth() {
  return typeof window !== "undefined" ? window.innerWidth : 1440
}

function readStoredLayout() {
  const vw = getViewportWidth()
  const isCompactViewport = vw < 1280
  const defaults = {
    leftWidth: isCompactViewport ? 236 : LEFT_DEFAULT_WIDTH,
    rightWidth: isCompactViewport ? 310 : RIGHT_DEFAULT_WIDTH,
    isLeftOpen: vw >= 1024,
    isRightOpen: false,
  }
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return defaults
    const parsed = JSON.parse(raw)
    return {
      leftWidth: clamp(Number(parsed.leftWidth) || defaults.leftWidth, LEFT_MIN_WIDTH, LEFT_MAX_WIDTH),
      rightWidth: clamp(Number(parsed.rightWidth) || defaults.rightWidth, RIGHT_MIN_WIDTH, RIGHT_MAX_WIDTH),
      isLeftOpen: typeof parsed.isLeftOpen === "boolean" ? parsed.isLeftOpen : defaults.isLeftOpen,
      isRightOpen: typeof parsed.isRightOpen === "boolean" ? parsed.isRightOpen : defaults.isRightOpen,
    }
  } catch {
    return defaults
  }
}

export function useResizablePanels() {
  const [layout, setLayout] = useState(readStoredLayout)
  const [draggingSide, setDraggingSide] = useState(null)
  const [viewportWidth, setViewportWidth] = useState(getViewportWidth)

  useEffect(() => {
    const handleResize = () => {
      setViewportWidth(window.innerWidth)
    }
    window.addEventListener("resize", handleResize)
    return () => window.removeEventListener("resize", handleResize)
  }, [])

  useEffect(() => {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify(layout))
    } catch {
      // Ignore storage access errors
    }
  }, [layout])

  // Dynamically clamp widths so sidebars + handles + center minimum never exceed viewportWidth
  const { effectiveLeftWidth, effectiveRightWidth } = useMemo(() => {
    const handleOverhead = (layout.isLeftOpen ? 4 : 0) + (layout.isRightOpen ? 4 : 0)
    const availableForSidebars = Math.max(0, viewportWidth - CENTER_MIN_WIDTH - handleOverhead)

    let leftW = layout.isLeftOpen ? layout.leftWidth : 0
    let rightW = layout.isRightOpen ? layout.rightWidth : 0

    if (leftW + rightW > availableForSidebars) {
      if (layout.isLeftOpen && layout.isRightOpen) {
        const half = Math.floor(availableForSidebars / 2)
        leftW = clamp(Math.min(leftW, half), LEFT_MIN_WIDTH, Math.max(LEFT_MIN_WIDTH, availableForSidebars - RIGHT_MIN_WIDTH))
        rightW = clamp(availableForSidebars - leftW, RIGHT_MIN_WIDTH, RIGHT_MAX_WIDTH)
        if (leftW + rightW > availableForSidebars) {
          leftW = Math.max(200, Math.floor(availableForSidebars * 0.45))
          rightW = Math.max(220, availableForSidebars - leftW)
        }
      } else if (layout.isLeftOpen) {
        leftW = clamp(leftW, LEFT_MIN_WIDTH, Math.max(LEFT_MIN_WIDTH, availableForSidebars))
      } else if (layout.isRightOpen) {
        rightW = clamp(rightW, RIGHT_MIN_WIDTH, Math.max(RIGHT_MIN_WIDTH, availableForSidebars))
      }
    }

    return {
      effectiveLeftWidth: layout.isLeftOpen ? leftW : layout.leftWidth,
      effectiveRightWidth: layout.isRightOpen ? rightW : layout.rightWidth,
    }
  }, [layout, viewportWidth])

  const setLeftWidth = useCallback(
    (nextWidth) => {
      setLayout((prev) => {
        const rightReserved = prev.isRightOpen ? effectiveRightWidth + 4 : 0
        const handleReserved = 4
        const dynamicMax = Math.max(
          LEFT_MIN_WIDTH,
          Math.min(LEFT_MAX_WIDTH, viewportWidth - rightReserved - handleReserved - CENTER_MIN_WIDTH),
        )
        return {
          ...prev,
          leftWidth: clamp(Math.round(nextWidth), LEFT_MIN_WIDTH, dynamicMax),
        }
      })
    },
    [viewportWidth, effectiveRightWidth],
  )

  const setRightWidth = useCallback(
    (nextWidth) => {
      setLayout((prev) => {
        const leftReserved = prev.isLeftOpen ? effectiveLeftWidth + 4 : 0
        const handleReserved = 4
        const dynamicMax = Math.max(
          RIGHT_MIN_WIDTH,
          Math.min(RIGHT_MAX_WIDTH, viewportWidth - leftReserved - handleReserved - CENTER_MIN_WIDTH),
        )
        return {
          ...prev,
          rightWidth: clamp(Math.round(nextWidth), RIGHT_MIN_WIDTH, dynamicMax),
        }
      })
    },
    [viewportWidth, effectiveLeftWidth],
  )

  const toggleLeft = useCallback(() => {
    setLayout((prev) => ({ ...prev, isLeftOpen: !prev.isLeftOpen }))
  }, [])

  const toggleRight = useCallback(() => {
    setLayout((prev) => ({ ...prev, isRightOpen: !prev.isRightOpen }))
  }, [])

  const openRight = useCallback(() => {
    setLayout((prev) => (prev.isRightOpen ? prev : { ...prev, isRightOpen: true }))
  }, [])

  const closeRight = useCallback(() => {
    setLayout((prev) => (prev.isRightOpen ? { ...prev, isRightOpen: false } : prev))
  }, [])

  const resetLeftWidth = useCallback(() => {
    setLeftWidth(LEFT_DEFAULT_WIDTH)
  }, [setLeftWidth])

  const resetRightWidth = useCallback(() => {
    setRightWidth(RIGHT_DEFAULT_WIDTH)
  }, [setRightWidth])

  const startResize = useCallback(
    (side) => (event) => {
      if (event.button !== 0) return
      event.preventDefault()

      const startX = event.clientX
      const initialWidth = side === "left" ? effectiveLeftWidth : effectiveRightWidth
      setDraggingSide(side)
      document.body.style.cursor = "col-resize"
      document.body.style.userSelect = "none"

      const handlePointerMove = (moveEvent) => {
        const delta = moveEvent.clientX - startX
        if (side === "left") {
          setLeftWidth(initialWidth + delta)
        } else {
          setRightWidth(initialWidth - delta)
        }
      }

      const handlePointerUp = () => {
        setDraggingSide(null)
        document.body.style.cursor = ""
        document.body.style.userSelect = ""
        window.removeEventListener("pointermove", handlePointerMove)
        window.removeEventListener("pointerup", handlePointerUp)
      }

      window.addEventListener("pointermove", handlePointerMove)
      window.addEventListener("pointerup", handlePointerUp)
    },
    [effectiveLeftWidth, effectiveRightWidth, setLeftWidth, setRightWidth],
  )

  return {
    leftWidth: effectiveLeftWidth,
    rightWidth: effectiveRightWidth,
    isLeftOpen: layout.isLeftOpen,
    isRightOpen: layout.isRightOpen,
    draggingSide,
    setLeftWidth,
    setRightWidth,
    toggleLeft,
    toggleRight,
    openRight,
    closeRight,
    resetLeftWidth,
    resetRightWidth,
    startResize,
  }
}
