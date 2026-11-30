"""Run matched virtual commissioning batches with isolated simulated devices."""

from autopack.diagnostics import SCENARIOS, SCENARIO_VERSION, run_scenario, stages_from_events, summarize
from autopack.simulacion import RECIPE_LIMITS, leer_configuracion, validate_recipe_value


PARAMETERS = {
    "vueltas": ("Vueltas objetivo", 1),
    "intervalo_ir7_s": ("Intervalo de IR7 (s)", "any"),
    "presion_sp_s": ("Confirmación de presión (s)", "any"),
}
MAX_REPETITIONS = 3
REPORT_VERSION = 1


def configuration(path):
    recipe = leer_configuracion(path) | {"usar_ia": 0}
    return {"scenarios": SCENARIOS, "max_repetitions": MAX_REPETITIONS,
            "parameters": {key: {"label": label, "step": step, "minimum": RECIPE_LIMITS[key][0],
                                 "maximum": RECIPE_LIMITS[key][1], "default": recipe[key]}
                           for key, (label, step) in PARAMETERS.items()}}


def measure_profile(recipe, scenarios, repetitions):
    cycles = []
    stage_means = {}
    for scenario in scenarios:
        trials = []
        for _ in range(repetitions):
            run = run_scenario(recipe, scenario)
            trials.append({"scenario": scenario, "outcome": run["outcome"], "seconds": run["seconds"],
                           "stage_seconds": stages_from_events(run["events"]), "alarm": run["alarm"]})
        cycles.extend(trials)
        # Incluir todas las corridas da peso cero a las etapas omitidas tras un fallo.
        totals = summarize(trials)["stage_seconds"]
        stage_means[scenario] = {stage: round(seconds / repetitions, 3) for stage, seconds in totals.items()}
    metrics = summarize(cycles)
    for scenario, means in stage_means.items():
        metrics["scenarios"][scenario]["mean_stage_seconds"] = means
    return metrics


def compare(path, data):
    if set(data) != {"scenarios", "repetitions", "candidate"}:
        raise ValueError("Indica escenarios, repeticiones y receta candidata.")
    scenarios, repetitions, changes = data["scenarios"], data["repetitions"], data["candidate"]
    if (not isinstance(scenarios, list) or not 1 <= len(scenarios) <= len(SCENARIOS)
            or any(not isinstance(name, str) or name not in SCENARIOS for name in scenarios)
            or len(set(scenarios)) != len(scenarios)):
        raise ValueError("Selecciona escenarios conocidos sin duplicados.")
    if type(repetitions) is not int or not 1 <= repetitions <= MAX_REPETITIONS:
        raise ValueError(f"Las repeticiones deben ser un entero de 1 a {MAX_REPETITIONS}.")
    if not isinstance(changes, dict) or changes.keys() - PARAMETERS.keys():
        raise ValueError("La receta candidata contiene parámetros no permitidos.")
    overrides = {key: validate_recipe_value(key, value) for key, value in changes.items()}
    baseline = leer_configuracion(path) | {"usar_ia": 0}
    candidate = baseline | overrides
    return {
        "report_version": REPORT_VERSION, "scenario_version": SCENARIO_VERSION, "source": "simulation",
        "scenarios": scenarios, "repetitions": repetitions,
        "baseline": {"recipe": baseline, "metrics": measure_profile(baseline, scenarios, repetitions)},
        "candidate": {"recipe": candidate, "metrics": measure_profile(candidate, scenarios, repetitions)},
    }
