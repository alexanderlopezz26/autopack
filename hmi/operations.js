(() => {
  const tab = document.getElementById("pestana-operaciones");
  const select = document.getElementById("operations-order");
  const status = document.getElementById("operations-status");
  const connectionForm = document.getElementById("operations-connection-form");
  const connectionDetails = document.getElementById("operations-connection-details");
  const settingsTab = document.getElementById("pestana-configuracion");
  const settingsDbState = document.getElementById("settings-db-state");
  const settingsDbDescription = document.getElementById("settings-db-description");
  const settingsControllerState = document.getElementById("settings-controller-state");
  const connectionStatus = document.getElementById("operations-connection-status");
  const connectionState = document.getElementById("operations-connection-state");
  const savedConnections = document.getElementById("operations-saved-connections");
  const savedConnectionSelect = document.getElementById("operations-saved-connection");
  const reconnectButton = document.getElementById("operations-reconnect");
  const forgetConnectionButton = document.getElementById("operations-forget-connection");
  const adoptLocalPortButton = document.getElementById("operations-adopt-local-port");
  const databaseHost = document.getElementById("operations-db-host");
  const databaseSsl = document.getElementById("operations-db-ssl");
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
  let operationsConnected = false;
  let operationsConfigured = false;
  let savedProfiles = [];
  let reconnectTimer = null;
  let reconnecting = false;
  let holds = [];
  let reworks = [];
  let releases = [];
  databaseHost.addEventListener("change", () => {
    databaseSsl.value = ["localhost", "127.0.0.1", "::1"].includes(databaseHost.value.trim().toLowerCase())
      ? "disable" : "require";
  });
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
    const response = await fetch(url, {...options, signal: options?.signal ?? AbortSignal.timeout(10000)});
    const body = await response.text();
    let data;
    try {
      data = body ? JSON.parse(body) : {};
    } catch {
      throw new Error(response.ok ? "El servicio devolvió una respuesta que no se pudo interpretar."
        : `Servicio no disponible (HTTP ${response.status}).`);
    }
    if (!response.ok) {
      const error = new Error(data.error || `Servicio no disponible (HTTP ${response.status}).`);
      error.code = data.code || "";
      error.details = data;
      throw error;
    }
    return data;
  }

  async function loadSavedConnections(selectNewest = false) {
    const config = await read("/api/operations/config");
    const selected = savedConnectionSelect.value;
    savedProfiles = Array.isArray(config.connections) ? config.connections : [];
    savedConnectionSelect.replaceChildren(...savedProfiles.map(profile => new Option(profile.label, profile.id)));
    if (selectNewest && savedProfiles.length) savedConnectionSelect.selectedIndex = 0;
    else if (savedProfiles.some(profile => profile.id === selected)) savedConnectionSelect.value = selected;
    savedConnections.hidden = !savedProfiles.length;
    reconnectButton.disabled = !savedConnectionSelect.value || reconnecting;
    forgetConnectionButton.disabled = !savedConnectionSelect.value || reconnecting;
    const remember = document.getElementById("operations-db-remember");
    remember.closest("label").hidden = !config.remember_supported;
    return config;
  }

  function scheduleReconnect() {
    if (reconnectTimer !== null) clearTimeout(reconnectTimer);
    reconnectTimer = null;
    if ((!savedProfiles.length && !operationsConfigured) || operationsConnected || reconnecting
        || !adoptLocalPortButton.hidden) return;
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      if (savedProfiles.length) reconnectSaved(true);
      else refresh();
    }, 15000);
  }

  async function reconnectSaved(silent = false) {
    if (reconnecting) return false;
    const profileId = savedConnectionSelect.value || savedProfiles[0]?.id;
    if (!profileId) {
      if (!silent) {
        connectionStatus.textContent = "Guarda primero una conexión para poder reconectar sin volver a escribir la contraseña.";
        connectionDetails.open = true;
      }
      return false;
    }
    reconnecting = true;
    adoptLocalPortButton.hidden = true;
    reconnectButton.disabled = true;
    forgetConnectionButton.disabled = true;
    connectionState.textContent = "Reconectando";
    connectionState.dataset.state = "checking";
    settingsDbState.textContent = "Reconectando";
    settingsDbState.dataset.state = "checking";
    if (!silent) connectionStatus.textContent = "Probando la conexión cifrada guardada…";
    try {
      const result = await read("/api/operations/reconnect", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({profile_id: profileId}),
      });
      operationsConnected = true;
      operationsConfigured = true;
      await loadSavedConnections();
      const profile = savedProfiles.find(item => item.id === result.profile_id);
      connectionStatus.textContent = `Conectado a ${profile?.label ?? "la base guardada"}.`;
      connectionDetails.open = false;
      await refresh();
      return true;
    } catch (error) {
      operationsConnected = false;
      connectionState.textContent = "Sin conexión";
      connectionState.dataset.state = "disconnected";
      settingsDbState.textContent = "Sin conexión";
      settingsDbState.dataset.state = "disconnected";
      if (error.code === "local_port_mismatch" && Number.isInteger(Number(error.details?.detected_port))) {
        const detectedPort = Number(error.details.detected_port);
        adoptLocalPortButton.textContent = `Probar instancia local en puerto ${detectedPort}`;
        adoptLocalPortButton.hidden = false;
        settingsDbDescription.textContent = "Se detectó una instancia local en otro puerto; espera la confirmación para probarla.";
        connectionStatus.textContent = error.message;
      } else {
        settingsDbDescription.textContent = "Se reintentará la conexión guardada automáticamente.";
        if (!silent) connectionStatus.textContent = error.message;
      }
      return false;
    } finally {
      reconnecting = false;
      reconnectButton.disabled = !savedConnectionSelect.value;
      forgetConnectionButton.disabled = !savedConnectionSelect.value;
      if (!operationsConnected && adoptLocalPortButton.hidden) scheduleReconnect();
    }
  }

  function showHold() {
    const hold = holds.find(candidate => candidate.cycle_id === holdSelect.value);
    if (!hold) return;
    const reason = hold.inspection?.reason;
    const source = hold.inspection_source === "synthetic_fixture" ? "muestra sintética" : "entrada de inspección";
    holdSummary.textContent = `Orden ${hold.order_id}, caja ${hold.position}. Motivo: ${reasons[reason] ?? reason ?? "sin motivo de inspección"}. Origen: ${source}.`;
  }

  function showQueue(rows, writable, message = "") {
    const selected = holdSelect.value;
    holds = rows;
    holdSelect.replaceChildren(...rows.map(row => new Option(
      `Orden ${row.order_id.slice(0, 8)}, caja ${row.position}, ${outcomes[row.status]}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === selected)) holdSelect.value = selected;
    holdDetails.hidden = !rows.length;
    qualityForm.hidden = !rows.length || !writable;
    holdSummary.textContent = "";
    showHold();
    holdsStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeras 100 cajas" : `${rows.length} cajas`} pendientes${writable ? "." : ". La bandeja está en modo de consulta."}`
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
      `Orden ${row.order_id.slice(0, 8)}, caja ${row.position}, etiqueta ${row.color}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === previous)) reworkSelect.value = previous;
    document.getElementById("rework-details").hidden = !rows.length;
    reworkForm.hidden = !rows.length || !writable;
    reworkStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeros 100" : rows.length} pendientes de reinspección${writable ? "." : ". La bandeja está en modo de consulta."}`
      : "No hay retrabajos pendientes de reinspección.");
  }

  function renderCycle(cycle) {
    const defect = cycle.inspection?.reason?.startsWith("custom_defect:")
      ? cycle.inspection.reason.slice("custom_defect:".length).replaceAll("_", " ") : null;
    const row = item(`Caja ${cycle.position}, ${cycle.color}. Estado: ${outcomes[cycle.status]}`
      + (cycle.inspection ? `. Inspección: ${defect ? `Defecto detectado: ${defect}` : reasons[cycle.inspection.reason] ?? cycle.inspection.reason}` : "")
      + (cycle.disposition ? `. Decisión: ${decisions[cycle.disposition.action]}. Responsable: ${cycle.disposition.operator}. Motivo: ${cycle.disposition.reason}. Fecha: ${cycle.disposition.decided_at}` : ""));
    if (cycle.reinspections?.length) {
      const history = document.createElement("details");
      const summary = document.createElement("summary");
      summary.textContent = "Historial de reinspección";
      const attempts = document.createElement("ol");
      attempts.replaceChildren(...cycle.reinspections.map(attempt => item(
        `${inspections[attempt.decision]}. Motivo: ${attempt.inspection.reason.startsWith("custom_defect:") ? attempt.inspection.reason.slice("custom_defect:".length).replaceAll("_", " ") : reasons[attempt.inspection.reason] ?? attempt.inspection.reason}. Responsable: ${attempt.operator}. Fecha: ${attempt.checked_at}. SHA-256: ${attempt.image_sha256}`)));
      history.append(summary, attempts);
      row.append(history);
    }
    if (cycle.release) {
      const release = document.createElement("p");
      release.textContent = `Liberación aprobada por ${cycle.release.approver}. Motivo: ${cycle.release.reason}. Fecha: ${cycle.release.released_at}. Reinspección: ${cycle.release.reinspection_id}.`;
      row.append(release);
    }
    return row;
  }

  function showReleases(rows, writable, message = "") {
    const previous = releaseSelect.value;
    releases = rows;
    releaseSelect.replaceChildren(...rows.map(row => new Option(
      `Orden ${row.order_id.slice(0, 8)}, caja ${row.position}, etiqueta ${row.color}`, row.cycle_id)));
    if (rows.some(row => row.cycle_id === previous)) releaseSelect.value = previous;
    document.getElementById("release-details").hidden = !rows.length;
    releaseForm.hidden = !rows.length || !writable;
    releaseStatus.textContent = message || (rows.length
      ? `${rows.length === 100 ? "Primeras 100 cajas" : `${rows.length} cajas`} pendientes de liberación${writable ? "." : ". La bandeja está en modo de consulta."}`
      : "No hay cajas pendientes de liberación.");
  }

  async function refresh(orderId) {
    const sequence = ++request;
    const selected = typeof orderId === "string" ? orderId : select.value;
    try {
      const runtime = await read("/api/estado");
      if (sequence !== request) return;
      settingsControllerState.textContent = "Conectado";
      settingsControllerState.dataset.state = "connected";
      operationsConnected = Boolean(runtime.operations_configured);
      operationsConfigured = operationsConnected;
      if (!runtime.operations_configured) {
        connectionState.textContent = "Sin conectar";
        connectionState.dataset.state = "disconnected";
        settingsDbState.textContent = "Sin conexión";
        settingsDbState.dataset.state = "disconnected";
        settingsDbDescription.textContent = "Configura PostgreSQL para consultar las cajas pendientes.";
        showQueue([], false, "Conecta PostgreSQL para consultar las cajas pendientes.");
        showReworks([], false, "Conecta PostgreSQL para reinspeccionar retrabajos.");
        showReleases([], false, "Conecta PostgreSQL para consultar liberaciones.");
        status.textContent = "Inicia la HMI con PostgreSQL para consultar órdenes.";
        benchStatus.textContent = "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.";
        scheduleReconnect();
        return;
      }
      await read("/api/operations/status");
      if (sequence !== request) return;
      connectionState.textContent = "Conectado";
      connectionState.dataset.state = "connected";
      if (reconnectTimer !== null) clearTimeout(reconnectTimer);
      reconnectTimer = null;
      settingsDbState.textContent = "Conectada";
      settingsDbState.dataset.state = "connected";
      settingsDbDescription.textContent = "PostgreSQL listo para las consultas de calidad y órdenes.";
      connectionStatus.textContent = "PostgreSQL está disponible para las bandejas de operaciones.";
      const [{orders}, benchHistory, queue, reworkQueue, releaseQueue] = await Promise.all([
        read("/api/orders"), read("/api/bench"), read("/api/quality/holds"), read("/api/quality/reworks"),
        read("/api/quality/releases"),
      ]);
      if (sequence !== request) return;
      showQueue(queue.holds, runtime.quality_writes_enabled);
      showReworks(reworkQueue.reworks, runtime.quality_writes_enabled);
      showReleases(releaseQueue.releases, runtime.release_writes_enabled);
      bench.replaceChildren(...benchHistory.events.map(event => item(
        `${event.device}, arranque ${event.boot}, evento ${event.sequence}, ${event.recorded_at}`)));
      benchStatus.textContent = benchHistory.events.length ? "" : "Todavía no hay eventos registrados.";
      select.replaceChildren(...orders.map(order => new Option(
        `${String(order.created_at).slice(0, 16)} UTC, orden ${order.id.slice(0, 8)}, ${outcomes[order.status]}`, order.id)));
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
      status.textContent = `${order.completed} completadas, ${order.rejected} rechazadas, ${order.aborted} abortadas y ${order.review} en revisión. Tiempo simulado: ${order.simulated_seconds.toFixed(1)} s. `
        + `Decisiones pendientes: ${order.quality_pending}. Reinspecciones pendientes: ${order.rework_pending}. `
        + `Liberaciones pendientes: ${order.release_pending}; aprobadas: ${order.released}.`
        + (rate === null ? "" : ` Ritmo simulado: ${rate.toFixed(1)} cajas/h.`);
      cycles.replaceChildren(...order.cycles.map(renderCycle));
      events.replaceChildren(...history.events.map(event => item(
        `Caja ${event.position}, ${event.state}. ${event.detail}`)));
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
      operationsConnected = false;
      connectionState.textContent = "Sin conectar";
      connectionState.dataset.state = "disconnected";
      connectionStatus.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
      settingsDbState.textContent = "Sin conexión";
      settingsDbState.dataset.state = "disconnected";
      settingsDbDescription.textContent = "Revisa que PostgreSQL esté iniciado y que la configuración siga vigente.";
      connectionDetails.open = !savedProfiles.length;
      scheduleReconnect();
    }
  }

  connectionForm.addEventListener("submit", async event => {
    event.preventDefault();
    const submit = connectionForm.querySelector("[type=submit]");
    const form = new FormData(connectionForm);
    const payload = Object.fromEntries(form.entries());
    payload.remember = document.getElementById("operations-db-remember").checked;
    submit.disabled = true;
    connectionStatus.textContent = "Probando servidor y esquema de AutoPack…";
    connectionState.textContent = "Comprobando";
    connectionState.dataset.state = "checking";
    try {
      const result = await read("/api/operations/connect", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(payload),
      });
      operationsConfigured = true;
      connectionForm.reset();
      connectionForm.elements.host.value = "127.0.0.1";
      connectionForm.elements.port.value = "5432";
      if (result.remembered) await loadSavedConnections(true);
      connectionDetails.open = false;
      connectionStatus.textContent = result.remembered
        ? "Conexión verificada y guardada cifrada. Se validará automáticamente al iniciar la HMI."
        : "Conexión verificada. Solo estará activa hasta cerrar la HMI.";
      connectionState.textContent = "Conectado";
      connectionState.dataset.state = "connected";
      settingsDbState.textContent = "Conectada";
      settingsDbState.dataset.state = "connected";
      settingsDbDescription.textContent = "PostgreSQL listo para las consultas de calidad y órdenes.";
      await refresh();
    } catch (error) {
      connectionState.textContent = operationsConnected ? "Conectado" : "Sin conectar";
      connectionState.dataset.state = operationsConnected ? "connected" : "disconnected";
      connectionStatus.textContent = (error instanceof TypeError ? "No hay conexión con AutoPack." : error.message)
        + (operationsConnected ? " La conexión activa anterior se conserva." : "");
    } finally {
      document.getElementById("operations-db-password").value = "";
      submit.disabled = false;
    }
  });

  const demoButton = document.getElementById("quality-demo-run");
  const demoStatus = document.getElementById("quality-demo-status");
  const demoResults = document.getElementById("quality-demo-results");
  const demoSummary = document.getElementById("quality-demo-summary");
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
      reworkResult.textContent = `Caja ${entry.position}. ${inspections[saved.decision]}. `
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
      releaseResult.textContent = `Caja ${entry.position}. Liberación aprobada.`;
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
      saveStatus.textContent = `Caja ${hold.position}. ${decisions[saved.action]}.`;
      await refresh(hold.order_id);
    } catch (error) {
      saveStatus.textContent = error instanceof TypeError ? "No hay conexión con AutoPack." : error.message;
    } finally {
      qualityToken.value = "";
      submit.disabled = false;
    }
  });

  const outcomeLabels = {completed:"Conforme",rejected:"No conforme",review:"Requiere revisión",aborted:"Interrumpida"};
  let demoLoaded=false;
  let demoLoading=null;

  function sampleCard(sample) {
    const card=document.createElement("article");
    card.className="quality-sample";
    card.dataset.outcome=sample.outcome;
    const image=document.createElement("img");
    image.src=`data:image/png;base64,${sample.png}`;
    image.alt=`Imagen sintética: ${sampleNames[sample.id] || "muestra"}`;
    image.width=320; image.height=240; image.loading="lazy"; image.decoding="async";
    const content=document.createElement("div");
    content.className="quality-sample-content";
    const title=document.createElement("h3");
    title.textContent=sampleNames[sample.id] || "Muestra sin nombre";
    const result=document.createElement("strong");
    result.className="quality-sample-result";
    result.dataset.outcome=sample.outcome;
    result.textContent=outcomeLabels[sample.outcome] || "Resultado no reconocido";
    const detail=document.createElement("p");
    detail.textContent=reasons[sample.inspection.reason] || sample.inspection.reason || "Sin detalle";
    const meta=document.createElement("div");
    meta.className="quality-sample-meta";
    const color=document.createElement("small");
    color.textContent=`Color detectado: ${sample.inspection.color || "sin color"}`;
    const duration=document.createElement("small");
    duration.textContent=`Duración simulada: ${Number(sample.simulated_seconds).toFixed(1)} s`;
    meta.append(color,duration);
    content.append(title,result,detail,meta);
    card.append(image,content);
    return card;
  }

  async function loadQualityDemo(force=false) {
    if(demoLoading) return demoLoading;
    if(demoLoaded && !force) return true;
    demoLoading=(async()=>{
      demoButton.disabled=true;
      demoButton.textContent="Inspeccionando…";
      demoStatus.textContent="Generando cuatro imágenes y ejecutando el detector…";
      demoResults.setAttribute("aria-busy","true");
      try {
        const result=await read("/api/quality/demo");
        const samples=result.samples;
        if(!Array.isArray(samples) || samples.length!==4 || samples.some(sample=>
          !sample || typeof sample.png!=="string" || !sample.inspection || !sample.inspection.reason
          || !Number.isFinite(Number(sample.simulated_seconds)))) {
          throw new Error("La demo respondió, pero no entregó las cuatro imágenes y resultados esperados.");
        }
        const expected=["correct","missing","shifted","tilted"];
        if(expected.some(id=>!samples.some(sample=>sample.id===id))) {
          throw new Error("La demo no contiene todas las muestras de diagnóstico.");
        }
        demoResults.replaceChildren(...samples.map(sampleCard));
        const completed=samples.filter(sample=>sample.outcome==="completed").length;
        const rejected=samples.filter(sample=>sample.outcome==="rejected").length;
        const review=samples.filter(sample=>sample.outcome==="review").length;
        const metrics=[["Conformes",completed,"completed"],["No conformes",rejected,"rejected"],["En revisión",review,"review"],["Total de casos",samples.length,"total"]];
        demoSummary.replaceChildren(...metrics.map(([label,value,state])=>{
          const item=document.createElement("div"); item.className="quality-demo-metric"; item.dataset.state=state;
          const number=document.createElement("strong"); number.textContent=String(value);
          const name=document.createElement("span"); name.textContent=label;
          item.append(number,name); return item;
        }));
        demoSummary.hidden=false;
        demoStatus.textContent="Inspección finalizada. Consulta el resultado individual de cada caso.";
        demoLoaded=true;
        demoResults.dataset.state="ready";
        return true;
      } catch(error) {
        demoStatus.textContent=`No se pudo cargar el diagnóstico: ${error.message} Puedes volver a intentarlo.`;
        demoResults.dataset.state="error";
        demoSummary.hidden=true;
        if(!demoLoaded) {
          const placeholder=document.createElement("p");
          placeholder.className="quality-demo-placeholder";
          placeholder.textContent="No hay resultados disponibles. Inicia AutoPack con su entorno .venv-core y vuelve a ejecutar la demo.";
          demoResults.replaceChildren(placeholder);
        }
        return false;
      } finally {
        demoResults.setAttribute("aria-busy","false");
        demoButton.disabled=false;
        demoButton.textContent=demoLoaded?"Volver a ejecutar":"Reintentar diagnóstico";
        demoLoading=null;
      }
    })();
    return demoLoading;
  }
  demoButton.addEventListener("click",()=>loadQualityDemo(true));
  document.addEventListener("autopack:subviewchange",event=>{
    if(event.detail?.group==="operations" && event.detail.target==="operations-view-inspection") loadQualityDemo();
  });

  document.getElementById("operations-refresh").addEventListener("click", refresh);
  document.getElementById("quality-refresh").addEventListener("click", refresh);
  holdSelect.addEventListener("change", showHold);
  select.addEventListener("change", refresh);
  savedConnectionSelect.addEventListener("change", () => {
    adoptLocalPortButton.hidden = true;
    reconnectButton.disabled = !savedConnectionSelect.value || reconnecting;
    forgetConnectionButton.disabled = !savedConnectionSelect.value || reconnecting;
  });
  reconnectButton.addEventListener("click", () => reconnectSaved(false));
  adoptLocalPortButton.addEventListener("click", async () => {
    if (reconnecting) return;
    const profileId = savedConnectionSelect.value || savedProfiles[0]?.id;
    if (!profileId) return;
    reconnecting = true;
    adoptLocalPortButton.disabled = true;
    reconnectButton.disabled = true;
    forgetConnectionButton.disabled = true;
    connectionState.textContent = "Comprobando instancia local";
    connectionState.dataset.state = "checking";
    settingsDbState.textContent = "Comprobando";
    settingsDbState.dataset.state = "checking";
    connectionStatus.textContent = "Se iniciará únicamente el servicio local detectado. El puerto nuevo solo se guardará después de validar el esquema completo de AutoPack.";
    try {
      const result = await read("/api/operations/reconnect-local-instance", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: JSON.stringify({profile_id: profileId}),
      });
      operationsConnected = true;
      operationsConfigured = true;
      adoptLocalPortButton.hidden = true;
      await loadSavedConnections(true);
      connectionDetails.open = false;
      connectionStatus.textContent = `Conectado y guardado en este equipo usando el puerto ${result.port}.`;
      connectionState.textContent = "Conectado";
      connectionState.dataset.state = "connected";
      settingsDbState.textContent = "Conectada";
      settingsDbState.dataset.state = "connected";
      settingsDbDescription.textContent = "PostgreSQL listo para las consultas de calidad y órdenes.";
      await refresh();
    } catch (error) {
      operationsConnected = false;
      connectionState.textContent = "Sin conexión";
      connectionState.dataset.state = "disconnected";
      settingsDbState.textContent = "Sin conexión";
      settingsDbState.dataset.state = "disconnected";
      connectionStatus.textContent = error.message;
    } finally {
      reconnecting = false;
      adoptLocalPortButton.disabled = false;
      reconnectButton.disabled = !savedConnectionSelect.value;
      forgetConnectionButton.disabled = !savedConnectionSelect.value;
      if (!operationsConnected) scheduleReconnect();
    }
  });
  forgetConnectionButton.addEventListener("click", async () => {
    const profileId = savedConnectionSelect.value;
    if (!profileId) return;
    forgetConnectionButton.disabled = true;
    try {
      await read("/api/operations/forget", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({profile_id: profileId})});
      await loadSavedConnections();
      connectionStatus.textContent = "Se quitó la conexión guardada de este equipo.";
    } catch (error) {
      connectionStatus.textContent = error.message;
    } finally {
      forgetConnectionButton.disabled = !savedConnectionSelect.value;
    }
  });
  tab.addEventListener("click",()=>{refresh();loadQualityDemo();});
  settingsTab.addEventListener("click", async () => {
    try {
      const config = await loadSavedConnections();
      connectionDetails.open = !config.configured && !savedProfiles.length;
      settingsControllerState.textContent = "Conectado";
      settingsControllerState.dataset.state = "connected";
      if (config.remembered && config.configured) {
        connectionStatus.textContent = "Conexión guardada cifrada y validada automáticamente al iniciar.";
      }
      if (config.remembered) connectionStatus.textContent = "Conexión guardada cifrada en este equipo. Se valida automáticamente al iniciar.";
      await refresh();
    } catch (error) {
      connectionStatus.textContent = error.message;
      settingsControllerState.textContent = "Sin conexión";
      settingsControllerState.dataset.state = "disconnected";
    }
  });
  async function initializeConnections() {
    try {
      await loadSavedConnections();
      await refresh();
      if (!operationsConnected && savedProfiles.length) await reconnectSaved(true);
    } catch (error) {
      connectionStatus.textContent = error.message;
      scheduleReconnect();
    }
  }
  initializeConnections();
  if(tab.getAttribute("aria-selected")==="true") loadQualityDemo();
})();
