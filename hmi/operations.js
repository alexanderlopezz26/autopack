(() => {
  const tab = document.getElementById("pestana-operaciones");
  const select = document.getElementById("operations-order");
  const status = document.getElementById("operations-status");
  const cycles = document.getElementById("operations-cycles");
  const events = document.getElementById("operations-events");
  const bench = document.getElementById("operations-bench");
  const benchStatus = document.getElementById("operations-bench-status");
  const holdsStatus = document.getElementById("quality-holds-status");
  const holdDetails = document.getElementById("quality-hold-details");
  const holdSelect = document.getElementById("quality-hold");
  const holdSummary = document.getElementById("quality-hold-summary");
  const qualityForm = document.getElementById("quality-disposition");
  const saveStatus = document.getElementById("quality-save-status");
  const qualityToken = document.getElementById("quality-token");
  const decisions = {rework: "Retrabajo registrado", scrap: "Descarte autorizado"};
  const outcomes = {
    pending: "pendiente", running: "en ejecución", closed: "cerrada", completed: "completada",
    rejected: "rechazada", aborted: "abortada", review: "revisión"
  };
  let request = 0;
  let holds = [];

  async function read(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Servicio no disponible.");
    return data;
  }

  function showHold() {
    const hold = holds.find(candidate => candidate.cycle_id === holdSelect.value);
    if (!hold) return;
    const reason = hold.inspection?.reason;
    const source = hold.inspection_source === "synthetic_fixture" ? "muestra sintética" : "entrada de inspección";
    holdSummary.textContent = `Orden ${hold.order_id} · caja ${hold.position} · ${reasons[reason] ?? reason ?? "sin motivo de inspección"} · ${source}`;
  }

  function showQueue(rows, writable, message = "") {
    const selected = holdSelect.value;
    holds = rows;
    holdSelect.replaceChildren(...rows.map(row => new Option(
      `Orden ${row.order_id.slice(0, 8)} · caja ${row.position} · ${outcomes[row.status]}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === selected)) holdSelect.value = selected;
    holdDetails.hidden = !rows.length;
    qualityForm.hidden = !rows.length || !writable;
    holdSummary.textContent = "";
    showHold();
    holdsStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeras 100 cajas" : `${rows.length} cajas`} pendientes${writable ? "." : " · consulta sin permisos de escritura."}`
      : "No hay cajas pendientes de decisión.");
  }

  function item(text) {
    const node = document.createElement("li");
    node.textContent = text;
    return node;
  }

  async function refresh(orderId) {
    const sequence = ++request;
    const selected = typeof orderId === "string" ? orderId : select.value;
    try {
      const runtime = await read("/api/estado");
      if (sequence !== request) return;
      if (!runtime.operations_configured) {
        showQueue([], false, "Conecta PostgreSQL para consultar las cajas pendientes.");
        status.textContent = "Inicia la HMI con PostgreSQL para consultar órdenes.";
        benchStatus.textContent = "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.";
        return;
      }
      const [{orders}, benchHistory, queue] = await Promise.all([
        read("/api/orders"), read("/api/bench"), read("/api/quality/holds"),
      ]);
      if (sequence !== request) return;
      showQueue(queue.holds, runtime.quality_writes_enabled);
      bench.replaceChildren(...benchHistory.events.map(event => item(
        `${event.device} · ${event.boot}:${event.sequence} · ${event.recorded_at}`)));
      benchStatus.textContent = benchHistory.events.length ? "" : "Todavía no hay eventos registrados.";
      select.replaceChildren(...orders.map(order => new Option(
        `${String(order.created_at).slice(0, 16)} UTC · ${order.id.slice(0, 8)} · ${outcomes[order.status]}`, order.id)));
      if (selected) {
        if (!orders.some(order => order.id === selected)) {
          select.append(new Option(`Orden ${selected.slice(0, 8)}`, selected));
        }
        select.value = selected;
      }
      select.disabled = !select.options.length;
      if (!select.value) {
        status.textContent = "Todavía no hay órdenes.";
        cycles.replaceChildren();
        events.replaceChildren();
        return;
      }
      const path = `/api/orders/${encodeURIComponent(select.value)}`;
      const [order, history] = await Promise.all([read(path), read(`${path}/events`)]);
      if (sequence !== request) return;
      const rate = order.completed_per_simulated_hour;
      status.textContent = `${order.completed} completadas · ${order.rejected} rechazadas · ${order.aborted} abortadas · ${order.review} en revisión · ${order.simulated_seconds.toFixed(1)} s simulados`
        + ` · ${order.quality_pending} pendientes de decisión`
        + (rate === null ? "" : ` · ${rate.toFixed(1)} cajas/h simulada`);
      cycles.replaceChildren(...order.cycles.map(cycle => item(
        `${cycle.position}. ${cycle.color} · ${outcomes[cycle.status]}`
          + (cycle.inspection ? ` · ${reasons[cycle.inspection.reason] ?? cycle.inspection.reason}` : "")
          + (cycle.disposition ? ` · ${decisions[cycle.disposition.action]} · ${cycle.disposition.operator} · ${cycle.disposition.reason} · ${cycle.disposition.decided_at}` : ""))));
      events.replaceChildren(...history.events.map(event => item(
        `Caja ${event.position} · ${event.state} · ${event.detail}`)));
    } catch (error) {
      if (sequence !== request) return;
      showQueue([], false, "No se pudo cargar la bandeja de calidad.");
      select.disabled = true;
      cycles.replaceChildren();
      events.replaceChildren();
      bench.replaceChildren();
      status.textContent = "Registro de operaciones no disponible.";
      benchStatus.textContent = "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.";
    }
  }

  const demoButton = document.getElementById("quality-demo-run");
  const demoStatus = document.getElementById("quality-demo-status");
  const demoResults = document.getElementById("quality-demo-results");
  const sampleNames = {
    correct: "Etiqueta centrada", missing: "Etiqueta ausente",
    shifted: "Etiqueta desplazada", tilted: "Etiqueta inclinada",
  };
  const reasons = {
    within_tolerance: "Dentro de tolerancia", missing_label: "Sin etiqueta detectable",
    misplaced_label: "Fuera de tolerancia", ambiguous_label: "Geometría ambigua",
    invalid_image: "Imagen no válida", box_not_confirmed: "Caja no confirmada",
  };

  qualityForm.addEventListener("submit", async event => {
    event.preventDefault();
    const hold = holds.find(row => row.cycle_id === holdSelect.value);
    if (!hold) return;
    const submit = qualityForm.querySelector("[type=submit]");
    submit.disabled = true;
    saveStatus.textContent = "Registrando decisión…";
    try {
      const saved = await read("/api/quality/disposition", {
        method: "POST",
        headers: {"Content-Type": "application/json", Authorization: `Bearer ${qualityToken.value}`},
        body: JSON.stringify({order_id: hold.order_id, position: hold.position,
          action: document.getElementById("quality-action").value,
          operator: document.getElementById("quality-operator").value,
          reason: document.getElementById("quality-reason").value}),
      });
      qualityForm.reset();
      saveStatus.textContent = `Caja ${hold.position} · ${decisions[saved.action]}.`;
      await refresh(hold.order_id);
    } catch (error) {
      saveStatus.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
    } finally {
      qualityToken.value = "";
      submit.disabled = false;
    }
  });

  function sampleCard(sample) {
    const card = document.createElement("article");
    card.className = "quality-sample";
    const image = document.createElement("img");
    image.src = `data:image/png;base64,${sample.png}`;
    image.alt = sampleNames[sample.id];
    image.width = 320;
    image.height = 240;
    const title = document.createElement("h3");
    title.textContent = sampleNames[sample.id];
    const result = document.createElement("strong");
    result.dataset.outcome = sample.outcome;
    result.textContent = `Caja ${outcomes[sample.outcome]}`;
    const detail = document.createElement("p");
    detail.textContent = `${reasons[sample.inspection.reason]} · ${sample.simulated_seconds.toFixed(1)} s simulados`;
    card.append(image, title, result, detail);
    return card;
  }

  demoButton.addEventListener("click", async () => {
    demoButton.disabled = true;
    demoStatus.textContent = "Inspeccionando las cuatro muestras…";
    demoResults.replaceChildren();
    try {
      const {samples} = await read("/api/quality/demo");
      const completed = samples.filter(sample => sample.outcome === "completed").length;
      const rejected = samples.filter(sample => sample.outcome === "rejected").length;
      demoResults.replaceChildren(...samples.map(sampleCard));
      demoStatus.textContent = `${completed} completadas · ${rejected} rechazadas · ${samples.length} muestras sintéticas`;
    } catch (error) {
      demoStatus.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
    } finally {
      demoButton.disabled = false;
    }
  });

  document.getElementById("operations-refresh").addEventListener("click", refresh);
  document.getElementById("quality-refresh").addEventListener("click", refresh);
  holdSelect.addEventListener("change", showHold);
  select.addEventListener("change", refresh);
  tab.addEventListener("click", refresh);
  if (tab.getAttribute("aria-selected") === "true") refresh();
})();
