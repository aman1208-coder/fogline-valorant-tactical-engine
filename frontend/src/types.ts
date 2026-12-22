export type DataMode = "synthetic" | "real_local";

export type EventCategory =
  | "round_start"
  | "ability"
  | "damage"
  | "kill"
  | "bomb"
  | "orb";

export interface Vec2 {
  x: number;
  y: number;
  nx: number;
  ny: number;
}

export interface Vec3 {
  x: number;
  y: number;
  z: number;
}

export interface MapBounds {
  min_x: number;
  min_y: number;
  max_x: number;
  max_y: number;
}

export interface AbilityCast {
  grid_event_id: string;
  ability: string;
  slot: string | null;
  charges_consumed: number | null;
  position: Vec3 | null;
  view: Vec3 | null;
  quality: string | null;
  from_supplement: boolean;
}

export interface DefenderEvent {
  event_id: string;
  t_sec: number;
  occurred_at: string | null;
  event_type: string;
  category: EventCategory;
  position: Vec2;
  detail: string;
  ability_cast: AbilityCast | null;
  alive: boolean;
}

export interface SmokeConfig {
  agent: string;
  ability_name: string;
  duration_sec: number;
  radius_m: number;
  is_fuel_based: boolean;
  note: string;
}

export interface ManualSmoke {
  id: string;
  label: string;
  agent: string;
  cast_time_sec: number;
  duration_sec: number;
  position: Vec2;
  is_manual_estimate: true;
}

export interface RoundState {
  data_mode: DataMode;
  series_id: string;
  game_id: string;
  round_number: number;
  map_name: string;
  duration_sec: number;
  defender_id: string;
  defender_name: string;
  defender_agent: string;
  defender_team: string;
  map_bounds: MapBounds;
  events: DefenderEvent[];
  manual_smokes: ManualSmoke[];
  note: string;
}

export interface EvaluatedSmoke {
  id: string;
  label: string;
  agent: string;
  t_start: number;
  t_end: number;
  duration_sec: number;
  radius_px: number;
  cx: number;
  cy: number;
  is_fuel_based: boolean;
  note: string;
}

export interface VisibilitySample {
  t_sec: number;
  in_entry_window: boolean;
  exposed_angle_deg: number;
  cover_remaining_s: number;
  is_gap: boolean;
}

export interface GapWindow {
  start_sec: number;
  end_sec: number;
  duration_sec: number;
  max_exposed_angle_deg: number;
  reason: string;
}

export interface TimelineEvaluateResponse {
  data_mode: DataMode;
  entry_start_sec: number;
  entry_end_sec: number;
  step_sec: number;
  smokes: EvaluatedSmoke[];
  samples: VisibilitySample[];
  gap_windows: GapWindow[];
  total_gap_sec: number;
  max_exposed_angle_deg: number;
  crossing_fully_covered: boolean;
}

export type SiteId = "A" | "B";

export interface DecoyCue {
  t_sec: number;
  site: SiteId;
  cue_type: "ability" | "damage" | "kill" | "bomb";
  ability: string;
  weight: number;
  label: string;
}

export interface SuspicionPoint {
  t_sec: number;
  s_a: number;
  s_b: number;
  p_anchor_a: number;
  p_anchor_b: number;
  rotation_triggered: boolean;
  rotation_target: SiteId | null;
}

export interface RotationTrigger {
  t_sec: number;
  site: SiteId;
  suspicion_value: number;
  threshold_tau: number;
}

export interface SuspicionSeries {
  points: SuspicionPoint[];
  rotation_triggers: RotationTrigger[];
}

export interface BeliefDeltaPoint {
  t_sec: number;
  delta_s_a: number;
  delta_s_b: number;
  delta_p_anchor_a: number;
  delta_p_anchor_b: number;
}

export interface DeceptionSimulateResponse {
  data_mode: DataMode;
  decay_lambda: number;
  tau: number;
  tau_is_assumption: boolean;
  assumption_note: string;
  baseline: SuspicionSeries;
  with_decoy: SuspicionSeries;
  belief_delta: BeliefDeltaPoint[];
  max_belief_shift_to_a: number;
  max_belief_shift_to_b: number;
  decoy_triggered_rotation: boolean;
}

export interface SplitSummary {
  train_series_ids: string[];
  val_series_ids: string[];
  test_series_ids: string[];
  train_rounds: number;
  val_rounds: number;
  test_rounds: number;
}

export interface PositionModelMetrics {
  name: string;
  brier_score: number;
  log_loss: number;
  top1_coverage: number;
  top2_coverage: number;
  top1_hits: number;
  top2_hits: number;
  sample_count: number;
}

export interface CheckAResult {
  zones: string[];
  delta_t_range_sec: [number, number];
  tuned_diffusion_weight: number;
  sample_count: number;
  model: PositionModelMetrics;
  uniform_baseline: PositionModelMetrics;
  spot_frequency_baseline: PositionModelMetrics;
}

export interface PreRegisteredDefinitions {
  fake_definition: string;
  rotation_definition: string;
  early_utility_window_sec: number;
  rotation_delta_t_sec: number;
  zone_midline_nx: number;
}

export interface BacktestEvidenceItem {
  series_id: string;
  game_id: string;
  round_number: number;
  event_time_sec: number;
  site: SiteId;
  is_fake: boolean;
  actual_rotation: boolean;
  predicted_rotation: boolean;
  peak_suspicion: number;
  outcome: "TP" | "FP" | "FN" | "TN";
  summary: string;
}

export interface CheckBResult {
  definitions: PreRegisteredDefinitions;
  tuned_tau: number;
  decay_lambda: number;
  sample_count: number;
  fake_round_count: number;
  tp: number;
  fp: number;
  fn: number;
  tn: number;
  precision: number;
  recall: number;
  base_rate: number;
  evidence: BacktestEvidenceItem[];
}

export interface BacktestResponse {
  data_mode: DataMode;
  is_simulation_test: boolean;
  disclaimer: string;
  split: SplitSummary;
  check_a: CheckAResult;
  check_b: CheckBResult;
}

export interface EvidenceRow {
  id: string;
  tag: string;
  roundRef: string;
  timestampSec?: number;
  detail: string;
  tone?: "default" | "crimson" | "emerald" | "amber";
  scrubbable?: boolean;
}

export interface EvidenceDrawerState {
  title: string;
  dataMode: DataMode;
  isSimulationTest?: boolean;
  summary: string;
  sampleCountLabel?: string;
  note?: string;
  rows: EvidenceRow[];
}
