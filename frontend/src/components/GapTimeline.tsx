import type { MouseEvent } from "react";
import type { GapWindow, TimelineEvaluateResponse } from "../types";

interface GapTimelineProps {
  timeline: TimelineEvaluateResponse | null;
  currentTime: number;
  durationSec: number;
  entryStart: number;
  entryEnd: number;
  onEntryStartChange: (val: number) => void;
  onEntryEndChange: (val: number) => void;
  onScrub: (time: number) => void;
  onInspectGap?: (gap: GapWindow) => void;
}

const AXIS_TICKS = [0, 5, 10, 15, 20, 25, 30, 35];

export default function GapTimeline({
  timeline,
  currentTime,
  durationSec,
  entryStart,
  entryEnd,
  onEntryStartChange,
  onEntryEndChange,
  onScrub,
  onInspectGap,
}: GapTimelineProps) {
  const pct = (t: number) => `${Math.max(0, Math.min(100, (t / durationSec) * 100))}%`;

  const handleTrackClick = (event: MouseEvent<HTMLDivElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    if (!rect.width) return;
    const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    onScrub(Math.round(ratio * durationSec * 10) / 10);
  };

  const currentSample = timeline
    ? timeline.samples.reduce((best, sample) =>
        Math.abs(sample.t_sec - currentTime) < Math.abs(best.t_sec - currentTime)
          ? sample
          : best
      )
    : null;

  const totalGap = timeline?.total_gap_sec ?? 0;
  const covered = timeline ? timeline.crossing_fully_covered : false;

  return (
    <section className="card phase2-card">
      <div className="card-title-row wrap">
        <div className="title-cluster">
          <h2>B Main Smoke Gap Timeline</h2>
          <span className={`pill ${covered ? "active" : "crimson"}`}>
            {timeline
              ? covered
                ? "0.0s GAP · COVERED"
                : `${totalGap.toFixed(1)}s EXPOSED GAP`
              : "EVALUATING..."}
          </span>
        </div>

        <div className="inline-stats mono">
          <span>
            Exposed:{" "}
            <strong className={currentSample && currentSample.exposed_angle_deg > 0 ? "text-crimson" : "text-emerald"}>
              {currentSample ? `${currentSample.exposed_angle_deg.toFixed(1)}°` : "—"}
            </strong>
          </span>
          <span>
            Cover Left:{" "}
            <strong>
              {currentSample ? `${currentSample.cover_remaining_s.toFixed(1)}s` : "—"}
            </strong>
          </span>
        </div>
      </div>

      <div className="window-controls">
        <span className="note-text">B Main crossing window (s):</span>
        <label className="compact-num">
          Start
          <input
            type="number"
            min={0}
            max={Math.max(0, entryEnd - 0.5)}
            step={0.5}
            value={entryStart}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (!Number.isNaN(v)) {
                onEntryStartChange(Math.max(0, Math.min(entryEnd - 0.5, v)));
              }
            }}
          />
        </label>
        <label className="compact-num">
          End
          <input
            type="number"
            min={Math.min(durationSec, entryStart + 0.5)}
            max={durationSec}
            step={0.5}
            value={entryEnd}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (!Number.isNaN(v)) {
                onEntryEndChange(Math.max(entryStart + 0.5, Math.min(durationSec, v)));
              }
            }}
          />
        </label>
        <span className="note-text">Click any bar row to scrub.</span>
      </div>

      <div className="gantt-chart">
        {/* Axis header */}
        <div className="gantt-row axis-row">
          <div className="gantt-label">Timeline (s)</div>
          <div className="gantt-track axis-track" onClick={handleTrackClick}>
            {AXIS_TICKS.filter((t) => t <= durationSec).map((tick) => (
              <span
                key={tick}
                className="axis-tick-label mono"
                style={{ left: pct(tick) }}
              >
                {tick}s
              </span>
            ))}
          </div>
        </div>

        {/* B Main Crossing + Crimson Gap Row */}
        <div className="gantt-row">
          <div className="gantt-label">
            B Main Crossing
            <span className="sub-label mono">
              {entryStart.toFixed(1)}–{entryEnd.toFixed(1)}s
            </span>
          </div>
          <div className="gantt-track" onClick={handleTrackClick}>
            {AXIS_TICKS.filter((t) => t <= durationSec).map((tick) => (
              <span
                key={tick}
                className="grid-line"
                style={{ left: pct(tick) }}
              />
            ))}
            <div
              className="crossing-bar"
              style={{
                left: pct(entryStart),
                width: pct(entryEnd - entryStart),
              }}
              title={`B Main crossing ${entryStart.toFixed(1)}s–${entryEnd.toFixed(1)}s`}
            />
            {(timeline?.gap_windows ?? []).map((gap, i) => (
              <div
                key={`${gap.start_sec}-${i}`}
                className="gap-bar"
                style={{
                  left: pct(gap.start_sec),
                  width: pct(gap.duration_sec),
                }}
                title={`Exposed gap ${gap.start_sec.toFixed(1)}s–${gap.end_sec.toFixed(1)}s: ${gap.reason}`}
                onClick={(e) => {
                  e.stopPropagation();
                  onScrub(gap.start_sec);
                  onInspectGap?.(gap);
                }}
              />
            ))}
            <div className="playhead" style={{ left: pct(currentTime) }} />
          </div>
        </div>

        {/* Per-agent smoke rows */}
        {(timeline?.smokes ?? []).length === 0 ? (
          <div className="gantt-row">
            <div className="gantt-label muted">No Smokes</div>
            <div className="gantt-track empty-track" onClick={handleTrackClick}>
              <span className="note-text">
                Click on the tactical map above to place a Manual Estimate smoke.
              </span>
              <div className="playhead" style={{ left: pct(currentTime) }} />
            </div>
          </div>
        ) : (
          (timeline?.smokes ?? []).map((smoke, idx) => {
            const clippedEnd = Math.min(durationSec, smoke.t_end);
            const width = Math.max(0, clippedEnd - smoke.t_start);
            return (
              <div className="gantt-row" key={smoke.id}>
                <div className="gantt-label">
                  #{idx + 1} {smoke.agent}
                  <span className="sub-label mono">
                    {smoke.duration_sec.toFixed(2)}s{smoke.is_fuel_based ? " fuel" : ""}
                  </span>
                </div>
                <div className="gantt-track" onClick={handleTrackClick}>
                  {AXIS_TICKS.filter((t) => t <= durationSec).map((tick) => (
                    <span
                      key={tick}
                      className="grid-line"
                      style={{ left: pct(tick) }}
                    />
                  ))}
                  <div
                    className={`smoke-bar ${smoke.is_fuel_based ? "fuel" : ""}`}
                    style={{
                      left: pct(smoke.t_start),
                      width: pct(width),
                    }}
                    title={`${smoke.label} · ${smoke.agent} (${smoke.t_start.toFixed(1)}s–${smoke.t_end.toFixed(1)}s)`}
                  >
                    <span className="bar-text">
                      {smoke.t_start.toFixed(1)}–{smoke.t_end.toFixed(1)}s · Manual Estimate
                    </span>
                  </div>
                  <div className="playhead" style={{ left: pct(currentTime) }} />
                </div>
              </div>
            );
          })
        )}
      </div>

      {/* Gap window callouts */}
      {timeline && timeline.gap_windows.length > 0 && (
        <div className="gap-list">
          {timeline.gap_windows.map((gap, i) => (
            <button
              key={`${gap.start_sec}-${gap.end_sec}-${i}`}
              type="button"
              className="gap-callout"
              onClick={() => {
                onScrub(gap.start_sec);
                onInspectGap?.(gap);
              }}
            >
              <span className="mono text-crimson">
                {gap.start_sec.toFixed(1)}s–{gap.end_sec.toFixed(1)}s ({gap.duration_sec.toFixed(1)}s)
              </span>
              <span>
                {gap.reason} · max {gap.max_exposed_angle_deg.toFixed(1)}°
              </span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
