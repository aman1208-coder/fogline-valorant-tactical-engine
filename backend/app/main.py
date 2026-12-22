from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.backtest import run_local_grid_backtest, run_synthetic_backtest
from app.grid_parser import build_synthetic_round, parse_real_round
from app.schemas import (
    BacktestResponse,
    DataMode,
    DeceptionSimulateRequest,
    DeceptionSimulateResponse,
    RoundState,
    SmokeConfig,
    TimelineEvaluateRequest,
    TimelineEvaluateResponse,
)
from app.smoke_config import get_smoke_configs
from app.suspicion import simulate_deception
from app.visibility import evaluate_timeline

app = FastAPI(title="FogLine Tactical Engine API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "service": "fogline",
        "default_mode": "synthetic",
    }


@app.get("/api/smokes/config", response_model=dict[str, SmokeConfig])
def smokes_config() -> dict[str, SmokeConfig]:
    return get_smoke_configs()


@app.get("/api/round", response_model=RoundState)
def get_round(
    mode: DataMode = Query(default="synthetic"),
    series_id: str = Query(default="2748743"),
) -> RoundState:
    if mode == "synthetic":
        return build_synthetic_round()
    try:
        return parse_real_round(series_id=series_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.post("/api/timeline/evaluate", response_model=TimelineEvaluateResponse)
def timeline_evaluate(req: TimelineEvaluateRequest) -> TimelineEvaluateResponse:
    if req.entry_end_sec <= req.entry_start_sec:
        raise HTTPException(
            status_code=422,
            detail="entry_end_sec must be greater than entry_start_sec.",
        )
    return evaluate_timeline(req)


@app.post("/api/deception/simulate", response_model=DeceptionSimulateResponse)
def deception_simulate(req: DeceptionSimulateRequest) -> DeceptionSimulateResponse:
    return simulate_deception(req)


@app.get("/api/backtest/run", response_model=BacktestResponse)
def backtest_run(
    mode: DataMode = Query(default="synthetic"),
    max_series: int = Query(default=15, ge=3, le=50),
) -> BacktestResponse:
    if mode == "synthetic":
        return run_synthetic_backtest(num_series=max_series)
    try:
        return run_local_grid_backtest(max_series=max_series)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
