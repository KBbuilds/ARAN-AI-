export type OperatingMode = "LIVE" | "SIMULATION" | "HISTORICAL";

export type DisasterType =
  | "flood"
  | "cyclone"
  | "earthquake"
  | "landslide"
  | "fire";

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  version: string;
  app_env: string;
  deployment_platform?: string;
  storage_backend: string;
  persistence_mode?: string;
  active_mode: OperatingMode;
  python_version: string;
  timestamp_utc: string;
  warnings?: string[];
  capabilities: {
    backend_api: string;
    database: "connected" | "unconfigured" | "error" | string;
    mode_selector: string;
    cv_detection: string;
    navic_verifier: string;
    ai_agents: string;
    what_if_simulator: string;
    alternate_routing: string;
  };
}

export interface ModeStateResponse {
  active_mode: OperatingMode;
  is_simulated_mode: boolean;
  banner_title: string;
  banner_detail: string;
  updated_at_utc: string;
}

export interface AgentSlotInfo {
  agent_id: string;
  role: string;
  order: number;
  slot_type: "core" | "extension_ready";
  requires: string[];
  produces: string;
  status: string;
  description: string;
}

export interface WorkflowProfileSummary {
  disaster_type: DisasterType;
  label: string;
  primary_evidence: string[];
  gis_layers: string[];
  response_focus: string;
}

export interface SystemOverviewResponse {
  agents: AgentSlotInfo[];
  workflows: WorkflowProfileSummary[];
  positioning_tiers: Array<{
    tier: string;
    label: string;
    rule: string;
  }>;
}

export interface MapFeatureRecord {
  id: string;
  title: string;
  category: string;
  disaster_type: DisasterType;
  lat: number;
  lon: number;
  data_source_type: "LIVE" | "SIMULATED" | "HISTORICAL";
  is_simulated: boolean;
  positioning_tier: string;
  severity: "info" | "low" | "moderate" | "high";
  description: string;
  source_note: string;
}

export interface ModeDatasetResponse {
  mode: OperatingMode;
  disaster_filter: DisasterType | null;
  map_center: {
    lat: number;
    lon: number;
    zoom: number;
  };
  record_count: number;
  empty_state_message: string | null;
  records: MapFeatureRecord[];
}

export type PositioningTier =
  | "VERIFIED_NAVIC"
  | "MULTI_CONSTELLATION_GNSS"
  | "BROWSER_FUSED_LOCATION"
  | "SIMULATED"
  | "UNVERIFIED_GNSS"
  | "UNVERIFIED_TELEMETRY";

export interface PositioningRecordResponse {
  id: string | null;
  label: string;
  source_type: string;
  operating_mode: OperatingMode;
  is_simulated: boolean;
  validation_status: string;
  positioning_tier: PositioningTier;
  navic_verified: boolean;
  latitude: number | null;
  longitude: number | null;
  utm_easting_m: number | null;
  utm_northing_m: number | null;
  utm_crs: string | null;
  in_chennai_bounds: boolean | null;
  altitude_m: number | null;
  timestamp_utc: string | null;
  reported_accuracy_m: number | null;
  hdop?: number | null;
  constellations_detected: string[];
  provenance_reason: string;
  accuracy_note: string;
  created_at_utc?: string | null;
  nmea_details?: {
    total_lines: number;
    valid_fix_count: number;
    valid_gsv_count: number;
    invalid_line_count: number;
    gsv_navic_satellites: number;
  } | null;
}
