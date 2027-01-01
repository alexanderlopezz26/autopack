/* Virtual Commissioning, PackML Diagnostics, VisionLineEdge 8-Step Cycle, Real OEE & Maintenance UI. */
(() => {
  "use strict";

  const byId = (id) => document.getElementById(id);

  async function apiJson(url, body) {
    const res = await fetch(url, {
      method: body !== undefined ? "POST" : "GET",
      headers: body !== undefined ? { "Content-Type": "application/json" } : {},
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(15000),
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new Error(data.error || `HTTP ${res.status}`);
    }
    return data;
  }

  function clearAndAppend(el, nodes) {
    if (!el) return;
    el.replaceChildren(...nodes);
  }

  function makeEl(tag, text, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  // ---- 1. Virtual Commissioning 13-Scenario Suite + PackML + I/O Contract ----
  const commRunAll = byId("comm-run-all");
  const commRunSingle = byId("comm-run-single");
  const commExportJson = byId("comm-export-json");
  const commSelect = byId("comm-scenario-select");
  const commStatus = byId("comm-status");
  const commBody = byId("comm-results-body");
  const commEvidencePanel = byId("comm-evidence-panel");
  const commEvidenceTitle = byId("comm-evidence-title");
  const commEvidenceMeta = byId("comm-evidence-meta");
  const commEvidenceCriteria = byId("comm-evidence-criteria");
  const packmlSummary = byId("packml-live-summary");
  const packmlCmdMatrix = byId("packml-command-matrix");
  const packmlCatalogBody = byId("packml-catalog-body");
  const ioContractBody = byId("io-contract-body");
  const ioSafetyNote = byId("io-safety-note");
  const ioPlcBtn = byId("io-run-plc-test");
  const ioOpcuaBtn = byId("io-probe-opcua");
  const ioPhysBtn = byId("io-check-physical");
  const ioProbeStatus = byId("io-probe-status");

  let commScenarios = [];
  let lastCommissioningReport = null;

  function showScenarioEvidence(item) {
    if (!commEvidencePanel || !item) return;
    commEvidencePanel.hidden = false;
    if (commEvidenceTitle) {
      commEvidenceTitle.textContent = `Evidencia: ${item.name_es || item.scenario} (${item.scenario})`;
    }
    const kin = item.twin_fidelity?.kinematics_summary || {};
    const timing = item.twin_fidelity?.timing_summary || {};
    const pairs = [
      ["Precondiciones", JSON.stringify(item.initial_conditions || {})],
      ["Secuencia esperada", (item.expected_sequence || []).join(" → ")],
      ["Secuencia observada", (item.observed_sequence || []).join(" → ")],
      ["Colisiones / Límites", `${kin.collision_violations ?? 0} colisiones · ${kin.envelope_violations ?? 0} límites`],
      ["Envolvente física", `X=${kin.final_box_x_mm ?? 0} mm · Zmax=${kin.max_lift_mm ?? 0} mm · Paro seguro=${kin.final_safe_stopped ? "Sí" : "No"}`],
      ["Latencia / Pasos", `${timing.snapshots_verified ?? 0} muestras · Δmáx=${timing.max_step_delta_s ?? 0} s`],
      ["Huella SHA-256", item.deterministic_digest || "—"],
    ];
    clearAndAppend(
      commEvidenceMeta,
      pairs.map(([k, v]) => {
        const div = document.createElement("div");
        div.append(makeEl("dt", k), makeEl("dd", v));
        return div;
      })
    );
    clearAndAppend(
      commEvidenceCriteria,
      (item.criteria_results || []).map((c) => makeEl("li", `${c.passed ? "✓ APROBADO" : "✕ FALLIDO"} — ${c.name}`))
    );
  }

  function renderCommissioningRows(results) {
    if (!commBody) return;
    const rows = results.map((item) => {
      const tr = document.createElement("tr");
      tr.className = "vc-row-clickable";
      tr.tabIndex = 0;
      tr.addEventListener("click", () => showScenarioEvidence(item));
      tr.addEventListener("keydown", (ev) => {
        if (ev.key === "Enter" || ev.key === " ") {
          ev.preventDefault();
          showScenarioEvidence(item);
        }
      });
      const th = makeEl("th", item.name_es || item.scenario);
      th.scope = "row";
      const tdCat = makeEl("td", item.category || "—");
      const tdSrc = makeEl("td", item.execution_source || "simulated");
      const tdOut = makeEl("td", `${item.observed_outcome} (${item.packml_outcome || "—"})`);
      const tdDur = makeEl("td", `${Number(item.observed_seconds ?? 0).toFixed(2)} s`);
      const tdFid = makeEl(
        "td",
        item.twin_fidelity
          ? `${item.twin_fidelity.checks_run} checks · ${item.twin_fidelity.violations_count} err`
          : "—"
      );
      const tdHash = makeEl("td", item.deterministic_digest || "—");
      tdHash.className = "vc-mono";
      const tdPass = document.createElement("td");
      const badge = makeEl("span", item.passed ? "APROBADO" : "FALLIDO", "vc-badge");
      badge.dataset.state = item.passed ? "ok" : "fail";
      tdPass.append(badge);
      tr.append(th, tdCat, tdSrc, tdOut, tdDur, tdFid, tdHash, tdPass);
      return tr;
    });
    clearAndAppend(commBody, rows);
    if (results.length) showScenarioEvidence(results[0]);
  }

  async function loadCommissioningCatalog() {
    if (!commSelect) return;
    try {
      const [cat, sm, io] = await Promise.all([
        apiJson("/api/commissioning/scenarios"),
        apiJson("/api/state-model"),
        apiJson("/api/io/contract"),
      ]);
      commScenarios = cat.scenarios || [];
      clearAndAppend(
        commSelect,
        commScenarios.map((s) => new Option(`${s.name_es} (${s.id})`, s.id))
      );
      if (commStatus) {
        commStatus.textContent = `${commScenarios.length} escenarios reproducibles listos (modo simulado determinista).`;
      }
      renderPackML(sm.live);
      renderPackMLCatalog(sm);
      renderIoContract(io);
    } catch (err) {
      if (commStatus) commStatus.textContent = err.message;
    }
  }

  function renderPackMLCatalog(sm) {
    if (!packmlCatalogBody || !sm) return;
    const all = [...(sm.sequence_states || []), ...(sm.supervisory_and_terminal_states || [])];
    clearAndAppend(
      packmlCatalogBody,
      all.map((s) => {
        const tr = document.createElement("tr");
        const th = makeEl("th", s.sequence_step ? String(s.sequence_step) : "Term");
        th.scope = "row";
        const waitText = [s.waiting_for ? `Señal ${s.waiting_for}` : null, s.timeout_s ? `Timeout ${s.timeout_s}s` : null, s.dwell_s ? `Dwell ${s.dwell_s}s` : null].filter(Boolean).join(" · ") || "—";
        const nextText = (s.allowed_transitions || []).map((t) => `${t.to} (${t.trigger})`).join(", ") || "—";
        tr.append(th, makeEl("td", s.autopack_state), makeEl("td", `${s.packml_state} (#${s.packml_code})`), makeEl("td", waitText), makeEl("td", nextText));
        return tr;
      })
    );
  }

  function renderPackML(live) {
    if (!packmlSummary || !live) return;
    const allowedText = (live.allowed_transitions || []).map((t) => `${t.to} (${t.trigger})`).join(" · ") || "—";
    const lastRej = live.last_rejected_transition
      ? `${live.last_rejected_transition.requested_action}: ${live.last_rejected_transition.reason}`
      : "Ninguna transición rechazada";
    const items = [
      ["Estado AutoPack", `${live.autopack_state} (paso ${live.sequence?.step ?? 0}/${live.sequence?.total_steps ?? 16})`],
      ["Estado PackML", `${live.packml_state} (#${live.packml_code})`],
      ["Modo PackML", `${live.mode} (#${live.mode_code})`],
      ["Tiempo en estado", `${Number(live.time_in_state_s ?? 0).toFixed(2)} s`],
      ["Transiciones permitidas", allowedText],
      ["Última transición rechazada", lastRej],
      ["Alarmas activas", String((live.alarms || []).length)],
      ["Referencia normativa", live.standard || "ISA-TR88.00.02"],
    ];
    clearAndAppend(
      packmlSummary,
      items.map(([k, v]) => {
        const div = document.createElement("div");
        div.append(makeEl("dt", k), makeEl("dd", v));
        return div;
      })
    );
    if (packmlCmdMatrix && live.command_evaluation) {
      clearAndAppend(
        packmlCmdMatrix,
        Object.entries(live.command_evaluation).map(([cmd, ev]) =>
          makeEl("li", `${ev.allowed ? "✓ PERMITIDO" : "✕ RECHAZADO"} · ${cmd.toUpperCase()} — ${ev.reason}`)
        )
      );
    }
  }

  function renderIoContract(io) {
    if (!ioContractBody || !io) return;
    if (ioSafetyNote) ioSafetyNote.textContent = io.safety_boundary || "";
    const rows = (io.signals || []).map((sig) => {
      const tr = document.createElement("tr");
      const th = makeEl("th", sig.id);
      th.scope = "row";
      tr.append(
        th,
        makeEl("td", `${sig.direction.toUpperCase()} · ${sig.signal_type}`),
        makeEl("td", sig.esp32_gpio),
        makeEl("td", sig.plc_tag),
        makeEl("td", sig.opcua_node),
        makeEl("td", sig.fail_safe)
      );
      return tr;
    });
    clearAndAppend(ioContractBody, rows);
  }

  async function executeCommissioning(ids) {
    if (commRunAll) { commRunAll.disabled = true; commRunAll.setAttribute("aria-busy", "true"); }
    if (commRunSingle) commRunSingle.disabled = true;
    if (commStatus) commStatus.textContent = "Ejecutando verificación determinista de escenarios…";
    try {
      const report = await apiJson("/api/commissioning/run", ids ? { scenarios: ids } : {});
      lastCommissioningReport = report;
      if (commExportJson) commExportJson.disabled = false;
      renderCommissioningRows(report.results || []);
      if (commStatus) {
        commStatus.textContent =
          `${report.passed_count}/${report.total} aprobados · Origen: ${report.execution_source} · Huella determinista: ${report.deterministic_digest} · Pulsa cualquier fila para ver evidencia.`;
      }
    } catch (err) {
      if (commStatus) commStatus.textContent = err.message;
    } finally {
      if (commRunAll) { commRunAll.disabled = false; commRunAll.removeAttribute("aria-busy"); }
      if (commRunSingle) commRunSingle.disabled = false;
    }
  }

  commRunAll?.addEventListener("click", () => executeCommissioning(null));
  commRunSingle?.addEventListener("click", () => {
    if (commSelect?.value) executeCommissioning([commSelect.value]);
  });
  commExportJson?.addEventListener("click", () => {
    if (!lastCommissioningReport) return;
    const blob = new Blob([JSON.stringify(lastCommissioningReport, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `autopack-commissioning-${lastCommissioningReport.deterministic_digest || "report"}.json`;
    a.click();
    URL.revokeObjectURL(url);
  });

  ioPlcBtn?.addEventListener("click", async () => {
    ioPlcBtn.disabled = true;
    if (ioProbeStatus) ioProbeStatus.textContent = "Ejecutando secuencia de contrato PLC externo (simulada)…";
    try {
      const res = await apiJson("/api/io/simulate-plc", {});
      if (ioProbeStatus) {
        ioProbeStatus.textContent = `Prueba contrato PLC OK (${res.frame_count} tramas) → etapa final ${res.final_stage} (PackML: ${res.final_packml_state}) · Salidas físicas energizadas: No.`;
      }
    } catch (err) {
      if (ioProbeStatus) ioProbeStatus.textContent = err.message;
    } finally {
      ioPlcBtn.disabled = false;
    }
  });

  ioOpcuaBtn?.addEventListener("click", async () => {
    ioOpcuaBtn.disabled = true;
    if (ioProbeStatus) ioProbeStatus.textContent = "Sondeando espejo OPC UA local en 127.0.0.1:4840…";
    try {
      const res = await apiJson("/api/io/opcua-probe");
      if (ioProbeStatus) {
        ioProbeStatus.textContent = res.reachable
          ? `OPC UA verificado en vivo (${res.status}) · MachineState=${res.snapshot?.MachineState} · PackML=${res.snapshot?.PackMLState} · Fresh=${res.fresh}`
          : (res.detail || "Espejo OPC UA local no activo.");
      }
    } catch (err) {
      if (ioProbeStatus) ioProbeStatus.textContent = err.message;
    } finally {
      ioOpcuaBtn.disabled = false;
    }
  });

  ioPhysBtn?.addEventListener("click", async () => {
    ioPhysBtn.disabled = true;
    if (ioProbeStatus) ioProbeStatus.textContent = "Evaluando compuerta independiente de seguridad física…";
    try {
      const gate = await apiJson("/api/io/physical-check");
      if (ioProbeStatus) {
        ioProbeStatus.textContent = gate.allowed
          ? "Compuerta física autorizada (todas las validaciones independientes aprobadas)."
          : `Control físico BLOQUEADO (modo seguro simulado): ${(gate.reasons || ["No autorizado"]).join(" ")}`;
      }
    } catch (err) {
      if (ioProbeStatus) ioProbeStatus.textContent = err.message;
    } finally {
      ioPhysBtn.disabled = false;
    }
  });

  document.addEventListener("autopack:statechange", (ev) => {
    if (ev.detail?.packml) renderPackML(ev.detail.packml);
  });

  // ---- 2. VisionLineEdge 8-Step Contract Panel (Operations -> Inspection) ----
  const vlFixture = byId("vl-fixture");
  const vlPartId = byId("vl-part-id");
  const vlRunBtn = byId("vl-run-cycle");
  const vlStatus = byId("vl-status");
  const vlResultBox = byId("vl-result-box");
  const vlEvidenceImg = byId("vl-evidence-img");
  const vlMeta = byId("vl-meta");
  const vlSteps = byId("vl-steps");

  async function loadVisionLineStatus() {
    if (!vlFixture) return;
    try {
      const data = await apiJson("/api/visionline/contract");
      const fixtures = data.fixtures || [];
      if (fixtures.length && !vlFixture.options.length) {
        clearAndAppend(
          vlFixture,
          fixtures.map((f) => new Option(f.label_es || f.id, f.id))
        );
      }
      if (vlStatus && !vlStatus.dataset.ran) {
        vlStatus.textContent = data.configured_http_url
          ? `Contrato v${data.contract_version} · Simulador local activo (HTTP opcional: ${data.configured_http_url})`
          : `Contrato v${data.contract_version} · Modo simulado autónomo (sin cámara, PLC ni servidor externo obligatorio).`;
      }
    } catch (err) {
      if (vlStatus) vlStatus.textContent = err.message;
    }
  }

  vlRunBtn?.addEventListener("click", async () => {
    vlRunBtn.disabled = true;
    if (vlStatus) vlStatus.textContent = "Ejecutando ciclo completo AutoPack ↔ VisionLineEdge (8 pasos)…";
    try {
      const payload = {
        fixture: vlFixture?.value || "correct",
        part_id: vlPartId?.value?.trim() || undefined,
      };
      const res = await apiJson("/api/visionline/cycle", payload);
      if (vlStatus) {
        vlStatus.dataset.ran = "1";
        vlStatus.textContent =
          `Decisión VisionLine: ${res.visionline.decision} → Controlador: ${res.controller_outcome} (PackML: ${res.packml_outcome}) · ${res.visionline.inference_ms} ms`;
      }
      if (vlResultBox) vlResultBox.hidden = false;
      if (vlEvidenceImg && res.evidence_png_b64) {
        vlEvidenceImg.src = `data:image/png;base64,${res.evidence_png_b64}`;
        vlEvidenceImg.alt = `Evidencia VisionLineEdge para ${res.part_id}`;
      }
      if (vlMeta) {
        const pairs = [
          ["Part ID", res.part_id],
          ["Receta", res.recipe_id],
          ["Adaptador", res.adapter_mode],
          ["Decisión VisionLine", `${res.visionline.decision} (${res.visionline.reason})`],
          ["Estado controlador", `${res.controller_outcome} (${res.packml_outcome})`],
          ["Fidelidad gemelo", res.twin_fidelity_passed ? "Verificada (0 violaciones)" : "Con alertas"],
          ["SHA-256 evidencia", (res.visionline.image_sha256 || "").slice(0, 16) + "…"],
        ];
        clearAndAppend(
          vlMeta,
          pairs.map(([k, v]) => {
            const div = document.createElement("div");
            div.append(makeEl("dt", k), makeEl("dd", v));
            return div;
          })
        );
      }
      if (vlSteps) {
        clearAndAppend(
          vlSteps,
          (res.steps || []).map((s) => makeEl("li", `[${Number(s.at_seconds).toFixed(2)} s] ${s.detail}`))
        );
      }
    } catch (err) {
      if (vlStatus) vlStatus.textContent = err.message;
    } finally {
      vlRunBtn.disabled = false;
    }
  });

  // ---- 3. Real OEE with Period / Batch / Shift Filters ----
  const oeePeriod = byId("oee-filter-period");
  const oeeBatch = byId("oee-filter-batch");
  const oeeShift = byId("oee-filter-shift");
  const oeeRefresh = byId("oee-refresh");
  const oeeStatus = byId("oee-panel-status");
  const oeeCards = byId("oee-kpi-cards");
  const oeeExportCsv = byId("oee-export-csv");
  const oeeFormulasList = byId("oee-formulas-list");
  const oeeContextForm = byId("oee-context-form");
  const oeeCtxBatch = byId("oee-ctx-batch");
  const oeeCtxShift = byId("oee-ctx-shift");
  const oeeCtxStatus = byId("oee-ctx-status");

  function fmtPct(v) {
    return v === null || v === undefined ? "Sin datos" : `${Number(v).toFixed(1)}%`;
  }

  async function loadOeePanel() {
    if (!oeeCards) return;
    const params = new URLSearchParams();
    if (oeePeriod?.value) params.set("period", oeePeriod.value);
    if (oeeBatch?.value && oeeBatch.value !== "all") params.set("batch", oeeBatch.value);
    if (oeeShift?.value && oeeShift.value !== "all") params.set("shift", oeeShift.value);
    if (oeeExportCsv) oeeExportCsv.href = `/api/oee/export?${params.toString()}`;
    try {
      const data = await apiJson(`/api/oee?${params.toString()}`);
      if (oeeBatch) {
        const current = oeeBatch.value || "all";
        const opts = [new Option("Todos los lotes", "all")].concat(
          (data.available_batches || []).map((b) => new Option(b, b))
        );
        clearAndAppend(oeeBatch, opts);
        if ([...oeeBatch.options].some((o) => o.value === current)) oeeBatch.value = current;
      }
      if (oeeCtxBatch && !oeeCtxBatch.value && data.active_context?.batch_id) {
        oeeCtxBatch.value = data.active_context.batch_id;
      }
      if (oeeCtxShift && data.active_context?.shift) {
        oeeCtxShift.value = data.active_context.shift;
      }
      const p = data.production || {};
      const ct = data.cycle_time || {};
      const st = data.stops || {};
      const kpis = [
        ["OEE real (simulador)", fmtPct(data.overall_pct)],
        ["Disponibilidad", fmtPct(data.availability_pct)],
        ["Rendimiento", fmtPct(data.performance_pct)],
        ["Calidad", fmtPct(data.quality_pct)],
        ["Producción buena / total", `${p.good ?? 0} / ${p.total_cycles ?? 0}`],
        ["Rechazos / Revisión", `${p.rejected ?? 0} / ${p.review ?? 0}`],
        ["Tiempo de ciclo medio", ct.mean_seconds != null ? `${ct.mean_seconds} s (ideal ${ct.ideal_seconds} s)` : `Sin datos (ideal ${ct.ideal_seconds} s)`],
        ["Paros / tiempo muerto", `${st.count ?? 0} paros (${st.downtime_seconds ?? 0} s)`],
      ];
      clearAndAppend(
        oeeCards,
        kpis.map(([k, v]) => {
          const div = document.createElement("div");
          div.append(makeEl("dt", k), makeEl("dd", v));
          return div;
        })
      );
      if (oeeStatus) {
        oeeStatus.textContent = `${data.note || ""} · Origen: ${data.data_origin}`;
      }
      if (oeeFormulasList && data.formulas) {
        clearAndAppend(
          oeeFormulasList,
          Object.values(data.formulas).map((line) => makeEl("li", line))
        );
      }
    } catch (err) {
      if (oeeStatus) oeeStatus.textContent = err.message;
    }
  }

  oeePeriod?.addEventListener("change", loadOeePanel);
  oeeBatch?.addEventListener("change", loadOeePanel);
  oeeShift?.addEventListener("change", loadOeePanel);
  oeeRefresh?.addEventListener("click", loadOeePanel);

  oeeContextForm?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (oeeCtxStatus) oeeCtxStatus.textContent = "Actualizando lote y turno activos…";
    try {
      const res = await apiJson("/api/oee/context", {
        batch_id: oeeCtxBatch?.value?.trim(),
        shift: oeeCtxShift?.value,
      });
      if (oeeCtxStatus) oeeCtxStatus.textContent = `Contexto activo: ${res.batch_id} · Turno ${res.shift}.`;
      loadOeePanel();
    } catch (err) {
      if (oeeCtxStatus) oeeCtxStatus.textContent = err.message;
    }
  });

  // ---- 4. Maintenance & Component Diagnostics ----
  const maintIndicators = byId("maint-indicators");
  const maintComponents = byId("maint-components-body");
  const maintCauses = byId("maint-stop-causes");
  const maintRecurring = byId("maint-recurring-alarms");
  const maintRunbooks = byId("maint-runbooks");
  const maintInterventions = byId("maint-interventions-list");
  const maintTrends = byId("maint-trends");
  const maintFaultHistory = byId("maint-fault-history-body");
  const maintModeBadge = byId("maint-mode-badge");
  const maintModeBtn = byId("maint-mode-toggle");
  const maintForm = byId("maint-intervention-form");
  const maintStatus = byId("maint-status");

  let currentMaintActive = false;

  async function loadMaintenancePanel() {
    if (!maintIndicators) return;
    try {
      const data = await apiJson("/api/maintenance/overview");
      const mode = data.maintenance_mode || { active: false };
      currentMaintActive = Boolean(mode.active);
      if (maintModeBadge) {
        maintModeBadge.textContent = currentMaintActive ? "Modo MAINTENANCE activo" : "Modo operacional normal";
        maintModeBadge.dataset.state = currentMaintActive ? "checking" : "connected";
      }
      if (maintModeBtn) {
        maintModeBtn.textContent = currentMaintActive ? "Salir de modo MAINTENANCE" : "Activar modo MAINTENANCE";
      }

      const ind = data.indicators || {};
      const pred = ind.predictive_maintenance || {};
      const indItems = [
        ["Ciclos observados", String(ind.total_cycles_observed ?? 0)],
        ["Fallos registrados", String(ind.total_faults_observed ?? 0)],
        ["Intervenciones", String(ind.total_interventions ?? 0)],
        ["MTBF observado (simulado)", ind.mtbf_simulated_seconds != null ? `${ind.mtbf_simulated_seconds} s` : "Datos insuficientes"],
        ["MTTR observado", ind.mttr_seconds != null ? `${ind.mttr_seconds} s` : "Datos insuficientes"],
        ["Mantenimiento predictivo / RUL", pred.message || "Sin datos suficientes; no se inventa RUL."],
      ];
      clearAndAppend(
        maintIndicators,
        indItems.map(([k, v]) => {
          const div = document.createElement("div");
          div.append(makeEl("dt", k), makeEl("dd", v));
          return div;
        })
      );

      if (maintComponents) {
        const compSel = byId("maint-comp");
        if (compSel && !compSel.options.length) {
          clearAndAppend(
            compSel,
            (data.by_component || []).map((c) => new Option(`${c.id} — ${c.name_es}`, c.id))
          );
        }
        clearAndAppend(
          maintComponents,
          (data.by_component || []).map((c) => {
            const tr = document.createElement("tr");
            const th = makeEl("th", `${c.id} · ${c.name_es}`);
            th.scope = "row";
            const badge = makeEl("span", c.status, "vc-badge");
            badge.dataset.state = c.status === "nominal" ? "ok" : (c.status === "attention" ? "warn" : "fail");
            const tdStatus = document.createElement("td");
            tdStatus.append(badge);
            tr.append(
              th,
              makeEl("td", c.group),
              makeEl("td", String(c.fault_count)),
              makeEl("td", String(c.intervention_count)),
              makeEl("td", `${c.downtime_seconds} s`),
              tdStatus
            );
            return tr;
          })
        );
      }

      if (maintCauses) {
        const causes = data.stop_causes || [];
        clearAndAppend(
          maintCauses,
          causes.length
            ? causes.map((c) => makeEl("li", `${c.code} (${c.component}): ${c.count} eventos (${c.share_pct}%)`))
            : [makeEl("li", "Sin causas de paro registradas todavía.")]
        );
      }
      if (maintRecurring) {
        const rec = data.recurring_alarms || [];
        clearAndAppend(
          maintRecurring,
          rec.length
            ? rec.map((r) => makeEl("li", `${r.component} · ${r.code}: ${r.count} ocurrencias`))
            : [makeEl("li", "Sin alarmas recurrentes (>= 2 ocurrencias).")]
        );
      }
      if (maintRunbooks) {
        clearAndAppend(
          maintRunbooks,
          (data.recovery_runbooks || []).map((rb) => {
            const det = document.createElement("details");
            det.className = "vc-runbook";
            det.append(makeEl("summary", `${rb.code} — ${rb.title_es}`));
            const ol = document.createElement("ol");
            for (const step of rb.steps || []) ol.append(makeEl("li", step));
            det.append(ol);
            return det;
          })
        );
      }
      if (maintInterventions) {
        const list = data.interventions || [];
        clearAndAppend(
          maintInterventions,
          list.length
            ? list.map((inv) =>
                makeEl(
                  "li",
                  `${new Date(inv.recorded_at).toLocaleString()} · ${inv.component} (${inv.intervention_type}, ${inv.duration_minutes} min) — ${inv.technician}: ${inv.notes}`
                )
              )
            : [makeEl("li", "Sin intervenciones de mantenimiento registradas.")]
        );
      }
      if (maintTrends) {
        const trends = data.trends || [];
        clearAndAppend(
          maintTrends,
          trends.length
            ? trends.map((t) => makeEl("li", `${t.date}: ${t.faults} fallo(s)`))
            : [makeEl("li", "Sin tendencia diaria registrada todavía.")]
        );
      }
      if (maintFaultHistory) {
        const history = data.fault_history || [];
        clearAndAppend(
          maintFaultHistory,
          history.length
            ? history.slice(0, 30).map((f) => {
                const tr = document.createElement("tr");
                const th = makeEl("th", (f.at || "—").slice(0, 19).replace("T", " "));
                th.scope = "row";
                tr.append(
                  th,
                  makeEl("td", f.source || "—"),
                  makeEl("td", f.component || "—"),
                  makeEl("td", f.code || "—"),
                  makeEl("td", f.stage || "—"),
                  makeEl("td", `${Number(f.downtime_seconds ?? 0).toFixed(2)} s`)
                );
                return tr;
              })
            : [(() => {
                const tr = document.createElement("tr");
                const th = makeEl("th", "Sin fallas registradas todavía.");
                th.scope = "row";
                th.colSpan = 6;
                tr.append(th);
                return tr;
              })()]
        );
      }
    } catch (err) {
      if (maintStatus) maintStatus.textContent = err.message;
    }
  }

  maintModeBtn?.addEventListener("click", async () => {
    maintModeBtn.disabled = true;
    try {
      await apiJson("/api/maintenance/mode", {
        active: !currentMaintActive,
        technician: byId("maint-tech")?.value?.trim() || "operator",
        reason: byId("maint-notes")?.value?.trim() || "Cambio de modo desde HMI",
      });
      if (maintStatus) maintStatus.textContent = "Modo de mantenimiento actualizado.";
      await loadMaintenancePanel();
    } catch (err) {
      if (maintStatus) maintStatus.textContent = err.message;
    } finally {
      maintModeBtn.disabled = false;
    }
  });

  maintForm?.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    if (maintStatus) maintStatus.textContent = "Guardando intervención…";
    try {
      await apiJson("/api/maintenance/interventions", {
        technician: byId("maint-tech")?.value?.trim() || "",
        component: byId("maint-comp")?.value || "MB",
        intervention_type: byId("maint-type")?.value || "inspection",
        duration_minutes: Number(byId("maint-duration")?.value || 0),
        notes: byId("maint-notes")?.value?.trim() || "",
      });
      if (byId("maint-notes")) byId("maint-notes").value = "";
      if (maintStatus) maintStatus.textContent = "Intervención registrada correctamente.";
      await loadMaintenancePanel();
    } catch (err) {
      if (maintStatus) maintStatus.textContent = err.message;
    }
  });

  // ---- 5. Remote Activity Audit Log (Settings -> Remote) ----
  const remoteAuditList = byId("settings-remote-audit");
  const remoteAuditRefresh = byId("settings-remote-refresh");

  async function loadRemoteActivity() {
    if (!remoteAuditList) return;
    try {
      const data = await apiJson("/api/remote/activity");
      const events = data.events || [];
      clearAndAppend(
        remoteAuditList,
        events.length
          ? events.slice(0, 25).map((e) =>
              makeEl("li", `${new Date(e.at).toLocaleString()} · [${e.event}] ${e.method} ${e.path} (${e.status}) · ${e.client_ip} — ${e.detail}`)
            )
          : [makeEl("li", "Sin actividad remota registrada en esta sesión.")]
      );
    } catch {
      clearAndAppend(remoteAuditList, [makeEl("li", "El registro de auditoría solo es visible desde la estación local.")]);
    }
  }
  remoteAuditRefresh?.addEventListener("click", loadRemoteActivity);

  // Lazy-load panels when their subviews/tabs become active.
  document.addEventListener("autopack:subviewchange", (ev) => {
    const target = ev.detail?.target;
    if (target === "diagnostics-view-commissioning") loadCommissioningCatalog();
    else if (target === "diagnostics-view-oee") loadOeePanel();
    else if (target === "diagnostics-view-maintenance") loadMaintenancePanel();
    else if (target === "operations-view-inspection") loadVisionLineStatus();
    else if (target === "settings-view-remote") loadRemoteActivity();
  });

  byId("pestana-operaciones")?.addEventListener("click", loadVisionLineStatus);
  byId("pestana-configuracion")?.addEventListener("click", loadRemoteActivity);
  byId("diagnostics-tab")?.addEventListener("click", () => {
    loadCommissioningCatalog();
    loadOeePanel();
    loadMaintenancePanel();
  });

  // Initial load for visible inspection view if opened directly via ?vista=operaciones.
  loadVisionLineStatus();
})();
