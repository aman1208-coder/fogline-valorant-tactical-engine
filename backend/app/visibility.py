from __future__ import annotations

import numpy as np

from app.schemas import (
    EvaluatedSmoke,
    GapWindow,
    ManualSmoke,
    TimelineEvaluateRequest,
    TimelineEvaluateResponse,
    VisibilitySample,
)
from app.smoke_config import get_smoke_configs

# Schematic B Sector walls & cover blocks in 1000x1000 canvas coordinates.
# Each row is [x1, y1, x2, y2]. Matches TacticalCanvas.tsx geometry exactly.
SCHEMATIC_WALLS = np.array(
    [
        # Outer B Main corridor
        [70.0, 510.0, 340.0, 510.0],
        [70.0, 650.0, 340.0, 650.0],
        # Choke B Main -> B Site
        [340.0, 470.0, 340.0, 525.0],
        [340.0, 635.0, 340.0, 830.0],
        # B Site outer walls
        [340.0, 830.0, 720.0, 830.0],
        [720.0, 470.0, 720.0, 830.0],
        # Market doorway wall (opening: x in [505, 600] at y=470)
        [340.0, 470.0, 505.0, 470.0],
        [600.0, 470.0, 670.0, 470.0],
        # Market interior walls
        [450.0, 240.0, 450.0, 470.0],
        [450.0, 240.0, 670.0, 240.0],
        [670.0, 240.0, 670.0, 295.0],
        [670.0, 365.0, 670.0, 470.0],
        # CT Spawn connector & perimeter (matches CT polygon east wall at x=720)
        [720.0, 360.0, 720.0, 470.0],
        [670.0, 130.0, 930.0, 130.0],
        [930.0, 130.0, 930.0, 360.0],
        [720.0, 360.0, 930.0, 360.0],
        # Cover block 1: (515,625) -> (567,683)
        [515.0, 625.0, 567.0, 625.0],
        [567.0, 625.0, 567.0, 683.0],
        [567.0, 683.0, 515.0, 683.0],
        [515.0, 683.0, 515.0, 625.0],
        # Cover block 2: (370,720) -> (436,764)
        [370.0, 720.0, 436.0, 720.0],
        [436.0, 720.0, 436.0, 764.0],
        [436.0, 764.0, 370.0, 764.0],
        [370.0, 764.0, 370.0, 720.0],
        # Cover block 3: (520,315) -> (564,359)
        [520.0, 315.0, 564.0, 315.0],
        [564.0, 315.0, 564.0, 359.0],
        [564.0, 359.0, 520.0, 359.0],
        [520.0, 359.0, 520.0, 315.0],
    ],
    dtype=np.float64,
)

VIEW_SIZE = 1000.0
ENTRY_ORIGIN = np.array([390.0, 580.0], dtype=np.float64)
RAY_ANGLE_MIN_DEG = -75.0
RAY_ANGLE_MAX_DEG = -10.0
RAY_STEP_DEG = 0.5
RADIUS_PX_PER_METER = 14.15
EPS = 1e-9


def _ray_segment_distances(
    origin: np.ndarray,
    dirs: np.ndarray,
    segments: np.ndarray,
    max_dist: float = 2000.0,
) -> np.ndarray:
    """Vectorized 2D ray-segment intersection returning nearest hit distance per ray."""
    # dirs: (R, 2), segments: (S, 4)
    p1 = segments[:, :2]  # (S, 2)
    s_vec = segments[:, 2:] - p1  # (S, 2)
    q_minus_p = p1 - origin  # (S, 2)

    # denom[r, s] = dirs[r] x s_vec[s]
    denom = dirs[:, None, 0] * s_vec[None, :, 1] - dirs[:, None, 1] * s_vec[None, :, 0]
    valid_denom = np.abs(denom) > 1e-9
    safe_denom = np.where(valid_denom, denom, 1.0)

    # t[r, s] = (q_minus_p[s] x s_vec[s]) / denom[r, s]
    q_cross_s = q_minus_p[:, 0] * s_vec[:, 1] - q_minus_p[:, 1] * s_vec[:, 0]
    t = q_cross_s[None, :] / safe_denom

    # u[r, s] = (q_minus_p[s] x dirs[r]) / denom[r, s]
    u = (
        q_minus_p[None, :, 0] * dirs[:, None, 1]
        - q_minus_p[None, :, 1] * dirs[:, None, 0]
    ) / safe_denom

    hit = valid_denom & (t >= 0.0) & (u >= 0.0) & (u <= 1.0)
    t_masked = np.where(hit, t, max_dist)
    return np.min(t_masked, axis=1)


