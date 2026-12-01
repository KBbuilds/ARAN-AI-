# ARAN AI

**AI-powered Multi-Disaster Intelligence and Emergency Response System**

- **Primary Focus**: Chennai, Tamil Nadu, India (designed to expand to other regions and disaster types)
- **Disaster Coverage**: Floods, Cyclones, Earthquakes, Landslides, and Fires
- **Target Deployment**: Google Cloud Run (with Cloud SQL PostGIS + Google Cloud Storage)

## Mandatory Operating Modes

1. **Live Monitoring Mode (`LIVE`)**: Processes uploaded or streamed imagery, UAV video, and verified telemetry with strict data-source and NavIC provenance labeling.
2. **Simulation Mode (`SIMULATED`)**: Runs the **What-If Disaster Simulator** and synthetic Chennai emergency scenarios. Every simulated record, map overlay, video watermark, and export is explicitly labeled `SIMULATED`.
3. **Historical Disaster Testing (`HISTORICAL`)**: Replays and benchmarks past disaster datasets (such as public flood/disaster imagery with Ground Control Points) to evaluate detection quality, routing, and the **10-metre mean positional error** target without mislabeling historical benchmarks as live feeds.

## Core Capabilities

- **Hybrid Intelligence**: Combines deterministic computer vision (OpenCV + runtime-fetched detectors), deterministic geospatial math (`UTM Zone 44N / EPSG:32644`, routing, buffering), rule-based validation/fallback scoring, and extensible LLM-powered reasoning.
- **Extensible Multi-Agent Pipeline**: Registry-based orchestrator starting with 4 core agents (*Image Interpreter*, *Damage Analyst*, *Spatial Reasoner*, *Prioritisation & Resource Planner*) and pluggable extension slots (e.g., *Disaster Classification*, *Resource Planning*).
- **Strict 4-Tier NavIC Provenance**: Distinguishes `VERIFIED_NAVIC`, `MULTI_CONSTELLATION_GNSS`, `BROWSER_FUSED_LOCATION`, and `SIMULATED` (and rejects/downgrades unverified NMEA logs).
- **Three Signature Features**:
  1. What-If Disaster Simulator
  2. Dynamic Alternate Route Intelligence
  3. Disaster Intelligence Timeline
- **Standard Outputs**: Annotated MP4 video, interactive Chennai map, explainable rescue priorities, and RFC 7946 **GeoJSON** + **CSV** exports.

## Repository Rules

- **Single Branch Only**: All development happens on `main`.
- **Size Strictly Below 10 MB**: Never commit datasets, videos, GeoTIFFs, `.venv/`, `node_modules/`, or ML model weights.
- **No Secrets**: Copy `.env.example` to `.env` locally (gitignored) and use Google Cloud Secret Manager in production.

See [docs/ROADMAP.md](docs/ROADMAP.md) for the complete approved architecture and phased implementation plan.
