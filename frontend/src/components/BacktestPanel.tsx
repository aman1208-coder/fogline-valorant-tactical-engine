import type { BacktestResponse, DataMode, EvidenceDrawerState } from "../types";

interface BacktestPanelProps {
  mode: DataMode;
  result: BacktestResponse | null;
  loading: boolean;
  error: string | null;
  onRunBacktest: () => void;
  onOpenEvidence: (drawer: EvidenceDrawerState) => void;
}

const fmtPct = (v: number) => `${(v * 100).toFixed(1)}%`;

export default function BacktestPanel({
  mode,
  result,
  loading,
  error,
  onRunBacktest,
  onOpenEvidence,
}: BacktestPanelProps) {
  const isReal = mode === "real_local";

  const handleInspectCheckA = () => {
    if (!result) return;
    const ca = result.check_a;
    onOpenEvidence({
      title: "Check A — Defender Position Forecast",
      dataMode: result.data_mode,
      isSimulationTest: result.is_simulation_test,
      summary: `Evaluated strictly on held-out Test matches (dt in ${ca.delta_t_range_sec[0]}–${ca.delta_t_range_sec[1]}s, tuned diffusion weight ${ca.tuned_diffusion_weight}).`,
      sampleCountLabel: `n = ${ca.sample_count} test transitions`,
      note: result.disclaimer,
      rows: [ca.model, ca.uniform_baseline, ca.spot_frequency_baseline].map(
        (m, idx) => ({
          id: `ca-${idx}`,
          tag: m.name,
          roundRef: `Test split (${result.split.test_series_ids.length} series)`,
          detail: `Brier ${m.brier_score.toFixed(4)} · Log-loss ${m.log_loss.toFixed(4)} · Top-1 ${m.top1_hits}/${m.sample_count} (${fmtPct(m.top1_coverage)}) · Top-2 ${m.top2_hits}/${m.sample_count} (${fmtPct(m.top2_coverage)})`,
          tone: idx === 0 ? "emerald" : "default",
        })
      ),
    });
  };

  const handleInspectCheckB = () => {
    if (!result) return;
    const cb = result.check_b;
    onOpenEvidence({
      title: "Check B — Fake-Smoke / Rotation Evidence",
      dataMode: result.data_mode,
      isSimulationTest: result.is_simulation_test,
      summary: `Precision ${cb.tp}/${cb.tp + cb.fp} (${fmtPct(cb.precision)}) · Recall ${cb.tp}/${cb.tp + cb.fn} (${fmtPct(cb.recall)}) · Base Rate ${cb.tp + cb.fn}/${cb.sample_count} (${fmtPct(cb.base_rate)}).`,
      sampleCountLabel: `n = ${cb.sample_count} test rounds (τ=${cb.tuned_tau.toFixed(2)})`,
      note: `Fake: ${cb.definitions.fake_definition} Rotation: ${cb.definitions.rotation_definition}`,
      rows: cb.evidence.map((ev, idx) => ({
        id: `cb-${ev.series_id}-${ev.round_number}-${idx}`,
        tag: ev.outcome,
        roundRef: `${ev.series_id} · R${ev.round_number}`,
        timestampSec: ev.event_time_sec,
        detail: ev.summary,
        tone:
          ev.outcome === "TP"
            ? "emerald"
            : ev.outcome === "FP" || ev.outcome === "FN"
              ? "crimson"
              : "default",
      })),
    });
  };

  return (
    <section className="card phase2-card backtest-panel">
      <div className="card-title-row wrap">
        <div className="title-cluster">
          <h2>Phase 3 Backtest (Whole-Match 60 / 20 / 20 Split)</h2>
          <span className={`mode-badge ${mode}`}>
            {isReal ? "REAL LOCAL" : "SYNTHETIC · SIMULATION TEST"}
          </span>
        </div>
        <button
          type="button"
          className="btn primary"
          disabled={loading}
          onClick={onRunBacktest}
        >
          {loading
            ? "Running Backtest..."
            : isReal
              ? "Run Real Local Backtest (max 15 series)"
              : "Run Simulation Test"}
        </button>
      </div>

      {error && <div className="error-banner">{error}</div>}

      {!result ? (
        <p className="note-text">
          Runs deterministic whole-match splitting (sorted <code>series_id</code>:
          Train 60%, Val 20%, Test 20%) with zero round leakage. Click the button
          above to measure Check A (position forecast vs. Uniform &amp; Historical
          Spot Frequency) and Check B (pre-registered fake/rotation Precision,
          Recall, and Base Rate).
        </p>
      ) : (
        <>
          <div className="backtest-meta">
            <p className="note-text">{result.disclaimer}</p>
            <div className="split-pills mono">
              <span className="pill">
                Train: {result.split.train_series_ids.length} series ({result.split.train_rounds}r)
              </span>
              <span className="pill">
                Val: {result.split.val_series_ids.length} series ({result.split.val_rounds}r)
              </span>
              <span className="pill active">
                Test: {result.split.test_series_ids.length} series ({result.split.test_rounds}r)
              </span>
            </div>
          </div>

          <div className="backtest-grid">
            {/* Check A Table */}
            <div className="backtest-box">
              <div className="card-title-row">
                <h3>Check A · Defender Position Forecast</h3>
                <button
                  type="button"
                  className="btn tiny"
                  onClick={handleInspectCheckA}
                >
                  Inspect (n={result.check_a.sample_count})
                </button>
              </div>
              <table className="metrics-table">
                <thead>
                  <tr>
                    <th>Method</th>
                    <th>Brier ↓</th>
                    <th>Log-Loss ↓</th>
                    <th>Top-1</th>
                    <th>Top-2</th>
                  </tr>
                </thead>
                <tbody>
                  {[
                    result.check_a.model,
                    result.check_a.uniform_baseline,
                    result.check_a.spot_frequency_baseline,
                  ].map((m, idx) => (
                    <tr key={m.name} className={idx === 0 ? "model-row" : ""}>
                      <td>{m.name}</td>
                      <td className="mono">{m.brier_score.toFixed(4)}</td>
                      <td className="mono">{m.log_loss.toFixed(4)}</td>
                      <td className="mono">
                        {fmtPct(m.top1_coverage)} ({m.top1_hits}/{m.sample_count})
                      </td>
                      <td className="mono">
                        {fmtPct(m.top2_coverage)} ({m.top2_hits}/{m.sample_count})
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="note-text">
                Actual measured test scores across {result.check_a.zones.length} walkable
                zones (dt {result.check_a.delta_t_range_sec[0]}–{result.check_a.delta_t_range_sec[1]}s).
                Spot frequency fitted strictly on Train.
              </p>
            </div>

            {/* Check B Cards */}
            <div className="backtest-box">
              <div className="card-title-row">
                <h3>Check B · Fake-Smoke / Rotation Detection</h3>
                <button
                  type="button"
                  className="btn tiny"
                  onClick={handleInspectCheckB}
                >
                  Evidence ({result.check_b.evidence.length})
                </button>
              </div>

              <div className="checkb-cards">
                <div className="kv">
                  <div className="kv-label">Precision TP/(TP+FP)</div>
                  <div className="kv-value mono">
                    {fmtPct(result.check_b.precision)}
                  </div>
                </div>
                <div className="kv">
                  <div className="kv-label">Recall TP/(TP+FN)</div>
                  <div className="kv-value mono">
                    {fmtPct(result.check_b.recall)}
                  </div>
                </div>
                <div className="kv">
                  <div className="kv-label">Base Rate (Rotate Anyway)</div>
                  <div className="kv-value mono">
                    {fmtPct(result.check_b.base_rate)}
                  </div>
                </div>
              </div>

              <div className="confusion-row mono">
                <span className="pill active">TP {result.check_b.tp}</span>
                <span className="pill crimson">FP {result.check_b.fp}</span>
                <span className="pill pending">FN {result.check_b.fn}</span>
                <span className="pill">TN {result.check_b.tn}</span>
                <span className="pill">n = {result.check_b.sample_count}</span>
                <span className="pill">
                  fakes = {result.check_b.fake_round_count}
                </span>
                <span className="pill">τ = {result.check_b.tuned_tau.toFixed(2)}</span>
              </div>

              <p className="note-text">
                <strong>Fake:</strong> {result.check_b.definitions.fake_definition}{" "}
                <strong>Rotation:</strong> {result.check_b.definitions.rotation_definition}
              </p>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
