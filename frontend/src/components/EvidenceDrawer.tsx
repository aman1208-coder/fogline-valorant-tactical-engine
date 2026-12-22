import type { EvidenceDrawerState } from "../types";

interface EvidenceDrawerProps {
  evidence: EvidenceDrawerState | null;
  onClose: () => void;
  onScrub?: (timeSec: number) => void;
}

export default function EvidenceDrawer({
  evidence,
  onClose,
  onScrub,
}: EvidenceDrawerProps) {
  if (!evidence) return null;

  const isReal = evidence.dataMode === "real_local";

  return (
    <div
      className="drawer-backdrop"
      role="dialog"
      aria-modal="true"
      aria-label="Evidence drawer"
      onClick={onClose}
    >
      <aside
        className="evidence-drawer"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="drawer-header">
          <div className="drawer-title-group">
            <span className={`mode-badge ${evidence.dataMode}`}>
              {isReal
                ? "REAL LOCAL"
                : evidence.isSimulationTest
                  ? "SYNTHETIC · SIMULATION TEST"
                  : "SYNTHETIC"}
            </span>
            <h2>{evidence.title}</h2>
          </div>
          <button
            type="button"
            className="btn tiny"
            onClick={onClose}
            aria-label="Close evidence drawer"
          >
            Close
          </button>
        </div>

        <p className="drawer-summary">{evidence.summary}</p>

        {evidence.sampleCountLabel && (
          <div className="drawer-meta-row">
            <span className="pill">{evidence.sampleCountLabel}</span>
            <span className="note-text">
              Zero footstep assumptions · Observable events only
            </span>
          </div>
        )}

        {evidence.note && <p className="note-text drawer-note">{evidence.note}</p>}

        <div className="drawer-rows">
          {evidence.rows.length === 0 ? (
            <p className="note-text">No evidence records for this item.</p>
          ) : (
            evidence.rows.map((row) => {
              const clickable = row.scrubbable && row.timestampSec !== undefined && onScrub;
              return (
                <div
                  key={row.id}
                  className={`evidence-row ${row.tone ?? "default"} ${
                    clickable ? "clickable" : ""
                  }`}
                  onClick={() => {
                    if (clickable && row.timestampSec !== undefined && onScrub) {
                      onScrub(row.timestampSec);
                    }
                  }}
                >
                  <div className="evidence-row-top">
                    <span className="mono evidence-tag">{row.tag}</span>
                    <span className="mono evidence-ref">{row.roundRef}</span>
                    {row.timestampSec !== undefined && (
                      <span className="mono evidence-time">
                        @{row.timestampSec.toFixed(1)}s
                      </span>
                    )}
                  </div>
                  <div className="evidence-detail">{row.detail}</div>
                </div>
              );
            })
          )}
        </div>
      </aside>
    </div>
  );
}
