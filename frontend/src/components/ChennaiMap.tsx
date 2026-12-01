import { useEffect, useRef } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import type {
  MapFeatureRecord,
  OperatingMode,
  PositioningRecordResponse,
  PositioningTier,
} from "../types";

interface ChennaiMapProps {
  center: { lat: number; lon: number; zoom: number };
  mode: OperatingMode;
  records: MapFeatureRecord[];
  positioningRecords: PositioningRecordResponse[];
  selectedRecordId: string | null;
  onSelectRecord: (id: string) => void;
}

const POS_TIER_STYLE: Record<
  PositioningTier,
  { color: string; fillColor: string }
> = {
  VERIFIED_NAVIC: { color: "#059669", fillColor: "#10b981" },
  MULTI_CONSTELLATION_GNSS: { color: "#0284c7", fillColor: "#38bdf8" },
  BROWSER_FUSED_LOCATION: { color: "#64748b", fillColor: "#94a3b8" },
  SIMULATED: { color: "#d97706", fillColor: "#fbbf24" },
  UNVERIFIED_GNSS: { color: "#ea580c", fillColor: "#fb923c" },
  UNVERIFIED_TELEMETRY: { color: "#991b1b", fillColor: "#f87171" },
};

function buildPositioningPopupNode(rec: PositioningRecordResponse): HTMLElement {
  const wrapper = document.createElement("div");
  wrapper.className = "map-popup";

  const badge = document.createElement("span");
  badge.className = "popup-badge badge-historical";
  badge.textContent = rec.positioning_tier;
  wrapper.appendChild(badge);

  const title = document.createElement("h4");
  title.textContent = rec.label;
  wrapper.appendChild(title);

  const reason = document.createElement("p");
  reason.textContent = rec.provenance_reason;
  wrapper.appendChild(reason);

  const meta = document.createElement("div");
  meta.className = "popup-meta";
  meta.textContent = `WGS84: ${rec.latitude?.toFixed(5)}, ${rec.longitude?.toFixed(5)} | ${rec.utm_crs}: E ${rec.utm_easting_m}m, N ${rec.utm_northing_m}m`;
  wrapper.appendChild(meta);

  return wrapper;
}

const SOURCE_STYLE: Record<
  MapFeatureRecord["data_source_type"],
  { color: string; fillColor: string; dashArray?: string }
> = {
  LIVE: { color: "#dc2626", fillColor: "#ef4444" },
  SIMULATED: { color: "#d97706", fillColor: "#f59e0b", dashArray: "5 4" },
  HISTORICAL: { color: "#4f46e5", fillColor: "#6366f1" },
};

function buildPopupNode(record: MapFeatureRecord): HTMLElement {
  const wrapper = document.createElement("div");
  wrapper.className = "map-popup";

  const badge = document.createElement("span");
  badge.className = `popup-badge badge-${record.data_source_type.toLowerCase()}`;
  badge.textContent = record.is_simulated
    ? "SIMULATED DATA"
    : record.data_source_type;
  wrapper.appendChild(badge);

  const title = document.createElement("h4");
  title.textContent = record.title;
  wrapper.appendChild(title);

  const desc = document.createElement("p");
  desc.textContent = record.description;
  wrapper.appendChild(desc);

  const meta = document.createElement("div");
  meta.className = "popup-meta";
  meta.textContent = `Disaster: ${record.disaster_type.toUpperCase()} | Tier: ${record.positioning_tier} | Coords: ${record.lat.toFixed(4)}, ${record.lon.toFixed(4)}`;
  wrapper.appendChild(meta);

  const note = document.createElement("div");
  note.className = "popup-note";
  note.textContent = record.source_note;
  wrapper.appendChild(note);

  return wrapper;
}

export function ChennaiMap({
  center,
  mode,
  records,
  positioningRecords,
  selectedRecordId,
  onSelectRecord,
}: ChennaiMapProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const mapRef = useRef<L.Map | null>(null);
  const layerGroupRef = useRef<L.LayerGroup | null>(null);
  const markerMapRef = useRef<Map<string, L.CircleMarker>>(new Map());

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;

    const map = L.map(containerRef.current, {
      center: [center.lat, center.lon],
      zoom: center.zoom,
      zoomControl: true,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19,
    }).addTo(map);

    const group = L.layerGroup().addTo(map);
    mapRef.current = map;
    layerGroupRef.current = group;

    return () => {
      map.remove();
      mapRef.current = null;
      layerGroupRef.current = null;
      markerMapRef.current.clear();
    };
  }, [center.lat, center.lon, center.zoom]);

  useEffect(() => {
    const group = layerGroupRef.current;
    if (!group) return;

    group.clearLayers();
    markerMapRef.current.clear();

    for (const rec of records) {
      const style = SOURCE_STYLE[rec.data_source_type];
      const isSelected = rec.id === selectedRecordId;
      const marker = L.circleMarker([rec.lat, rec.lon], {
        radius: isSelected ? 12 : 9,
        color: style.color,
        fillColor: style.fillColor,
        fillOpacity: 0.72,
        weight: isSelected ? 3 : 2,
        dashArray: style.dashArray,
      });
      marker.bindPopup(buildPopupNode(rec));
      marker.on("click", () => onSelectRecord(rec.id));
      marker.addTo(group);
      markerMapRef.current.set(rec.id, marker);
    }

    for (const pos of positioningRecords) {
      if (pos.latitude === null || pos.longitude === null) continue;
      const style = POS_TIER_STYLE[pos.positioning_tier];
      const marker = L.circleMarker([pos.latitude, pos.longitude], {
        radius: 7,
        color: style.color,
        fillColor: style.fillColor,
        fillOpacity: 0.9,
        weight: 2,
      });
      marker.bindPopup(buildPositioningPopupNode(pos));
      marker.addTo(group);
    }
  }, [records, positioningRecords, selectedRecordId, onSelectRecord]);

  useEffect(() => {
    if (!selectedRecordId || !mapRef.current) return;
    const marker = markerMapRef.current.get(selectedRecordId);
    if (marker) {
      mapRef.current.panTo(marker.getLatLng(), { animate: true });
      marker.openPopup();
    }
  }, [selectedRecordId]);

  return (
    <div className="map-shell">
      <div className={`map-mode-watermark watermark-${mode.toLowerCase()}`}>
        {mode === "LIVE" && "LIVE MONITORING VIEW — 0 FAKE RECORDS"}
        {mode === "SIMULATION" && "SIMULATION MODE — SYNTHETIC DRILL OVERLAY"}
        {mode === "HISTORICAL" && "HISTORICAL TESTING — REFERENCE BENCHMARK SLOTS"}
      </div>
      <div ref={containerRef} className="leaflet-canvas" />
      <div className="map-legend">
        <span className="legend-title">Data Provenance Legend</span>
        <span className="legend-item">
          <i className="dot dot-live" /> Live Verified
        </span>
        <span className="legend-item">
          <i className="dot dot-sim" /> Simulated Drill
        </span>
        <span className="legend-item">
          <i className="dot dot-hist" /> Historical Benchmark
        </span>
      </div>
    </div>
  );
}
