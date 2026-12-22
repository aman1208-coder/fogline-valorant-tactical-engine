from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from app.grid_parser import (
    build_synthetic_round,
    extract_events_with_rollbacks,
    get_data_dir,
)
from app.main import app
from app.schemas import RoundState
from app.smoke_config import get_smoke_configs

SOUND_TOKENS = ("sound", "step", "foot", "hear", "noise")


def test_rollback_game_and_event_handling() -> None:
    envelopes = [
        {
            "occurredAt": "2025-01-16T22:00:00.000Z",
            "events": [
                {
                    "id": "g1-start",
                    "type": "series-started-game",
                    "actor": {"type": "series", "id": "s1"},
                    "action": "started",
                    "target": {"type": "game", "id": "game-abandoned"},
                    "includesFullState": True,
                    "seriesState": {
                        "id": "s1",
                        "games": [
                            {
                                "id": "game-abandoned",
                                "map": {"name": "ascent"},
                                "teams": [],
                            }
                        ],
                    },
                },
                {
                    "id": "g1-kill",
                    "type": "player-killed-player",
                    "actor": {"type": "player", "id": "p1"},
                    "action": "killed",
                    "target": {"type": "player", "id": "p2"},
                    "includesFullState": False,
                    "seriesState": {"id": "s1", "games": [{"id": "game-abandoned"}]},
                },
            ],
        },
        {
            "occurredAt": "2025-01-16T22:01:00.000Z",
            "events": [
                {
                    "id": "g1-rollback",
                    "type": "series-!started-game",
                    "actor": {"type": "series", "id": "s1"},
                    "action": "!started",
                    "target": {"type": "game", "id": "game-abandoned"},
                    "includesFullState": False,
                    "seriesStateDelta": {"games": [{"id": "game-abandoned"}]},
                }
            ],
        },
        {
            "occurredAt": "2025-01-16T22:05:00.000Z",
            "events": [
                {
                    "id": "g2-start",
                    "type": "series-started-game",
                    "actor": {"type": "series", "id": "s1"},
                    "action": "started",
                    "target": {"type": "game", "id": "game-real"},
                    "includesFullState": True,
                    "seriesState": {
                        "id": "s1",
                        "games": [
                            {
                                "id": "game-real",
                                "map": {"name": "split"},
                                "teams": [],
                            }
                        ],
                    },
                },
                {
                    "id": "g2-ability-1",
                    "type": "player-used-ability",
                    "actor": {"type": "player", "id": "p1"},
                    "action": "used",
                    "target": {"type": "ability", "id": "dark-cover"},
                    "includesFullState": False,
                    "seriesState": {"id": "s1", "games": [{"id": "game-real"}]},
                },
                {
                    "id": "g2-ability-undo",
                    "type": "player-!used-ability",
                    "actor": {"type": "player", "id": "p1"},
                    "action": "!used",
                    "target": {"type": "ability", "id": "dark-cover"},
                    "includesFullState": False,
                    "seriesState": {"id": "s1", "games": [{"id": "game-real"}]},
                },
                {
                    "id": "g2-ability-2",
                    "type": "player-used-ability",
                    "actor": {"type": "player", "id": "p1"},
                    "action": "used",
                    "target": {"type": "ability", "id": "paranoia"},
                    "includesFullState": False,
                    "seriesState": {"id": "s1", "games": [{"id": "game-real"}]},
                },
            ],
        },
    ]

    records, final_state = extract_events_with_rollbacks(envelopes)
    assert all(r["game_id"] != "game-abandoned" for r in records)
    assert [g["id"] for g in final_state["games"]] == ["game-real"]
    ability_ids = [r["id"] for r in records if r["type"] == "player-used-ability"]
    assert ability_ids == ["g2-ability-2"]


