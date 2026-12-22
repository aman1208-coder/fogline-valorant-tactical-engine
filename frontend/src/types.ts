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
