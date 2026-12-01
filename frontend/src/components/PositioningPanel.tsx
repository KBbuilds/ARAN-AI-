import { useState, type ChangeEvent, type FormEvent } from "react";
import { apiUrl } from "../lib/api";
import type { OperatingMode, PositioningRecordResponse } from "../types";

interface PositioningPanelProps {
  activeMode: OperatingMode;
  records: PositioningRecordResponse[];
  onRecordAdded: (record: PositioningRecordResponse) => void;
}

const SIMULATED_NMEA_SAMPLE =
  "$GIGGA,061530.00,1304.9620,N,08016.2420,E,1,08,1.1,14.2,M,-84.0,M,,*6A\n" +
  "$GIRMC,061530.00,A,1304.9620,N,08016.2420,E,0.2,45.0,011226,,,A*73\n" +
  "$GIGSA,A,3,02,03,06,07,,,,,,,,,1.8,1.1,1.4,6*3D\n" +
  "$GIGSV,1,1,04,02,48,140,42,03,62,215,44,06,35,085,39,07,71,310,45*6D";

export function PositioningPanel({
  activeMode,
  records,
  onRecordAdded,
}: PositioningPanelProps) {
  const [nmeaInput, setNmeaInput] = useState("");
  const [label, setLabel] = useState("Chennai Field Check");
  const [markSimulated, setMarkSimulated] = useState(activeMode === "SIMULATION");
  const [latestResult, setLatestResult] = useState<PositioningRecordResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const effectiveSimulated = activeMode === "SIMULATION" ? true : markSimulated;

  const submitNmea = async (e: FormEvent) => {
    e.preventDefault();
    if (!nmeaInput.trim()) {
      setErrorMsg("Enter NMEA sentences or load the simulated sample first.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    try {
      const res = await fetch(apiUrl("/api/positioning/nmea"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          raw_nmea: nmeaInput,
          operating_mode: activeMode,
          is_simulated: effectiveSimulated,
          label: label.trim() || "NMEA Submission",
          persist: true,
        }),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "NMEA verification request failed.");
      }
      const data: PositioningRecordResponse = await res.json();
      setLatestResult(data);
      onRecordAdded(data);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to verify NMEA.");
    } finally {
      setBusy(false);
    }
  };

  const handleImageExifUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setBusy(true);
    setErrorMsg(null);
    try {
      const form = new FormData();
      form.append("file", file);
      form.append("operating_mode", activeMode);
      form.append("is_simulated", String(effectiveSimulated));
      form.append("label", `EXIF: ${file.name}`);
      const res = await fetch(apiUrl("/api/positioning/exif"), {
        method: "POST",
        body: form,
      });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || "EXIF extraction failed.");
      }
      const data: PositioningRecordResponse = await res.json();
      setLatestResult(data);
      onRecordAdded(data);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to read EXIF.");
    } finally {
      setBusy(false);
      e.target.value = "";
    }
  };

  const handleBrowserLocation = () => {
    if (activeMode === "SIMULATION") {
      setErrorMsg("Switch to Live Monitoring or Historical mode to record browser geolocation.");
      return;
    }
    if (!navigator.geolocation) {
      setErrorMsg("Browser geolocation is not supported in this browser.");
      return;
    }
    setBusy(true);
    setErrorMsg(null);
    navigator.geolocation.getCurrentPosition(
      async (pos) => {
        try {
          const res = await fetch(apiUrl("/api/positioning/browser"), {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              latitude: pos.coords.latitude,
              longitude: pos.coords.longitude,
              accuracy_m: pos.coords.accuracy,
              timestamp_utc: new Date(pos.timestamp).toISOString(),
              operating_mode: activeMode,
              label: "Browser Geolocation Ping",
              persist: true,
            }),
          });
          if (!res.ok) {
            const body = await res.json().catch(() => ({}));
            throw new Error(body.detail || "Failed to store browser location.");
          }
          const data: PositioningRecordResponse = await res.json();
          setLatestResult(data);
          onRecordAdded(data);
        } catch (err) {
          setErrorMsg(err instanceof Error ? err.message : "Browser location failed.");
        } finally {
          setBusy(false);
        }
      },
      (geoErr) => {
        setBusy(false);
        setErrorMsg(`Browser geolocation denied/unavailable: ${geoErr.message}`);
      },
      { enableHighAccuracy: true, timeout: 8000 }
    );
  };

  const loadSimulatedSample = () => {
    setNmeaInput(SIMULATED_NMEA_SAMPLE);
    setLabel("SIMULATED NavIC-Formatted Drill Track");
    setMarkSimulated(true);
    setErrorMsg(null);
  };

  return (
    <section className="panel" aria-label="NavIC and GNSS Positioning Verification">
      <div className="panel-header">
        <h2>NavIC / GNSS Verifier (UTM 44N)</h2>
        <span className="tier-label">Phase 2A</span>
      </div>

      <form onSubmit={(e) => void submitNmea(e)} className="pos-form">
        <label className="field-label" htmlFor="pos-label">
          Source Label
        </label>
        <input
          id="pos-label"
          type="text"
          className="text-input"
          value={label}
          onChange={(e) => setLabel(e.target.value)}
        />

        <label className="field-label" htmlFor="nmea-textarea">
          NMEA-0183 Log (GGA / RMC / GSV)
        </label>
        <textarea
          id="nmea-textarea"
          className="text-area"
          rows={3}
          placeholder="$GIGGA,...*XX or $GNRMC,...*XX"
          value={nmeaInput}
          onChange={(e) => setNmeaInput(e.target.value)}
        />

        <label className="checkbox-row">
          <input
            type="checkbox"
            checked={effectiveSimulated}
            disabled={activeMode === "SIMULATION"}
            onChange={(e) => setMarkSimulated(e.target.checked)}
          />
          <span>
            Mark as SIMULATED test data
            {activeMode === "SIMULATION" ? " (forced in Simulation Mode)" : ""}
          </span>
        </label>

        <div className="pos-actions">
          <button type="submit" className="primary-btn" disabled={busy}>
            {busy ? "Checking..." : "Verify NMEA & Project"}
          </button>
          <button
            type="button"
            className="secondary-btn"
            onClick={loadSimulatedSample}
          >
            Load Simulated Sample
          </button>
        </div>
      </form>

      <div className="pos-extra-tools">
        <label className="upload-btn">
          <span>Inspect Image EXIF GPS</span>
          <input
            type="file"
            accept="image/jpeg,image/png,image/tiff"
            onChange={(e) => void handleImageExifUpload(e)}
            hidden
          />
        </label>
        <button
          type="button"
          className="secondary-btn"
          disabled={busy || activeMode === "SIMULATION"}
          onClick={handleBrowserLocation}
        >
          Use Browser Location
        </button>
      </div>

      {errorMsg && <div className="error-box" role="alert">{errorMsg}</div>}

      {latestResult && (
        <div className="pos-result">
          <div className="record-top">
            <span className={`tier-pill tier-${latestResult.positioning_tier.toLowerCase()}`}>
              {latestResult.positioning_tier}
            </span>
            <span className="tier-label">{latestResult.validation_status.toUpperCase()}</span>
          </div>
          <p className="pos-reason">{latestResult.provenance_reason}</p>
          {latestResult.latitude !== null && latestResult.longitude !== null ? (
            <div className="pos-coords">
              <div>
                <strong>WGS84:</strong> {latestResult.latitude.toFixed(6)},{" "}
                {latestResult.longitude.toFixed(6)}
              </div>
              <div>
                <strong>{latestResult.utm_crs}:</strong> E {latestResult.utm_easting_m} m, N{" "}
                {latestResult.utm_northing_m} m
              </div>
              <div>
                <strong>Reported Accuracy:</strong>{" "}
                {latestResult.reported_accuracy_m !== null
                  ? `${latestResult.reported_accuracy_m} m`
                  : "Not reported"}
              </div>
            </div>
          ) : (
            <div className="pos-coords">No valid coordinates extracted.</div>
          )}
          <div className="pos-note">{latestResult.accuracy_note}</div>
        </div>
      )}

      {records.length > 0 && (
        <div className="pos-history">
          <div className="card-kicker">Saved Positioning Checks ({records.length})</div>
          {records.slice(0, 4).map((rec) => (
            <div key={rec.id ?? rec.label} className="pos-history-row">
              <span>{rec.label}</span>
              <span className={`tier-pill tier-${rec.positioning_tier.toLowerCase()}`}>
                {rec.positioning_tier}
              </span>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
