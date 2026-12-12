export default function ResizeHandle({
  side,
  value,
  min,
  max,
  isDragging,
  onPointerDown,
  onDoubleClick,
  onStep,
  onReset,
}) {
  const handleKeyDown = (event) => {
    if (event.key === "ArrowLeft") {
      event.preventDefault()
      onStep?.(side === "left" ? -16 : 16)
    } else if (event.key === "ArrowRight") {
      event.preventDefault()
      onStep?.(side === "left" ? 16 : -16)
    } else if (event.key === "Home") {
      event.preventDefault()
      onReset?.()
    }
  }

  return (
    <div
      role="separator"
      aria-orientation="vertical"
      aria-label={side === "left" ? "Điều chỉnh độ rộng sidebar trái" : "Điều chỉnh độ rộng panel phải"}
      aria-valuenow={value}
      aria-valuemin={min}
      aria-valuemax={max}
      tabIndex={0}
      onPointerDown={onPointerDown}
      onDoubleClick={onDoubleClick}
      onKeyDown={handleKeyDown}
      title="Kéo để thay đổi kích thước (Nhấp đúp để đặt lại mặc định)"
      className={`group relative hidden w-1 shrink-0 cursor-col-resize select-none lg:flex items-center justify-center focus-visible:outline-none ${
        isDragging ? "bg-accent/25" : "bg-transparent hover:bg-accent/15"
      } transition-colors motion-reduce:transition-none`}
    >
      <div
        className={`h-full w-px transition-colors motion-reduce:transition-none ${
          isDragging ? "bg-accent" : "bg-line group-hover:bg-accent group-focus-visible:bg-accent"
        }`}
      />
    </div>
  )
}
