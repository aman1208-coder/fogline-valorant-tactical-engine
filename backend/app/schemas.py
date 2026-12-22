from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

DataMode = Literal["synthetic", "real_local"]
EventCategory = Literal["round_start", "ability", "damage", "kill", "bomb", "orb"]


class Vec2(BaseModel):
    x: float
    y: float
    nx: float = Field(ge=0.0, le=1.0)
    ny: float = Field(ge=0.0, le=1.0)


class Vec3(BaseModel):
    x: float
    y: float
    z: float


class MapBounds(BaseModel):
    min_x: float
    min_y: float
    max_x: float
    max_y: float


class AbilityCast(BaseModel):
    grid_event_id: str
    ability: str
    slot: str | None = None
    charges_consumed: int | None = None
    position: Vec3 | None = None
    view: Vec3 | None = None
    quality: str | None = None
    from_supplement: bool = False


class DefenderEvent(BaseModel):
    event_id: str
    t_sec: float = Field(ge=0.0)
    occurred_at: str | None = None
    event_type: str
    category: EventCategory
    position: Vec2
    detail: str = ""
    ability_cast: AbilityCast | None = None
    alive: bool = True


class SmokeConfig(BaseModel):
    agent: str
    ability_name: str
    duration_sec: float = Field(gt=0.0)
    radius_m: float = Field(gt=0.0)
    is_fuel_based: bool = False
    note: str = ""


class ManualSmoke(BaseModel):
    id: str = "manual-smoke-1"
    label: str = "Manual Estimate"
    agent: str
    cast_time_sec: float = Field(ge=0.0)
    duration_sec: float = Field(gt=0.0)
    position: Vec2
    is_manual_estimate: Literal[True] = True


class RoundState(BaseModel):
    data_mode: DataMode
    series_id: str
    game_id: str
    round_number: int = Field(ge=1)
    map_name: str
    duration_sec: float = Field(default=35.0, gt=0.0)
    defender_id: str
    defender_name: str
    defender_agent: str
    defender_team: str
    map_bounds: MapBounds
    events: list[DefenderEvent]
    manual_smokes: list[ManualSmoke] = Field(default_factory=list)
    note: str = ""


class EvaluatedSmoke(BaseModel):
    id: str
    label: str = "Manual Estimate"
    agent: str
    t_start: float
    t_end: float
    duration_sec: float = Field(gt=0.0)
    radius_px: float = Field(gt=0.0)
    cx: float
    cy: float
    is_fuel_based: bool = False
    note: str = ""


class VisibilitySample(BaseModel):
    t_sec: float
    in_entry_window: bool
    exposed_angle_deg: float = Field(ge=0.0)
    cover_remaining_s: float = Field(ge=0.0)
    is_gap: bool


class GapWindow(BaseModel):
    start_sec: float
    end_sec: float
    duration_sec: float = Field(gt=0.0)
    max_exposed_angle_deg: float = Field(ge=0.0)
    reason: str


class TimelineEvaluateRequest(BaseModel):
    round_state: RoundState
    manual_smokes: list[ManualSmoke] = Field(default_factory=list)
    entry_start_sec: float = Field(default=14.0, ge=0.0, le=35.0)
    entry_end_sec: float = Field(default=20.0, gt=0.0, le=35.0)
    step_sec: float = Field(default=0.5, gt=0.0, le=2.0)


class TimelineEvaluateResponse(BaseModel):
    data_mode: DataMode
    entry_start_sec: float
    entry_end_sec: float
    step_sec: float
    smokes: list[EvaluatedSmoke]
    samples: list[VisibilitySample]
    gap_windows: list[GapWindow]
    total_gap_sec: float = Field(ge=0.0)
    max_exposed_angle_deg: float = Field(ge=0.0)
    crossing_fully_covered: bool


SiteId = Literal["A", "B"]


class DecoyCue(BaseModel):
    t_sec: float = Field(ge=0.0, le=35.0)
    site: SiteId = "A"
    cue_type: Literal["ability", "damage", "kill", "bomb"] = "ability"
    ability: str = "dark-cover"
    weight: float = Field(default=1.15, gt=0.0)
    label: str = "Fake Smoke (Manual Estimate)"


