from __future__ import annotations

from app.schemas import SmokeConfig

SMOKE_CONFIGS: dict[str, SmokeConfig] = {
    "brimstone": SmokeConfig(
        agent="Brimstone",
        ability_name="Sky Smoke",
        duration_sec=19.25,
        radius_m=4.15,
        is_fuel_based=False,
        note="Fixed-duration orb smoke; 3 non-recharging charges.",
    ),
    "omen": SmokeConfig(
        agent="Omen",
        ability_name="Dark Cover",
        duration_sec=15.0,
        radius_m=4.1,
        is_fuel_based=False,
        note="Recharging hollow orb smoke (30s cooldown).",
    ),
    "astra": SmokeConfig(
        agent="Astra",
        ability_name="Nebula",
        duration_sec=14.25,
        radius_m=4.15,
        is_fuel_based=False,
        note="Star-placed orb smoke; dissipates early if recalled.",
    ),
    "clove": SmokeConfig(
        agent="Clove",
        ability_name="Ruse",
        duration_sec=13.5,
        radius_m=4.1,
        is_fuel_based=False,
        note="Shortest orb smoke; can be cast post-death within range.",
    ),
    "viper": SmokeConfig(
        agent="Viper",
        ability_name="Poison Cloud / Toxic Screen",
        duration_sec=13.0,
        radius_m=4.5,
        is_fuel_based=True,
        note=(
            "Fuel-based toggleable smoke (~13s max uptime at full fuel for a single "
            "emitter, ~8.5s with both active). Actual duration depends on fuel and "
            "manual toggles."
        ),
    ),
}


def get_smoke_configs() -> dict[str, SmokeConfig]:
    """Return a shallow copy of per-agent controller smoke configurations."""
    return dict(SMOKE_CONFIGS)