def test_partial_series_state_merge_preserves_full_state() -> None:
    envelopes = [
        {
            "occurredAt": "2025-01-16T22:10:00.000Z",
            "events": [
                {
                    "id": "full-1",
                    "type": "round-ended-freezetime",
                    "actor": {"type": "round", "id": "r1"},
                    "action": "ended",
                    "target": {"type": "freezetime", "id": "ft1"},
                    "includesFullState": True,
                    "seriesState": {
                        "id": "s1",
                        "games": [
                            {
                                "id": "g1",
                                "map": {"name": "split"},
                                "teams": [
                                    {
                                        "id": "t1",
                                        "name": "Defenders",
                                        "side": "defender",
                                        "players": [
                                            {
                                                "id": "p1",
                                                "name": "PlayerOne",
                                                "character": {"name": "omen"},
                                                "position": {"x": 100.0, "y": 200.0},
                                                "alive": True,
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                    },
                }
            ],
        },
        {
            "occurredAt": "2025-01-16T22:10:05.000Z",
            "events": [
                {
                    "id": "partial-1",
                    "type": "player-damaged-player",
                    "actor": {"type": "player", "id": "p9"},
                    "action": "damaged",
                    "target": {"type": "player", "id": "p1"},
                    "includesFullState": False,
                    "seriesState": {
                        "id": "s1",
                        "games": [
                            {
                                "id": "g1",
                                "teams": [
                                    {
                                        "id": "t1",
                                        "players": [
                                            {
                                                "id": "p1",
                                                "position": {"x": 250.0, "y": 350.0},
                                            }
                                        ],
                                    }
                                ],
                            }
                        ],
                    },
                }
            ],
        },
    ]

    records, final_state = extract_events_with_rollbacks(envelopes)
    assert len(records) == 2
    p1 = records[1]["players"]["p1"]
    assert p1["side"] == "defender"
    assert p1["character"] == "omen"
    assert p1["position"] == {"x": 250.0, "y": 350.0}
    assert final_state["games"][0]["map"]["name"] == "split"


def test_smoke_config_positive_distinct_and_viper_note() -> None:
    configs = get_smoke_configs()
    expected = {"omen", "brimstone", "astra", "clove", "viper"}
    assert expected.issubset(configs.keys())

    durations = [configs[k].duration_sec for k in expected]
    assert all(d > 0 for d in durations)
    assert len(set(durations)) == len(expected), "Smoke durations must be distinct per agent"

    viper = configs["viper"]
    assert viper.is_fuel_based is True
    assert "fuel" in viper.note.lower()


def test_synthetic_round_conforms_to_schema() -> None:
    round_state = build_synthetic_round()
    validated = RoundState.model_validate(round_state.model_dump())

    assert validated.data_mode == "synthetic"
    assert len(validated.events) >= 2
    times = [e.t_sec for e in validated.events]
    assert times == sorted(times)
    assert all(0.0 <= t <= validated.duration_sec for t in times)
    for event in validated.events:
        assert 0.0 <= event.position.nx <= 1.0
        assert 0.0 <= event.position.ny <= 1.0
        assert not any(tok in event.event_type.lower() for tok in SOUND_TOKENS)


def test_api_endpoints() -> None:
    client = TestClient(app)

    health_resp = client.get("/api/health")
    assert health_resp.status_code == 200
    assert health_resp.json()["status"] == "ok"
    assert health_resp.json()["default_mode"] == "synthetic"

    smokes_resp = client.get("/api/smokes/config")
    assert smokes_resp.status_code == 200
    smokes_data = smokes_resp.json()
    assert {"omen", "brimstone", "astra", "clove", "viper"}.issubset(smokes_data.keys())

    default_round_resp = client.get("/api/round")
    assert default_round_resp.status_code == 200
    parsed = RoundState.model_validate(default_round_resp.json())
    assert parsed.data_mode == "synthetic"


_REAL_FEED = pathlib.Path(get_data_dir()) / "val" / "events_2748743_grid.jsonl.zst"


@pytest.mark.skipif(not _REAL_FEED.exists(), reason="Local GRID starter data not present")
def test_real_local_round_if_data_present() -> None:
    client = TestClient(app)
    resp = client.get("/api/round?mode=real_local&series_id=2748743")
    assert resp.status_code == 200
    parsed = RoundState.model_validate(resp.json())

    assert parsed.data_mode == "real_local"
    assert parsed.series_id == "2748743"
    assert len(parsed.events) >= 2
    assert all(
        not any(tok in e.event_type.lower() for tok in SOUND_TOKENS)
        for e in parsed.events
    )
    assert any(
        e.ability_cast is not None and e.ability_cast.from_supplement
        for e in parsed.events
    )
