from __future__ import annotations

import copy
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

try:
    from compression import zstd
except ImportError:
    import zstandard as zstd  # type: ignore[no-redef]

from app.schemas import (
    AbilityCast,
    DefenderEvent,
    EventCategory,
    MapBounds,
    RoundState,
    Vec2,
    Vec3,
)

OBSERVABLE_EVENT_CATEGORY: dict[str, EventCategory] = {
    "player-used-ability": "ability",
    "player-damaged-player": "damage",
    "player-selfdamaged-player": "damage",
    "player-teamdamaged-player": "damage",
    "player-killed-player": "kill",
    "player-selfkilled-player": "kill",
    "player-completed-plantBomb": "bomb",
    "player-completed-beginDefuseBomb": "bomb",
    "player-completed-stopDefuseBomb": "bomb",
    "player-completed-reachDefuseBombCheckpoint": "bomb",
    "player-completed-defuseBomb": "bomb",
    "player-completed-explodeBomb": "bomb",
    "player-completed-captureUltimateOrb": "orb",
}


def get_data_dir() -> Path:
    env_dir = os.environ.get("STL_DATA_DIR")
    if env_dir:
        return Path(env_dir)
    # Default to ../stl-hackathon-2026-grid-starter relative to the repo root.
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root.parent / "stl-hackathon-2026-grid-starter"


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def normalize_pos(x: float, y: float, bounds: MapBounds) -> Vec2:
    span_x = bounds.max_x - bounds.min_x
    span_y = bounds.max_y - bounds.min_y
    nx = _clamp((x - bounds.min_x) / span_x) if span_x else 0.5
    ny = _clamp((y - bounds.min_y) / span_y) if span_y else 0.5
    return Vec2(x=x, y=y, nx=nx, ny=ny)


def _is_id_dict_list(items: Any) -> bool:
    return (
        isinstance(items, list)
        and all(isinstance(item, dict) and "id" in item for item in items)
    )


