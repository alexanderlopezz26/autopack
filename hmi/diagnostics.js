(() => {
  const get = id => document.getElementById(`diagnostics-${id}`);
  const actions = {
    acknowledge: "Reconocer alarma",
    clear: "Retirar fallo simulado",
    reset: "Restablecer banco",
  };
  const outcomes = {FINALIZADO: "Completado", FALLO: "Fallo", REVISION: "En revisión", RECHAZADO: "Rechazado"};
  let overview = null;
  let selected = null;
  let pendingStart = null;
  let busy = false;
  let playback = null;

  async function request(path = "", data) {
    const response = await fetch(`/api/diagnostics${path}`, {
      method: data ? "POST" : "GET",
      headers: data ? {"Content-Type": "application/json"} : {},
      body: data ? JSON.stringify(data) : undefined,
      signal: AbortSignal.timeout(8000),
    });
    const result = await response.json();
    if (!response.ok) {
      const error = new Error(result.error);
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function controlAvailability() {
    get("refresh").disabled = busy;
    get("scenario").disabled = busy || !overview;
    get("start").disabled = busy || !overview || Boolean(overview.pending);
    get("history").disabled = busy || !overview?.cycles.length;
    get("recovery").disabled = busy || !overview?.pending;
  }

  async function perform(action) {
    if (busy) return;
    busy = true;
    get("error").hidden = true;
    controlAvailability();
    let nextFocus;
    try {
      nextFocus = await action();
    } catch (error) {
      get("error").textContent = error.status ? error.message : "No se pudo consultar el banco. Pulsa Actualizar registro.";
      get("error").hidden = false;
    } finally {
      busy = false;
      controlAvailability();
    }
    nextFocus?.focus();
  }

  function definitions(element, items) {
    element.replaceChildren(...items.flatMap(([label, value]) => {
      const term = document.createElement("dt");
      const description = document.createElement("dd");
      term.textContent = label;
      description.textContent = value;
      return [term, description];
    }));
  }

  function list(element, entries, empty) {
    element.replaceChildren(...(entries.length ? entries : [empty]).map(text => {
      const item = document.createElement("li");
      item.textContent = text;
      return item;
    }));
  }

  function alarmText(alarm) {
    const certainty = alarm.certainty === "confirmed_simulated_condition" ? "Causa simulada confirmada" : "Evidencia insuficiente";
    return `${alarm.severity === "high" ? "Alta" : "Advertencia"} · ${alarm.component} · ${alarm.stage} · ${alarm.condition}. ${certainty}. ${alarm.diagnosis}`;
  }

  function renderOverview() {
    const {scenarios, cycles, metrics, pending, window: limit} = overview;
    const scenario = get("scenario").value;
    get("scenario").replaceChildren(...Object.entries(scenarios).map(([id, name]) => new Option(name, id)));
    if (scenario && scenarios[scenario]) get("scenario").value = scenario;
    get("history").replaceChildren(...cycles.map(cycle => new Option(
      `${new Date(cycle.ended_at).toLocaleString()} · ${scenarios[cycle.scenario]} · ${outcomes[cycle.outcome]}`, cycle.id
    )));
    if (!cycles.length) get("history").append(new Option("Sin ciclos registrados", ""));
    get("metrics-window").textContent = `${metrics.cycles} ciclos registrados · ventana de hasta ${limit} ciclos`;
    definitions(get("metrics"), [
      ["Completados", metrics.outcomes.FINALIZADO ?? 0],
      ["Con fallo", metrics.outcomes.FALLO ?? 0],
      ["En revisión", metrics.outcomes.REVISION ?? 0],
      ["Rechazados", metrics.outcomes.RECHAZADO ?? 0],
      ["Promedio de ciclos completos (s)", metrics.mean_completed_seconds ?? "Sin datos"],
      ["Cajas por hora simulada", metrics.completed_per_simulated_hour ?? "Sin datos"],
    ]);
    definitions(get("breakdown"), [
      ...Object.entries(metrics.stage_seconds).map(([stage, seconds]) => [stage, `${seconds} s`]),
      ...Object.entries(metrics.alarms_by_code),
    ]);
    definitions(get("comparison"), Object.entries(metrics.scenarios).map(([scenario, stats]) =>
      [scenarios[scenario], `${stats.completed}/${stats.cycles} completados · ${stats.mean_seconds} s de media`]));

    const alarmCycle = cycles.find(cycle => cycle.id === pending);
    get("alarm").hidden = !alarmCycle;
    get("status").textContent = pending ? "Recuperación pendiente. El inicio está bloqueado." : "Banco listo para ejecutar.";
    if (alarmCycle) {
      get("alarm-detail").textContent = `${alarmCycle.alarm.active ? "Activa" : "Causa retirada"} · ${alarmText(alarmCycle.alarm)}. ${alarmCycle.alarm.recovery}`;
      list(get("recovery-log"), alarmCycle.recovery_log.map(entry =>
        `${actions[entry.action]} · ${new Date(entry.at).toLocaleString()}`), "Pendiente de reconocimiento");
      get("recovery").dataset.action = Object.keys(actions)[alarmCycle.recovery_log.length];
      get("recovery").textContent = actions[get("recovery").dataset.action];
    }
  }

  function stopPlayback() {
    clearInterval(playback);
    playback = null;
    get("play").textContent = "Reproducir eventos";
  }

  function renderEvent() {
    const event = selected.events[Number(get("position").value)];
    get("event").textContent = `Evento ${event.sequence} de ${selected.events.length} · ${event.seconds} s · ${event.stage}`;
    get("position").setAttribute("aria-valuetext", get("event").textContent);
    definitions(get("readings"), [
      ["Vueltas", event.rounds], ["Clasificación", event.inspection?.decision ?? event.category],
      ...Object.entries(event.sensors), ...Object.entries(event.actuators),
    ]);
    list(get("messages"), event.messages, "Cambio de lecturas");
  }

  function showCycle(cycle) {
    stopPlayback();
    selected = cycle;
    get("replay").hidden = !cycle;
    if (!cycle) return;
    get("history").value = cycle.id;
    const times = Object.entries(cycle.stage_seconds).map(([stage, seconds]) => `${stage} ${seconds} s`);
    get("cycle").textContent = `${outcomes[cycle.outcome]} · ${cycle.seconds} s simulados · ${times.join(" · ")}`;
    get("history-alarm").textContent = cycle.alarm ? [
      alarmText(cycle.alarm), new Date(cycle.alarm.raised_at).toLocaleString(),
      ...cycle.recovery_log.map(entry => `${actions[entry.action]} · ${new Date(entry.at).toLocaleString()}`),
    ].join(" · ") : "Sin alarma";
    get("position").max = cycle.events.length - 1;
    get("position").value = 0;
    renderEvent();
  }

  async function refresh(cycle = null) {
    overview = await request();
    renderOverview();
    const id = overview.cycles.some(item => item.id === selected?.id) ? selected.id : overview.cycles[0]?.id;
    showCycle(cycle ?? (id ? await request(`/cycles/${id}`) : null));
  }

  get("form").addEventListener("submit", event => {
    event.preventDefault();
    perform(async () => {
      const scenario = get("scenario").value;
      if (pendingStart?.scenario !== scenario) pendingStart = {id: crypto.randomUUID(), scenario};
      let cycle;
      try {
        cycle = await request("/start", pendingStart);
      } catch (error) {
        if (error.status === 409) await refresh();
        throw error;
      }
      pendingStart = null;
      await refresh(cycle);
    });
  });
  get("recovery").addEventListener("click", () => perform(async () => {
    const cycle = await request("/recovery", {id: overview.pending, action: get("recovery").dataset.action});
    await refresh(cycle);
    return overview.pending ? get("recovery") : get("scenario");
  }));
  get("refresh").addEventListener("click", () => perform(() => refresh()));
  get("history").addEventListener("change", () => perform(async () => {
    try {
      showCycle(await request(`/cycles/${get("history").value}`));
    } catch (error) {
      get("history").value = selected?.id ?? "";
      throw error;
    }
  }));
  get("position").addEventListener("input", () => {
    stopPlayback();
    renderEvent();
  });
  get("play").addEventListener("click", () => {
    if (playback) {
      stopPlayback();
      return;
    }
    const position = get("position");
    if (position.value === position.max) position.value = 0;
    renderEvent();
    get("play").textContent = "Pausar reproducción";
    playback = setInterval(() => {
      if (position.value === position.max || get("view").hidden) {
        stopPlayback();
      } else {
        position.stepUp();
        renderEvent();
      }
    }, 400);
  });
  get("tab").addEventListener("click", () => perform(() => refresh()));
  if (new URLSearchParams(location.search).get("vista") === "diagnostics") get("tab").click();
})();
