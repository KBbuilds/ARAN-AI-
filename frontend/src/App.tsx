import { useCallback, useEffect, useMemo, useState } from "react";
import { ChennaiMap } from "./components/ChennaiMap";
import { PositioningPanel } from "./components/PositioningPanel";
import { apiUrl } from "./lib/api";
import type {
  DisasterType,
  HealthResponse,
  ModeDatasetResponse,
  ModeStateResponse,
  OperatingMode,
  PositioningRecordResponse,
  SystemOverviewResponse,
} from "./types";

const MODE_OPTIONS: Array<{ mode: OperatingMode; label: string; hint: string }> = [
  { mode: "LIVE", label: "Live Monitoring", hint: "Verified live feeds only" },
  { mode: "SIMULATION", label: "Simulation Mode", hint: "Clearly labeled drills" },
  { mode: "HISTORICAL", label: "Historical Testing", hint: "Past disaster benchmarks" },
];

const DISASTER_OPTIONS: Array<{ value: DisasterType | "all"; label: string }> = [
  { value: "all", label: "All Disasters" },
  { value: "flood", label: "Flood" },
  { value: "cyclone", label: "Cyclone" },
  { value: "earthquake", label: "Earthquake" },
  { value: "landslide", label: "Landslide" },
  { value: "fire", label: "Fire" },
];