class SuspicionPoint(BaseModel):
    t_sec: float
    s_a: float = Field(ge=0.0)
    s_b: float = Field(ge=0.0)
    p_anchor_a: float = Field(ge=0.0, le=1.0)
    p_anchor_b: float = Field(ge=0.0, le=1.0)
    rotation_triggered: bool
    rotation_target: SiteId | None = None


class RotationTrigger(BaseModel):
    t_sec: float
    site: SiteId
    suspicion_value: float
    threshold_tau: float


class SuspicionSeries(BaseModel):
    points: list[SuspicionPoint]
    rotation_triggers: list[RotationTrigger]


class BeliefDeltaPoint(BaseModel):
    t_sec: float
    delta_s_a: float
    delta_s_b: float
    delta_p_anchor_a: float
    delta_p_anchor_b: float


class DeceptionSimulateRequest(BaseModel):
    round_state: RoundState
    decoy_cues: list[DecoyCue] = Field(default_factory=list)
    decay_lambda: float = Field(default=0.12, ge=0.0, le=2.0)
    tau: float = Field(default=1.0, gt=0.0, le=5.0)
    step_sec: float = Field(default=0.5, gt=0.0, le=2.0)
    tau_fitted: bool = False


class DeceptionSimulateResponse(BaseModel):
    data_mode: DataMode
    decay_lambda: float
    tau: float
    tau_is_assumption: bool
    assumption_note: str
    baseline: SuspicionSeries
    with_decoy: SuspicionSeries
    belief_delta: list[BeliefDeltaPoint]
    max_belief_shift_to_a: float
    max_belief_shift_to_b: float
    decoy_triggered_rotation: bool


class SplitSummary(BaseModel):
    train_series_ids: list[str]
    val_series_ids: list[str]
    test_series_ids: list[str]
    train_rounds: int = Field(ge=0)
    val_rounds: int = Field(ge=0)
    test_rounds: int = Field(ge=0)


class PositionModelMetrics(BaseModel):
    name: str
    brier_score: float = Field(ge=0.0)
    log_loss: float = Field(ge=0.0)
    top1_coverage: float = Field(ge=0.0, le=1.0)
    top2_coverage: float = Field(ge=0.0, le=1.0)
    top1_hits: int = Field(ge=0)
    top2_hits: int = Field(ge=0)
    sample_count: int = Field(ge=0)


class CheckAResult(BaseModel):
    zones: list[str]
    delta_t_range_sec: tuple[float, float]
    tuned_diffusion_weight: float
    sample_count: int = Field(ge=0)
    model: PositionModelMetrics
    uniform_baseline: PositionModelMetrics
    spot_frequency_baseline: PositionModelMetrics


class PreRegisteredDefinitions(BaseModel):
    fake_definition: str
    rotation_definition: str
    early_utility_window_sec: float = Field(gt=0.0)
    rotation_delta_t_sec: float = Field(gt=0.0)
    zone_midline_nx: float


class BacktestEvidenceItem(BaseModel):
    series_id: str
    game_id: str
    round_number: int = Field(ge=1)
    event_time_sec: float = Field(ge=0.0)
    site: SiteId
    is_fake: bool
    actual_rotation: bool
    predicted_rotation: bool
    peak_suspicion: float = Field(ge=0.0)
    outcome: Literal["TP", "FP", "FN", "TN"]
    summary: str


class CheckBResult(BaseModel):
    definitions: PreRegisteredDefinitions
    tuned_tau: float = Field(gt=0.0)
    decay_lambda: float = Field(ge=0.0)
    sample_count: int = Field(ge=0)
    fake_round_count: int = Field(ge=0)
    tp: int = Field(ge=0)
    fp: int = Field(ge=0)
    fn: int = Field(ge=0)
    tn: int = Field(ge=0)
    precision: float = Field(ge=0.0, le=1.0)
    recall: float = Field(ge=0.0, le=1.0)
    base_rate: float = Field(ge=0.0, le=1.0)
    evidence: list[BacktestEvidenceItem]


class BacktestResponse(BaseModel):
    data_mode: DataMode
    is_simulation_test: bool
    disclaimer: str
    split: SplitSummary
    check_a: CheckAResult
    check_b: CheckBResult
