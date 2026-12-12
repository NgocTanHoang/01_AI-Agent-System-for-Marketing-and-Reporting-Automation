import { Moon, Sun } from "lucide-react"
import { useTheme } from "../hooks/useTheme"

export default function ThemeToggleButton({ className = "" }) {
  const { isDark, toggleTheme } = useTheme()

  return (
    <button
      type="button"
      onClick={toggleTheme}
      aria-label={isDark ? "Chuyển sang chế độ sáng" : "Chuyển sang chế độ tối"}
      title={isDark ? "Chuyển sang chế độ sáng" : "Chuyển sang chế độ tối"}
      className={`inline-flex items-center gap-1.5 rounded-lg border border-line bg-elevated px-2.5 py-1.5 text-xs font-medium text-ink-primary transition-colors hover:border-line-strong hover:bg-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent motion-reduce:transition-none ${className}`}
    >
      {isDark ? (
        <>
          <Sun className="h-3.5 w-3.5 text-tone-warning-text" />
          <span>Chế độ sáng</span>
        </>
      ) : (
        <>
          <Moon className="h-3.5 w-3.5 text-ink-secondary" />
          <span>Chế độ tối</span>
        </>
      )}
    </button>
  )
}
