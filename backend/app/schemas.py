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
