import type { DeceptionSimulateResponse, RotationTrigger } from "../types";

interface DeceptionPanelProps {
  simulation: DeceptionSimulateResponse | null;
  currentTime: number;
  durationSec: number;
  fakeSmokeEnabled: boolean;
  onToggleFakeSmoke: (enabled: boolean) => void;
  fakeSmokeTime: number;
  onFakeSmokeTimeChange: (t: number) => void;
  tau: number;
  onTauChange: (val: number) => void;
  decayLambda: number;
  onDecayLambdaChange: (val: number) => void;
  onScrub: (t: number) => void;
  onInspectTrigger?: (trigger: RotationTrigger) => void;
}

const CHART_W = 540;
const CHART_H = 190;
const PAD_L = 40;
const PAD_R = 16;
const PAD_T = 18;
const PAD_B = 26;

export default function DeceptionPanel({
  simulation,
  currentTime,
  durationSec,
  fakeSmokeEnabled,
  onToggleFakeSmoke,
  fakeSmokeTime,
  onFakeSmokeTimeChange,
  tau,
  onTauChange,
  decayLambda,
  onDecayLambdaChange,
  onScrub,
  onInspectTrigger,
}: DeceptionPanelProps) {
  const plotW = CHART_W - PAD_L - PAD_R;
  const plotH = CHART_H - PAD_T - PAD_B;

  const pointsWith = simulation?.with_decoy.points ?? [];
  const pointsBase = simulation?.baseline.points ?? [];
  const maxVal = Math.max(
    tau * 1.25,
    1.5,
    ...pointsWith.flatMap((p) => [p.s_a, p.s_b]),
    ...pointsBase.flatMap((p) => [p.s_a, p.s_b])
  );

  const sx = (t: number) => PAD_L + (t / durationSec) * plotW;
  const sy = (v: number) => PAD_T + plotH - (Math.min(v, maxVal) / maxVal) * plotH;

  const toPolyline = (pts: { t_sec: number }[], getter: (p: never) => number) =>
    pts
      .map((p) => `${sx(p.t_sec).toFixed(1)},${sy(getter(p as never)).toFixed(1)}`)
      .join(" ");

  const tauY = sy(tau);
  const currentIdx = pointsWith.length
    ? pointsWith.reduce(
        (bestIdx, pt, idx) =>
          Math.abs(pt.t_sec - currentTime) <
          Math.abs(pointsWith[bestIdx].t_sec - currentTime)
            ? idx
            : bestIdx,
        0
      )
    : -1;

  const curBase = currentIdx >= 0 ? pointsBase[currentIdx] : null;
  const curDecoy = currentIdx >= 0 ? pointsWith[currentIdx] : null;
  const curDelta =
    currentIdx >= 0 ? simulation?.belief_delta[currentIdx] ?? null : null;

  return (
    <section className="card phase2-card">
      <div className="card-title-row wrap">
        <div className="title-cluster">
          <h2>Deception &amp; Site Suspicion Model</h2>
          <span className="pill pending">MODEL ASSUMPTION</span>
        </div>
        <span
          className={`pill ${
            simulation?.decoy_triggered_rotation ? "active" : ""
          }`}
        >
          {simulation?.decoy_triggered_rotation
            ? "ROTATION TRIGGERED"
            : "NO DECOY ROTATION"}
        </span>
      </div>

      <p className="note-text">
        {simulation?.assumption_note ??
          "Model Assumption: τ and λ are adjustable heuristic parameters (not fitted from training matches). Driven strictly by observable events — zero footsteps."}
      </p>

      <div className="deception-controls">
        <label className="toggle-row">
          <input
            type="checkbox"
            checked={fakeSmokeEnabled}
            onChange={(e) => onToggleFakeSmoke(e.target.checked)}
          />
          <span>Inject Fake Smoke on Site A (Manual Estimate)</span>
        </label>

        <div className="slider-grid">
          <label className="slider-field">
            <span>
              Fake Smoke Time: <strong className="mono">{fakeSmokeTime.toFixed(1)}s</strong>
            </span>
            <input
              type="range"
              min={0}
              max={durationSec}
              step={0.5}
              disabled={!fakeSmokeEnabled}
              value={fakeSmokeTime}
              onChange={(e) => onFakeSmokeTimeChange(Number(e.target.value))}
            />
          </label>

          <label className="slider-field">
            <span>
              τ Threshold <em className="assumption-tag">(Model Assumption)</em>:{" "}
              <strong className="mono">{tau.toFixed(2)}</strong>
            </span>
            <input
              type="range"
              min={0.4}
              max={2.5}
              step={0.05}
              value={tau}
              onChange={(e) => onTauChange(Number(e.target.value))}
            />
          </label>

          <label className="slider-field">
            <span>
              λ Decay <em className="assumption-tag">(Model Assumption)</em>:{" "}
              <strong className="mono">{decayLambda.toFixed(2)}</strong>
            </span>
            <input
              type="range"
              min={0.02}
              max={0.4}
              step={0.01}
              value={decayLambda}
              onChange={(e) => onDecayLambdaChange(Number(e.target.value))}
            />
          </label>
        </div>
      </div>

      {/* SVG Suspicion Chart */}
      <div className="chart-wrap">
        <svg
          className="suspicion-svg"
          viewBox={`0 0 ${CHART_W} ${CHART_H}`}
          role="img"
          aria-label="Site suspicion curves S_A(t) and S_B(t)"
          onClick={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            if (!rect.width) return;
            const svgX = ((e.clientX - rect.left) / rect.width) * CHART_W;
            const t = Math.max(
              0,
              Math.min(durationSec, ((svgX - PAD_L) / plotW) * durationSec)
            );
            onScrub(Math.round(t * 10) / 10);
          }}
        >
          <rect width={CHART_W} height={CHART_H} rx="6" fill="#070b12" />

          {/* Grid lines */}
          {[0, 0.5, 1.0, 1.5, 2.0].map((v) =>
            v <= maxVal ? (
              <g key={v}>
                <line
                  x1={PAD_L}
                  y1={sy(v)}
                  x2={CHART_W - PAD_R}
                  y2={sy(v)}
                  stroke="#162032"
                  strokeWidth="1"
                />
                <text
                  x={PAD_L - 6}
                  y={sy(v) + 4}
                  textAnchor="end"
                  fill="#64748b"
                  fontSize="10"
                  fontFamily="ui-monospace, monospace"
                >
                  {v.toFixed(1)}
                </text>
              </g>
            ) : null
          )}

          {/* X-axis ticks */}
          {[0, 5, 10, 15, 20, 25, 30, 35].map((t) => (
            <text
              key={t}
              x={sx(t)}
              y={CHART_H - 8}
              textAnchor="middle"
              fill="#64748b"
              fontSize="10"
              fontFamily="ui-monospace, monospace"
            >
              {t}s
            </text>
          ))}

          {/* Horizontal tau threshold line */}
          <line
            x1={PAD_L}
            y1={tauY}
            x2={CHART_W - PAD_R}
            y2={tauY}
            stroke="#f59e0b"
            strokeWidth="1.5"
            strokeDasharray="6 4"
          />
          <text
            x={CHART_W - PAD_R - 4}
            y={Math.max(12, tauY - 5)}
            textAnchor="end"
            fill="#fde68a"
            fontSize="10"
            fontWeight="700"
            fontFamily="ui-monospace, monospace"
          >
            τ = {tau.toFixed(2)} (Assumption)
          </text>

          {/* Baseline S_A dashed when fake smoke is toggled */}
          {fakeSmokeEnabled && pointsBase.length > 0 && (
            <polyline
              points={toPolyline(pointsBase, (p: { s_a: number }) => p.s_a)}
              fill="none"
              stroke="#fb7185"
              strokeWidth="1.5"
              strokeDasharray="4 4"
              opacity="0.55"
            />
          )}

          {/* S_B(t) curve */}
          {pointsWith.length > 0 && (
            <polyline
              points={toPolyline(pointsWith, (p: { s_b: number }) => p.s_b)}
              fill="none"
              stroke="#22d3ee"
              strokeWidth="2.2"
            />
          )}

          {/* S_A(t) curve */}
          {pointsWith.length > 0 && (
            <polyline
              points={toPolyline(pointsWith, (p: { s_a: number }) => p.s_a)}
              fill="none"
              stroke="#f43f5e"
              strokeWidth="2.4"
            />
          )}

          {/* Rotation triggered markers */}
          {(simulation?.with_decoy.rotation_triggers ?? []).map((tr, i) => {
            const x = sx(tr.t_sec);
            const y = sy(tr.suspicion_value);
            const color = tr.site === "A" ? "#f43f5e" : "#22d3ee";
            return (
              <g
                key={`${tr.site}-${tr.t_sec}-${i}`}
                style={{ cursor: "pointer" }}
                onClick={(e) => {
                  e.stopPropagation();
                  onScrub(tr.t_sec);
                  onInspectTrigger?.(tr);
                }}
              >
                <polygon
                  points={`${x},${y - 7} ${x + 6},${y} ${x},${y + 7} ${x - 6},${y}`}
                  fill={color}
                  stroke="#f8fafc"
                  strokeWidth="1.5"
                />
                <text
                  x={Math.min(CHART_W - 64, Math.max(PAD_L + 42, x))}
                  y={Math.max(12, y - 10)}
                  textAnchor="middle"
                  fill={tr.site === "A" ? "#fecdd3" : "#cffafe"}
                  fontSize="9.5"
                  fontWeight="700"
                  fontFamily="ui-monospace, monospace"
                >
                  Rot→{tr.site} @{tr.t_sec.toFixed(1)}s
                </text>
              </g>
            );
          })}

          {/* Scrubber playhead */}
          <line
            x1={sx(currentTime)}
            y1={PAD_T}
            x2={sx(currentTime)}
            y2={CHART_H - PAD_B}
            stroke="#e2e8f0"
            strokeWidth="1.5"
            opacity="0.75"
          />
        </svg>
      </div>

      <div className="legend-row">
        <span className="legend-item">
          <i className="swatch sa" /> S_A(t){fakeSmokeEnabled ? " (with fake smoke)" : ""}
        </span>
        {fakeSmokeEnabled && (
          <span className="legend-item">
            <i className="swatch sa-base" /> Baseline S_A(t)
          </span>
        )}
        <span className="legend-item">
          <i className="swatch sb" /> S_B(t)
        </span>
        <span className="legend-item">
          <i className="swatch tau" /> τ threshold
        </span>
      </div>

      {/* Baseline vs With-Fake-Smoke Belief Delta */}
      <div className="delta-grid">
        <div className="kv">
          <div className="kv-label">Baseline P(Anchor B) @{currentTime.toFixed(1)}s</div>
          <div className="kv-value mono">
            {curBase ? `${(curBase.p_anchor_b * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="kv">
          <div className="kv-label">With Fake Smoke P(Anchor B)</div>
          <div className="kv-value mono">
            {curDecoy ? `${(curDecoy.p_anchor_b * 100).toFixed(1)}%` : "—"}
          </div>
        </div>
        <div className="kv">
          <div className="kv-label">Δ P(Anchor A) Now</div>
          <div className="kv-value mono">
            {curDelta
              ? `${curDelta.delta_p_anchor_a >= 0 ? "+" : ""}${(
                  curDelta.delta_p_anchor_a * 100
                ).toFixed(1)}%`
              : "—"}
          </div>
        </div>
        <div className="kv">
          <div className="kv-label">Peak Shift → Site A</div>
          <div className="kv-value mono text-emerald">
            {simulation
              ? `+${(simulation.max_belief_shift_to_a * 100).toFixed(1)}%`
              : "—"}
          </div>
        </div>
      </div>

      {simulation && simulation.with_decoy.rotation_triggers.length > 0 && (
        <div className="trigger-badges">
          {simulation.with_decoy.rotation_triggers.map((tr, i) => (
            <button
              key={`${tr.site}-${tr.t_sec}-${i}`}
              type="button"
              className="trigger-chip"
              onClick={() => {
                onScrub(tr.t_sec);
                onInspectTrigger?.(tr);
              }}
            >
              Rotation Triggered → {tr.site} @ {tr.t_sec.toFixed(1)}s (S_{tr.site}=
              {tr.suspicion_value.toFixed(2)} &gt; {tr.threshold_tau.toFixed(2)})
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
