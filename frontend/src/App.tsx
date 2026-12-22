import { useEffect, useRef, useState } from "react";
import TacticalCanvas, { getSmokeStatus } from "./components/TacticalCanvas";
import type { DataMode, ManualSmoke, RoundState, SmokeConfig, Vec2 } from "./types";

const MAX_TIME_SEC = 35;

export default function App() {
  const [mode, setMode] = useState<DataMode>("synthetic");
  const [round, setRound] = useState<RoundState | null>(null);
  const [smokeConfigs, setSmokeConfigs] = useState<Record<string, SmokeConfig>>({});
  const [selectedAgentKey, setSelectedAgentKey] = useState<string>("omen");
  const [castTime, setCastTime] = useState<number>(6);
  const [manualSmoke, setManualSmoke] = useState<ManualSmoke | null>(null);
  const [currentTime, setCurrentTime] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const lastFrameRef = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/smokes/config")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<Record<string, SmokeConfig>>;
      })
      .then((data) => {
        if (!active) return;
        setSmokeConfigs(data);
        if (!data[selectedAgentKey]) {
          const firstKey = Object.keys(data)[0];
          if (firstKey) setSelectedAgentKey(firstKey);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(`Failed to load smoke configs from /api/smokes/config: ${String(err)}`);
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    setIsPlaying(false);

    const url =
      mode === "real_local"
        ? "/api/round?mode=real_local&series_id=2748743"
        : "/api/round?mode=synthetic";

    fetch(url)
      .then(async (res) => {
        if (!res.ok) {
          const payload = await res.json().catch(() => ({}));
          throw new Error(payload.detail || `HTTP ${res.status}`);
        }
        return res.json() as Promise<RoundState>;
      })
      .then((data) => {
        if (!active) return;
        setRound(data);
        setCurrentTime(0);
      })
      .catch((err) => {
        if (!active) return;
        setError(`Failed to load ${mode} round: ${err instanceof Error ? err.message : String(err)}`);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [mode]);

  useEffect(() => {
    if (!isPlaying) {
      lastFrameRef.current = null;
      return;
    }
    let rafId = 0;
    const step = (now: number) => {
      if (lastFrameRef.current !== null) {
        const dt = (now - lastFrameRef.current) / 1000;
        setCurrentTime((prev) => {
          const next = prev + dt;
          if (next >= MAX_TIME_SEC) {
            setIsPlaying(false);
            return MAX_TIME_SEC;
          }
          return next;
        });
      }
      lastFrameRef.current = now;
      rafId = requestAnimationFrame(step);
    };
    rafId = requestAnimationFrame(step);
    return () => cancelAnimationFrame(rafId);
  }, [isPlaying]);

  const activeSmokeConfig = smokeConfigs[selectedAgentKey];

  // Keep the placed manual smoke synchronized with agent duration and cast time edits.
  useEffect(() => {
    if (!manualSmoke || !activeSmokeConfig) return;
    setManualSmoke((prev) =>
      prev
        ? {
            ...prev,
            agent: activeSmokeConfig.agent,
            duration_sec: activeSmokeConfig.duration_sec,
            cast_time_sec: castTime,
          }
        : null
    );
  }, [selectedAgentKey, castTime, activeSmokeConfig]);

  const handlePlaceSmoke = (position: Vec2) => {
    if (!activeSmokeConfig) return;
    setManualSmoke({
      id: "manual-smoke-1",
      label: "Manual Estimate",
      agent: activeSmokeConfig.agent,
      cast_time_sec: castTime,
      duration_sec: activeSmokeConfig.duration_sec,
      position,
      is_manual_estimate: true,
    });
  };

  const pastEvents = round
    ? round.events.filter((ev) => ev.t_sec <= currentTime)
    : [];
  const latestEvent =
    pastEvents.length > 0 ? pastEvents[pastEvents.length - 1] : null;
  const dtSinceEvent = latestEvent
    ? Math.max(0, currentTime - latestEvent.t_sec)
    : 0;
  const smokeInfo = manualSmoke ? getSmokeStatus(manualSmoke, currentTime) : null;

  const badgeLabel =
    round?.data_mode === "real_local" ? "REAL LOCAL" : "SYNTHETIC DEMO";
  const badgeClass =
    round?.data_mode === "real_local" ? "real_local" : "synthetic";

  return (
    <div className="app-shell">
      <header className="topbar">
        <div className="brand">
          <h1>FOGLINE</h1>
          <span className="subtitle">
            Defender Event-Time Uncertainty · Dec 30 Vertical Slice
          </span>
        </div>

        <div className="mode-controls">
          <span className={`mode-badge ${badgeClass}`}>{badgeLabel}</span>
          <div className="mode-toggle" role="group" aria-label="Data mode">
            <button
              type="button"
              className={mode === "synthetic" ? "active" : ""}
              onClick={() => setMode("synthetic")}
            >
              Synthetic Demo
            </button>
            <button
              type="button"
              className={mode === "real_local" ? "active" : ""}
              onClick={() => setMode("real_local")}
            >
              Real Local
            </button>
          </div>
        </div>
      </header>

      {error && <div className="error-banner">{error}</div>}

      <main className="workspace">
        <section className="canvas-panel">
          <div className="canvas-header">
            <span>
              <strong>{round ? round.map_name : "Loading map..."}</strong>
              {round && ` · ${round.defender_team}`}
            </span>
            <span>Click anywhere on the map to place 1 Manual Estimate smoke</span>
          </div>
          <div className="canvas-frame">
            <TacticalCanvas
              round={round}
              currentTime={currentTime}
              manualSmoke={manualSmoke}
              onPlaceSmoke={handlePlaceSmoke}
            />
          </div>
        </section>

        <aside className="sidebar">
          <section className="card">
            <div className="card-title-row">
              <h2>Defender Telemetry</h2>
              <span className="pill">{loading ? "LOADING" : `${round?.events.length ?? 0} EVENTS`}</span>
            </div>
            <div className="kv-grid">
              <div className="kv">
                <div className="kv-label">Player / Agent</div>
                <div className="kv-value">
                  {round ? `${round.defender_name} · ${round.defender_agent}` : "—"}
                </div>
              </div>
              <div className="kv">
                <div className="kv-label">Unobserved Δt</div>
                <div className="kv-value mono">
                  {latestEvent
                    ? latestEvent.alive
                      ? `+${dtSinceEvent.toFixed(1)}s`
                      : "ELIMINATED"
                    : "—"}
                </div>
              </div>
            </div>
            <p className="note-text">
              Last event:{" "}
              <strong>{latestEvent ? latestEvent.detail : "None"}</strong>.{" "}
              Zero footstep/sound assumptions — uncertainty circle expands
              between sparse observable events only.
            </p>
          </section>

          <section className="card">
            <div className="card-title-row">
              <h2>Manual Smoke (Manual Estimate)</h2>
              <span
                className={`pill ${smokeInfo ? smokeInfo.status : ""}`}
              >
                {smokeInfo
                  ? smokeInfo.status === "active"
                    ? `ACTIVE · ${smokeInfo.remaining.toFixed(1)}s`
                    : smokeInfo.status.toUpperCase()
                  : "NOT PLACED"}
              </span>
            </div>

            <div className="form-row">
              <label htmlFor="smoke-agent-select">
                Controller Agent (from /api/smokes/config)
              </label>
              <select
                id="smoke-agent-select"
                value={selectedAgentKey}
                onChange={(e) => setSelectedAgentKey(e.target.value)}
              >
                {Object.entries(smokeConfigs).map(([key, cfg]) => (
                  <option key={key} value={key}>
                    {cfg.agent} — {cfg.ability_name} ({cfg.duration_sec}s
                    {cfg.is_fuel_based ? ", fuel" : ""})
                  </option>
                ))}
              </select>
            </div>

            {activeSmokeConfig && (
              <p
                className={`note-text ${activeSmokeConfig.is_fuel_based ? "fuel" : ""}`}
              >
                {activeSmokeConfig.note}
              </p>
            )}

            <div className="form-row">
              <label htmlFor="cast-time-range">Cast Time (0–35s)</label>
              <div className="inline-inputs">
                <input
                  id="cast-time-range"
                  type="range"
                  min={0}
                  max={MAX_TIME_SEC}
                  step={0.5}
                  value={castTime}
                  onChange={(e) => setCastTime(Number(e.target.value))}
                />
                <input
                  type="number"
                  min={0}
                  max={MAX_TIME_SEC}
                  step={0.5}
                  value={castTime}
                  onChange={(e) =>
                    setCastTime(
                      Math.max(0, Math.min(MAX_TIME_SEC, Number(e.target.value) || 0))
                    )
                  }
                />
              </div>
            </div>

            <div className="btn-row">
              <button
                type="button"
                className="btn primary"
                onClick={() => setCastTime(Math.round(currentTime * 2) / 2)}
              >
                Set to Scrubber Time
              </button>
              <button
                type="button"
                className="btn"
                disabled={!manualSmoke}
                onClick={() => setManualSmoke(null)}
              >
                Clear Smoke
              </button>
            </div>
          </section>

          <section className="card">
            <div className="card-title-row">
              <h2>Observable Events</h2>
              <span className="pill">0–35s</span>
            </div>
            <div className="events-list">
              {(round?.events ?? []).map((ev) => {
                const isCurrent = latestEvent?.event_id === ev.event_id;
                const isFuture = ev.t_sec > currentTime;
                return (
                  <button
                    key={ev.event_id}
                    type="button"
                    className={`event-item ${isCurrent ? "current" : ""} ${
                      isFuture ? "future" : ""
                    }`}
                    onClick={() => {
                      setIsPlaying(false);
                      setCurrentTime(ev.t_sec);
                    }}
                  >
                    <span className="event-time">{ev.t_sec.toFixed(1)}s</span>
                    <span>
                      <div className="event-cat">
                        {ev.category}
                        {ev.ability_cast?.from_supplement ? " · supplement" : ""}
                      </div>
                      <div>{ev.detail}</div>
                    </span>
                  </button>
                );
              })}
            </div>
          </section>
        </aside>
      </main>

      <footer className="scrubber-bar">
        <div className="scrubber-top">
          <button
            type="button"
            className="btn primary"
            onClick={() => {
              if (currentTime >= MAX_TIME_SEC) setCurrentTime(0);
              setIsPlaying((prev) => !prev);
            }}
          >
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => {
              setIsPlaying(false);
              setCurrentTime(0);
            }}
          >
            Reset
          </button>
          <div className="time-readout">
            {currentTime.toFixed(1)}s / {MAX_TIME_SEC.toFixed(1)}s
          </div>
          <span className="note-text">
            {round?.note || "Loading round data..."}
          </span>
        </div>

        <div className="timeline-track-wrap">
          {manualSmoke && (
            <div
              className="timeline-smoke-window"
              style={{
                left: `${(manualSmoke.cast_time_sec / MAX_TIME_SEC) * 100}%`,
                width: `${
                  (Math.min(
                    MAX_TIME_SEC - manualSmoke.cast_time_sec,
                    manualSmoke.duration_sec
                  ) /
                    MAX_TIME_SEC) *
                  100
                }%`,
              }}
            />
          )}
          {(round?.events ?? []).map((ev) => (
            <div
              key={ev.event_id}
              className="timeline-tick"
              style={{ left: `${(ev.t_sec / MAX_TIME_SEC) * 100}%` }}
              title={`${ev.t_sec.toFixed(1)}s — ${ev.detail}`}
            />
          ))}
          <input
            className="timeline-range"
            type="range"
            min={0}
            max={MAX_TIME_SEC}
            step={0.1}
            value={currentTime}
            aria-label="Round time scrubber"
            onChange={(e) => {
              setIsPlaying(false);
              setCurrentTime(Number(e.target.value));
            }}
          />
        </div>
      </footer>
    </div>
  );
}
