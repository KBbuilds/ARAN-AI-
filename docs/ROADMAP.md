# ARAN AI — Approved Architecture & Development Roadmap

## 1. System Architecture (Cloud Run Ready)

1. **Presentation Layer (`frontend/`)**: React + TypeScript + Vite + Leaflet interactive map, annotated video viewer, timeline scrubber, What-If Simulator, Dynamic Alternate Route comparison, GeoJSON/CSV downloads, and explainable AI reasoning cards.
2. **Application & Processing Layer (`backend/`)**: Python 3.12 + FastAPI handling ingestion, 4-tier NavIC verification, OpenCV + runtime-loaded CV detection, UTM Zone 44N (`EPSG:32644`) georeferencing, NetworkX/Shapely spatial analysis, rule-based validation gates, and the extensible multi-agent orchestrator.
3. **Persistent Production Database**: **Cloud SQL (PostgreSQL + PostGIS)** for jobs, georeferenced detections, agent audit logs, timeline snapshots, road segments, and facility status. *(Local dev uses SQLite when `APP_ENV=local`; Cloud Run never relies on ephemeral local disk.)*
4. **Persistent Object Storage**: **Google Cloud Storage (GCS)** for raw GeoTIFFs, UAV videos, keyframes, and annotated MP4s. *(Local dev uses gitignored `local_storage/`.)*

## 2. Mandatory Operating Modes

- **Live Monitoring Mode (`LIVE`)**: Live/near-real-time ingestion with verified GNSS/NavIC provenance and real-time alert triage.
- **Simulation Mode (`SIMULATED`)**: Interactive What-If Disaster Simulator and synthetic Chennai training scenarios, strictly watermarked and tagged `is_simulated = true`.
- **Historical Disaster Testing (`HISTORICAL`)**: Replays historical or benchmark disaster datasets with Ground Control Points (GCPs) to measure real positional accuracy (10 m target) and detection metrics.

## 3. Hybrid Intelligence Split

| Engine | Responsibility |
| :--- | :--- |
| **Computer Vision (OpenCV + Pretrained ONNX/Runtime Detector)** | Frame extraction, people/vehicle/building detection, hazard masks (water/smoke/debris), annotated MP4 generation. |
| **Deterministic Geospatial Engine (PyProj, Shapely, Rasterio, NetworkX)** | `EPSG:4326` <-> `EPSG:32644` (Chennai UTM 44N), pixel-to-coordinate mapping, 10 m MPE/RMSE evaluation, facility intersection, alternate routing. |
| **Rule-Based Validation & Scoring** | NMEA checksum & NavIC proof checks, Pydantic schema gates, `detection_id`/`facility_id` existence checks, deterministic priority fallback matrix. |
| **LLM Reasoning Layer (Gemini API)** | Disaster-specific scene synthesis and plain-English rescue explanations grounded in verified CV + GIS JSON outputs. |

## 4. Extensible Multi-Agent Pipeline

Built on a **Plugin Registry + Shared Blackboard** (`BaseAgent` with `requires`, `produces`, `supported_disasters`):

- **Extension Slot A**: e.g., `DisasterClassificationAgent` (optional auto-classifier)
- **Core Agent 1**: `ImageInterpreterAgent` -> **Validation Gate 1**
- **Core Agent 2**: `DamageAnalystAgent` -> **Validation Gate 2**
- **Core Agent 3**: `SpatialReasonerAgent` -> **Validation Gate 3**
- **Core Agent 4**: `PrioritisationPlannerAgent` -> **Validation Gate 4**
- **Extension Slot B**: e.g., `ResourcePlanningAgent` (fleet & unit allocator)

Every validation gate retries once on malformed output and falls back cleanly to deterministic rules (`reasoning_mode: "deterministic_fallback"`) if needed.

## 5. Disaster-Specific Workflows

- **Floods**: Water masks, rooftop entrapment, Adyar/Cooum/Buckingham Canal & DEM elevation context, boat corridors.
- **Cyclones**: Roof damage, fallen trees/poles blocking roads, Marina/Ennore/Royapuram coastal surge buffers.
- **Earthquakes**: Structural collapse/rubble footprints, narrow-lane USAR blockage, alluvial/coastal liquefaction risk.
- **Landslides**: Slope-failure scars, mud/rock runout lobes, uphill/downhill exclusion zones (critical for regional expansion).
- **Fires**: Flame/smoke segmentation, industrial/fuel proximity, wind-direction spread buffers, burn-unit routing.

## 6. Four-Tier NavIC Provenance Model

1. `VERIFIED_NAVIC`: Valid NMEA checksum + explicit `GI` Talker ID (`$GIGGA`/`$GIGSA`/`$GIGSV`) or Android `GnssStatus` `CONSTELLATION_IRNSS` `usedInFix = true`.
2. `MULTI_CONSTELLATION_GNSS`: Valid `$GN...` or mixed-constellation receiver output where NavIC cannot be isolated.
3. `BROWSER_FUSED_LOCATION`: Standard browser `navigator.geolocation` (OS-fused, constellation hidden).
4. `SIMULATED`: Synthetic telemetry or simulator coordinates. *(Invalid/unverified NMEA logs downgrade to `UNVERIFIED_TELEMETRY`.)*

## 7. Chennai Data Availability Summary

- **Publicly Available**: OpenStreetMap Chennai road network, Copernicus/SRTM 30 m DEM, rivers/coastline, Sentinel-1/2 (10 m) imagery.
- **Partially Public**: Hospital/fire-station/shelter locations (OSM + Greater Chennai Corporation lists), historical flood maps.
- **Requires Controlled Benchmarks or Clearly Labeled Simulation**: Live sub-metre commercial imagery, synchronized Chennai UAV videos with raw `$GI...` NavIC logs, and real-time hospital bed/roadblock telemetry.

## 8. Phased Implementation Plan

- **Phase 0 (Current)**: Python 3.12 setup, single-branch `main` Git repo, `.gitignore`, `.env.example`, project skeleton, and `< 10 MB` + secret guardrail checks.
- **Phase 1**: FastAPI + React/Leaflet skeleton, PostGIS/SQLite persistence + GCS/local storage abstraction, Chennai base map & facilities, and Live / Simulation / Historical mode switchers.
- **Phase 2**: 4-tier NavIC verifier, OpenCV + runtime-fetched detector, annotated MP4 renderer, UTM Zone 44N georeferencing, and 10 m GCP accuracy evaluator.
- **Phase 3**: Extensible `BaseAgent` registry, 4 core agents + extension test, Pydantic validation gates with deterministic fallback, and 5 disaster-specific workflows.
- **Phase 4**: Geospatial facility impact, Dynamic Alternate Route Intelligence, What-If Disaster Simulator, Disaster Intelligence Timeline, and GeoJSON/CSV exports.
- **Phase 5**: Full end-to-end verification (unit, accuracy, schema, integration tests) and Google Cloud Run + Cloud SQL + GCS + Secret Manager deployment.
