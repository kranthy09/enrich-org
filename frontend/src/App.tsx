import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, NavLink, Route, Routes, useParams } from "react-router-dom";
import { ThemeToggle } from "./components/ThemeToggle";
import { HealthView } from "./views/HealthView";
import { LogsView } from "./views/LogsView";
import { MetricsView } from "./views/MetricsView";
import { RunDetailView } from "./views/RunDetailView";
import { RunsView } from "./views/RunsView";

const queryClient = new QueryClient();

const navLinkStyle = ({ isActive }: { isActive: boolean }) => ({
  padding: "6px 10px",
  borderRadius: 6,
  fontSize: 14,
  textDecoration: "none",
  color: isActive ? "var(--text-primary)" : "var(--text-secondary)",
  background: isActive ? "var(--surface-1)" : "transparent",
  fontWeight: isActive ? 600 : 400,
});

function RunTabs() {
  const { runId } = useParams();
  if (!runId) return null;
  return (
    <div style={{ display: "flex", gap: 4, marginBottom: 16 }}>
      <NavLink to={`/runs/${runId}`} end style={navLinkStyle}>
        Detail
      </NavLink>
      <NavLink to={`/runs/${runId}/metrics`} style={navLinkStyle}>
        Metrics
      </NavLink>
      <NavLink to={`/runs/${runId}/logs`} style={navLinkStyle}>
        Logs
      </NavLink>
    </div>
  );
}

function Shell() {
  return (
    <div style={{ maxWidth: 1040, margin: "0 auto", padding: "20px 24px 60px" }}>
      <header
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          marginBottom: 24,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          <span style={{ fontWeight: 700, fontSize: 16 }}>Orbital Control Room</span>
          <nav style={{ display: "flex", gap: 4 }}>
            <NavLink to="/" end style={navLinkStyle}>
              Runs
            </NavLink>
            <NavLink to="/health" style={navLinkStyle}>
              Health
            </NavLink>
          </nav>
        </div>
        <ThemeToggle />
      </header>

      <Routes>
        <Route path="/" element={<RunsView />} />
        <Route path="/health" element={<HealthView />} />
        <Route
          path="/runs/:runId"
          element={
            <>
              <RunTabs />
              <RunDetailView />
            </>
          }
        />
        <Route
          path="/runs/:runId/metrics"
          element={
            <>
              <RunTabs />
              <MetricsView />
            </>
          }
        />
        <Route
          path="/runs/:runId/logs"
          element={
            <>
              <RunTabs />
              <LogsView />
            </>
          }
        />
      </Routes>
    </div>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Shell />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