def _ray_circle_blocks(
    origin: np.ndarray,
    dirs: np.ndarray,
    t_wall: np.ndarray,
    centers: np.ndarray,
    radii: np.ndarray,
) -> np.ndarray:
    """Vectorized 2D ray-circle blocking mask of shape (R, M)."""
    # f = origin - centers: (M, 2)
    f = origin[None, :] - centers  # (M, 2)
    b = 2.0 * (dirs @ f.T)  # (R, M)
    c = np.sum(f * f, axis=1) - radii * radii  # (M,)
    disc = b * b - 4.0 * c[None, :]  # (R, M)

    has_hit = disc >= 0.0
    sqrt_disc = np.sqrt(np.maximum(disc, 0.0))
    t1 = (-b - sqrt_disc) * 0.5
    t2 = (-b + sqrt_disc) * 0.5
    t_enter = np.maximum(t1, 0.0)

    return has_hit & (t2 > 1e-6) & (t_enter < t_wall[:, None])


def resolve_manual_smokes(manual_smokes: list[ManualSmoke]) -> list[EvaluatedSmoke]:
    configs = get_smoke_configs()
    resolved: list[EvaluatedSmoke] = []
    for idx, smoke in enumerate(manual_smokes):
        cfg = configs.get(smoke.agent.strip().lower())
        if cfg is not None:
            duration = float(cfg.duration_sec)
            radius_px = float(cfg.radius_m * RADIUS_PX_PER_METER)
            agent_name = cfg.agent
            is_fuel_based = cfg.is_fuel_based
            note = cfg.note
        else:
            duration = float(smoke.duration_sec)
            radius_px = float(4.1 * RADIUS_PX_PER_METER)
            agent_name = smoke.agent
            is_fuel_based = False
            note = "Custom smoke duration."

        cx = float(smoke.position.nx * VIEW_SIZE)
        cy = float(smoke.position.ny * VIEW_SIZE)
        t_start = float(smoke.cast_time_sec)
        resolved.append(
            EvaluatedSmoke(
                id=smoke.id or f"manual-smoke-{idx + 1}",
                label=smoke.label or "Manual Estimate",
                agent=agent_name,
                t_start=round(t_start, 3),
                t_end=round(t_start + duration, 3),
                duration_sec=round(duration, 3),
                radius_px=round(radius_px, 2),
                cx=round(cx, 2),
                cy=round(cy, 2),
                is_fuel_based=is_fuel_based,
                note=note,
            )
        )
    return resolved


def _classify_gap_reason(
    gap_start: float,
    gap_end: float,
    smokes: list[EvaluatedSmoke],
    entry_start: float,
) -> str:
    if not smokes:
        return "No smoke placed to block Market sightline during B Main crossing"
    ended_before_or_at = [
        s for s in smokes if abs(s.t_end - gap_start) <= 1.0 or s.t_end <= gap_start
    ]
    starts_after = [
        s for s in smokes if s.t_start >= gap_start and s.t_start <= gap_end + 0.5
    ]
    if ended_before_or_at and gap_start > entry_start:
        return "Smoke faded before B Main crossing finished"
    if starts_after and abs(gap_start - entry_start) <= 1e-6:
        return "Crossing started before smoke bloomed"
    if ended_before_or_at:
        return "Smoke expired before B Main crossing window began"
    return "Uncovered Market sightline during B Main crossing"


