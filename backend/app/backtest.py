from __future__ import annotations

import csv
import json
import math
import random
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

try:
    from compression import zstd
except ImportError:
    import zstandard as zstd  # type: ignore[no-redef]

from app.grid_parser import (
    OBSERVABLE_EVENT_CATEGORY,
    get_data_dir,
    load_ability_supplements,
)
from app.schemas import (
    BacktestEvidenceItem,
    BacktestResponse,
    CheckAResult,
    CheckBResult,
    PositionModelMetrics,
    PreRegisteredDefinitions,
    SiteId,
    SplitSummary,
)
from app.suspicion import OBSERVABLE_WEIGHTS, SOUND_TOKENS, run_suspicion_trace

# 6 walkable macro-zones (3 columns x 2 rows) over normalized [0, 1] x [0, 1].
ZONES: list[str] = [
    "A_FRONT",
    "MID_FRONT",
    "B_FRONT",
    "A_BACK",
    "MID_BACK",
    "B_BACK",
]
NUM_ZONES = len(ZONES)
ZONE_CENTROIDS: list[tuple[float, float]] = [
    (1.0 / 6.0, 0.75),  # A_FRONT
    (3.0 / 6.0, 0.75),  # MID_FRONT
    (5.0 / 6.0, 0.75),  # B_FRONT
    (1.0 / 6.0, 0.25),  # A_BACK
    (3.0 / 6.0, 0.25),  # MID_BACK
    (5.0 / 6.0, 0.25),  # B_BACK
]

# Pre-registered Check B constants (zero footsteps).
EARLY_UTILITY_WINDOW_SEC = 18.0
ROTATION_DELTA_T_SEC = 12.0
ZONE_MIDLINE_NX = 0.5
CHECK_A_DT_MIN = 2.0
CHECK_A_DT_MAX = 12.0
DEFAULT_DECAY_LAMBDA = 0.12
TAU_GRID = [0.35, 0.50, 0.65, 0.80, 1.00, 1.25, 1.50, 1.80]
DIFFUSION_GRID = [0.15, 0.35, 0.55, 0.75]


@dataclass
class _BacktestRound:
    series_id: str
    game_id: str
    round_number: int
    duration_sec: float = 45.0
    # defender_id -> list of (t_sec, nx, ny) from observable events only
    defender_obs: dict[str, list[tuple[float, float, float]]] = field(default_factory=dict)
    # list of (t_sec, site, category, actor_side, weight)
    observable_cues: list[tuple[float, SiteId, str, str, float]] = field(default_factory=list)


@dataclass
class _PositionSample:
    z0: int
    nx0: float
    ny0: float
    dt: float
    z1: int


@dataclass
class _RotationSample:
    series_id: str
    game_id: str
    round_number: int
    utility_time_sec: float
    site: SiteId
    is_fake: bool
    actual_rotation: bool
    peak_suspicion: float


def pos_to_zone(nx: float, ny: float) -> int:
    col = 0 if nx < (1.0 / 3.0) else (1 if nx < (2.0 / 3.0) else 2)
    row = 1 if ny < 0.5 else 0  # lower ny = back/CT side, higher ny = front/main side
    return row * 3 + col


def nx_to_site(nx: float) -> SiteId:
    return "A" if nx < ZONE_MIDLINE_NX else "B"


def opposite_site(site: SiteId) -> SiteId:
    return "B" if site == "A" else "A"


def split_series_ids(series_ids: Iterable[str]) -> tuple[list[str], list[str], list[str]]:
    """Deterministic whole-match split into Train (60%), Val (20%), Test (20%)."""
    unique_sorted = sorted({str(sid) for sid in series_ids})
    n = len(unique_sorted)
    if n < 3:
        raise ValueError(f"Need at least 3 distinct series for Train/Val/Test split, got {n}.")

    n_train = max(1, int(round(n * 0.6)))
    n_val = max(1, int(round(n * 0.2)))
    while n_train + n_val >= n:
        if n_train >= n_val and n_train > 1:
            n_train -= 1
        elif n_val > 1:
            n_val -= 1
        else:
            break

    train = unique_sorted[:n_train]
    val = unique_sorted[n_train : n_train + n_val]
    test = unique_sorted[n_train + n_val :]
    return train, val, test


