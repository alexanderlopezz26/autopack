(() => {
  const get = id => document.getElementById(`diagnostics-${id}`);
  const actions = {
    acknowledge: "Reconocer alarma",
    clear: "Retirar fallo simulado",
    reset: "Restablecer banco",
  };
  const outcomes = {FINALIZADO: "Completado", FALLO: "Fallo", REVISION: "En revisión", RECHAZADO: "Rechazado"};
  const stages = {
    ESPERA: "Espera de entrada", CENTRADO: "Traslado a la estación", CLASIFICAR: "Clasificación",
    PRESION: "Elevación y sujeción", BRAZO_AVANCE: "Avance del brazo", ESPERA_FILM: "Espera de film",
    SOLTAR: "Liberación del film", BRAZO_RETORNO: "Retorno del brazo", ESPERA_GIRO: "Espera de giro",
    GIRO: "Giro y emplayado", SUJETAR_FILM: "Sujeción del film", CORTE: "Corte del film",
    ESPERA_BAJADA: "Espera de descenso", BAJADA: "Descenso", ESPERA_SALIDA: "Espera de salida",
    SALIDA: "Traslado a la salida", FINALIZADO: "Salida confirmada", FALLO: "Detención por fallo",
    REVISION: "Inspección pendiente", RECHAZADO: "Inspección rechazada",
  };
  const holding = new Set(["BRAZO_AVANCE", "ESPERA_FILM", "SOLTAR", "BRAZO_RETORNO", "ESPERA_GIRO",
                          "GIRO", "SUJETAR_FILM", "CORTE", "ESPERA_BAJADA"]);
  const stationForStage = {
    ESPERA: 0, CENTRADO: 1, CLASIFICAR: 1, REVISION: 1, RECHAZADO: 1,
    PRESION: 2, BRAZO_AVANCE: 3, ESPERA_FILM: 3, SOLTAR: 3, BRAZO_RETORNO: 3,
    ESPERA_GIRO: 4, GIRO: 4, SUJETAR_FILM: 4, CORTE: 4,
    ESPERA_BAJADA: 4, BAJADA: 5, ESPERA_SALIDA: 5, SALIDA: 5, FINALIZADO: 5,
  };
  const signalNames = {
    IR1: "Entrada", IR2: "Centro", IR6: "Salida", IR7: "Pulso de giro", SP: "Presión",
    MB: "Banda", AL: "Elevador", ME: "Giro", ST: "Brazo", S1: "Pinza", HN: "Corte",
  };
  const plot = {left: 130, right: 790, top: 45, row: 20};
  const formatSeconds = new Intl.NumberFormat("es-MX", {maximumFractionDigits: 2});
  let overview = null;
  let selected = null;
  let pendingStart = null;
  let busy = false;
  let playbackFrame = null;
  let isPlaying = false;
  let frameIndex = -1;

  async function request(path = "", data) {
    const response = await fetch(`/api/diagnostics${path}`, {
      method: data ? "POST" : "GET",
      headers: data ? {"Content-Type": "application/json"} : {},
      body: data instanceof File ? data : data ? JSON.stringify(data) : undefined,
      signal: AbortSignal.timeout(8000),
    });
    const body = await response.text();
    let result;
    try {
      result = body ? JSON.parse(body) : {};
    } catch {
      throw new Error(response.ok
        ? "El banco devolvió una respuesta que no se pudo interpretar."
        : `Servicio de diagnóstico no disponible (HTTP ${response.status}).`);
    }
    if (!response.ok) {
      const error = new Error(result.error || `Servicio de diagnóstico no disponible (HTTP ${response.status}).`);
      error.status = response.status;
      throw error;
    }
    return result;
  }

  function controlAvailability() {
    get("refresh").disabled = busy;
    get("scenario").disabled = busy || !overview;
    get("start").disabled = busy || !overview || Boolean(overview.pending);
    get("preview-run").disabled = busy;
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

  function definitions(element, items, grouped = false) {
    element.replaceChildren(...items.flatMap(([label, value]) => {
      const term = document.createElement("dt");
      const description = document.createElement("dd");
      term.textContent = label;
      description.textContent = value;
      if (grouped) {
        const pair = document.createElement("div");
        pair.append(term, description);
        return pair;
      }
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

  function bars(element, rows) {
    const maximum = Math.max(1, ...rows.map(row => row.seconds));
    element.replaceChildren(...rows.map(({label, seconds, detail}) => {
      const item = document.createElement("li");
      const description = document.createElement("span");
      const bar = document.createElement("span");
      const value = document.createElement("strong");
      description.textContent = label;
      value.textContent = `${formatSeconds.format(seconds)} s${detail ? `, ${detail}` : ""}`;
      bar.className = "diagnostics-bar";
      bar.setAttribute("aria-hidden", "true");
      const fill = document.createElement("i");
      fill.style.width = `${100 * seconds / maximum}%`;
      bar.append(fill);
      item.append(description, value, bar);
      return item;
    }));
  }

  function alarmText(alarm) {
    const certainty = alarm.certainty === "confirmed_simulated_condition" ? "Causa simulada confirmada" : "Evidencia insuficiente";
    return `${alarm.severity === "high" ? "Alta" : "Advertencia"}, ${alarm.component}, ${alarm.stage}, ${alarm.condition}. ${certainty}. ${alarm.diagnosis}`;
  }

  function renderOverview() {
    const {scenarios, cycles, metrics, pending, window: limit} = overview;
    const scenario = get("scenario").value;
    get("scenario").replaceChildren(...Object.entries(scenarios).map(([id, name]) => new Option(name, id)));
    if (scenario && scenarios[scenario]) get("scenario").value = scenario;
    get("history").replaceChildren(...cycles.map(cycle => new Option(
      `${scenarios[cycle.scenario]}, ${outcomes[cycle.outcome]}, ${new Date(cycle.ended_at).toLocaleString()}`, cycle.id
    )));
    if (!cycles.length) get("history").append(new Option("Sin ciclos registrados", ""));
    get("metrics-window").textContent = `${metrics.cycles} ciclos registrados, ventana de hasta ${limit} ciclos`;
    definitions(get("metrics"), [
      ["Completados", metrics.outcomes.FINALIZADO ?? 0],
      ["Con fallo", metrics.outcomes.FALLO ?? 0],
      ["En revisión", metrics.outcomes.REVISION ?? 0],
      ["Rechazados", metrics.outcomes.RECHAZADO ?? 0],
      ["Promedio de ciclos completos (s)", metrics.mean_completed_seconds ?? "Sin datos"],
      ["Cajas por hora simulada", metrics.completed_per_simulated_hour ?? "Sin datos"],
    ], true);
    bars(get("breakdown"), Object.entries(metrics.stage_seconds)
      .sort((first, second) => second[1] - first[1]).map(([stage, seconds]) => ({label: stages[stage] ?? stage, seconds})));
    bars(get("comparison"), Object.entries(metrics.scenarios)
      .sort((first, second) => second[1].mean_seconds - first[1].mean_seconds).map(([scenario, stats]) =>
        ({label: scenarios[scenario], seconds: stats.mean_seconds, detail: `${stats.completed}/${stats.cycles} completos`})));
    definitions(get("frequencies"), Object.entries(metrics.alarms_by_code));

    const alarmCycle = cycles.find(cycle => cycle.id === pending);
    get("alarm").hidden = !alarmCycle;
    get("status").textContent = pending ? "Recuperación pendiente. El inicio está bloqueado." : "Banco listo para ejecutar.";
    if (alarmCycle) {
      get("alarm").dataset.severity = alarmCycle.alarm.active ? alarmCycle.alarm.severity : "cleared";
      get("alarm-title").textContent = alarmCycle.alarm.active
        ? (alarmCycle.alarm.severity === "high" ? "Alarma de severidad alta" : "Advertencia de inspección")
        : "Restablecimiento pendiente";
      get("alarm-detail").textContent = `${alarmCycle.alarm.active ? "Activa" : "Causa retirada"}, ${alarmText(alarmCycle.alarm)}. ${alarmCycle.alarm.recovery}`;
      list(get("recovery-log"), alarmCycle.recovery_log.map(entry =>
        `${actions[entry.action]}, ${new Date(entry.at).toLocaleString()}`), "Pendiente de reconocimiento");
      get("recovery").dataset.action = Object.keys(actions)[alarmCycle.recovery_log.length];
      get("recovery").textContent = actions[get("recovery").dataset.action];
    }
  }

  function stopPlayback() {
    if (playbackFrame !== null) cancelAnimationFrame(playbackFrame);
    playbackFrame = null;
    isPlaying = false;
    get("play").textContent = "Reproducir eventos";
    get("play").setAttribute("aria-pressed", "false");
  }

  document.addEventListener("autopack:subviewchange", event => {
    if (event.detail?.group === "diagnostics" && event.detail.target !== "diagnostics-view-bench") {
      stopPlayback();
    }
  });

  function signalActive(event, key) {
    if (key.startsWith("IR")) return event.sensors[key] < 400;
    if (key === "SP") return event.sensors.SP >= selected.recipe.umbral_presion;
    if (key === "S1") return event.actuators.S1 === "CERRADO";
    return !["DETENIDO", "RETENIDO"].includes(event.actuators[key]);
  }

  function segmentProgress(event, stage) {
    const events = selected.events;
    const index = events.indexOf(event);
    let first = index;
    let last = index;
    while (first > 0 && events[first - 1].stage === stage) first--;
    while (last + 1 < events.length && events[last + 1].stage === stage) last++;
    const start = events[first - 1]?.seconds ?? events[first].seconds;
    const end = events[last + 1]?.seconds ?? events[last].seconds;
    return end > start ? Math.max(0, Math.min(1, (event.seconds - start) / (end - start))) : 1;
  }

  function boxLocation(event) {
    const observedStage = event.stage;
    const stage = observedStage === "FALLO" && selected.alarm?.stage ? selected.alarm.stage : observedStage;
    if (stage === "FINALIZADO" && signalActive(event, "IR6")) return [865, 151, "Salida confirmada por IR6"];
    if (stage === "ESPERA") {
      return signalActive(event, "IR1")
        ? [110, 151, "Entrada confirmada por IR1"]
        : [null, null, "Esperando detección de entrada"];
    }
    if (stage === "CENTRADO") {
      const progress = segmentProgress(event, "CENTRADO");
      return [110 + 250 * progress, 151, signalActive(event, "IR2")
        ? "Centro confirmado por IR2" : "Traslado de entrada hacia el centro"];
    }
    if (["CLASIFICAR", "REVISION", "RECHAZADO"].includes(stage)) {
      return [360, 151, stage === "CLASIFICAR" ? "Caja centrada para inspección" : "Inspección pendiente en el centro"];
    }
    if (stage === "BAJADA") {
      return [477, 135 + 16 * segmentProgress(event, "BAJADA"), "Descenso de caja"];
    }
    if (holding.has(stage) && signalActive(event, "SP")) {
      return [477, 135, "Caja elevada y sujeta por presión SP"];
    }
    if (["PRESION", "ESPERA_BAJADA", "ESPERA_SALIDA"].includes(stage)) {
      return [477, 151, stage === "PRESION" ? "Elevación y sujeción" : "Caja preparada para la salida"];
    }
    if (stage === "SALIDA") {
      const progress = segmentProgress(event, "SALIDA");
      return [477 + 388 * progress, 151, signalActive(event, "IR6")
        ? "Salida detectada por IR6" : "Traslado hacia la salida"];
    }
    return [477, 151, "Ubicación sin confirmar"];
  }

  function renderMachine(event, alarm) {
    const [x, y, location] = boxLocation(event);
    const box = get("box");
    box.setAttribute("visibility", x === null ? "hidden" : "visible");
    if (x !== null) box.setAttribute("transform", `translate(${x} ${y})`);
    box.dataset.wrapped = String(event.rounds > 0);
    box.dataset.moving = String(["CENTRADO","SALIDA"].includes(event.stage));
    const travel = get("travel");
    const conveyor = event.actuators.MB === "ENCENDIDO";
    travel.setAttribute("visibility", conveyor ? "visible" : "hidden");
    travel.setAttribute("transform", "");
    const lift = get("lift");
    lift.setAttribute("visibility", ["EXTENDIENDO", "RETRAYENDO"].includes(event.actuators.AL) ? "visible" : "hidden");
    lift.setAttribute("transform", event.actuators.AL === "RETRAYENDO" ? "rotate(180 477 180)" : "");
    lift.dataset.moving = String(["EXTENDIENDO","RETRAYENDO"].includes(event.actuators.AL));
    get("turn").setAttribute("visibility", event.actuators.ME === "ENCENDIDO" ? "visible" : "hidden");
    get("turn").dataset.running = String(event.actuators.ME === "ENCENDIDO");

    const inspection = event.inspection;
    window.AutoPackStationDiagram?.updateLabel(get("machine"), event.label ?? event.category);
    const station = stationForStage[event.stage === "FALLO" && selected.alarm?.stage
      ? selected.alarm.stage : event.stage] ?? 0;
    window.AutoPackStationDiagram?.updateStage(get("machine"), station);
    const classification = inspection ? {review: "requiere revisión", reject: "rechazada", accept: "aceptada"}[inspection.decision]
      : event.category;
    const roundTarget = selected.recipe.vueltas;
    const caption = `${location}, Clasificación: ${classification}, Vueltas: ${event.rounds}/${roundTarget}`;
    get("location").textContent = caption;
    get("stage").textContent = stages[event.stage] ?? event.stage;
    get("stage").dataset.severity = alarm?.severity ?? "";
    get("machine-desc").textContent = `${get("stage").textContent}. ${caption}.${alarm ? ` Alarma en ${alarm.component}.` : ""}`;

    const signals = Object.entries(signalNames).map(([key, name]) => {
      const state = signalActive(event, key) ? "on" : "off";
      const node = get("machine").querySelector(`[data-machine="${key}"]`);
      node.dataset.state = state;
      node.dataset.fault = String(key === alarm?.component);
      node.dataset.command = event.actuators[key] ?? "";
      const item = document.createElement("li");
      item.dataset.state = state;
      item.dataset.fault = node.dataset.fault;
      const label = document.createElement("strong");
      label.textContent = `${key}, ${name}`;
      const reading = document.createElement("span");
      const value = event.sensors[key];
      if (value === undefined) {
        reading.textContent = key === "S1"
          ? `${event.actuators[key] === "CERRADO" ? "Cerrada" : "Abierta"}, ${state === "on" ? "activa" : "inactiva"}`
          : event.actuators[key] ?? "Sin lectura";
      } else {
        reading.textContent = `${state === "on" ? "Activo" : "Inactivo"}, ${value} ADC`;
      }
      if (key === alarm?.component) reading.textContent += ", Alarma";
      item.append(label, reading);
      return item;
    });
    for (const key of ["vision", "input_link"]) {
      const node = get("machine").querySelector(`[data-machine="${key}"]`);
      node.dataset.fault = String(key === alarm?.component);
      node.dataset.state = String(key === "vision"
        ? Boolean(event.inspection || event.category !== "pendiente")
        : key === "input_link" && alarm?.component !== "input_link");
    }
    get("signals").replaceChildren(...signals);
  }

  function svg(tag, attributes, label = null) {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    Object.entries(attributes).forEach(([name, value]) => node.setAttribute(name, value));
    if (label !== null) node.textContent = label;
    return node;
  }

  function plotX(seconds) {
    return plot.left + (plot.right - plot.left) * seconds / (selected.seconds || 1);
  }

  function drawTimeline() {
    const items = [svg("text", {x: 8, y: 30}, "ETAPA")];
    const {events, seconds, alarm} = selected;
    for (let tick = 0; tick <= 5; tick += 1) {
      const time = seconds * tick / 5;
      const x = plotX(time);
      items.push(svg("line", {x1: x, x2: x, y1: 13, y2: 286, class: "signal-grid"}));
      items.push(svg("text", {x, y: 308, "text-anchor": "middle"}, `${formatSeconds.format(time)} s`));
    }
    const transitions = events.filter((event, index) => event.stage !== events[index - 1]?.stage);
    transitions.forEach((event, index) => {
      const left = plotX(event.seconds);
      const right = plotX(transitions[index + 1]?.seconds ?? seconds);
      const phase = svg("rect", {x: left, y: 15, width: right - left, height: 20, rx: 2,
        class: `signal-phase phase-${index % 3}`});
      phase.append(svg("title", {}, `${stages[event.stage] ?? event.stage}, ${event.seconds} s`));
      items.push(phase);
      if (right - left >= event.stage.length * 6 + 12) {
        items.push(svg("text", {x: (left + right) / 2, y: 29, "text-anchor": "middle",
          class: "signal-phase-label"}, event.stage));
      }
    });
    Object.keys(signalNames).forEach((key, index) => {
      const row = plot.top + index * plot.row;
      const y = event => row + ((key === "S1" ? event.actuators.S1 === "CERRADO" : signalActive(event, key)) ? 2 : 14);
      const segments = [`M${plotX(events[0].seconds)} ${y(events[0])}`];
      for (let n = 1; n < events.length; n += 1) {
        if (y(events[n]) !== y(events[n - 1])) segments.push(`H${plotX(events[n].seconds)} V${y(events[n])}`);
      }
      segments.push(`H${plotX(seconds)}`);
      const lane = svg("path", {d: segments.join(" "), class: "signal-wave", "data-signal": key});
      items.push(svg("text", {x: 8, y: row + 13}, `${key} ${key === "S1" ? "Cerrar pinza" : signalNames[key]}`), lane);
    });
    if (alarm) {
      const x = plotX(events.at(-1).seconds);
      const marker = svg("g", {class: "signal-alarm", "data-severity": alarm.severity});
      marker.append(svg("title", {}, selected.scenario === "custom" ? alarm.condition : alarmText(alarm)),
        svg("line", {x1: x, x2: x, y1: 13, y2: 286}), svg("path", {d: `M${x - 6} 4h12l-6 9z`}));
      items.push(marker);
    }
    get("traces").replaceChildren(...items);
  }

  function setTime(seconds, exactIndex = null) {
    const time = Math.max(Number(get("position").min), Math.min(selected.seconds, seconds));
    const events = selected.events;
    let index = exactIndex ?? events.findLastIndex(event => event.seconds <= time);
    index = Math.max(0, index);
    get("position").value = time;
    get("clock").textContent = `${formatSeconds.format(time)} / ${formatSeconds.format(selected.seconds)} s`;
    const x = plotX(time);
    get("cursor").setAttribute("x1", x);
    get("cursor").setAttribute("x2", x);
    const event = events[index];
    get("position").setAttribute("aria-valuetext", `${formatSeconds.format(time)} segundos, ${stages[event.stage] ?? event.stage}`);
    get("previous").disabled = index === 0;
    get("next").disabled = index === events.length - 1;
    if (index === frameIndex) return;
    frameIndex = index;
    get("event").textContent = `Evento ${event.sequence} de ${selected.events.length}, ${formatSeconds.format(event.seconds)} s, ${stages[event.stage] ?? event.stage}`;
    renderMachine(event, index === events.length - 1 ? selected.alarm : null);
    const messages = event.stage_elapsed === undefined ? event.messages : [
      ...event.messages,
      `Tiempo en etapa: ${event.stage_elapsed} s, Bloqueo: ${event.blocked || "ninguno"}, Paro: ${event.emergency ? "sí" : "no"}`,
    ];
    list(get("messages"), messages, "Cambio de lecturas");
  }

  function showCycle(cycle) {
    stopPlayback();
    const hasEvents = Boolean(cycle && Array.isArray(cycle.events) && cycle.events.length);
    selected = hasEvents ? cycle : null;
    get("replay").hidden = false;
    get("replay-controls").hidden = !hasEvents;
    get("replay-empty").hidden = hasEvents;
    get("frame").hidden = !hasEvents;
    frameIndex = -1;

    if (!hasEvents) {
      get("replay-empty").textContent = cycle
        ? "El ciclo seleccionado no contiene eventos reproducibles. Actualiza el registro o selecciona otro ciclo."
        : "Ejecuta un escenario en el banco o selecciona un ciclo registrado. Aquí aparecerá su reproducción con el esquema de la estación, la gráfica de señales y el registro de eventos.";
      get("cycle").textContent = "Selecciona o ejecuta un ciclo.";
      get("stage").textContent = "Sin ciclo";
      delete get("stage").dataset.severity;
      get("machine-desc").textContent = "Estación sin ciclo seleccionado.";
      get("play").disabled = true;
      get("previous").disabled = true;
      get("next").disabled = true;
      get("position").disabled = true;
      get("clock").textContent = "—";
      get("event").textContent = "";
      get("history-alarm").textContent = "";
      get("messages").replaceChildren();
      get("signals").replaceChildren();
      get("traces").replaceChildren();
      window.AutoPackStationDiagram?.updateLabel(get("machine"), "pendiente");
      window.AutoPackStationDiagram?.updateStage(get("machine"), 0);
      for (const group of get("machine").querySelectorAll("[data-machine]")) {
        for (const key of ["state", "fault", "command"]) delete group.dataset[key];
      }
      for (const part of ["travel", "box", "lift", "turn"]) get(part).setAttribute("visibility", "hidden");
      get("position").value = 0;
      get("position").min = 0;
      get("position").max = 0;
      get("cursor").setAttribute("x1", plot.left);
      get("cursor").setAttribute("x2", plot.left);
      return;
    }

    const custom = cycle.scenario === "custom";
    get("history").value = cycle.id ?? "";
    const title = custom ? "Vista previa sin guardar" : overview.scenarios[cycle.scenario];
    const outcome = outcomes[cycle.outcome] ?? `Secuencia agotada en ${cycle.outcome}`;
    get("cycle").textContent = `${title}, ${outcome}, ${formatSeconds.format(cycle.seconds)} s simulados`;
    if (custom) {
      const alarm = cycle.alarm;
      get("history-alarm").textContent = [
        alarm ? `${alarm.code}, ${alarm.component}, ${alarm.stage}, ${alarm.condition}` : "Sin alarma",
        cycle.ignored_samples ? `Muestras posteriores al estado terminal: ${cycle.ignored_samples}` : null,
      ].filter(Boolean).join(", ");
    } else get("history-alarm").textContent = cycle.alarm ? [
      alarmText(cycle.alarm), cycle.alarm.raised_at ? new Date(cycle.alarm.raised_at).toLocaleString() : null,
      ...(cycle.recovery_log ?? []).map(entry => `${actions[entry.action]}, ${new Date(entry.at).toLocaleString()}`),
    ].filter(Boolean).join(", ") : "Sin alarma";

    const firstEventTime = cycle.events[0].seconds;
    get("position").min = custom ? firstEventTime : Math.min(0, firstEventTime);
    get("position").max = Math.max(cycle.seconds, firstEventTime);
    get("position").disabled = false;
    get("play").disabled = cycle.events.length < 2 || cycle.seconds <= firstEventTime;
    drawTimeline();
    setTime(cycle.alarm ? cycle.seconds : Number(get("position").min));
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
      return get("replay");
    });
  });
  get("preview-form").addEventListener("submit", event => {
    event.preventDefault();
    const file = get("preview-file").files[0];
    if (!file) return;
    if (!file.size || file.size > 32 * 1024) {
      get("error").textContent = "Selecciona un archivo JSON de 1 a 32768 bytes.";
      get("error").hidden = false;
      return;
    }
    perform(async () => {
      showCycle(await request("/preview", file));
      return get("replay");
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
      return get("replay");
    } catch (error) {
      get("history").value = selected?.id ?? "";
      throw error;
    }
  }));
  get("position").addEventListener("input", () => {
    stopPlayback();
    setTime(Number(get("position").value));
  });
  function stepEvent(offset) {
    if (!selected) return;
    stopPlayback();
    const index = frameIndex + offset;
    if (selected.events[index]) setTime(selected.events[index].seconds, index);
  }
  get("previous").addEventListener("click", () => stepEvent(-1));
  get("next").addEventListener("click", () => stepEvent(1));
  get("timeline").addEventListener("click", event => {
    if (!selected) return;
    stopPlayback();
    const chart = get("timeline");
    const matrix = chart.getScreenCTM();
    if (!matrix) return;
    const point = new DOMPoint(event.clientX, event.clientY).matrixTransform(matrix.inverse());
    setTime(selected.seconds * (point.x - plot.left) / (plot.right - plot.left));
  });
  get("play").addEventListener("click", () => {
    if (!selected || !selected.events.length) return;
    if (isPlaying) {
      stopPlayback();
      return;
    }
    let time = Number(get("position").value);
    if (time >= selected.seconds) time = Number(get("position").min);
    setTime(time);
    isPlaying = true;
    get("play").textContent = "Pausar reproducción";
    get("play").setAttribute("aria-pressed", "true");
    let previousFrame = null;
    const advance = stamp => {
      playbackFrame = null;
      if (!isPlaying) return;
      if (get("view").hidden || time >= selected.seconds) {
        stopPlayback();
        return;
      }
      if (previousFrame !== null) {
        time += (stamp - previousFrame) * Number(get("speed").value) / 1000;
      }
      previousFrame = stamp;
      setTime(Math.min(time, selected.seconds));
      if (time >= selected.seconds) {
        stopPlayback();
        return;
      }
      playbackFrame = requestAnimationFrame(advance);
    };
    playbackFrame = requestAnimationFrame(advance);
  });
  get("tab").addEventListener("click", () => perform(() => refresh()));
  if (new URLSearchParams(location.search).get("vista") === "diagnostics") get("tab").click();
})();
