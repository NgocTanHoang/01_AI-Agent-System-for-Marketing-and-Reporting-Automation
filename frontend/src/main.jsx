import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { BrowserRouter } from "react-router-dom"

import "./index.css"
import { ThemeProvider } from "./context/ThemeContext.jsx"
import RootRouter from "./RootRouter.jsx"

createRoot(document.getElementById("root")).render(
  <StrictMode>
    <BrowserRouter>
      <ThemeProvider>
        <RootRouter />
      </ThemeProvider>
    </BrowserRouter>
  </StrictMode>,
)
