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
  let reworks = [];
  let releases = [];
  const reworkStatus = document.getElementById("rework-status");
  const reworkSelect = document.getElementById("rework-case");
  const reworkForm = document.getElementById("rework-form");
  const reworkResult = document.getElementById("rework-result");
  const reworkToken = document.getElementById("rework-token");
  const releaseStatus = document.getElementById("release-status");
  const releaseSelect = document.getElementById("release-case");
  const releaseForm = document.getElementById("release-form");
  const releaseResult = document.getElementById("release-result");
  const releaseToken = document.getElementById("release-token");
  const inspections = {accept: "Conforme", reject: "Defecto detectado", review: "Requiere revisión"};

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

  function showReworks(rows, writable, message = "") {
    const previous = reworkSelect.value;
    reworks = rows;
    reworkSelect.replaceChildren(...rows.map(row => new Option(
      `Orden ${row.order_id.slice(0, 8)} · caja ${row.position} · etiqueta ${row.color}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === previous)) reworkSelect.value = previous;
    document.getElementById("rework-details").hidden = !rows.length;
    reworkForm.hidden = !rows.length || !writable;
    reworkStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeros 100" : rows.length} pendientes de reinspección${writable ? "." : " · consulta sin permisos de escritura."}`
      : "No hay retrabajos pendientes de reinspección.");
  }

  function renderCycle(cycle) {
    const row = item(`${cycle.position}. ${cycle.color} · ${outcomes[cycle.status]}`
      + (cycle.inspection ? ` · ${reasons[cycle.inspection.reason] ?? cycle.inspection.reason}` : "")
      + (cycle.disposition ? ` · ${decisions[cycle.disposition.action]} · ${cycle.disposition.operator} · ${cycle.disposition.reason} · ${cycle.disposition.decided_at}` : ""));
    if (cycle.reinspections?.length) {
      const history = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Historial de reinspección";
      const attempts = document.createElement("ol");
      attempts.replaceChildren(...cycle.reinspections.map(attempt => item(
        `${inspections[attempt.decision]} · ${reasons[attempt.inspection.reason] ?? attempt.inspection.reason} · ${attempt.operator} · ${attempt.checked_at} · SHA-256 ${attempt.image_sha256}`)));
      history.append(summary, attempts);
      row.append(history);
    }
    if (cycle.release) {
      const release = document.createElement("p");
      release.textContent = `Liberación aprobada · ${cycle.release.approver} · ${cycle.release.reason} · ${cycle.release.released_at} · reinspección ${cycle.release.reinspection_id}`;
      row.append(release);
    }
    return row;
  }

  function showReleases(rows, writable, message = "") {
    const previous = releaseSelect.value;
    releases = rows;
    releaseSelect.replaceChildren(...rows.map(row => new Option(
      `Orden ${row.order_id.slice(0, 8)} · caja ${row.position} · etiqueta ${row.color}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === previous)) releaseSelect.value = previous;
    document.getElementById("release-details").hidden = !rows.length;
    releaseForm.hidden = !rows.length || !writable;
    releaseStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeras 100 cajas" : `${rows.length} cajas`} pendientes de liberación${writable ? "." : " · consulta sin permisos de aprobación."}`
      : "No hay cajas pendientes de liberación.");
  }

  async function refresh(orderId) {
    const sequence = ++request;
    const selected = typeof orderId === "string" ? orderId : select.value;
    try {
      const runtime = await read("/api/estado");
      if (sequence !== request) return;
      if (!runtime.operations_configured) {
        showQueue([], false, "Conecta PostgreSQL para consultar las cajas pendientes.");
        showReworks([], false, "Conecta PostgreSQL para reinspeccionar retrabajos.");
        showReleases([], false, "Conecta PostgreSQL para consultar liberaciones.");
        status.textContent = "Inicia la HMI con PostgreSQL para consultar órdenes.";
        benchStatus.textContent = "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.";
        return;
      }
      const [{orders}, benchHistory, queue, reworkQueue, releaseQueue] = await Promise.all([
        read("/api/orders"), read("/api/bench"), read("/api/quality/holds"), read("/api/quality/reworks"),
        read("/api/quality/releases"),
      ]);
      if (sequence !== request) return;
      showQueue(queue.holds, runtime.quality_writes_enabled);
      showReworks(reworkQueue.reworks, runtime.quality_writes_enabled);
      showReleases(releaseQueue.releases, runtime.release_writes_enabled);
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
        + ` · ${order.rework_pending} pendientes de reinspección`
        + ` · ${order.release_pending} pendientes de liberación · ${order.released} liberaciones aprobadas`
        + (rate === null ? "" : ` · ${rate.toFixed(1)} cajas/h simulada`);
      cycles.replaceChildren(...order.cycles.map(renderCycle));
      events.replaceChildren(...history.events.map(event => item(
        `Caja ${event.position} · ${event.state} · ${event.detail}`)));
    } catch (error) {
      if (sequence !== request) return;
      showQueue([], false, "No se pudo cargar la bandeja de calidad.");
      showReworks([], false, "No se pudieron cargar los retrabajos.");
      showReleases([], false, "No se pudieron cargar las liberaciones.");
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
    unexpected_label_color: "El color no coincide con la orden",
  };

  function encodeImage(file) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(",", 2)[1]);
      reader.onerror = () => reject(new Error("No se pudo leer el archivo."));
      reader.readAsDataURL(file);
    });
  }

  reworkForm.addEventListener("submit", async event => {
    event.preventDefault();
    const entry = reworks.find(row => row.cycle_id === reworkSelect.value);
    const image = document.getElementById("rework-image").files[0];
    if (!entry || !image) return;
    if (image.size > 1024 * 1024) {
      reworkResult.textContent = "Selecciona un PNG de hasta 1 MiB.";
      document.getElementById("rework-image").focus();
      return;
    }
    const submit = reworkForm.querySelector("[type=submit]");
    submit.disabled = true;
    reworkResult.textContent = "Analizando imagen…";
    try {
      const saved = await read("/api/quality/reinspection", {
        method: "POST",
        headers: {"Content-Type": "application/json", Authorization: `Bearer ${reworkToken.value}`},
        body: JSON.stringify({order_id: entry.order_id, position: entry.position,
          operator: document.getElementById("rework-operator").value, image: await encodeImage(image)}),
      });
      reworkForm.reset();
      reworkResult.textContent = `Caja ${entry.position} · ${inspections[saved.decision]}. `
        + (saved.decision === "accept" ? "Verificación registrada. La caja está pendiente de liberación."
          : "El retrabajo sigue pendiente.");
      await refresh(entry.order_id);
    } catch (error) {
      reworkResult.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
    } finally {
      reworkToken.value = "";
      submit.disabled = false;
    }
  });

  releaseForm.addEventListener("submit", async event => {
    event.preventDefault();
    const entry = releases.find(row => row.cycle_id === releaseSelect.value);
    if (!entry) return;
    const submit = releaseForm.querySelector("[type=submit]");
    submit.disabled = true;
    releaseResult.textContent = "Registrando aprobación…";
    try {
      await read("/api/quality/release", {
        method: "POST",
        headers: {"Content-Type": "application/json", Authorization: `Bearer ${releaseToken.value}`},
        body: JSON.stringify({order_id: entry.order_id, position: entry.position,
          approver: document.getElementById("release-approver").value,
          reason: document.getElementById("release-reason").value}),
      });
      releaseForm.reset();
      releaseResult.textContent = `Caja ${entry.position} · Liberación aprobada.`;
      await refresh(entry.order_id);
    } catch (error) {
      releaseResult.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
    } finally {
      releaseToken.value = "";
      submit.disabled = false;
    }
  });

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