export function App() {
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [modeState, setModeState] = useState<ModeStateResponse | null>(null);
  const [overview, setOverview] = useState<SystemOverviewResponse | null>(null);
  const [dataset, setDataset] = useState<ModeDatasetResponse | null>(null);
  const [positioningRecords, setPositioningRecords] = useState<
    PositioningRecordResponse[]
  >([]);
  const [disasterFilter, setDisasterFilter] = useState<DisasterType | "all">("all");
  const [selectedRecordId, setSelectedRecordId] = useState<string | null>(null);
  const [switchingMode, setSwitchingMode] = useState(false);
  const [modeError, setModeError] = useState<string | null>(null);

  const loadHealthAndOverview = useCallback(async () => {
    try {
      const [healthRes, modeRes, overviewRes] = await Promise.all([
        fetch(apiUrl("/api/health")),
        fetch(apiUrl("/api/mode")),
        fetch(apiUrl("/api/system/overview")),
      ]);
      if (!healthRes.ok || !modeRes.ok || !overviewRes.ok) {
        throw new Error("Backend API returned an error response.");
      }
      setHealth(await healthRes.json());
      setModeState(await modeRes.json());
      setOverview(await overviewRes.json());
      setHealthError(null);
    } catch (err) {
      setHealthError(err instanceof Error ? err.message : "Backend unreachable");
    }
  }, []);

  const loadMapData = useCallback(
    async (mode: OperatingMode, filter: DisasterType | "all") => {
      const params = new URLSearchParams({ mode });
      if (filter !== "all") params.set("disaster", filter);
      const [mapRes, posRes] = await Promise.all([
        fetch(apiUrl(`/api/map/data?${params.toString()}`)),
        fetch(apiUrl(`/api/positioning/records?mode=${mode}`)),
      ]);
      if (mapRes.ok) {
        const data: ModeDatasetResponse = await mapRes.json();
        setDataset(data);
        setSelectedRecordId(null);
      }
      if (posRes.ok) {
        setPositioningRecords(await posRes.json());
      }
    },
    []
  );

  useEffect(() => {
    void loadHealthAndOverview();
  }, [loadHealthAndOverview]);

  useEffect(() => {
    if (modeState?.active_mode) {
      void loadMapData(modeState.active_mode, disasterFilter);
    }
  }, [modeState?.active_mode, disasterFilter, loadMapData]);

  const handleModeChange = async (nextMode: OperatingMode) => {
    setSwitchingMode(true);
    setModeError(null);
    try {
      const res = await fetch(apiUrl("/api/mode"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode: nextMode,
          reason: `Switched via dashboard to ${nextMode}`,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "Unable to persist mode switch.");
      }
      const updated: ModeStateResponse = await res.json();
      setModeState(updated);
      await loadHealthAndOverview();
    } catch (err) {
      setModeError(err instanceof Error ? err.message : "Mode switch failed.");
    } finally {
      setSwitchingMode(false);
    }
  };

  const activeWorkflow = useMemo(() => {
    if (!overview) return null;
    if (disasterFilter === "all") return overview.workflows[0] ?? null;
    return (
      overview.workflows.find((w) => w.disaster_type === disasterFilter) ?? null
    );
  }, [overview, disasterFilter]);

  const activeMode = modeState?.active_mode ?? "SIMULATION";

  return (
    <div className="app-layout">
      <header className="top-bar">
        <div className="brand-block">
          <div className="brand-badge">ARAN AI</div>
          <div>
            <h1>Multi-Disaster Intelligence &amp; Emergency Response</h1>
            <p>Chennai, Tamil Nadu &bull; NavIC-Aware &bull; Phase 1 Foundation</p>
          </div>
        </div>

        <div className="mode-switcher" role="group" aria-label="Operating Mode">
          {MODE_OPTIONS.map((opt) => (
            <button
              key={opt.mode}
              type="button"
              disabled={switchingMode}
              className={`mode-btn ${activeMode === opt.mode ? `active mode-${opt.mode.toLowerCase()}` : ""}`}
              onClick={() => void handleModeChange(opt.mode)}
              title={opt.hint}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <div className="health-box">
          <div
            className={`health-pill ${health?.status === "ok" && !healthError ? "ok" : "err"}`}
          >
            <span className="pulse-dot" />
            {healthError
              ? "Backend Offline"
              : health
                ? `API ${health.status.toUpperCase()} | DB ${health.capabilities.database}`
                : "Checking API..."}
          </div>
          <button
            type="button"
            className="refresh-btn"
            onClick={() => void loadHealthAndOverview()}
          >
            Refresh Health
          </button>
        </div>
      </header>

      <div className={`mode-banner banner-${activeMode.toLowerCase()}`}>
        <strong>{modeState?.banner_title ?? "LOADING MODE..."}</strong>
        <span>{modeState?.banner_detail ?? ""}</span>
      </div>

      {(modeError || (health?.warnings && health.warnings.length > 0)) && (
        <div className="runtime-warning-bar" role="status">
          {modeError && <div>{modeError}</div>}
          {health?.warnings?.map((warn) => (
            <div key={warn}>{warn}</div>
          ))}
        </div>
      )}

      <main className="workspace-grid">
        <aside className="sidebar">
          <section className="panel">
            <h2>Disaster Workflow Filter</h2>
            <div className="filter-pills">
              {DISASTER_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={`pill-btn ${disasterFilter === opt.value ? "selected" : ""}`}
                  onClick={() => setDisasterFilter(opt.value)}
                >
                  {opt.label}
                </button>
              ))}
            </div>
            {activeWorkflow && (
              <div className="workflow-card">
                <div className="card-kicker">{activeWorkflow.label}</div>
                <p className="muted">{activeWorkflow.response_focus}</p>
                <div className="tag-list">
                  {activeWorkflow.primary_evidence.map((ev) => (
                    <span key={ev} className="tag">
                      {ev}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </section>

          <section className="panel">
            <div className="panel-header">
              <h2>Active Map Records ({dataset?.record_count ?? 0})</h2>
              <span className={`source-chip chip-${activeMode.toLowerCase()}`}>
                {activeMode}
              </span>
            </div>

            {dataset?.empty_state_message && (
              <div className="empty-notice">{dataset.empty_state_message}</div>
            )}

            <div className="record-list">
              {dataset?.records.map((rec) => (
                <button
                  key={rec.id}
                  type="button"
                  className={`record-card ${selectedRecordId === rec.id ? "selected" : ""}`}
                  onClick={() => setSelectedRecordId(rec.id)}
                >
                  <div className="record-top">
                    <span className={`source-chip chip-${rec.data_source_type.toLowerCase()}`}>
                      {rec.is_simulated ? "SIMULATED" : rec.data_source_type}
                    </span>
                    <span className="tier-label">{rec.positioning_tier}</span>
                  </div>
                  <div className="record-title">{rec.title}</div>
                  <div className="record-desc">{rec.description}</div>
                </button>
              ))}
            </div>
          </section>

          <PositioningPanel
            activeMode={activeMode}
            records={positioningRecords}
            onRecordAdded={(rec) =>
              setPositioningRecords((prev) => [rec, ...prev])
            }
          />

          <section className="panel">
            <h2>Honest Subsystem Readiness</h2>
            {health && (
              <ul className="status-list">
                <li>
                  <span>Backend API &amp; Persistence</span>
                  <strong className="status-ready">Operational</strong>
                </li>
                <li>
                  <span>Mode Isolation (Live / Sim / Hist)</span>
                  <strong className="status-ready">Operational</strong>
                </li>
                <li>
                  <span>NavIC / GNSS &amp; UTM 44N Verifier</span>
                  <strong className="status-ready">Operational</strong>
                </li>
                <li>
                  <span>CV Detection &amp; Video Annotation</span>
                  <strong className="status-pending">Pending Phase 2B</strong>
                </li>
                <li>
                  <span>4-Agent Pipeline &amp; Extensions</span>
                  <strong className="status-pending">Scaffolded (Phase 3)</strong>
                </li>
                <li>
                  <span>Simulator, Routing &amp; Timeline</span>
                  <strong className="status-pending">Pending Phase 4</strong>
                </li>
              </ul>
            )}

            {overview && (
              <div className="agent-slots">
                <h3>Extensible Agent Registry</h3>
                {overview.agents.map((agent) => (
                  <div key={agent.agent_id} className="agent-row">
                    <span className="agent-order">#{agent.order}</span>
                    <div>
                      <div className="agent-name">{agent.role}</div>
                      <div className="agent-meta">
                        {agent.slot_type === "core" ? "Core Agent" : "Plugin Slot"} &bull;{" "}
                        {agent.status}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        </aside>

        <section className="map-column">
          <ChennaiMap
            center={dataset?.map_center ?? { lat: 13.0827, lon: 80.2707, zoom: 12 }}
            mode={activeMode}
            records={dataset?.records ?? []}
            positioningRecords={positioningRecords}
            selectedRecordId={selectedRecordId}
            onSelectRecord={setSelectedRecordId}
          />
        </section>
      </main>
    </div>
  );
}

export default App;
