import type { MouseEvent } from "react";
import type { DefenderEvent, ManualSmoke, RoundState, Vec2 } from "../types";

interface TacticalCanvasProps {
  round: RoundState | null;
  currentTime: number;
  manualSmoke: ManualSmoke | null;
  onPlaceSmoke: (position: Vec2) => void;
}

const VIEW_SIZE = 1000;

const CATEGORY_COLOR: Record<DefenderEvent["category"], string> = {
  round_start: "#94a3b8",
  ability: "#22d3ee",
  damage: "#f59e0b",
  kill: "#f43f5e",
  bomb: "#fb923c",
  orb: "#a78bfa",
};

export function getSmokeStatus(smoke: ManualSmoke, currentTime: number) {
  const end = smoke.cast_time_sec + smoke.duration_sec;
  if (currentTime < smoke.cast_time_sec) {
    return { status: "pending" as const, remaining: smoke.duration_sec };
  }
  if (currentTime < end) {
    return { status: "active" as const, remaining: Math.max(0, end - currentTime) };
  }
  return { status: "expired" as const, remaining: 0 };
}

export default function TacticalCanvas({
  round,
  currentTime,
  manualSmoke,
  onPlaceSmoke,
}: TacticalCanvasProps) {
  const isRealLocal = round?.data_mode === "real_local";
  const pastEvents = round
    ? round.events.filter((ev) => ev.t_sec <= currentTime)
    : [];
  const latestEvent =
    pastEvents.length > 0 ? pastEvents[pastEvents.length - 1] : null;
  const dtSinceEvent = latestEvent
    ? Math.max(0, currentTime - latestEvent.t_sec)
    : 0;
  const uncertaintyRadius = latestEvent?.alive
    ? 18 + Math.min(dtSinceEvent * 26, 260)
    : 0;

  const handleSvgClick = (event: MouseEvent<SVGSVGElement>) => {
    const svg = event.currentTarget;
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return;

    const scale = Math.min(rect.width / VIEW_SIZE, rect.height / VIEW_SIZE);
    const offsetX = (rect.width - VIEW_SIZE * scale) / 2;
    const offsetY = (rect.height - VIEW_SIZE * scale) / 2;
    const nx = Math.max(
      0,
      Math.min(1, (event.clientX - rect.left - offsetX) / (VIEW_SIZE * scale))
    );
    const ny = Math.max(
      0,
      Math.min(1, (event.clientY - rect.top - offsetY) / (VIEW_SIZE * scale))
    );

    onPlaceSmoke({
      x: Math.round(nx * 1000 * 10) / 10,
      y: Math.round(ny * 1000 * 10) / 10,
      nx,
      ny,
    });
  };

  const smokeInfo = manualSmoke ? getSmokeStatus(manualSmoke, currentTime) : null;

  return (
    <svg
      className="tactical-svg"
      viewBox={`0 0 ${VIEW_SIZE} ${VIEW_SIZE}`}
      onClick={handleSvgClick}
      role="img"
      aria-label="FogLine tactical map canvas"
    >
      <defs>
        <pattern
          id="tactical-grid"
          width="50"
          height="50"
          patternUnits="userSpaceOnUse"
        >
          <path
            d="M 50 0 L 0 0 0 50"
            fill="none"
            stroke="#162032"
            strokeWidth="1"
          />
        </pattern>
        <radialGradient id="uncertainty-grad" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#22d3ee" stopOpacity="0.18" />
          <stop offset="80%" stopColor="#22d3ee" stopOpacity="0.06" />
          <stop offset="100%" stopColor="#22d3ee" stopOpacity="0.02" />
        </radialGradient>
        <radialGradient id="smoke-grad" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stopColor="#cbd5e1" stopOpacity="0.72" />
          <stop offset="72%" stopColor="#64748b" stopOpacity="0.58" />
          <stop offset="100%" stopColor="#475569" stopOpacity="0.28" />
        </radialGradient>
      </defs>

      <rect width={VIEW_SIZE} height={VIEW_SIZE} fill="#070b12" />
      <rect width={VIEW_SIZE} height={VIEW_SIZE} fill="url(#tactical-grid)" />

      {/* Original schematic B Sector geometry (B Main / B Site / Market / CT Spawn) */}
      <g opacity={isRealLocal ? 0.16 : 1}>
        {/* Floor zones */}
        {/* B Main corridor */}
        <polygon
          points="70,510 340,510 340,650 70,650"
          fill="#101a2a"
          stroke="#26354d"
          strokeWidth="2"
        />
        {/* B Site arena */}
        <polygon
          points="340,470 720,470 720,830 340,830"
          fill="#0f1b2d"
          stroke="#2f4361"
          strokeWidth="2.5"
        />
        {/* Market room */}
        <polygon
          points="450,240 670,240 670,470 450,470"
          fill="#111d30"
          stroke="#26354d"
          strokeWidth="2"
        />
        {/* CT Spawn connector & area */}
        <polygon
          points="670,130 930,130 930,360 720,360 720,470 670,470"
          fill="#101a2a"
          stroke="#26354d"
          strokeWidth="2"
        />

        {/* Plant zone outline inside B Site */}
        <rect
          x="455"
          y="580"
          width="170"
          height="155"
          rx="8"
          fill="rgba(245, 158, 11, 0.06)"
          stroke="rgba(245, 158, 11, 0.45)"
          strokeDasharray="8 6"
          strokeWidth="2"
        />

        {/* Schematic cover blocks */}
        <rect x="515" y="625" width="52" height="58" rx="4" fill="#1e293b" stroke="#3b4f6e" strokeWidth="2" />
        <rect x="370" y="720" width="66" height="44" rx="4" fill="#1e293b" stroke="#3b4f6e" strokeWidth="2" />
        <rect x="520" y="315" width="44" height="44" rx="4" fill="#1e293b" stroke="#3b4f6e" strokeWidth="2" />

        {/* Wall lines with doorway openings */}
        <g stroke="#475569" strokeWidth="7" strokeLinecap="square">
          {/* Outer B Main */}
          <line x1="70" y1="510" x2="340" y2="510" />
          <line x1="70" y1="650" x2="340" y2="650" />
          {/* Choke B Main -> B Site */}
          <line x1="340" y1="470" x2="340" y2="525" />
          <line x1="340" y1="635" x2="340" y2="830" />
          {/* B Site outer */}
          <line x1="340" y1="830" x2="720" y2="830" />
          <line x1="720" y1="470" x2="720" y2="830" />
          {/* Market doorway to B Site */}
          <line x1="340" y1="470" x2="505" y2="470" />
          <line x1="600" y1="470" x2="670" y2="470" />
          {/* Market walls */}
          <line x1="450" y1="240" x2="450" y2="470" />
          <line x1="450" y1="240" x2="670" y2="240" />
          {/* Market doorway to CT */}
          <line x1="670" y1="240" x2="670" y2="295" />
          <line x1="670" y1="365" x2="670" y2="470" />
          {/* CT Spawn */}
          <line x1="670" y1="130" x2="930" y2="130" />
          <line x1="930" y1="130" x2="930" y2="360" />
          <line x1="720" y1="360" x2="930" y2="360" />
        </g>

        {/* Callout labels */}
        <g fill="#64748b" fontFamily="ui-monospace, monospace" fontWeight="700" letterSpacing="2">
          <text x="115" y="588" fontSize="22">B MAIN</text>
          <text x="488" y="610" fontSize="20" fill="#d97706" opacity="0.85">B SITE</text>
          <text x="498" y="292" fontSize="21">MARKET</text>
          <text x="738" y="218" fontSize="21">CT SPAWN</text>
        </g>
      </g>

      {/* Real-local map coordinate badge */}
      {isRealLocal && round && (
        <g>
          <rect
            x="24"
            y="24"
            width="360"
            height="58"
            rx="8"
            fill="rgba(17, 24, 39, 0.9)"
            stroke="rgba(16, 185, 129, 0.45)"
          />
          <text
            x="40"
            y="49"
            fill="#6ee7b7"
            fontSize="14"
            fontWeight="700"
            fontFamily="ui-monospace, monospace"
          >
            REAL COORDINATE FRAME · {round.map_name.toUpperCase()}
          </text>
          <text
            x="40"
            y="69"
            fill="#94a3b8"
            fontSize="12"
            fontFamily="ui-monospace, monospace"
          >
            Series {round.series_id} · Round {round.round_number} (schematic muted)
          </text>
        </g>
      )}

      {/* Past event trail */}
      {pastEvents.length > 1 && (
        <polyline
          points={pastEvents
            .map((ev) => `${ev.position.nx * VIEW_SIZE},${ev.position.ny * VIEW_SIZE}`)
            .join(" ")}
          fill="none"
          stroke="rgba(34, 211, 238, 0.35)"
          strokeWidth="2.5"
          strokeDasharray="6 6"
        />
      )}

      {/* Past observable event nodes */}
      {pastEvents.slice(0, -1).map((ev) => {
        const cx = ev.position.nx * VIEW_SIZE;
        const cy = ev.position.ny * VIEW_SIZE;
        return (
          <g key={ev.event_id}>
            <circle
              cx={cx}
              cy={cy}
              r="7"
              fill={CATEGORY_COLOR[ev.category]}
              opacity="0.7"
              stroke="#0a0f18"
              strokeWidth="2"
            />
            <text
              x={cx + 12}
              y={cy + 4}
              fill="#94a3b8"
              fontSize="12"
              fontFamily="ui-monospace, monospace"
            >
              {ev.t_sec.toFixed(1)}s
            </text>
          </g>
        );
      })}

      {/* Expanding uncertainty circle & current defender event-time marker */}
      {latestEvent && round && (
        <g>
          {latestEvent.alive && (
            <circle
              cx={latestEvent.position.nx * VIEW_SIZE}
              cy={latestEvent.position.ny * VIEW_SIZE}
              r={uncertaintyRadius}
              fill="url(#uncertainty-grad)"
              stroke="#22d3ee"
              strokeWidth="2"
              strokeDasharray="7 5"
              opacity={0.85}
            />
          )}

          {latestEvent.alive ? (
            <circle
              cx={latestEvent.position.nx * VIEW_SIZE}
              cy={latestEvent.position.ny * VIEW_SIZE}
              r="11"
              fill={CATEGORY_COLOR[latestEvent.category]}
              stroke="#f8fafc"
              strokeWidth="3"
            />
          ) : (
            <g
              stroke="#f43f5e"
              strokeWidth="4"
              strokeLinecap="round"
            >
              <line
                x1={latestEvent.position.nx * VIEW_SIZE - 10}
                y1={latestEvent.position.ny * VIEW_SIZE - 10}
                x2={latestEvent.position.nx * VIEW_SIZE + 10}
                y2={latestEvent.position.ny * VIEW_SIZE + 10}
              />
              <line
                x1={latestEvent.position.nx * VIEW_SIZE + 10}
                y1={latestEvent.position.ny * VIEW_SIZE - 10}
                x2={latestEvent.position.nx * VIEW_SIZE - 10}
                y2={latestEvent.position.ny * VIEW_SIZE + 10}
              />
            </g>
          )}

          <text
            x={latestEvent.position.nx * VIEW_SIZE + 16}
            y={latestEvent.position.ny * VIEW_SIZE - 8}
            fill="#f8fafc"
            fontSize="14"
            fontWeight="700"
            fontFamily="ui-monospace, monospace"
          >
            {round.defender_name} · {round.defender_agent}
          </text>
          <text
            x={latestEvent.position.nx * VIEW_SIZE + 16}
            y={latestEvent.position.ny * VIEW_SIZE + 11}
            fill={latestEvent.alive ? "#67e8f9" : "#fda4af"}
            fontSize="12"
            fontFamily="ui-monospace, monospace"
          >
            {latestEvent.alive
              ? `Last event @ ${latestEvent.t_sec.toFixed(1)}s (Δt ${dtSinceEvent.toFixed(1)}s)`
              : `Eliminated @ ${latestEvent.t_sec.toFixed(1)}s`}
          </text>
        </g>
      )}

      {/* Manual smoke estimate */}
      {manualSmoke && smokeInfo && (
        <g pointerEvents="none">
          {smokeInfo.status === "active" && (
            <>
              <circle
                cx={manualSmoke.position.nx * VIEW_SIZE}
                cy={manualSmoke.position.ny * VIEW_SIZE}
                r="58"
                fill="url(#smoke-grad)"
                stroke="#e2e8f0"
                strokeWidth="2.5"
              />
              <circle
                cx={manualSmoke.position.nx * VIEW_SIZE}
                cy={manualSmoke.position.ny * VIEW_SIZE}
                r="4"
                fill="#f8fafc"
              />
            </>
          )}
          {smokeInfo.status === "pending" && (
            <circle
              cx={manualSmoke.position.nx * VIEW_SIZE}
              cy={manualSmoke.position.ny * VIEW_SIZE}
              r="58"
              fill="rgba(245, 158, 11, 0.08)"
              stroke="#f59e0b"
              strokeWidth="2"
              strokeDasharray="8 6"
            />
          )}
          {smokeInfo.status === "expired" && (
            <circle
              cx={manualSmoke.position.nx * VIEW_SIZE}
              cy={manualSmoke.position.ny * VIEW_SIZE}
              r="58"
              fill="none"
              stroke="#64748b"
              strokeWidth="2"
              strokeDasharray="4 6"
              opacity="0.7"
            />
          )}
          <rect
            x={Math.min(720, Math.max(12, manualSmoke.position.nx * VIEW_SIZE - 120))}
            y={Math.max(14, manualSmoke.position.ny * VIEW_SIZE - 86)}
            width="240"
            height="22"
            rx="4"
            fill="rgba(10, 15, 24, 0.88)"
            stroke="rgba(148, 163, 184, 0.45)"
          />
          <text
            x={Math.min(840, Math.max(132, manualSmoke.position.nx * VIEW_SIZE))}
            y={Math.max(29, manualSmoke.position.ny * VIEW_SIZE - 71)}
            textAnchor="middle"
            fill={
              smokeInfo.status === "active"
                ? "#f8fafc"
                : smokeInfo.status === "pending"
                  ? "#fde68a"
                  : "#94a3b8"
            }
            fontSize="12"
            fontWeight="700"
            fontFamily="ui-monospace, monospace"
          >
            {smokeInfo.status === "active"
              ? `Manual Estimate · ${manualSmoke.agent} (${smokeInfo.remaining.toFixed(1)}s left)`
              : smokeInfo.status === "pending"
                ? `Manual Estimate · Pending @ ${manualSmoke.cast_time_sec.toFixed(1)}s`
                : "Manual Estimate · Expired"}
          </text>
        </g>
      )}
    </svg>
  );
}
