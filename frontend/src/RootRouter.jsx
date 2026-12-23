import { Navigate, Route, Routes } from "react-router-dom"

import App from "./App.jsx"
import Layout from "./layout/Layout.jsx"
import Knowledge from "./pages/Knowledge.jsx"
import Overview from "./pages/Overview.jsx"
import Reports from "./pages/Reports.jsx"
import Settings from "./pages/Settings.jsx"

export default function RootRouter() {
  return (
    <Routes>
      <Route path="/" element={<Layout />}>
        <Route index element={<App />} />
        <Route path="overview" element={<Navigate to="/dashboard/overview" replace />} />
        <Route path="analytics" element={<Navigate to="/dashboard/overview" replace />} />
        <Route path="agents" element={<Navigate to="/" state={{ openDrawerTab: "agents" }} replace />} />
        <Route path="research" element={<Navigate to="/dashboard/overview" replace />} />
        <Route path="reports" element={<Navigate to="/dashboard/reports" replace />} />
        <Route path="knowledge" element={<Navigate to="/dashboard/knowledge" replace />} />
        <Route path="settings" element={<Navigate to="/dashboard/settings" replace />} />
        <Route path="dashboard">
          <Route index element={<Navigate to="/dashboard/overview" replace />} />
          <Route path="overview" element={<Overview />} />
          <Route path="analytics" element={<Navigate to="/dashboard/overview" replace />} />
          <Route path="agents" element={<Navigate to="/" state={{ openDrawerTab: "agents" }} replace />} />
          <Route path="research" element={<Navigate to="/dashboard/overview" replace />} />
          <Route path="reports" element={<Reports />} />
          <Route path="knowledge" element={<Knowledge />} />
          <Route path="settings" element={<Settings />} />
        </Route>
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
