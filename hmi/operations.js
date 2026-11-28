(() => {
  const tab = document.getElementById("pestana-operaciones");
  const select = document.getElementById("operations-order");
  const status = document.getElementById("operations-status");
  const cycles = document.getElementById("operations-cycles");
  const events = document.getElementById("operations-events");
  const bench = document.getElementById("operations-bench");
  const benchStatus = document.getElementById("operations-bench-status");
  const outcomes = {
    pending: "pendiente", running: "en ejecución", closed: "cerrada", completed: "completada",
    rejected: "rechazada", aborted: "abortada", review: "revisión"
  };
  let request = 0;

  async function read(url) {
    const response = await fetch(url);
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Servicio no disponible.");
    return data;
  }

  function item(text) {
    const node = document.createElement("li");
    node.textContent = text;
    return node;
  }

  async function refresh() {
    const sequence = ++request;
    const selected = select.value;
    try {
      const runtime = await read("/api/estado");
      if (sequence !== request) return;
      if (!runtime.operations_configured) {
        status.textContent = "Inicia la HMI con PostgreSQL para consultar órdenes.";
        benchStatus.textContent = "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.";
        return;
      }
      const [{orders}, benchHistory] = await Promise.all([read("/api/orders"), read("/api/bench")]);
      if (sequence !== request) return;
      bench.replaceChildren(...benchHistory.events.map(event => item(
        `${event.device} · ${event.boot}:${event.sequence} · ${event.recorded_at}`)));
      benchStatus.textContent = benchHistory.events.length ? "" : "Todavía no hay eventos registrados.";
      select.replaceChildren(...orders.map(order => new Option(
        `${String(order.created_at).slice(0, 16)} UTC · ${order.id.slice(0, 8)} · ${outcomes[order.status]}`, order.id)));
      if (orders.some(order => order.id === selected)) select.value = selected;
      select.disabled = !orders.length;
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
        + (rate === null ? "" : ` · ${rate.toFixed(1)} cajas/h simulada`);
      cycles.replaceChildren(...order.cycles.map(cycle => item(
        `${cycle.position}. ${cycle.color} · ${outcomes[cycle.status]}`
          + (cycle.inspection ? ` · ${cycle.inspection.reason}` : ""))));
      events.replaceChildren(...history.events.map(event => item(
        `Caja ${event.position} · ${event.state} · ${event.detail}`)));
    } catch (error) {
      if (sequence !== request) return;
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
  select.addEventListener("change", refresh);
  tab.addEventListener("click", refresh);
  if (tab.getAttribute("aria-selected") === "true") refresh();
})();