def evaluate_timeline(req: TimelineEvaluateRequest) -> TimelineEvaluateResponse:
    duration_sec = float(req.round_state.duration_sec)
    step = float(req.step_sec)
    times = np.arange(0.0, duration_sec + EPS, step, dtype=np.float64)

    angles_deg = np.arange(
        RAY_ANGLE_MIN_DEG, RAY_ANGLE_MAX_DEG + EPS, RAY_STEP_DEG, dtype=np.float64
    )
    angles_rad = np.deg2rad(angles_deg)
    dirs = np.stack([np.cos(angles_rad), np.sin(angles_rad)], axis=1)

    t_wall = _ray_segment_distances(ENTRY_ORIGIN, dirs, SCHEMATIC_WALLS)
    hit_pts = ENTRY_ORIGIN[None, :] + t_wall[:, None] * dirs
    # Wall-unblocked threat rays: rays clearing the y=470 Market doorway into Market/CT interior.
    threat_mask = (hit_pts[:, 1] < 465.0) & (
        (hit_pts[:, 0] <= 672.0) | (hit_pts[:, 1] <= 365.0)
    )
    threat_indices = np.nonzero(threat_mask)[0]

    smokes = resolve_manual_smokes(req.manual_smokes)
    num_t = len(times)
    num_threat = len(threat_indices)

    if smokes and num_threat > 0:
        centers = np.array([[s.cx, s.cy] for s in smokes], dtype=np.float64)
        radii = np.array([s.radius_px for s in smokes], dtype=np.float64)
        t_starts = np.array([s.t_start for s in smokes], dtype=np.float64)
        t_ends = np.array([s.t_end for s in smokes], dtype=np.float64)

        blocks_all = _ray_circle_blocks(ENTRY_ORIGIN, dirs, t_wall, centers, radii)
        blocks_threat = blocks_all[threat_indices, :]  # (R_threat, M)

        # active[k, m] is True when smoke m is active at times[k]
        active = (times[:, None] >= t_starts[None, :] - EPS) & (
            times[:, None] < t_ends[None, :] - EPS
        )  # (T, M)

        # covered[k, r] = any smoke m active at k that blocks threat ray r
        covered = (active[:, None, :] & blocks_threat[None, :, :]).any(axis=2)  # (T, R_threat)

        # Per-ray max t_end among active blocking smokes
        end_matrix = np.where(
            active[:, None, :] & blocks_threat[None, :, :],
            t_ends[None, None, :],
            times[:, None, None],
        )  # (T, R_threat, M)
        ray_cover_end = end_matrix.max(axis=2)  # (T, R_threat)
        cover_remaining_arr = np.maximum(0.0, ray_cover_end.min(axis=1) - times)
        exposed_angle_arr = (~covered).sum(axis=1).astype(np.float64) * RAY_STEP_DEG
    else:
        exposed_angle_arr = np.full(
            num_t, float(num_threat) * RAY_STEP_DEG, dtype=np.float64
        )
        cover_remaining_arr = np.zeros(num_t, dtype=np.float64)

    samples: list[VisibilitySample] = []
    gap_windows: list[GapWindow] = []
    run_start: float | None = None
    run_max_angle = 0.0

    entry_start = float(req.entry_start_sec)
    entry_end = float(req.entry_end_sec)

    for k, t_val in enumerate(times):
        t = round(float(t_val), 4)
        in_entry = (t >= entry_start - EPS) and (t < entry_end - EPS)
        exposed_deg = round(float(exposed_angle_arr[k]), 2)
        cover_rem = round(float(cover_remaining_arr[k]), 2)
        is_gap = bool(in_entry and exposed_deg > 0.0)

        samples.append(
            VisibilitySample(
                t_sec=t,
                in_entry_window=in_entry,
                exposed_angle_deg=exposed_deg,
                cover_remaining_s=cover_rem,
                is_gap=is_gap,
            )
        )

        if is_gap:
            if run_start is None:
                run_start = t
                run_max_angle = exposed_deg
            else:
                run_max_angle = max(run_max_angle, exposed_deg)
        elif run_start is not None:
            gap_end = min(t, entry_end)
            dur = round(gap_end - run_start, 4)
            if dur > 0.0:
                gap_windows.append(
                    GapWindow(
                        start_sec=round(run_start, 2),
                        end_sec=round(gap_end, 2),
                        duration_sec=dur,
                        max_exposed_angle_deg=round(run_max_angle, 2),
                        reason=_classify_gap_reason(
                            run_start, gap_end, smokes, entry_start
                        ),
                    )
                )
            run_start = None
            run_max_angle = 0.0

    if run_start is not None:
        gap_end = entry_end
        dur = round(gap_end - run_start, 4)
        if dur > 0.0:
            gap_windows.append(
                GapWindow(
                    start_sec=round(run_start, 2),
                    end_sec=round(gap_end, 2),
                    duration_sec=dur,
                    max_exposed_angle_deg=round(run_max_angle, 2),
                    reason=_classify_gap_reason(
                        run_start, gap_end, smokes, entry_start
                    ),
                )
            )

    total_gap_sec = round(sum(g.duration_sec for g in gap_windows), 4)
    entry_angles = [s.exposed_angle_deg for s in samples if s.in_entry_window]
    max_exposed = max(entry_angles, default=0.0)

    return TimelineEvaluateResponse(
        data_mode=req.round_state.data_mode,
        entry_start_sec=entry_start,
        entry_end_sec=entry_end,
        step_sec=step,
        smokes=smokes,
        samples=samples,
        gap_windows=gap_windows,
        total_gap_sec=total_gap_sec,
        max_exposed_angle_deg=round(max_exposed, 2),
        crossing_fully_covered=len(gap_windows) == 0,
    )
