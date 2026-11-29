(() => {
  const get = id => document.getElementById(`experiment-${id}`);
  const number = new Intl.NumberFormat("es-MX", {maximumFractionDigits: 2});
  let configuration = null;
  let loading = false;
  let report = null;

  async function request(data) {
    const response = await fetch("/api/diagnostics/experiments", {
      method: data ? "POST" : "GET",
      headers: data ? {"Content-Type": "application/json"} : {},
      body: data ? JSON.stringify(data) : undefined,
      signal: AbortSignal.timeout(15000),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.error);
    return result;
  }

  function showError(error) {
    get("error").textContent = error.name === "TimeoutError" ? "El laboratorio tardó demasiado. Intenta de nuevo." : error.message;
    get("error").hidden = false;
  }

  async function load() {
    if (configuration || loading) return;
    loading = true;
    get("error").hidden = true;
    get("reload").hidden = true;
    try {
      configuration = await request();
      for (const [id, name] of Object.entries(configuration.scenarios)) {
        const label = document.createElement("label");
        const checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.value = id;
        checkbox.checked = id === "normal" || id === "conveyor_blocked";
        label.append(checkbox, name);
        get("scenarios").append(label);
      }
      for (const [id, spec] of Object.entries(configuration.parameters)) {
        const label = document.createElement("label");
        label.htmlFor = `experiment-${id}`;
        label.textContent = `${spec.label} · base ${number.format(spec.default)}`;
        const input = document.createElement("input");
        input.id = label.htmlFor;
        input.type = "number";
        input.required = true;
        input.min = spec.minimum;
        input.max = spec.maximum;
        input.step = spec.step;
        input.value = spec.default;
        get("parameters").append(label, input);
      }
      get("repetitions").max = configuration.max_repetitions;
      get("run").disabled = false;
      get("status").textContent = "La receta base se carga del CSV al ejecutar.";
    } catch (error) {
      get("status").textContent = "Configuración no disponible.";
      get("reload").hidden = false;
      showError(error);
    } finally {
      loading = false;
    }
  }

  function plotRow(label, sample, maximum, profile) {
    const row = document.createElement("div");
    row.className = `experiment-row experiment-${profile}`;
    const title = document.createElement("span");
    title.textContent = label;
    const bar = document.createElement("span");
    bar.className = "diagnostics-bar";
    bar.setAttribute("aria-hidden", "true");
    const fill = document.createElement("i");
    fill.style.width = `${100 * sample.mean_seconds / maximum}%`;
    bar.append(fill);
    const value = document.createElement("span");
    value.textContent = `${number.format(sample.mean_seconds)} s · ${sample.completed}/${sample.cycles} completos`;
    row.append(title, bar, value);
    return row;
  }

  function summarize(label, metrics) {
    const longest = Object.entries(metrics.stage_seconds).sort((a, b) => b[1] - a[1])[0];
    const alarms = Object.entries(metrics.alarms_by_code).map(([code, count]) => `${code} × ${count}`);
    const term = document.createElement("dt");
    term.textContent = label;
    const value = document.createElement("dd");
    const rate = metrics.completed_per_simulated_hour;
    value.textContent = [
      `${metrics.outcomes.FINALIZADO ?? 0}/${metrics.cycles} ciclos completos`,
      rate === null ? "Sin duración medible" : `${number.format(rate)} cajas/h simulada`,
      longest ? `Mayor tiempo acumulado: ${longest[0]} (${number.format(longest[1])} s)` : null,
      alarms.length ? `Alarmas: ${alarms.join(", ")}` : "Sin alarmas",
    ].filter(Boolean).join(" · ");
    return [term, value];
  }

  function render() {
    const base = report.baseline.metrics;
    const candidate = report.candidate.metrics;
    const maximum = Math.max(1, ...report.scenarios.flatMap(id =>
      [base.scenarios[id].mean_seconds, candidate.scenarios[id].mean_seconds]));
    get("comparison").replaceChildren(...report.scenarios.map(id => {
      const item = document.createElement("li");
      const title = document.createElement("h4");
      title.textContent = configuration.scenarios[id];
      item.append(title, plotRow("Base", base.scenarios[id], maximum, "baseline"),
        plotRow("Candidata", candidate.scenarios[id], maximum, "candidate"));
      return item;
    }));
    get("summary").replaceChildren(...summarize("Base", base), ...summarize("Candidata", candidate));
    get("result").hidden = false;
  }

  get("form").addEventListener("submit", async event => {
    event.preventDefault();
    if (get("run").disabled) return;
    get("error").hidden = true;
    const scenarios = [...get("scenarios").querySelectorAll("input:checked")].map(input => input.value);
    if (!scenarios.length) {
      showError(new Error("Selecciona al menos un escenario."));
      get("scenarios").querySelector("input").focus();
      return;
    }
    get("run").disabled = true;
    get("result").hidden = true;
    get("status").textContent = "Ejecutando ambas recetas…";
    try {
      const candidate = Object.fromEntries(Object.keys(configuration.parameters).map(id => [id, get(id).valueAsNumber]));
      report = await request({scenarios, candidate, repetitions: get("repetitions").valueAsNumber});
      render();
      get("status").textContent = `${report.baseline.metrics.cycles + report.candidate.metrics.cycles} ciclos simulados.`;
    } catch (error) {
      get("status").textContent = "Comparación sin resultados.";
      showError(error);
    } finally {
      get("run").disabled = false;
    }
  });
  get("export").addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], {type: "application/json"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "autopack-experiment.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  get("reload").addEventListener("click", load);
  document.getElementById("diagnostics-tab").addEventListener("click", load);
  if (!document.getElementById("diagnostics-view").hidden) load();
})();
