from __future__ import annotations

import math

from app.schemas import (
    BeliefDeltaPoint,
    DeceptionSimulateRequest,
    DeceptionSimulateResponse,
    DecoyCue,
    RotationTrigger,
    RoundState,
    SiteId,
    SuspicionPoint,
    SuspicionSeries,
)

# Strictly observable event weights — ZERO footstep/sound cues.
OBSERVABLE_WEIGHTS: dict[str, float] = {
    "ability": 0.55,
    "damage": 0.70,
    "kill": 1.00,
    "bomb": 1.40,
    "orb": 0.35,
}

SOUND_TOKENS = ("sound", "step", "foot", "hear", "noise")
PRIOR_ANCHOR_A = 0.35
PRIOR_LOGIT_A = math.log(PRIOR_ANCHOR_A / (1.0 - PRIOR_ANCHOR_A))
EPS = 1e-9


def _sigmoid(x: float) -> float:
    if x >= 0.0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


def _attribute_site(nx: float, ny: float, data_mode: str) -> SiteId:
    if data_mode == "synthetic":
        # CT / A-link upper-right corner maps to A; B Main / Market / B Site map to B.
        return "A" if (nx >= 0.65 and ny < 0.45) else "B"
    return "A" if nx < 0.5 else "B"


def _extract_observable_cues(round_state: RoundState) -> list[tuple[float, SiteId, float]]:
    cues: list[tuple[float, SiteId, float]] = []
    for ev in round_state.events:
        if any(tok in ev.event_type.lower() for tok in SOUND_TOKENS):
            continue
        weight = OBSERVABLE_WEIGHTS.get(ev.category, 0.0)
        if weight <= 0.0:
            continue
        site = _attribute_site(ev.position.nx, ev.position.ny, round_state.data_mode)
        cues.append((float(ev.t_sec), site, float(weight)))
    return cues


def run_suspicion_trace(
    cues: list[tuple[float, SiteId, float]],
    duration_sec: float,
    decay_lambda: float,
    tau: float,
    step_sec: float = 0.5,
) -> SuspicionSeries:
    """Compute S_A(t), S_B(t), anchor belief, and rotation triggers via exponential decay."""
    decay_factor = math.exp(-decay_lambda * step_sec)
    s_a = 0.0
    s_b = 0.0
    prev_target: SiteId | None = None

    points: list[SuspicionPoint] = []
    triggers: list[RotationTrigger] = []

    steps = int(round(duration_sec / step_sec))
    prev_t = -1.0
    for k in range(steps + 1):
        t = round(k * step_sec, 4)
        if t > duration_sec + EPS:
            break

        if k > 0:
            s_a *= decay_factor
            s_b *= decay_factor

        for cue_t, site, weight in cues:
            if prev_t < cue_t <= t + EPS:
                if site == "A":
                    s_a += weight
                else:
                    s_b += weight

        a_exceeds = s_a > tau
        b_exceeds = s_b > tau
        rotation_triggered = a_exceeds or b_exceeds
        rotation_target: SiteId | None = None
        if a_exceeds and b_exceeds:
            rotation_target = "A" if s_a >= s_b else "B"
        elif a_exceeds:
            rotation_target = "A"
        elif b_exceeds:
            rotation_target = "B"

        if rotation_target is not None and rotation_target != prev_target:
            triggers.append(
                RotationTrigger(
                    t_sec=t,
                    site=rotation_target,
                    suspicion_value=round(s_a if rotation_target == "A" else s_b, 4),
                    threshold_tau=round(tau, 4),
                )
            )
        prev_target = rotation_target

        rot_boost = 1.1 if rotation_target == "A" else (-1.1 if rotation_target == "B" else 0.0)
        p_a = _sigmoid(PRIOR_LOGIT_A + 0.6 * (s_a - s_b) + rot_boost)
        p_b = 1.0 - p_a

        points.append(
            SuspicionPoint(
                t_sec=t,
                s_a=round(s_a, 6),
                s_b=round(s_b, 6),
                p_anchor_a=round(p_a, 4),
                p_anchor_b=round(p_b, 4),
                rotation_triggered=rotation_triggered,
                rotation_target=rotation_target,
            )
        )
        prev_t = t + EPS

    return SuspicionSeries(points=points, rotation_triggers=triggers)


def _decoy_to_cues(decoy_cues: list[DecoyCue]) -> list[tuple[float, SiteId, float]]:
    return [(float(c.t_sec), c.site, float(c.weight)) for c in decoy_cues]


def simulate_deception(req: DeceptionSimulateRequest) -> DeceptionSimulateResponse:
    base_cues = _extract_observable_cues(req.round_state)
    combined_cues = base_cues + _decoy_to_cues(req.decoy_cues)

    duration_sec = float(req.round_state.duration_sec)
    baseline = run_suspicion_trace(
        base_cues,
        duration_sec=duration_sec,
        decay_lambda=req.decay_lambda,
        tau=req.tau,
        step_sec=req.step_sec,
    )
    with_decoy = run_suspicion_trace(
        combined_cues,
        duration_sec=duration_sec,
        decay_lambda=req.decay_lambda,
        tau=req.tau,
        step_sec=req.step_sec,
    )

    belief_delta: list[BeliefDeltaPoint] = []
    max_shift_a = 0.0
    max_shift_b = 0.0
    for bp, dp in zip(baseline.points, with_decoy.points):
        da_s = round(dp.s_a - bp.s_a, 6)
        db_s = round(dp.s_b - bp.s_b, 6)
        da_p = round(dp.p_anchor_a - bp.p_anchor_a, 4)
        db_p = round(dp.p_anchor_b - bp.p_anchor_b, 4)
        max_shift_a = max(max_shift_a, da_p)
        max_shift_b = max(max_shift_b, db_p)
        belief_delta.append(
            BeliefDeltaPoint(
                t_sec=bp.t_sec,
                delta_s_a=da_s,
                delta_s_b=db_s,
                delta_p_anchor_a=da_p,
                delta_p_anchor_b=db_p,
            )
        )

    base_trigger_keys = {(tr.t_sec, tr.site) for tr in baseline.rotation_triggers}
    decoy_triggered_rotation = any(
        (tr.t_sec, tr.site) not in base_trigger_keys
        for tr in with_decoy.rotation_triggers
    )
    tau_is_assumption = not req.tau_fitted
    assumption_note = (
        "Model Assumption: τ and λ are adjustable heuristic parameters (not fitted "
        "from training matches). Driven strictly by observable events — zero footsteps."
        if tau_is_assumption
        else "τ fitted from training matches. Driven strictly by observable events — zero footsteps."
    )

    return DeceptionSimulateResponse(
        data_mode=req.round_state.data_mode,
        decay_lambda=req.decay_lambda,
        tau=req.tau,
        tau_is_assumption=tau_is_assumption,
        assumption_note=assumption_note,
        baseline=baseline,
        with_decoy=with_decoy,
        belief_delta=belief_delta,
        max_belief_shift_to_a=round(max_shift_a, 4),
        max_belief_shift_to_b=round(max_shift_b, 4),
        decoy_triggered_rotation=decoy_triggered_rotation,
    )
