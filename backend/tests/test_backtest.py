from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from app.backtest import (
    compute_classification_metrics,
    run_synthetic_backtest,
    split_series_ids,
)
from app.grid_parser import get_data_dir
from app.main import app
from app.schemas import BacktestResponse


def test_whole_match_split_no_overlap_and_deterministic() -> None:
    ids = [f"s{i:02d}" for i in range(15, 0, -1)]
    train1, val1, test1 = split_series_ids(ids)
    train2, val2, test2 = split_series_ids(ids)

    assert (train1, val1, test1) == (train2, val2, test2)
    assert len(train1) == 9
    assert len(val1) == 3
    assert len(test1) == 3

    assert set(train1).isdisjoint(val1)
    assert set(train1).isdisjoint(test1)
    assert set(val1).isdisjoint(test1)
    assert set(train1) | set(val1) | set(test1) == set(ids)


def test_classification_metrics_hand_checked_fixture() -> None:
    precision, recall, base_rate = compute_classification_metrics(
        tp=6, fp=2, fn=4, tn=8
    )
    assert precision == pytest.approx(0.75)
    assert recall == pytest.approx(0.60)
    assert base_rate == pytest.approx(0.50)
    assert all(0.0 <= m <= 1.0 for m in (precision, recall, base_rate))

    p0, r0, b0 = compute_classification_metrics(tp=0, fp=0, fn=0, tn=5)
    assert (p0, r0, b0) == (0.0, 0.0, 0.0)


def test_synthetic_backtest_flags_and_bounds() -> None:
    res = run_synthetic_backtest(num_series=15)
    assert res.data_mode == "synthetic"
    assert res.is_simulation_test is True
    assert "simulation test" in res.disclaimer.lower()

    train_set = set(res.split.train_series_ids)
    val_set = set(res.split.val_series_ids)
    test_set = set(res.split.test_series_ids)
    assert train_set.isdisjoint(val_set)
    assert train_set.isdisjoint(test_set)
    assert val_set.isdisjoint(test_set)

    # Check A baselines exist and report valid non-negative scores.
    for metrics in (
        res.check_a.model,
        res.check_a.uniform_baseline,
        res.check_a.spot_frequency_baseline,
    ):
        assert metrics.brier_score >= 0.0
        assert metrics.log_loss >= 0.0
        assert 0.0 <= metrics.top1_coverage <= 1.0
        assert 0.0 <= metrics.top2_coverage <= 1.0
        assert metrics.sample_count == res.check_a.sample_count

    # Check B precision/recall/base_rate bounded and consistent with TP/FP/FN/TN.
    cb = res.check_b
    assert cb.tp + cb.fp + cb.fn + cb.tn == cb.sample_count
    assert 0.0 <= cb.precision <= 1.0
    assert 0.0 <= cb.recall <= 1.0
    assert 0.0 <= cb.base_rate <= 1.0
    exp_p, exp_r, exp_b = compute_classification_metrics(cb.tp, cb.fp, cb.fn, cb.tn)
    assert cb.precision == pytest.approx(exp_p, abs=1e-4)
    assert cb.recall == pytest.approx(exp_r, abs=1e-4)
    assert cb.base_rate == pytest.approx(exp_b, abs=1e-4)


def test_backtest_api_endpoint_default_synthetic() -> None:
    client = TestClient(app)
    resp = client.get("/api/backtest/run")
    assert resp.status_code == 200
    parsed = BacktestResponse.model_validate(resp.json())
    assert parsed.data_mode == "synthetic"
    assert parsed.is_simulation_test is True


_SERIES_CSV = pathlib.Path(get_data_dir()) / "val" / "series.csv"


@pytest.mark.skipif(not _SERIES_CSV.exists(), reason="Local GRID starter data not present")
def test_real_local_backtest_if_data_present() -> None:
    client = TestClient(app)
    resp = client.get("/api/backtest/run?mode=real_local&max_series=5")
    assert resp.status_code == 200
    parsed = BacktestResponse.model_validate(resp.json())
    assert parsed.data_mode == "real_local"
    assert parsed.is_simulation_test is False
    assert set(parsed.split.train_series_ids).isdisjoint(parsed.split.test_series_ids)
    assert set(parsed.split.val_series_ids).isdisjoint(parsed.split.test_series_ids)
    assert 0.0 <= parsed.check_b.precision <= 1.0
    assert 0.0 <= parsed.check_b.recall <= 1.0
    assert 0.0 <= parsed.check_b.base_rate <= 1.0
    assert parsed.check_a.sample_count > 0
