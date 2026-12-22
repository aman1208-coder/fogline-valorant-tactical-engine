from __future__ import annotations

import math

import pytest
from fastapi.testclient import TestClient

from app.grid_parser import build_synthetic_round
from app.main import app
from app.schemas import (
    DeceptionSimulateRequest,
    DecoyCue,
    DefenderEvent,
    ManualSmoke,
    TimelineEvaluateRequest,
    Vec2,
)
from app.smoke_config import get_smoke_configs
from app.suspicion import run_suspicion_trace, simulate_deception
from app.visibility import evaluate_timeline


def _market_smoke(agent: str, cast_time_sec: float, smoke_id: str = "s1") -> ManualSmoke:
    cfg = get_smoke_configs()[agent.lower()]
    return ManualSmoke(
        id=smoke_id,
        label="Manual Estimate",
        agent=cfg.agent,
        cast_time_sec=cast_time_sec,
        duration_sec=cfg.duration_sec,
        position=Vec2(x=552.0, y=470.0, nx=0.552, ny=0.470),
    )


def test_smoke_covering_full_crossing_yields_zero_gap() -> None:
    round_state = build_synthetic_round()
    # Omen smoke lasts 15.0s: cast at 5.0s -> active [5.0, 20.0), covers entry [14.0, 20.0).
    req = TimelineEvaluateRequest(
        round_state=round_state,
        manual_smokes=[_market_smoke("omen", cast_time_sec=5.0)],
        entry_start_sec=14.0,
        entry_end_sec=20.0,
        step_sec=0.5,
    )
    res = evaluate_timeline(req)

    assert res.total_gap_sec == 0.0
    assert res.gap_windows == []
    assert res.crossing_fully_covered is True
    assert res.max_exposed_angle_deg == 0.0
    entry_samples = [s for s in res.samples if s.in_entry_window]
    assert entry_samples
    assert all(s.cover_remaining_s > 0.0 for s in entry_samples)


def test_shifting_smoke_earlier_creates_exact_gap() -> None:
    round_state = build_synthetic_round()
    # Shift Omen smoke 2.5s earlier: cast at 2.5s -> expires at 17.5s -> gap [17.5, 20.0].
    req = TimelineEvaluateRequest(
        round_state=round_state,
        manual_smokes=[_market_smoke("omen", cast_time_sec=2.5)],
        entry_start_sec=14.0,
        entry_end_sec=20.0,
        step_sec=0.5,
    )
    res = evaluate_timeline(req)

    assert res.crossing_fully_covered is False
    assert len(res.gap_windows) == 1
    gap = res.gap_windows[0]
    assert gap.start_sec == pytest.approx(17.5)
    assert gap.end_sec == pytest.approx(20.0)
    assert res.total_gap_sec == pytest.approx(2.5)
    assert gap.max_exposed_angle_deg > 0.0
    assert "faded" in gap.reason.lower()


def test_multiple_smokes_extend_cover_and_close_gap() -> None:
    round_state = build_synthetic_round()
    # First Omen smoke expires at 17.5s; second Brimstone smoke (19.25s) cast at 12.0s covers through 31.25s.
    req = TimelineEvaluateRequest(
        round_state=round_state,
        manual_smokes=[
            _market_smoke("omen", cast_time_sec=2.5, smoke_id="s-omen"),
            _market_smoke("brimstone", cast_time_sec=12.0, smoke_id="s-brim"),
        ],
        entry_start_sec=14.0,
        entry_end_sec=20.0,
        step_sec=0.5,
    )
    res = evaluate_timeline(req)

    assert res.crossing_fully_covered is True
    assert res.total_gap_sec == 0.0
    assert len(res.smokes) == 2
    assert res.smokes[0].duration_sec == pytest.approx(15.0)
    assert res.smokes[1].duration_sec == pytest.approx(19.25)
    assert all(s.label == "Manual Estimate" for s in res.smokes)


