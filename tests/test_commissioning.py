"""Tests for the 13-scenario standardized virtual commissioning library."""

from pathlib import Path

import pytest

from autopack.commissioning import (
    COMMISSIONING_SCENARIOS,
    compare_commissioning_runs,
    list_commissioning_scenarios,
    run_commissioning_scenario,
    run_commissioning_suite,
)
from autopack.simulacion import leer_configuracion

RECIPE = Path(__file__).resolve().parents[1] / "datos/simulacion_hmi.csv"

REQUIRED_SCENARIOS = {
    "normal_startup",
    "controlled_stop",
    "missing_product",
    "missing_label",
    "misplaced_label",
    "jam",
    "sensor_fault",
    "timeout",
    "actuator_fault",
    "communication_error",
    "recovery",
    "restart",
    "maintenance_intervention",
}


def test_commissioning_library_contains_all_13_required_scenarios():
    catalog = list_commissioning_scenarios()
    ids = {item["id"] for item in catalog}
    assert ids == REQUIRED_SCENARIOS
    for item in catalog:
        assert item["initial_conditions"]
        assert item["expected_sequence"]
        assert item["pass_criteria"]
        assert item["execution_source"] == "simulated"


@pytest.mark.parametrize("scenario_id", sorted(COMMISSIONING_SCENARIOS.keys()))
def test_each_commissioning_scenario_passes_and_is_deterministic(scenario_id):
    recipe = leer_configuracion(RECIPE)
    first = run_commissioning_scenario(scenario_id, recipe, recipe_path=RECIPE)
    second = run_commissioning_scenario(scenario_id, recipe, recipe_path=RECIPE)

    assert first["passed"], f"Scenario {scenario_id} failed: {first['criteria_results']} / {first['twin_fidelity']}"
    assert first["twin_fidelity"]["passed"] is True
    assert first["deterministic_digest"] == second["deterministic_digest"]
    assert first["observed_sequence"] == second["observed_sequence"]
    assert first["observed_outcome"] == second["observed_outcome"]
    assert first["observed_seconds"] == second["observed_seconds"]


def test_full_commissioning_suite_repeatable_comparison():
    recipe = leer_configuracion(RECIPE)
    run_a = run_commissioning_suite(recipe, recipe_path=RECIPE)
    run_b = run_commissioning_suite(recipe, recipe_path=RECIPE)

    assert run_a["total"] == 13
    assert run_a["passed_count"] == 13
    assert run_a["failed_count"] == 0
    assert run_a["all_passed"] is True
    assert run_a["deterministic_digest"] == run_b["deterministic_digest"]
    comparison = compare_commissioning_runs(run_a, run_b)
    assert comparison["identical"] is True
    assert comparison["compared_scenarios"] == 13
    assert comparison["differences_count"] == 0

    # Changing vueltas in recipe must be detected cleanly as a deterministic timing diff.
    fast_recipe = recipe | {"vueltas": 3}
    run_fast = run_commissioning_suite(fast_recipe, ["normal_startup"], recipe_path=RECIPE)
    base_single = run_commissioning_suite(recipe, ["normal_startup"], recipe_path=RECIPE)
    diff = compare_commissioning_runs(base_single, run_fast)
    assert diff["identical"] is False
    assert diff["differences"][0]["delta_seconds"] < 0
