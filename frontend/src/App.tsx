import { useEffect, useMemo, useRef, useState } from "react";
import BacktestPanel from "./components/BacktestPanel";
import DeceptionPanel from "./components/DeceptionPanel";
import EvidenceDrawer from "./components/EvidenceDrawer";
import GapTimeline from "./components/GapTimeline";
import TacticalCanvas, { getSmokeStatus } from "./components/TacticalCanvas";
import type {
  BacktestResponse,
  DataMode,
  DeceptionSimulateResponse,
  DecoyCue,
  EvidenceDrawerState,
  GapWindow,
  ManualSmoke,
  RotationTrigger,
  RoundState,
  SmokeConfig,
  TimelineEvaluateResponse,
  Vec2,
} from "./types";

const MAX_TIME_SEC = 35;

export default function App() {
  const [mode, setMode] = useState<DataMode>("synthetic");
  const [round, setRound] = useState<RoundState | null>(null);
  const [smokeConfigs, setSmokeConfigs] = useState<Record<string, SmokeConfig>>({});
  const [selectedAgentKey, setSelectedAgentKey] = useState<string>("omen");
  const [castTime, setCastTime] = useState<number>(2.5);
  const [manualSmokes, setManualSmokes] = useState<ManualSmoke[]>([]);
  const [entryStart, setEntryStart] = useState<number>(14);
  const [entryEnd, setEntryEnd] = useState<number>(20);
  const [timelineEval, setTimelineEval] = useState<TimelineEvaluateResponse | null>(null);

  const [fakeSmokeEnabled, setFakeSmokeEnabled] = useState<boolean>(true);
  const [fakeSmokeTime, setFakeSmokeTime] = useState<number>(10);
  const [tau, setTau] = useState<number>(1.0);
  const [decayLambda, setDecayLambda] = useState<number>(0.12);
  const [deceptionSim, setDeceptionSim] = useState<DeceptionSimulateResponse | null>(null);

  const [currentTime, setCurrentTime] = useState<number>(0);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const [backtestResult, setBacktestResult] = useState<BacktestResponse | null>(null);
  const [backtestLoading, setBacktestLoading] = useState<boolean>(false);
  const [backtestError, setBacktestError] = useState<string | null>(null);
  const [drawerEvidence, setDrawerEvidence] = useState<EvidenceDrawerState | null>(null);

  const lastFrameRef = useRef<number | null>(null);
  const smokeCounterRef = useRef<number>(1);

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
    setBacktestResult(null);
    setBacktestError(null);
    setDrawerEvidence(null);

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

  // Seed 1 default Market smoke on first synthetic load so the gap timeline is immediately informative.
  useEffect(() => {
    if (!smokeConfigs.omen || smokeCounterRef.current > 1) return;
    setManualSmokes([
      {
        id: "manual-smoke-1",
        label: "Manual Estimate",
        agent: smokeConfigs.omen.agent,
        cast_time_sec: 2.5,
        duration_sec: smokeConfigs.omen.duration_sec,
        position: { x: 552, y: 470, nx: 0.552, ny: 0.47 },
        is_manual_estimate: true,
      },
    ]);
    smokeCounterRef.current = 2;
  }, [smokeConfigs]);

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

  // Phase 2: evaluate vectorized visibility & gap timeline whenever round, smokes, or crossing window changes.
  useEffect(() => {
    if (!round || entryEnd <= entryStart) return;
    let active = true;
    fetch("/api/timeline/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        round_state: round,
        manual_smokes: manualSmokes,
        entry_start_sec: entryStart,
        entry_end_sec: entryEnd,
        step_sec: 0.5,
      }),
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<TimelineEvaluateResponse>;
      })
      .then((data) => {
        if (active) setTimelineEval(data);
      })
      .catch((err) => {
        if (active) setError(`Timeline evaluation failed: ${String(err)}`);
      });
    return () => {
      active = false;
    };
  }, [round, manualSmokes, entryStart, entryEnd]);

  // Phase 2: simulate two-sided site suspicion S_A(t), S_B(t) and rotation triggers.
  useEffect(() => {
    if (!round) return;
    let active = true;
    const decoyCues: DecoyCue[] = fakeSmokeEnabled
      ? [
          {
            t_sec: fakeSmokeTime,
            site: "A",
            cue_type: "ability",
            ability: "dark-cover",
            weight: 1.15,
            label: "Fake Smoke (Manual Estimate)",
          },
        ]
      : [];

    fetch("/api/deception/simulate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        round_state: round,
        decoy_cues: decoyCues,
        decay_lambda: decayLambda,
        tau,
        step_sec: 0.5,
      }),
    })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<DeceptionSimulateResponse>;
      })
      .then((data) => {
        if (active) setDeceptionSim(data);
      })
      .catch((err) => {
        if (active) setError(`Deception simulation failed: ${String(err)}`);
      });
    return () => {
      active = false;
    };
  }, [round, fakeSmokeEnabled, fakeSmokeTime, tau, decayLambda]);

  const activeSmokeConfig = smokeConfigs[selectedAgentKey];

  const smokeRadiusPxById = useMemo(() => {
    const map: Record<string, number> = {};
    for (const s of timelineEval?.smokes ?? []) {
      map[s.id] = s.radius_px;
    }
    return map;
  }, [timelineEval]);

  const handlePlaceSmoke = (position: Vec2) => {
    if (!activeSmokeConfig) return;
    const id = `manual-smoke-${smokeCounterRef.current++}`;
    setManualSmokes((prev) => [
      ...prev,
      {
        id,
        label: "Manual Estimate",
        agent: activeSmokeConfig.agent,
        cast_time_sec: castTime,
        duration_sec: activeSmokeConfig.duration_sec,
        position,
        is_manual_estimate: true,
      },
    ]);
  };

  const handleScrub = (t: number) => {
    setIsPlaying(false);
    setCurrentTime(Math.max(0, Math.min(MAX_TIME_SEC, t)));
  };

  const handleRunBacktest = () => {
    setBacktestLoading(true);
    setBacktestError(null);
    const url = `/api/backtest/run?mode=${mode}&max_series=15`;
    fetch(url)
      .then(async (res) => {
        if (!res.ok) {
          const payload = await res.json().catch(() => ({}));
          throw new Error(payload.detail || `HTTP ${res.status}`);
        }
        return res.json() as Promise<BacktestResponse>;
      })
      .then((data) => {
        setBacktestResult(data);
      })
      .catch((err) => {
        setBacktestError(
          `Backtest failed: ${err instanceof Error ? err.message : String(err)}`
        );
      })
      .finally(() => {
        setBacktestLoading(false);
      });
  };

  const handleInspectGap = (gap: GapWindow) => {
    if (!round || !timelineEval) return;
    const gapSamples = timelineEval.samples.filter(
      (s) => s.t_sec >= gap.start_sec - 1e-6 && s.t_sec < gap.end_sec + 1e-6 && s.is_gap
    );
    setDrawerEvidence({
      title: `Exposed Smoke Gap (${gap.start_sec.toFixed(1)}s–${gap.end_sec.toFixed(1)}s)`,
      dataMode: round.data_mode,
      summary: `${gap.reason}. Max exposed Market sightline angle: ${gap.max_exposed_angle_deg.toFixed(1)}°.`,
      sampleCountLabel: `${gapSamples.length} / ${timelineEval.samples.filter((s) => s.in_entry_window).length} crossing samples exposed`,
      note: `Round ${round.series_id} / ${round.game_id} #${round.round_number} · Manual Estimate smoke coverage`,
      rows: gapSamples.map((s, i) => ({
        id: `gap-${i}-${s.t_sec}`,
        tag: "EXPOSED",
        roundRef: `${round.series_id} · R${round.round_number}`,
        timestampSec: s.t_sec,
        detail: `Exposed angle ${s.exposed_angle_deg.toFixed(1)}° · cover remaining ${s.cover_remaining_s.toFixed(1)}s`,
        tone: "crimson",
        scrubbable: true,
      })),
    });
  };

  const handleInspectTrigger = (trigger: RotationTrigger) => {
    if (!round || !deceptionSim) return;
    const nearbyEvents = round.events.filter(
      (ev) => ev.t_sec <= trigger.t_sec + 1e-6
    );
    setDrawerEvidence({
      title: `Rotation Triggered → Site ${trigger.site}`,
      dataMode: round.data_mode,
      summary: `S_${trigger.site}(t) reached ${trigger.suspicion_value.toFixed(2)}, exceeding adjustable threshold τ = ${trigger.threshold_tau.toFixed(2)}.`,
      sampleCountLabel: `${nearbyEvents.length} / ${round.events.length} observable events prior to trigger`,
      note: deceptionSim.assumption_note,
      rows: [
        ...(fakeSmokeEnabled
          ? [
              {
                id: "decoy-cue-row",
                tag: "DECOY",
                roundRef: `${round.series_id} · R${round.round_number}`,
                timestampSec: fakeSmokeTime,
                detail: "Fake Smoke on Site A (Manual Estimate, w=1.15)",
                tone: "amber" as const,
                scrubbable: true,
              },
            ]
          : []),
        ...nearbyEvents.map((ev) => ({
          id: `trig-${ev.event_id}`,
          tag: ev.category.toUpperCase(),
          roundRef: `${round.series_id} · R${round.round_number}`,
          timestampSec: ev.t_sec,
          detail: ev.detail,
          tone: "default" as const,
          scrubbable: true,
        })),
      ],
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
            v4 MVP · Visibility Gaps &amp; Observable Site Suspicion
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
            <span>Click anywhere on the map to add a Manual Estimate smoke</span>
          </div>
          <div className="canvas-frame">
            <TacticalCanvas
              round={round}
              currentTime={currentTime}
              manualSmokes={manualSmokes}
              smokeRadiusPxById={smokeRadiusPxById}
              onPlaceSmoke={handlePlaceSmoke}
            />
          </div>
        </section>

        <aside className="sidebar">
          <section className="card">
            <div className="card-title-row">
              <h2>Defender Telemetry</h2>
              <span className="pill">
                {loading ? "LOADING" : `${round?.events.length ?? 0} EVENTS`}
              </span>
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
              <strong>{latestEvent ? latestEvent.detail : "None"}</strong>. Zero
              footstep/sound assumptions — uncertainty circle expands between
              sparse observable events only.
            </p>
          </section>

          <section className="card">
            <div className="card-title-row">
              <h2>Manual Smokes (Manual Estimate)</h2>
              <span className="pill">{manualSmokes.length} PLACED</span>
            </div>

            <div className="form-row">
              <label htmlFor="smoke-agent-select">
                Agent for Next Smoke (/api/smokes/config)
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
              <label htmlFor="cast-time-range">Cast Time for Next Smoke (0–35s)</label>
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
                disabled={manualSmokes.length === 0}
                onClick={() => setManualSmokes([])}
              >
                Clear All
              </button>
            </div>

            {manualSmokes.length > 0 && (
              <div className="smoke-list">
                {manualSmokes.map((smoke, idx) => {
                  const st = getSmokeStatus(smoke, currentTime);
                  return (
                    <div key={smoke.id} className="smoke-item">
                      <div className="smoke-item-meta">
                        <strong>
                          #{idx + 1} {smoke.agent}
                        </strong>
                        <span className={`pill ${st.status}`}>
                          {st.status === "active"
                            ? `${st.remaining.toFixed(1)}s`
                            : st.status.toUpperCase()}
                        </span>
                      </div>
                      <div className="smoke-item-controls">
                        <label className="compact-num">
                          Cast
                          <input
                            type="number"
                            min={0}
                            max={MAX_TIME_SEC}
                            step={0.5}
                            value={smoke.cast_time_sec}
                            onChange={(e) => {
                              const nextVal = Math.max(
                                0,
                                Math.min(MAX_TIME_SEC, Number(e.target.value) || 0)
                              );
                              setManualSmokes((prev) =>
                                prev.map((s) =>
                                  s.id === smoke.id
                                    ? { ...s, cast_time_sec: nextVal }
                                    : s
                                )
                              );
                            }}
                          />
                        </label>
                        <span className="mono note-text">
                          dur {smoke.duration_sec}s
                        </span>
                        <button
                          type="button"
                          className="btn tiny"
                          onClick={() =>
                            setManualSmokes((prev) =>
                              prev.filter((s) => s.id !== smoke.id)
                            )
                          }
                        >
                          Remove
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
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
                    onClick={() => handleScrub(ev.t_sec)}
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

      <section className="phase2-grid">
        <GapTimeline
          timeline={timelineEval}
          currentTime={currentTime}
          durationSec={MAX_TIME_SEC}
          entryStart={entryStart}
          entryEnd={entryEnd}
          onEntryStartChange={setEntryStart}
          onEntryEndChange={setEntryEnd}
          onScrub={handleScrub}
          onInspectGap={handleInspectGap}
        />

        <DeceptionPanel
          simulation={deceptionSim}
          currentTime={currentTime}
          durationSec={MAX_TIME_SEC}
          fakeSmokeEnabled={fakeSmokeEnabled}
          onToggleFakeSmoke={setFakeSmokeEnabled}
          fakeSmokeTime={fakeSmokeTime}
          onFakeSmokeTimeChange={setFakeSmokeTime}
          tau={tau}
          onTauChange={setTau}
          decayLambda={decayLambda}
          onDecayLambdaChange={setDecayLambda}
          onScrub={handleScrub}
          onInspectTrigger={handleInspectTrigger}
        />
      </section>

      <BacktestPanel
        mode={mode}
        result={backtestResult}
        loading={backtestLoading}
        error={backtestError}
        onRunBacktest={handleRunBacktest}
        onOpenEvidence={setDrawerEvidence}
      />

      <EvidenceDrawer
        evidence={drawerEvidence}
        onClose={() => setDrawerEvidence(null)}
        onScrub={handleScrub}
      />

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
          {manualSmokes.map((smoke) => (
            <div
              key={smoke.id}
              className="timeline-smoke-window"
              style={{
                left: `${(smoke.cast_time_sec / MAX_TIME_SEC) * 100}%`,
                width: `${
                  (Math.min(
                    MAX_TIME_SEC - smoke.cast_time_sec,
                    smoke.duration_sec
                  ) /
                    MAX_TIME_SEC) *
                  100
                }%`,
              }}
            />
          ))}
          {(timelineEval?.gap_windows ?? []).map((gap, i) => (
            <div
              key={`${gap.start_sec}-${i}`}
              className="timeline-gap-window"
              style={{
                left: `${(gap.start_sec / MAX_TIME_SEC) * 100}%`,
                width: `${(gap.duration_sec / MAX_TIME_SEC) * 100}%`,
              }}
            />
          ))}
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
            onChange={(e) => handleScrub(Number(e.target.value))}
          />
        </div>
      </footer>
    </div>
  );
}