def compute_classification_metrics(
    tp: int, fp: int, fn: int, tn: int
) -> tuple[float, float, float]:
    """Return (precision, recall, base_rate), each bounded in [0, 1]."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    total = tp + fp + fn + tn
    base_rate = (tp + fn) / total if total > 0 else 0.0
    return precision, recall, base_rate


def _pre_registered_definitions() -> PreRegisteredDefinitions:
    return PreRegisteredDefinitions(
        fake_definition=(
            f"Early observable attacker utility (ability) on site s at t <= "
            f"{EARLY_UTILITY_WINDOW_SEC:.0f}s followed by a bomb plant or kill on the "
            "opposite site at t > t_utility."
        ),
        rotation_definition=(
            f"A defender anchored on the opposite site at or before t_utility crosses "
            f"the zone midline (nx = {ZONE_MIDLINE_NX:.2f}) toward site s within "
            f"delta_t = {ROTATION_DELTA_T_SEC:.0f}s."
        ),
        early_utility_window_sec=EARLY_UTILITY_WINDOW_SEC,
        rotation_delta_t_sec=ROTATION_DELTA_T_SEC,
        zone_midline_nx=ZONE_MIDLINE_NX,
    )


def _extract_position_samples(rounds: list[_BacktestRound]) -> list[_PositionSample]:
    samples: list[_PositionSample] = []
    for rnd in rounds:
        for obs in rnd.defender_obs.values():
            obs_sorted = sorted(obs, key=lambda item: item[0])
            for i in range(len(obs_sorted) - 1):
                t0, nx0, ny0 = obs_sorted[i]
                t1, nx1, ny1 = obs_sorted[i + 1]
                dt = t1 - t0
                if CHECK_A_DT_MIN <= dt <= CHECK_A_DT_MAX:
                    samples.append(
                        _PositionSample(
                            z0=pos_to_zone(nx0, ny0),
                            nx0=nx0,
                            ny0=ny0,
                            dt=dt,
                            z1=pos_to_zone(nx1, ny1),
                        )
                    )
    return samples


def _fit_check_a_train(
    train_samples: list[_PositionSample],
) -> tuple[list[float], list[list[float]]]:
    freq = [1e-3] * NUM_ZONES
    trans = [[0.5] * NUM_ZONES for _ in range(NUM_ZONES)]
    for s in train_samples:
        freq[s.z1] += 1.0
        trans[s.z0][s.z1] += 1.0

    freq_sum = sum(freq)
    p_hist = [v / freq_sum for v in freq]
    p_trans = [[v / sum(row) for v in row] for row in trans]
    return p_hist, p_trans


def _diffusion_probs(nx0: float, ny0: float, dt: float) -> list[float]:
    sigma = 0.14 + 0.03 * dt
    denom = 2.0 * sigma * sigma
    raw = [
        math.exp(-((nx0 - cx) ** 2 + (ny0 - cy) ** 2) / denom)
        for cx, cy in ZONE_CENTROIDS
    ]
    total = sum(raw)
    return [v / total for v in raw]


def _score_probs(
    name: str,
    samples: list[_PositionSample],
    prob_fn: Any,
    is_uniform: bool = False,
) -> PositionModelMetrics:
    n = len(samples)
    if n == 0:
        return PositionModelMetrics(
            name=name,
            brier_score=0.0,
            log_loss=0.0,
            top1_coverage=0.0,
            top2_coverage=0.0,
            top1_hits=0,
            top2_hits=0,
            sample_count=0,
        )

    brier_sum = 0.0
    log_loss_sum = 0.0
    top1_hits = 0
    top2_hits = 0

    for s in samples:
        probs: list[float] = prob_fn(s)
        for z in range(NUM_ZONES):
            target = 1.0 if z == s.z1 else 0.0
            brier_sum += (probs[z] - target) ** 2
        p_true = max(probs[s.z1], 1e-12)
        log_loss_sum += -math.log(p_true)

        if not is_uniform:
            ranked = sorted(range(NUM_ZONES), key=lambda z: probs[z], reverse=True)
            if s.z1 == ranked[0]:
                top1_hits += 1
            if s.z1 in ranked[:2]:
                top2_hits += 1

    if is_uniform:
        top1_cov = 1.0 / NUM_ZONES
        top2_cov = 2.0 / NUM_ZONES
        top1_hits = round(n * top1_cov)
        top2_hits = round(n * top2_cov)
    else:
        top1_cov = top1_hits / n
        top2_cov = top2_hits / n

    return PositionModelMetrics(
        name=name,
        brier_score=round(brier_sum / n, 4),
        log_loss=round(log_loss_sum / n, 4),
        top1_coverage=round(top1_cov, 4),
        top2_coverage=round(top2_cov, 4),
        top1_hits=top1_hits,
        top2_hits=top2_hits,
        sample_count=n,
    )


def _evaluate_check_a(
    train_rounds: list[_BacktestRound],
    val_rounds: list[_BacktestRound],
    test_rounds: list[_BacktestRound],
) -> CheckAResult:
    train_samples = _extract_position_samples(train_rounds)
    val_samples = _extract_position_samples(val_rounds)
    test_samples = _extract_position_samples(test_rounds)

    p_hist, p_trans = _fit_check_a_train(train_samples)

    # Tune diffusion blend weight strictly on Val.
    best_w = DIFFUSION_GRID[0]
    best_brier = float("inf")
    for w in DIFFUSION_GRID:
        def _model_p(s: _PositionSample, weight: float = w) -> list[float]:
            diff = _diffusion_probs(s.nx0, s.ny0, s.dt)
            tr = p_trans[s.z0]
            return [weight * diff[z] + (1.0 - weight) * tr[z] for z in range(NUM_ZONES)]

        metrics = _score_probs("val", val_samples, _model_p)
        if metrics.brier_score < best_brier:
            best_brier = metrics.brier_score
            best_w = w

    def _final_model_p(s: _PositionSample) -> list[float]:
        diff = _diffusion_probs(s.nx0, s.ny0, s.dt)
        tr = p_trans[s.z0]
        return [best_w * diff[z] + (1.0 - best_w) * tr[z] for z in range(NUM_ZONES)]

    uniform_p = [1.0 / NUM_ZONES] * NUM_ZONES

    return CheckAResult(
        zones=list(ZONES),
        delta_t_range_sec=(CHECK_A_DT_MIN, CHECK_A_DT_MAX),
        tuned_diffusion_weight=best_w,
        sample_count=len(test_samples),
        model=_score_probs("FogLine Forecast", test_samples, _final_model_p),
        uniform_baseline=_score_probs(
            "Uniform Walkable Prior",
            test_samples,
            lambda _s: uniform_p,
            is_uniform=True,
        ),
        spot_frequency_baseline=_score_probs(
            "Historical Spot Frequency (Train)",
            test_samples,
            lambda _s: p_hist,
        ),
    )


def _extract_rotation_samples(rounds: list[_BacktestRound]) -> list[_RotationSample]:
    samples: list[_RotationSample] = []
    for rnd in rounds:
        # First early observable attacker utility event (per pre-registered definition).
        early_utils = [
            (t, site)
            for (t, site, cat, side, _w) in rnd.observable_cues
            if cat == "ability" and side == "attacker" and t <= EARLY_UTILITY_WINDOW_SEC
        ]
        if not early_utils:
            continue
        early_utils.sort(key=lambda item: item[0])
        t_u, site = early_utils[0]
        opp = opposite_site(site)

        # Fake label: subsequent bomb plant or kill on opposite site.
        is_fake = any(
            t > t_u and cue_site == opp and cat in ("bomb", "kill")
            for (t, cue_site, cat, _side, _w) in rnd.observable_cues
        )

        # Rotation label: defender anchored on opposite site at/before t_u crosses midline toward s within delta_t.
        actual_rotation = False
        for obs in rnd.defender_obs.values():
            obs_sorted = sorted(obs, key=lambda item: item[0])
            prior = [item for item in obs_sorted if item[0] <= t_u]
            if not prior:
                continue
            _pt, p_nx, _p_ny = prior[-1]
            if nx_to_site(p_nx) != opp:
                continue
            crossed = any(
                t_u < ft <= t_u + ROTATION_DELTA_T_SEC and nx_to_site(f_nx) == site
                for (ft, f_nx, _f_ny) in obs_sorted
            )
            if crossed:
                actual_rotation = True
                break

        # Compute suspicion peak strictly from observable cues (zero footsteps).
        cues = [(t, c_site, w) for (t, c_site, _cat, _side, w) in rnd.observable_cues]
        trace = run_suspicion_trace(
            cues=cues,
            duration_sec=max(rnd.duration_sec, t_u + 5.0),
            decay_lambda=DEFAULT_DECAY_LAMBDA,
            tau=99.0,  # peak measurement independent of tau
            step_sec=0.5,
        )
        window_vals = [
            pt.s_a if site == "A" else pt.s_b
            for pt in trace.points
            if t_u - 1e-6 <= pt.t_sec <= t_u + 4.0 + 1e-6
        ]
        peak_s = max(window_vals, default=0.0)

        samples.append(
            _RotationSample(
                series_id=rnd.series_id,
                game_id=rnd.game_id,
                round_number=rnd.round_number,
                utility_time_sec=round(t_u, 2),
                site=site,
                is_fake=is_fake,
                actual_rotation=actual_rotation,
                peak_suspicion=round(peak_s, 4),
            )
        )
    return samples


def _evaluate_check_b(
    train_rounds: list[_BacktestRound],
    val_rounds: list[_BacktestRound],
    test_rounds: list[_BacktestRound],
) -> CheckBResult:
    tune_samples = _extract_rotation_samples(train_rounds + val_rounds)
    test_samples = _extract_rotation_samples(test_rounds)

    # Tune tau strictly on Train + Val maximizing F1 (tie-break higher precision).
    best_tau = 1.0
    best_score = (-1.0, -1.0)
    for cand_tau in TAU_GRID:
        tp = sum(1 for s in tune_samples if s.peak_suspicion > cand_tau and s.actual_rotation)
        fp = sum(1 for s in tune_samples if s.peak_suspicion > cand_tau and not s.actual_rotation)
        fn = sum(1 for s in tune_samples if s.peak_suspicion <= cand_tau and s.actual_rotation)
        tn = sum(1 for s in tune_samples if s.peak_suspicion <= cand_tau and not s.actual_rotation)
        prec, rec, _ = compute_classification_metrics(tp, fp, fn, tn)
        f1 = (2.0 * prec * rec / (prec + rec)) if (prec + rec) > 0 else 0.0
        key = (round(f1, 6), round(prec, 6))
        if key > best_score:
            best_score = key
            best_tau = cand_tau

    tp = fp = fn = tn = 0
    evidence: list[BacktestEvidenceItem] = []
    for s in test_samples:
        pred = s.peak_suspicion > best_tau
        if pred and s.actual_rotation:
            tp += 1
            outcome = "TP"
        elif pred and not s.actual_rotation:
            fp += 1
            outcome = "FP"
        elif not pred and s.actual_rotation:
            fn += 1
            outcome = "FN"
        else:
            tn += 1
            outcome = "TN"

        if len(evidence) < 40:
            label_fake = "Fake" if s.is_fake else "Real pressure"
            rot_txt = "rotated" if s.actual_rotation else "held"
            evidence.append(
                BacktestEvidenceItem(
                    series_id=s.series_id,
                    game_id=s.game_id,
                    round_number=s.round_number,
                    event_time_sec=s.utility_time_sec,
                    site=s.site,
                    is_fake=s.is_fake,
                    actual_rotation=s.actual_rotation,
                    predicted_rotation=pred,
                    peak_suspicion=s.peak_suspicion,
                    outcome=outcome,  # type: ignore[arg-type]
                    summary=(
                        f"{label_fake} on {s.site} @{s.utility_time_sec:.1f}s · "
                        f"S_{s.site}={s.peak_suspicion:.2f} (τ={best_tau:.2f}) · "
                        f"defender {rot_txt}"
                    ),
                )
            )

    prec, rec, base_rate = compute_classification_metrics(tp, fp, fn, tn)
    fake_count = sum(1 for s in test_samples if s.is_fake)

    return CheckBResult(
        definitions=_pre_registered_definitions(),
        tuned_tau=best_tau,
        decay_lambda=DEFAULT_DECAY_LAMBDA,
        sample_count=len(test_samples),
        fake_round_count=fake_count,
        tp=tp,
        fp=fp,
        fn=fn,
        tn=tn,
        precision=round(prec, 4),
        recall=round(rec, 4),
        base_rate=round(base_rate, 4),
        evidence=evidence,
    )


def _run_pipeline(
    rounds_by_series: dict[str, list[_BacktestRound]],
    data_mode: str,
    is_simulation_test: bool,
    disclaimer: str,
) -> BacktestResponse:
    train_ids, val_ids, test_ids = split_series_ids(rounds_by_series.keys())
    train_rounds = [r for sid in train_ids for r in rounds_by_series[sid]]
    val_rounds = [r for sid in val_ids for r in rounds_by_series[sid]]
    test_rounds = [r for sid in test_ids for r in rounds_by_series[sid]]

    check_a = _evaluate_check_a(train_rounds, val_rounds, test_rounds)
    check_b = _evaluate_check_b(train_rounds, val_rounds, test_rounds)

    return BacktestResponse(
        data_mode=data_mode,  # type: ignore[arg-type]
        is_simulation_test=is_simulation_test,
        disclaimer=disclaimer,
        split=SplitSummary(
            train_series_ids=train_ids,
            val_series_ids=val_ids,
            test_series_ids=test_ids,
            train_rounds=len(train_rounds),
            val_rounds=len(val_rounds),
            test_rounds=len(test_rounds),
        ),
        check_a=check_a,
        check_b=check_b,
    )


def run_synthetic_backtest(num_series: int = 15) -> BacktestResponse:
    """Deterministic simulation test (never a real-play accuracy claim)."""
    rng = random.Random(42)
    rounds_by_series: dict[str, list[_BacktestRound]] = {}

    for s_idx in range(num_series):
        sid = f"syn-series-{s_idx + 1:02d}"
        gid = f"syn-game-{s_idx + 1:02d}"
        rounds: list[_BacktestRound] = []
        for r_idx in range(8):
            rnd = _BacktestRound(
                series_id=sid,
                game_id=gid,
                round_number=r_idx + 1,
                duration_sec=40.0,
            )

            # Defender starts on A or B with realistic drift across observable events.
            start_site: SiteId = "B" if rng.random() < 0.6 else "A"
            util_site: SiteId = opposite_site(start_site) if rng.random() < 0.7 else start_site
            t_u = round(rng.uniform(3.5, 13.5), 1)
            is_fake = rng.random() < 0.40
            # Heavy utility sequence when pressure looks convincing.
            extra_util = rng.random() < (0.68 if not is_fake else 0.58)
            high_pressure = extra_util

            def _site_pos(site: SiteId) -> tuple[float, float]:
                nx = rng.uniform(0.10, 0.42) if site == "A" else rng.uniform(0.58, 0.90)
                ny = rng.uniform(0.18, 0.82)
                return nx, ny

            # Attacker early observable utility on util_site (zero footsteps).
            rnd.observable_cues.append(
                (t_u, util_site, "ability", "attacker", OBSERVABLE_WEIGHTS["ability"])
            )
            if extra_util:
                rnd.observable_cues.append(
                    (
                        round(t_u + rng.uniform(0.5, 2.0), 1),
                        util_site,
                        "ability",
                        "attacker",
                        OBSERVABLE_WEIGHTS["ability"],
                    )
                )

            if is_fake:
                exec_site = opposite_site(util_site)
                rnd.observable_cues.append(
                    (
                        round(t_u + rng.uniform(6.0, 14.0), 1),
                        exec_site,
                        "bomb",
                        "attacker",
                        OBSERVABLE_WEIGHTS["bomb"],
                    )
                )
            else:
                rnd.observable_cues.append(
                    (
                        round(t_u + rng.uniform(2.5, 8.0), 1),
                        util_site,
                        "kill",
                        "attacker",
                        OBSERVABLE_WEIGHTS["kill"],
                    )
                )

            # Defender behavior: more likely to rotate when early pressure is high.
            will_rotate = (
                start_site != util_site
                and rng.random() < (0.72 if high_pressure else 0.22)
            )

            d_id = f"def-{s_idx}-{r_idx}"
            nx0, ny0 = _site_pos(start_site)
            obs: list[tuple[float, float, float]] = [(0.0, nx0, ny0)]
            if will_rotate:
                nx1, ny1 = _site_pos(util_site)
                obs.append((round(t_u + rng.uniform(3.0, 9.0), 1), nx1, ny1))
                nx2, ny2 = (
                    max(0.05, min(0.95, nx1 + rng.gauss(0.0, 0.08))),
                    max(0.05, min(0.95, ny1 + rng.gauss(0.0, 0.08))),
                )
                obs.append((round(obs[-1][0] + rng.uniform(4.0, 8.0), 1), nx2, ny2))
            else:
                nx1 = max(0.05, min(0.95, nx0 + rng.gauss(0.0, 0.07)))
                ny1 = max(0.05, min(0.95, ny0 + rng.gauss(0.0, 0.08)))
                if nx_to_site(nx1) != start_site:
                    nx1 = 0.42 if start_site == "A" else 0.58
                obs.append((round(t_u + rng.uniform(3.0, 8.0), 1), nx1, ny1))
                nx2 = max(0.05, min(0.95, nx1 + rng.gauss(0.0, 0.07)))
                ny2 = max(0.05, min(0.95, ny1 + rng.gauss(0.0, 0.08)))
                obs.append((round(obs[-1][0] + rng.uniform(4.0, 8.0), 1), nx2, ny2))

            rnd.defender_obs[d_id] = obs
            rounds.append(rnd)
        rounds_by_series[sid] = rounds

    return _run_pipeline(
        rounds_by_series=rounds_by_series,
        data_mode="synthetic",
        is_simulation_test=True,
        disclaimer="Simulation test only — not a real-play accuracy claim.",
    )


def _parse_iso(ts: str) -> datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts)


def _norm(val: float, lo: float, hi: float) -> float:
    span = hi - lo
    if span <= 0.0:
        return 0.5
    return max(0.0, min(1.0, (val - lo) / span))


def _stream_series_rounds(
    series_id: str,
    feed_path: Path,
    supplements: dict[str, dict[str, Any]],
) -> list[_BacktestRound]:
    """Lightweight single-pass extractor honoring `!` rollbacks and partial states."""
    games_meta: dict[str, dict[str, Any]] = {}
    rounds_by_game: dict[str, list[_BacktestRound]] = {}
    active_round: dict[str, tuple[_BacktestRound, datetime]] = {}
    round_counts: dict[str, int] = {}

    def _update_game_meta(game_obj: dict[str, Any]) -> str:
        gid = str(game_obj.get("id", ""))
        if not gid:
            return ""
        meta = games_meta.setdefault(gid, {"bounds": None, "players": {}})
        bounds = (game_obj.get("map") or {}).get("bounds")
        if isinstance(bounds, dict) and "min" in bounds and "max" in bounds:
            bmin, bmax = bounds["min"], bounds["max"]
            if all(k in bmin for k in ("x", "y")) and all(k in bmax for k in ("x", "y")):
                meta["bounds"] = (
                    float(bmin["x"]),
                    float(bmin["y"]),
                    float(bmax["x"]),
                    float(bmax["y"]),
                )
        for team in game_obj.get("teams") or []:
            side = str(team.get("side") or "")
            for p in team.get("players") or []:
                pid = str(p.get("id", ""))
                if not pid:
                    continue
                p_meta = meta["players"].setdefault(pid, {"side": "", "pos": None})
                if side:
                    p_meta["side"] = side
                pos = p.get("position")
                if isinstance(pos, dict) and "x" in pos and "y" in pos:
                    p_meta["pos"] = (float(pos["x"]), float(pos["y"]))
        return gid

    with zstd.open(feed_path, "rt", encoding="utf-8") as f:
        for line in f:
            env = json.loads(line)
            occurred_at = env.get("occurredAt")
            if not occurred_at:
                continue
            for ev in env.get("events") or []:
                etype = str(ev.get("type", ""))
                action = str(ev.get("action", ""))
                if "-!" in etype or action.startswith("!"):
                    if etype == "series-!started-game":
                        target = ev.get("target") or {}
                        gid = str(target.get("id") or "")
                        if gid:
                            games_meta.pop(gid, None)
                            rounds_by_game.pop(gid, None)
                            active_round.pop(gid, None)
                    continue

                if any(tok in etype.lower() for tok in SOUND_TOKENS):
                    continue

                series_state = ev.get("seriesState") or {}
                games_list = series_state.get("games") or []
                cur_gid = ""
                for g in games_list:
                    if isinstance(g, dict):
                        gid = _update_game_meta(g)
                        if gid:
                            cur_gid = gid
                if not cur_gid:
                    continue

                meta = games_meta[cur_gid]
                bounds = meta["bounds"]
                players = meta["players"]

                if etype == "round-ended-freezetime":
                    round_counts[cur_gid] = round_counts.get(cur_gid, 0) + 1
                    rnd = _BacktestRound(
                        series_id=series_id,
                        game_id=cur_gid,
                        round_number=round_counts[cur_gid],
                    )
                    if bounds:
                        min_x, min_y, max_x, max_y = bounds
                        for pid, pm in players.items():
                            if pm["side"] == "defender" and pm["pos"] is not None:
                                px, py = pm["pos"]
                                rnd.defender_obs.setdefault(pid, []).append(
                                    (0.0, _norm(px, min_x, max_x), _norm(py, min_y, max_y))
                                )
                    active_round[cur_gid] = (rnd, _parse_iso(occurred_at))
                    continue

                if etype == "game-ended-round":
                    started = active_round.pop(cur_gid, None)
                    if started:
                        rnd, start_ts = started
                        rnd.duration_sec = max(
                            5.0,
                            round((_parse_iso(occurred_at) - start_ts).total_seconds(), 2),
                        )
                        rounds_by_game.setdefault(cur_gid, []).append(rnd)
                    continue

                started = active_round.get(cur_gid)
                if not started or not bounds:
                    continue
                cat = OBSERVABLE_EVENT_CATEGORY.get(etype)
                if not cat:
                    continue

                rnd, start_ts = started
                t_sec = (_parse_iso(occurred_at) - start_ts).total_seconds()
                if t_sec < 0.0:
                    continue
                min_x, min_y, max_x, max_y = bounds

                actor = ev.get("actor") or {}
                actor_id = str(actor.get("id") or "")
                target = ev.get("target") or {}
                target_id = str(target.get("id") or "")

                # Resolve actor position (prefer supplement for ability casts).
                actor_pos: tuple[float, float] | None = None
                if cat == "ability":
                    supp = supplements.get(str(ev.get("id") or ""))
                    interp_pos = (supp or {}).get("interpolated", {}).get("position")
                    if isinstance(interp_pos, dict) and "x" in interp_pos and "y" in interp_pos:
                        actor_pos = (float(interp_pos["x"]), float(interp_pos["y"]))
                if actor_pos is None:
                    ap = ((actor.get("state") or {}).get("game") or {}).get("position")
                    if isinstance(ap, dict) and "x" in ap and "y" in ap:
                        actor_pos = (float(ap["x"]), float(ap["y"]))
                if actor_pos is None and actor_id in players:
                    actor_pos = players[actor_id]["pos"]

                actor_side = (players.get(actor_id) or {}).get("side", "")
                if actor_pos is not None:
                    anx = _norm(actor_pos[0], min_x, max_x)
                    any_ = _norm(actor_pos[1], min_y, max_y)
                    if actor_side == "defender" and actor_id:
                        rnd.defender_obs.setdefault(actor_id, []).append(
                            (round(t_sec, 2), anx, any_)
                        )
                    weight = OBSERVABLE_WEIGHTS.get(cat, 0.0)
                    if weight > 0.0:
                        rnd.observable_cues.append(
                            (round(t_sec, 2), nx_to_site(anx), cat, actor_side, weight)
                        )

                # Record target defender observation on damage/kill.
                if target_id and target_id in players and players[target_id]["side"] == "defender":
                    tp = ((target.get("state") or {}).get("game") or {}).get("position")
                    tpos = (
                        (float(tp["x"]), float(tp["y"]))
                        if isinstance(tp, dict) and "x" in tp and "y" in tp
                        else players[target_id]["pos"]
                    )
                    if tpos is not None:
                        rnd.defender_obs.setdefault(target_id, []).append(
                            (round(t_sec, 2), _norm(tpos[0], min_x, max_x), _norm(tpos[1], min_y, max_y))
                        )

    all_rounds: list[_BacktestRound] = []
    for g_rounds in rounds_by_game.values():
        all_rounds.extend(g_rounds)
    return all_rounds


def run_local_grid_backtest(
    data_dir: Path | None = None,
    max_series: int = 15,
) -> BacktestResponse:
    """Run whole-match backtest on local GRID series under STL_DATA_DIR."""
    resolved_dir = data_dir or get_data_dir()
    series_csv = resolved_dir / "val" / "series.csv"
    if not series_csv.exists():
        raise FileNotFoundError(
            f"Local GRID index not found at '{series_csv}'. "
            "Set STL_DATA_DIR or use mode=synthetic."
        )

    selected: list[tuple[str, Path]] = []
    with open(series_csv, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            sid = str(row.get("series_id", "")).strip()
            rel_file = str(row.get("file", "")).strip()
            if not sid or not rel_file:
                continue
            feed_path = resolved_dir / rel_file
            if feed_path.exists():
                selected.append((sid, feed_path))
            if len(selected) >= max_series:
                break

    if len(selected) < 3:
        raise ValueError(
            f"Found only {len(selected)} local GRID series feeds; need at least 3 for Train/Val/Test."
        )

    rounds_by_series: dict[str, list[_BacktestRound]] = {}
    for sid, feed_path in selected:
        supps = load_ability_supplements(sid, resolved_dir)
        rnds = _stream_series_rounds(sid, feed_path, supps)
        if rnds:
            rounds_by_series[sid] = rnds

    return _run_pipeline(
        rounds_by_series=rounds_by_series,
        data_mode="real_local",
        is_simulation_test=False,
        disclaimer=(
            f"Evaluated locally on {len(rounds_by_series)} GRID series (whole-match "
            "60/20/20 split, zero raw files committed, zero footstep assumptions). "
            "Metrics reflect actual measured outcomes."
        ),
    )