def test_suspicion_decays_smoothly_with_zero_cues() -> None:
    decay_lambda = 0.15
    step_sec = 0.5
    trace = run_suspicion_trace(
        cues=[(0.0, "A", 1.0)],
        duration_sec=10.0,
        decay_lambda=decay_lambda,
        tau=2.0,
        step_sec=step_sec,
    )
    assert len(trace.points) == 21
    expected_factor = math.exp(-decay_lambda * step_sec)
    for idx in range(1, len(trace.points)):
        prev = trace.points[idx - 1].s_a
        curr = trace.points[idx].s_a
        assert curr < prev
        assert curr == pytest.approx(prev * expected_factor, abs=1e-5)
    assert all(p.s_b == 0.0 for p in trace.points)
    assert trace.rotation_triggers == []


def test_decoy_smoke_raises_suspicion_past_tau_and_triggers_rotation() -> None:
    round_state = build_synthetic_round()
    req = DeceptionSimulateRequest(
        round_state=round_state,
        decoy_cues=[
            DecoyCue(
                t_sec=10.0,
                site="A",
                cue_type="ability",
                ability="dark-cover",
                weight=1.15,
                label="Fake Smoke (Manual Estimate)",
            )
        ],
        decay_lambda=0.12,
        tau=1.0,
        step_sec=0.5,
    )
    res = simulate_deception(req)

    assert res.tau_is_assumption is True
    assert "assumption" in res.assumption_note.lower()
    assert res.decoy_triggered_rotation is True
    assert res.max_belief_shift_to_a > 0.0
    assert any(tr.site == "A" and tr.t_sec == pytest.approx(10.0) for tr in res.with_decoy.rotation_triggers)
    # Side-by-side lengths align
    assert len(res.baseline.points) == len(res.with_decoy.points) == len(res.belief_delta)


def test_suspicion_ignores_footstep_events() -> None:
    round_state = build_synthetic_round().model_copy(
        update={
            "events": [
                DefenderEvent(
                    event_id="bad-sound-1",
                    t_sec=2.0,
                    event_type="player-heard-footstep",
                    category="ability",
                    position=Vec2(x=800.0, y=200.0, nx=0.8, ny=0.2),
                    detail="Should be ignored",
                    alive=True,
                )
            ]
        }
    )
    res = simulate_deception(DeceptionSimulateRequest(round_state=round_state))
    assert all(p.s_a == 0.0 and p.s_b == 0.0 for p in res.baseline.points)


def test_phase2_api_endpoints() -> None:
    client = TestClient(app)
    round_state = build_synthetic_round()

    tl_resp = client.post(
        "/api/timeline/evaluate",
        json={
            "round_state": round_state.model_dump(),
            "manual_smokes": [_market_smoke("omen", cast_time_sec=2.5).model_dump()],
            "entry_start_sec": 14.0,
            "entry_end_sec": 20.0,
            "step_sec": 0.5,
        },
    )
    assert tl_resp.status_code == 200
    tl_data = tl_resp.json()
    assert tl_data["total_gap_sec"] == pytest.approx(2.5)
    assert tl_data["crossing_fully_covered"] is False

    bad_tl = client.post(
        "/api/timeline/evaluate",
        json={
            "round_state": round_state.model_dump(),
            "manual_smokes": [],
            "entry_start_sec": 20.0,
            "entry_end_sec": 14.0,
        },
    )
    assert bad_tl.status_code == 422

    dec_resp = client.post(
        "/api/deception/simulate",
        json={
            "round_state": round_state.model_dump(),
            "decoy_cues": [{"t_sec": 10.0, "site": "A", "weight": 1.15}],
            "decay_lambda": 0.12,
            "tau": 1.0,
        },
    )
    assert dec_resp.status_code == 200
    dec_data = dec_resp.json()
    assert dec_data["decoy_triggered_rotation"] is True
    assert dec_data["tau_is_assumption"] is True
