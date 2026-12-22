from __future__ import annotations

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware

from app.grid_parser import build_synthetic_round, parse_real_round
from app.schemas import DataMode, RoundState, SmokeConfig
from app.smoke_config import get_smoke_configs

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