def merge_partial_state(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge a partial GRID seriesState into base without deleting omitted keys."""
    for key, value in patch.items():
        existing = base.get(key)
        if isinstance(existing, dict) and isinstance(value, dict):
            merge_partial_state(existing, value)
        elif _is_id_dict_list(existing) and _is_id_dict_list(value):
            by_id: dict[str, dict[str, Any]] = {
                str(item["id"]): item for item in existing
            }
            for item in value:
                item_id = str(item["id"])
                if item_id in by_id:
                    merge_partial_state(by_id[item_id], item)
                else:
                    existing.append(item)
                    by_id[item_id] = item
        else:
            base[key] = value
    return base


def _parse_iso(ts: str) -> datetime:
    if ts.endswith("Z"):
        ts = ts[:-1] + "+00:00"
    return datetime.fromisoformat(ts)


def _extract_active_game(event: dict[str, Any], series_state: dict[str, Any]) -> dict[str, Any] | None:
    patch = event.get("seriesState") or {}
    patch_games = patch.get("games") or []
    state_games = series_state.get("games") or []
    if patch_games and isinstance(patch_games[0], dict):
        gid = str(patch_games[0].get("id", ""))
        for g in state_games:
            if str(g.get("id", "")) == gid:
                return g
    if state_games:
        # Prefer last started/active game in the merged state.
        return state_games[-1]
    return None


def _snapshot_game_players(game: dict[str, Any] | None) -> tuple[str | None, str, dict[str, float] | None, dict[str, dict[str, Any]]]:
    if not game:
        return None, "unknown", None, {}
    game_id = str(game.get("id", "")) or None
    map_info = game.get("map") or {}
    map_name = str(map_info.get("name") or "unknown")
    bounds = map_info.get("bounds")
    bounds_dict: dict[str, float] | None = None
    if isinstance(bounds, dict) and "min" in bounds and "max" in bounds:
        bmin = bounds["min"]
        bmax = bounds["max"]
        if all(k in bmin for k in ("x", "y")) and all(k in bmax for k in ("x", "y")):
            bounds_dict = {
                "min_x": float(bmin["x"]),
                "min_y": float(bmin["y"]),
                "max_x": float(bmax["x"]),
                "max_y": float(bmax["y"]),
            }

    players: dict[str, dict[str, Any]] = {}
    for team in game.get("teams") or []:
        team_id = str(team.get("id", ""))
        team_name = str(team.get("name") or team_id)
        side = str(team.get("side") or "")
        for p in team.get("players") or []:
            pid = str(p.get("id", ""))
            if not pid:
                continue
            char = p.get("character") or {}
            char_name = str(char.get("name") or char.get("id") or "unknown")
            pos = p.get("position")
            pos_copy = (
                {"x": float(pos["x"]), "y": float(pos["y"])}
                if isinstance(pos, dict) and "x" in pos and "y" in pos
                else None
            )
            players[pid] = {
                "id": pid,
                "name": str(p.get("name") or pid),
                "team_id": team_id,
                "team_name": team_name,
                "side": side,
                "character": char_name,
                "alive": bool(p.get("alive", True)),
                "position": pos_copy,
            }
    return game_id, map_name, bounds_dict, players


def _is_rollback_event(event: dict[str, Any]) -> bool:
    etype = str(event.get("type", ""))
    action = str(event.get("action", ""))
    return "-!" in etype or action.startswith("!")


def _rollback_game_id(event: dict[str, Any]) -> str | None:
    target = event.get("target") or {}
    if target.get("id"):
        return str(target["id"])
    delta_games = (event.get("seriesStateDelta") or {}).get("games") or []
    if delta_games and isinstance(delta_games[0], dict) and delta_games[0].get("id"):
        return str(delta_games[0]["id"])
    patch_games = (event.get("seriesState") or {}).get("games") or []
    if patch_games and isinstance(patch_games[0], dict) and patch_games[0].get("id"):
        return str(patch_games[0]["id"])
    return None


def extract_events_with_rollbacks(
    envelopes: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Replay GRID envelopes with partial-state merging and `!` rollback handling."""
    series_state: dict[str, Any] = {}
    records: list[dict[str, Any]] = []

    for env in envelopes:
        occurred_at = env.get("occurredAt")
        for event in env.get("events") or []:
            etype = str(event.get("type", ""))
            actor = event.get("actor") or {}
            target = event.get("target") or {}
            actor_id = str(actor.get("id")) if actor.get("id") is not None else None
            target_id = str(target.get("id")) if target.get("id") is not None else None

            if _is_rollback_event(event):
                if etype == "series-!started-game":
                    gid = _rollback_game_id(event)
                    if gid:
                        records = [r for r in records if r.get("game_id") != gid]
                        if isinstance(series_state.get("games"), list):
                            series_state["games"] = [
                                g
                                for g in series_state["games"]
                                if str(g.get("id", "")) != gid
                            ]
                else:
                    original_type = etype.replace("-!", "-", 1)
                    for idx in range(len(records) - 1, -1, -1):
                        rec = records[idx]
                        if rec.get("type") != original_type:
                            continue
                        if actor_id and rec.get("actor_id") != actor_id:
                            continue
                        if target_id and rec.get("target_id") != target_id:
                            continue
                        records.pop(idx)
                        break

                if event.get("includesFullState") and isinstance(event.get("seriesState"), dict):
                    series_state = copy.deepcopy(event["seriesState"])
                elif isinstance(event.get("seriesState"), dict):
                    series_state = merge_partial_state(series_state, event["seriesState"])
                continue

            if event.get("includesFullState") and isinstance(event.get("seriesState"), dict):
                series_state = copy.deepcopy(event["seriesState"])
            elif isinstance(event.get("seriesState"), dict):
                series_state = merge_partial_state(series_state, event["seriesState"])

            active_game = _extract_active_game(event, series_state)
            game_id, map_name, bounds_dict, players_snap = _snapshot_game_players(active_game)

            records.append(
                {
                    "id": str(event.get("id", "")),
                    "type": etype,
                    "occurred_at": occurred_at,
                    "actor_id": actor_id,
                    "target_id": target_id,
                    "actor": actor,
                    "target": target,
                    "game_id": game_id,
                    "map_name": map_name,
                    "map_bounds": bounds_dict,
                    "players": players_snap,
                }
            )

    return records, series_state


def load_ability_supplements(series_id: str, data_dir: Path) -> dict[str, dict[str, Any]]:
    supp_path = data_dir / "val-ability-supplements" / f"{series_id}.jsonl.zst"
    if not supp_path.exists():
        return {}
    casts: dict[str, dict[str, Any]] = {}
    with zstd.open(supp_path, "rt", encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            grid_event_id = row.get("grid_event_id")
            if grid_event_id:
                casts[str(grid_event_id)] = row
    return casts


def _iter_envelopes(feed_path: Path) -> Iterable[dict[str, Any]]:
    with zstd.open(feed_path, "rt", encoding="utf-8") as f:
        for line in f:
            yield json.loads(line)


def _participant_position(record: dict[str, Any], player_id: str) -> dict[str, float] | None:
    for key in ("actor", "target"):
        part = record.get(key) or {}
        if str(part.get("id", "")) == player_id:
            pos = ((part.get("state") or {}).get("game") or {}).get("position")
            if isinstance(pos, dict) and "x" in pos and "y" in pos:
                return {"x": float(pos["x"]), "y": float(pos["y"])}
    snap = (record.get("players") or {}).get(player_id) or {}
    return snap.get("position")


def _build_ability_cast(record: dict[str, Any], supp_row: dict[str, Any] | None) -> AbilityCast:
    event_id = record["id"]
    ability_name = record.get("target_id") or "ability"
    if supp_row:
        interp = supp_row.get("interpolated") or {}
        pos_raw = interp.get("position")
        view_raw = interp.get("view")
        pos3 = (
            Vec3(x=float(pos_raw["x"]), y=float(pos_raw["y"]), z=float(pos_raw["z"]))
            if isinstance(pos_raw, dict) and all(k in pos_raw for k in ("x", "y", "z"))
            else None
        )
        view3 = (
            Vec3(x=float(view_raw["x"]), y=float(view_raw["y"]), z=float(view_raw["z"]))
            if isinstance(view_raw, dict) and all(k in view_raw for k in ("x", "y", "z"))
            else None
        )
        return AbilityCast(
            grid_event_id=event_id,
            ability=str(supp_row.get("ability") or ability_name),
            slot=str(supp_row["slot"]) if supp_row.get("slot") is not None else None,
            charges_consumed=(
                int(supp_row["charges_consumed"])
                if supp_row.get("charges_consumed") is not None
                else None
            ),
            position=pos3,
            view=view3,
            quality=str(supp_row["quality"]) if supp_row.get("quality") is not None else None,
            from_supplement=True,
        )
    return AbilityCast(
        grid_event_id=event_id,
        ability=ability_name,
        from_supplement=False,
    )


def _format_event_detail(record: dict[str, Any], player_id: str, category: EventCategory) -> str:
    players = record.get("players") or {}
    actor_name = (players.get(record.get("actor_id") or "") or {}).get("name") or record.get("actor_id") or "unknown"
    target_name = (players.get(record.get("target_id") or "") or {}).get("name") or record.get("target_id") or "unknown"
    if category == "ability":
        return f"Used {record.get('target_id') or 'ability'}"
    if category == "damage":
        if record.get("actor_id") == player_id:
            return f"Dealt damage to {target_name}"
        return f"Took damage from {actor_name}"
    if category == "kill":
        if record.get("actor_id") == player_id:
            return f"Eliminated {target_name}"
        return f"Eliminated by {actor_name}"
    if category == "bomb":
        return record["type"].replace("player-completed-", "")
    if category == "orb":
        return "Captured ultimate orb"
    return "Round started (freezetime ended)"


def parse_real_round(
    series_id: str = "2748743",
    data_dir: Path | None = None,
    round_number: int = 1,
    max_duration_sec: float = 35.0,
) -> RoundState:
    resolved_dir = data_dir or get_data_dir()
    feed_path = resolved_dir / "val" / f"events_{series_id}_grid.jsonl.zst"
    if not feed_path.exists():
        raise FileNotFoundError(
            f"Local GRID feed not found at '{feed_path}'. "
            "Set STL_DATA_DIR or use mode=synthetic."
        )

    records, _final_state = extract_events_with_rollbacks(_iter_envelopes(feed_path))
    supplements = load_ability_supplements(series_id, resolved_dir)

    # Group non-rolled-back records by game_id preserving order.
    game_order: list[str] = []
    by_game: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        gid = rec.get("game_id")
        if not gid:
            continue
        if gid not in by_game:
            game_order.append(gid)
            by_game[gid] = []
        by_game[gid].append(rec)

    if not game_order:
        raise ValueError(f"No valid games found in series {series_id}.")

    selected_game_id = game_order[0]
    game_records = by_game[selected_game_id]

    # Segment rounds between round-ended-freezetime and game-ended-round.
    rounds: list[tuple[dict[str, Any], list[dict[str, Any]]]] = []
    current_start: dict[str, Any] | None = None
    current_events: list[dict[str, Any]] = []
    for rec in game_records:
        if rec["type"] == "round-ended-freezetime":
            current_start = rec
            current_events = []
        elif rec["type"] == "game-ended-round" and current_start is not None:
            rounds.append((current_start, current_events))
            current_start = None
            current_events = []
        elif current_start is not None:
            current_events.append(rec)
    if current_start is not None:
        rounds.append((current_start, current_events))

    if not rounds:
        raise ValueError(f"No rounds found in game {selected_game_id} of series {series_id}.")

    chosen_idx = max(0, min(round_number - 1, len(rounds) - 1))
    start_rec, round_recs = rounds[chosen_idx]

    def _defender_candidates(s_rec: dict[str, Any], r_recs: list[dict[str, Any]]) -> list[tuple[int, int, str]]:
        start_ts = _parse_iso(s_rec["occurred_at"])
        defenders = [
            pid
            for pid, pinfo in (s_rec.get("players") or {}).items()
            if pinfo.get("side") == "defender"
        ]
        counts: list[tuple[int, int, str]] = []
        for pid in defenders:
            obs_count = 0
            supp_count = 0
            for rec in r_recs:
                cat = OBSERVABLE_EVENT_CATEGORY.get(rec["type"])
                if not cat or not rec.get("occurred_at"):
                    continue
                t_sec = (_parse_iso(rec["occurred_at"]) - start_ts).total_seconds()
                if t_sec < 0.0 or t_sec > max_duration_sec:
                    continue
                if rec.get("actor_id") == pid or rec.get("target_id") == pid:
                    obs_count += 1
                    if cat == "ability" and rec["id"] in supplements:
                        supp_count += 1
            counts.append((obs_count, supp_count, pid))
        counts.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return counts

    ranked = _defender_candidates(start_rec, round_recs)
    if not ranked or ranked[0][0] == 0:
        for idx, (s_rec, r_recs) in enumerate(rounds):
            alt = _defender_candidates(s_rec, r_recs)
            if alt and alt[0][0] > 0:
                chosen_idx, start_rec, round_recs, ranked = idx, s_rec, r_recs, alt
                break

    if not ranked:
        raise ValueError(f"No defender players found in series {series_id}.")

    defender_id = ranked[0][2]
    start_players = start_rec.get("players") or {}
    def_info = start_players[defender_id]

    bounds_raw = start_rec.get("map_bounds")
    if bounds_raw:
        bounds = MapBounds(**bounds_raw)
    else:
        # Fallback bounding box computed from observed positions if map.bounds is missing.
        xs: list[float] = []
        ys: list[float] = []
        for pinfo in start_players.values():
            if pinfo.get("position"):
                xs.append(pinfo["position"]["x"])
                ys.append(pinfo["position"]["y"])
        bounds = MapBounds(
            min_x=min(xs, default=0.0) - 500.0,
            min_y=min(ys, default=0.0) - 500.0,
            max_x=max(xs, default=1000.0) + 500.0,
            max_y=max(ys, default=1000.0) + 500.0,
        )

    start_ts = _parse_iso(start_rec["occurred_at"])
    start_pos_raw = def_info.get("position") or {
        "x": (bounds.min_x + bounds.max_x) / 2.0,
        "y": (bounds.min_y + bounds.max_y) / 2.0,
    }
    defender_events: list[DefenderEvent] = [
        DefenderEvent(
            event_id=start_rec["id"] or f"{selected_game_id}-r{chosen_idx + 1}-start",
            t_sec=0.0,
            occurred_at=start_rec["occurred_at"],
            event_type="round-ended-freezetime",
            category="round_start",
            position=normalize_pos(start_pos_raw["x"], start_pos_raw["y"], bounds),
            detail="Round started (freezetime ended)",
            alive=True,
        )
    ]

    last_pos_raw = start_pos_raw
    alive = True
    for rec in round_recs:
        cat = OBSERVABLE_EVENT_CATEGORY.get(rec["type"])
        if not cat or not rec.get("occurred_at"):
            continue
        if rec.get("actor_id") != defender_id and rec.get("target_id") != defender_id:
            continue
        t_sec = round((_parse_iso(rec["occurred_at"]) - start_ts).total_seconds(), 2)
        if t_sec < 0.0 or t_sec > max_duration_sec:
            continue

        supp_row = supplements.get(rec["id"]) if cat == "ability" and rec.get("actor_id") == defender_id else None
        ability_cast = _build_ability_cast(rec, supp_row) if cat == "ability" and rec.get("actor_id") == defender_id else None

        pos_raw: dict[str, float] | None = None
        if ability_cast and ability_cast.position is not None:
            pos_raw = {"x": ability_cast.position.x, "y": ability_cast.position.y}
        else:
            pos_raw = _participant_position(rec, defender_id)
        if pos_raw is None:
            pos_raw = last_pos_raw
        last_pos_raw = pos_raw

        if cat == "kill" and rec.get("target_id") == defender_id:
            alive = False

        defender_events.append(
            DefenderEvent(
                event_id=rec["id"],
                t_sec=t_sec,
                occurred_at=rec["occurred_at"],
                event_type=rec["type"],
                category=cat,
                position=normalize_pos(pos_raw["x"], pos_raw["y"], bounds),
                detail=_format_event_detail(rec, defender_id, cat),
                ability_cast=ability_cast,
                alive=alive,
            )
        )

    return RoundState(
        data_mode="real_local",
        series_id=series_id,
        game_id=selected_game_id,
        round_number=chosen_idx + 1,
        map_name=start_rec.get("map_name") or "unknown",
        duration_sec=max_duration_sec,
        defender_id=defender_id,
        defender_name=def_info.get("name") or defender_id,
        defender_agent=(def_info.get("character") or "unknown").title(),
        defender_team=def_info.get("team_name") or "Defenders",
        map_bounds=bounds,
        events=defender_events,
        note=(
            "Loaded locally from GRID feed + ability supplement. "
            "Observable events only — zero footstep/sound events exist in the feed."
        ),
    )


def build_synthetic_round() -> RoundState:
    bounds = MapBounds(min_x=0.0, min_y=0.0, max_x=1000.0, max_y=1000.0)

    def _p(x: float, y: float) -> Vec2:
        return normalize_pos(x, y, bounds)

    events = [
        DefenderEvent(
            event_id="syn-evt-0",
            t_sec=0.0,
            occurred_at="2025-01-01T00:00:00.000Z",
            event_type="round-ended-freezetime",
            category="round_start",
            position=_p(620.0, 480.0),
            detail="Barrier drop near B Site / Market threshold",
            alive=True,
        ),
        DefenderEvent(
            event_id="syn-evt-1",
            t_sec=4.5,
            occurred_at="2025-01-01T00:00:04.500Z",
            event_type="player-used-ability",
            category="ability",
            position=_p(580.0, 380.0),
            detail="Used Dark Cover from Market corner",
            ability_cast=AbilityCast(
                grid_event_id="syn-evt-1",
                ability="dark-cover",
                slot="ABILITY_2",
                charges_consumed=1,
                position=Vec3(x=580.0, y=380.0, z=0.0),
                view=Vec3(x=-0.82, y=0.57, z=0.0),
                quality="synthetic",
                from_supplement=False,
            ),
            alive=True,
        ),
        DefenderEvent(
            event_id="syn-evt-2",
            t_sec=12.0,
            occurred_at="2025-01-01T00:00:12.000Z",
            event_type="player-damaged-player",
            category="damage",
            position=_p(380.0, 560.0),
            detail="Brief rifle trade at B Main choke",
            alive=True,
        ),
        DefenderEvent(
            event_id="syn-evt-3",
            t_sec=19.5,
            occurred_at="2025-01-01T00:00:19.500Z",
            event_type="player-used-ability",
            category="ability",
            position=_p(540.0, 660.0),
            detail="Used Paranoia anchoring B Site",
            ability_cast=AbilityCast(
                grid_event_id="syn-evt-3",
                ability="paranoia",
                slot="ABILITY_1",
                charges_consumed=1,
                position=Vec3(x=540.0, y=660.0, z=0.0),
                view=Vec3(x=-0.94, y=-0.34, z=0.0),
                quality="synthetic",
                from_supplement=False,
            ),
            alive=True,
        ),
        DefenderEvent(
            event_id="syn-evt-4",
            t_sec=26.5,
            occurred_at="2025-01-01T00:00:26.500Z",
            event_type="player-killed-player",
            category="kill",
            position=_p(680.0, 440.0),
            detail="Confirmed elimination holding Market–CT cross",
            alive=True,
        ),
        DefenderEvent(
            event_id="syn-evt-5",
            t_sec=32.0,
            occurred_at="2025-01-01T00:00:32.000Z",
            event_type="player-completed-captureUltimateOrb",
            category="orb",
            position=_p(780.0, 260.0),
            detail="Captured ultimate orb rotating toward CT Spawn",
            alive=True,
        ),
    ]

    return RoundState(
        data_mode="synthetic",
        series_id="synthetic-demo",
        game_id="synthetic-game-1",
        round_number=1,
        map_name="B Sector Schematic (B Main / Market / CT)",
        duration_sec=35.0,
        defender_id="def-omen-01",
        defender_name="Sentinel-01",
        defender_agent="Omen",
        defender_team="Defenders",
        map_bounds=bounds,
        events=events,
        note=(
            "Synthetic demo round with sparse observable events only. "
            "No GRID data files required and zero footstep assumptions."
        ),
    )
