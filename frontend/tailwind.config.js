/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--rgb-canvas) / <alpha-value>)",
        surface: "rgb(var(--rgb-surface) / <alpha-value>)",
        elevated: "rgb(var(--rgb-elevated) / <alpha-value>)",
        subtle: "rgb(var(--rgb-subtle) / <alpha-value>)",
        ink: {
          primary: "rgb(var(--rgb-text-primary) / <alpha-value>)",
          secondary: "rgb(var(--rgb-text-secondary) / <alpha-value>)",
          muted: "rgb(var(--rgb-text-muted) / <alpha-value>)",
        },
        line: {
          DEFAULT: "rgb(var(--rgb-border) / <alpha-value>)",
          strong: "rgb(var(--rgb-border-strong) / <alpha-value>)",
        },
        accent: {
          DEFAULT: "rgb(var(--rgb-accent) / <alpha-value>)",
          hover: "rgb(var(--rgb-accent-hover) / <alpha-value>)",
          soft: "rgb(var(--rgb-accent-soft) / <alpha-value>)",
          text: "rgb(var(--rgb-accent-text) / <alpha-value>)",
        },
        tone: {
          success: "rgb(var(--rgb-success) / <alpha-value>)",
          "success-text": "rgb(var(--rgb-success-text) / <alpha-value>)",
          "success-soft": "rgb(var(--rgb-success-soft) / <alpha-value>)",
          warning: "rgb(var(--rgb-warning) / <alpha-value>)",
          "warning-text": "rgb(var(--rgb-warning-text) / <alpha-value>)",
          "warning-soft": "rgb(var(--rgb-warning-soft) / <alpha-value>)",
          danger: "rgb(var(--rgb-danger) / <alpha-value>)",
          "danger-text": "rgb(var(--rgb-danger-text) / <alpha-value>)",
          "danger-soft": "rgb(var(--rgb-danger-soft) / <alpha-value>)",
        },
      },
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        headline: ["Inter", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["JetBrains Mono", "SFMono-Regular", "Consolas", "Liberation Mono", "Menlo", "monospace"],
      },
    },
  },
  plugins: [],
}
