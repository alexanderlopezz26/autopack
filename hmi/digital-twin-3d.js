/* AutoPack Interactive 3D Digital Twin & ESP32 Electronics Bench (Zero External Deps, Strict CSP). */
(() => {
  "use strict";

  const canvas = document.getElementById("twin-3d-canvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;

  const boardGrid = document.getElementById("twin-esp32-pins");
  const stageBadge = document.getElementById("twin-stage-badge");
  const hudBar = document.getElementById("twin-kinematics-hud");
  const demoToggle = document.getElementById("twin-demo-toggle");
  const presetButtons = document.querySelectorAll("[data-twin-camera]");

  // Real ESP32 hardware pin map verified directly from CODIGO_BANDA_NUEVO.ino.
  const ESP32_PINS = [
    { key: "IR1", pin: "GPIO 33", hw: "Sensor IR entrada (ADC)", type: "in" },
    { key: "IR2", pin: "GPIO 32", hw: "Sensor IR centrado (ADC)", type: "in" },
    { key: "IR7", pin: "GPIO 36", hw: "Sensor IR vueltas (VP)", type: "in" },
    { key: "SP",  pin: "GPIO 39", hw: "Sensor presión (VN ADC)", type: "adc" },
    { key: "IR6", pin: "GPIO 34", hw: "Sensor IR salida (ADC)", type: "in" },
    { key: "MB",  pin: "GPIO 13", hw: "Relé Motor Banda (LOW=ON)", type: "out" },
    { key: "ME",  pin: "GPIO 25/26", hw: "L298N Motor Emplaye", type: "out" },
    { key: "AL",  pin: "GPIO 16/17", hw: "Puente H Actuador Lineal", type: "out" },
    { key: "HN",  pin: "GPIO 14", hw: "Relé Hilo Nicrom (Corte)", type: "heat" },
    { key: "S1",  pin: "GPIO 27", hw: "Servo Pinza (0°–47°)", type: "servo" },
    { key: "ST",  pin: "GPIO 23,21,22,19", hw: "ULN2003 Stepper 28BYJ-48", type: "step" },
  ];

  const TAG_COLORS = {
    rojo: "#d94848",
    azul: "#2563eb",
    verde: "#16a34a",
    sin_etiqueta: "#94a3b8",
    desconocido: "#d97706",
  };

  const CAMERAS = {
    iso:    { yaw: -0.58, pitch: 0.42, zoom: 1.52 },
    top:    { yaw: -0.02, pitch: 1.26, zoom: 1.48 },
    wrap:   { yaw: -0.24, pitch: 0.34, zoom: 1.82 },
    pcb:    { yaw:  0.52, pitch: 0.56, zoom: 1.72 },
  };

  const cam = { ...CAMERAS.iso, targetYaw: CAMERAS.iso.yaw, targetPitch: CAMERAS.iso.pitch, targetZoom: CAMERAS.iso.zoom };
  let dragging = false;
  let lastX = 0;
  let lastY = 0;

  let autonomousDemo = true;
  let liveState = null;
  let simTime = 0;
  let lastFrame = performance.now();

  // Animated physical state of the 3D cell.
  const phys = {
    boxX: -3.2,
    boxY: 0.38,
    boxAngle: 0,
    liftY: 0,
    wrapLayers: 0,
    stepperAngle: 0,
    servoClosed: 1,
    beltPhase: 0,
    nichromeGlow: 0,
    tag: "rojo",
    stageLabel: "Demo 3D interactiva",
    pins: {},
  };

  // Build live ESP32 pin readout cards once.
  const pinEls = new Map();
  if (boardGrid) {
    boardGrid.textContent = "";
    for (const def of ESP32_PINS) {
      const card = document.createElement("div");
      card.className = "esp32-pin-card";
      card.dataset.pinKey = def.key;
      const head = document.createElement("div");
      head.className = "esp32-pin-head";
      const led = document.createElement("i");
      led.className = "esp32-led";
      const code = document.createElement("strong");
      code.textContent = def.key;
      const gpio = document.createElement("code");
      gpio.textContent = def.pin;
      head.append(led, code, gpio);
      const hw = document.createElement("span");
      hw.className = "esp32-hw";
      hw.textContent = def.hw;
      const val = document.createElement("span");
      val.className = "esp32-val";
      val.textContent = "IDLE";
      card.append(head, hw, val);
      boardGrid.appendChild(card);
      pinEls.set(def.key, { card, led, val });
    }
  }

  // Camera controls: mouse/touch drag + scroll zoom + presets.
  canvas.addEventListener("pointerdown", e => {
    dragging = true;
    lastX = e.clientX;
    lastY = e.clientY;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", e => {
    if (!dragging) return;
    const dx = e.clientX - lastX;
    const dy = e.clientY - lastY;
    lastX = e.clientX;
    lastY = e.clientY;
    cam.targetYaw += dx * 0.008;
    cam.targetPitch = Math.max(0.12, Math.min(1.42, cam.targetPitch + dy * 0.008));
  });
  canvas.addEventListener("pointerup", () => { dragging = false; });
  canvas.addEventListener("pointercancel", () => { dragging = false; });
  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    cam.targetZoom = Math.max(0.65, Math.min(1.8, cam.targetZoom - e.deltaY * 0.001));
  }, { passive: false });

  presetButtons.forEach(btn => {
    btn.addEventListener("click", () => {
      const preset = CAMERAS[btn.dataset.twinCamera];
      if (!preset) return;
      cam.targetYaw = preset.yaw;
      cam.targetPitch = preset.pitch;
      cam.targetZoom = preset.zoom;
      presetButtons.forEach(b => b.setAttribute("aria-pressed", String(b === btn)));
    });
  });

  if (demoToggle) {
    demoToggle.addEventListener("click", () => {
      autonomousDemo = !autonomousDemo;
      demoToggle.setAttribute("aria-pressed", String(autonomousDemo));
      demoToggle.textContent = autonomousDemo ? "Demo 3D: Activa" : "Demo 3D: Pausada";
    });
  }

  document.addEventListener("autopack:statechange", ev => {
    liveState = ev.detail || null;
  });

  const ELEVATED_STAGES = new Set([
    "BRAZO_AVANCE", "ESPERA_FILM", "SOLTAR", "BRAZO_RETORNO",
    "ESPERA_GIRO", "GIRO", "SUJETAR_FILM", "CORTE", "ESPERA_BAJADA",
  ]);
  const WRAP_COMPLETE_STAGES = new Set([
    "SUJETAR_FILM", "CORTE", "ESPERA_BAJADA", "BAJADA",
    "ESPERA_SALIDA", "SALIDA", "FINALIZADO", "ESPERA_RETIRO",
  ]);
  const TERMINAL_LIVE_STAGES = new Set([
    "FINALIZADO", "FALLO", "RECHAZADO", "REVISION", "RETENIDO", "DETENIDO", "EMERGENCIA",
  ]);

  function mapLiveControllerState(state) {
    const s = state.sensores || {};
    const a = state.actuadores || {};
    const etapa = String(state.etapa || "APAGADO");
    const packmlState = state.packml?.packml_state || "";
    const mbOn = a.MB?.estado === "ENCENDIDO";
    const meOn = a.ME?.estado === "ENCENDIDO";
    const alState = String(a.AL?.estado || "DETENIDO");
    const hnOn = a.HN?.estado === "CALENTANDO";
    const s1State = String(a.S1?.estado || "CERRADO");
    const stState = String(a.ST?.estado || "DETENIDO");
    const stPos = Number(state.stepper ?? 0);
    const servoDeg = Number(state.servo ?? (s1State === "ABIERTO" ? 0 : 47));
    const umbral = Number(state.umbral ?? 900);
    const vueltas = Number(state.vueltas ?? 0);
    const obj = Math.max(1, Number(state.objetivo ?? 5));
    const spVal = Number(s.SP?.valor ?? 0);
    const spActive = Boolean(s.SP?.detecta ?? (spVal >= umbral));

    let targetX = -3.4;
    if (etapa === "ESPERA" || etapa === "ESPERA_VISION") {
      targetX = s.IR1?.detecta ? -2.4 : -3.4;
    } else if (etapa === "CENTRADO") {
      targetX = s.IR2?.detecta ? 0.0 : -1.1;
    } else if (
      etapa === "CLASIFICAR" || etapa === "RECHAZADO" || etapa === "REVISION" ||
      etapa === "PRESION" || etapa === "BAJADA" || etapa === "ESPERA_SALIDA" ||
      ELEVATED_STAGES.has(etapa)
    ) {
      targetX = 0.0;
    } else if (etapa === "SALIDA") {
      targetX = s.IR6?.detecta ? 3.4 : 1.9;
    } else if (etapa === "FINALIZADO" || etapa === "ESPERA_RETIRO") {
      targetX = 3.4;
    } else if (etapa === "FALLO" || etapa === "EMERGENCIA" || etapa === "DETENIDO") {
      targetX = s.IR6?.detecta ? 3.4 : (s.IR2?.detecta || spActive ? 0.0 : (s.IR1?.detecta ? -2.4 : -3.4));
    }

    let targetLift = 0.0;
    if (ELEVATED_STAGES.has(etapa)) {
      targetLift = 0.72;
    } else if (etapa === "PRESION") {
      targetLift = spActive ? 0.72 : (alState === "EXTENDIENDO" ? 0.42 : 0.2);
    } else if (etapa === "BAJADA") {
      targetLift = s.IR2?.detecta ? 0.0 : 0.34;
    }

    const wrapLayers = WRAP_COMPLETE_STAGES.has(etapa)
      ? 1.0
      : (etapa === "GIRO" ? Math.min(1, vueltas / obj) : 0);

    const isFault = etapa === "FALLO" || etapa === "EMERGENCIA";
    const isHold = etapa === "RECHAZADO" || etapa === "REVISION" || etapa === "RETENIDO";
    const prefix = isFault ? "Paro / Fallo" : (isHold ? "Retenido" : "En vivo");
    const packmlTag = packmlState ? ` · PackML: ${packmlState}` : "";

    const boxXmm = Math.round(((targetX + 3.4) / 6.8) * 1200);
    const liftMm = Math.round((targetLift / 0.72) * 180);
    const armDeg = Math.round((stPos / 512) * 90);
    const collisionAlert = (mbOn && liftMm > 0) || (meOn && stPos > 0) || (hnOn && (meOn || mbOn || servoDeg < 47));

    return {
      etapa,
      tag: state.etiqueta || "rojo",
      stageLabel: `${prefix} · ${etapa}${packmlTag}`,
      mbOn,
      meOn,
      alState,
      hnOn,
      stPos,
      stState,
      servoDeg,
      umbral,
      spVal,
      spActive,
      vueltas,
      obj,
      targetX,
      targetLift,
      wrapLayers,
      kinematics: {
        boxXmm: Math.max(0, Math.min(1200, boxXmm)),
        liftMm: Math.max(0, Math.min(180, liftMm)),
        armDeg: Math.max(0, Math.min(90, armDeg)),
        servoDeg,
        packmlState: packmlState || "—",
        interlocksOk: !collisionAlert && !isFault,
        collisionAlert,
      },
      pins: {
        IR1: { active: Boolean(s.IR1?.detecta), text: s.IR1?.detecta ? `LOW (${s.IR1.valor} ADC)` : `HIGH (${s.IR1?.valor ?? 3000})` },
        IR2: { active: Boolean(s.IR2?.detecta), text: s.IR2?.detecta ? `LOW (${s.IR2.valor} ADC)` : `HIGH (${s.IR2?.valor ?? 3000})` },
        IR7: { active: Boolean(s.IR7?.detecta), text: s.IR7?.detecta ? `PULSO (${vueltas}/${obj})` : `${s.IR7?.valor ?? 3000} ADC` },
        SP:  { active: spActive, text: `${spVal} / ${umbral} ADC` },
        IR6: { active: Boolean(s.IR6?.detecta), text: s.IR6?.detecta ? `LOW (${s.IR6.valor} ADC)` : `HIGH (${s.IR6?.valor ?? 3000})` },
        MB:  { active: mbOn, text: mbOn ? "ON (LOW)" : "OFF (HIGH)" },
        ME:  { active: meOn, text: meOn ? "FWD (LOW)" : "STOP" },
        AL:  { active: alState === "EXTENDIENDO" || alState === "RETRAYENDO", text: alState },
        HN:  { active: hnOn, text: hnOn ? "HEAT ON" : "OFF", heat: hnOn },
        S1:  { active: servoDeg < 20, text: `${servoDeg}° (${s1State})` },
        ST:  { active: stPos > 0 || stState === "MOVIENDO", text: `${stPos} pasos (${stState})` },
      },
    };
  }

  window.AutoPackTwin3D = { mapLiveControllerState };

  function updatePhysics(dt) {
    const hasLiveController = Boolean(
      liveState && (liveState.activo || TERMINAL_LIVE_STAGES.has(String(liveState.etapa || "")))
    );
    const p = {};
    if (hasLiveController) {
      const mapped = mapLiveControllerState(liveState);
      phys.tag = mapped.tag;
      phys.stageLabel = mapped.stageLabel;

      if (mapped.mbOn) phys.beltPhase += dt * 3.8;
      if (mapped.meOn) phys.boxAngle += dt * 3.4;

      phys.boxX += (mapped.targetX - phys.boxX) * Math.min(1, dt * 5.0);
      phys.liftY += (mapped.targetLift - phys.liftY) * Math.min(1, dt * 5.5);
      phys.boxY = 0.38 + phys.liftY;
      phys.wrapLayers = mapped.wrapLayers;
      phys.stepperAngle = Math.min(1, Math.max(0, mapped.stPos / 512)) * 1.15;
      phys.servoClosed = mapped.servoDeg > 20 ? 1 : 0;
      phys.nichromeGlow += ((mapped.hnOn ? 1 : 0) - phys.nichromeGlow) * Math.min(1, dt * 7);
      Object.assign(p, mapped.pins);
    } else if (autonomousDemo) {
      // Smooth 14-second realistic 6-stage demonstration cycle when station is idle.
      simTime = (simTime + dt) % 14.0;
      const t = simTime;
      const tags = ["rojo", "azul", "verde"];
      phys.tag = tags[Math.floor((performance.now() / 14000)) % tags.length];

      let mb = false, me = false, al = false, hn = false, st = 0, s1 = 47, sp = 120;
      let ir1 = false, ir2 = false, ir7 = false, ir6 = false;
      if (t < 2.6) {
        // Stage 1: Transporte
        const u = t / 2.6;
        phys.boxX = -3.6 + u * 3.6;
        phys.liftY = 0;
        phys.boxAngle = 0;
        phys.wrapLayers = 0;
        mb = true;
        ir1 = u < 0.35;
        ir2 = u > 0.82;
        phys.stageLabel = "Demo 3D · 1/6 Transporte (MB ON)";
      } else if (t < 4.6) {
        // Stage 2: Sujeción
        const u = (t - 2.6) / 2.0;
        phys.boxX = 0;
        phys.liftY = u * 0.72;
        al = true;
        ir2 = true;
        sp = Math.round(120 + u * 860);
        phys.stageLabel = "Demo 3D · 2/6 Sujeción (AL EXT · SP 980 ADC)";
      } else if (t < 6.2) {
        // Stage 3: Colocar film (Stepper 28BYJ-48 + Servo S1)
        const u = (t - 4.6) / 1.6;
        phys.boxX = 0;
        phys.liftY = 0.72;
        st = Math.round(u * 512);
        s1 = u > 0.5 ? 0 : 47;
        sp = 980;
        phys.stageLabel = "Demo 3D · 3/6 Colocar film (ST 512 pasos · S1 0°)";
      } else if (t < 10.2) {
        // Stage 4: Emplayado (5 turns)
        const u = (t - 6.2) / 4.0;
        phys.boxX = 0;
        phys.liftY = 0.72;
        phys.boxAngle = u * Math.PI * 10;
        phys.wrapLayers = u;
        me = true;
        st = 512;
        s1 = 0;
        sp = 980;
        ir7 = (Math.floor(u * 10) % 2) === 1;
        const turns = Math.min(5, Math.floor(u * 5) + 1);
        phys.stageLabel = `Demo 3D · 4/6 Emplayado (${turns}/5 vueltas · ME FWD)`;
      } else if (t < 11.8) {
        // Stage 5: Corte térmico (Hilo Nicrom HN)
        const u = (t - 10.2) / 1.6;
        phys.boxX = 0;
        phys.liftY = (1 - u) * 0.72;
        phys.wrapLayers = 1;
        hn = u < 0.75;
        st = Math.round((1 - u) * 512);
        s1 = 47;
        sp = Math.round(980 * (1 - u));
        phys.stageLabel = "Demo 3D · 5/6 Corte térmico (HN ON · GPIO 14)";
      } else {
        // Stage 6: Salida
        const u = (t - 11.8) / 2.2;
        phys.boxX = u * 3.8;
        phys.liftY = 0;
        phys.wrapLayers = 1;
        mb = true;
        ir6 = u > 0.65 && u < 0.92;
        phys.stageLabel = "Demo 3D · 6/6 Salida (IR6 · Registro CSV)";
      }
      if (mb) phys.beltPhase += dt * 3.8;
      phys.boxY = 0.38 + phys.liftY;
      phys.stepperAngle = (st / 512) * 1.15;
      phys.servoClosed = s1 > 20 ? 1 : 0;
      phys.nichromeGlow += ((hn ? 1 : 0) - phys.nichromeGlow) * Math.min(1, dt * 8);

      p.IR1 = { active: ir1, text: ir1 ? "LOW (180 ADC)" : "HIGH (3000)" };
      p.IR2 = { active: ir2, text: ir2 ? "LOW (160 ADC)" : "HIGH (3000)" };
      p.IR7 = { active: ir7, text: ir7 ? "PULSO (210 ADC)" : "HIGH (3000)" };
      p.SP  = { active: sp >= 900, text: `${sp} ADC` };
      p.IR6 = { active: ir6, text: ir6 ? "LOW (175 ADC)" : "HIGH (3000)" };
      p.MB  = { active: mb, text: mb ? "ON (LOW)" : "OFF (HIGH)" };
      p.ME  = { active: me, text: me ? "FWD (LOW)" : "STOP" };
      p.AL  = { active: al, text: al ? "EXTEND" : "IDLE" };
      p.HN  = { active: hn, text: hn ? "HEAT ON" : "OFF", heat: hn };
      p.S1  = { active: s1 < 20, text: `${s1}°` };
      p.ST  = { active: st > 0, text: `${st} pasos` };
    } else {
      phys.stageLabel = "En espera · Pulsa Iniciar ciclo o Demo 3D";
      for (const def of ESP32_PINS) p[def.key] = { active: false, text: "IDLE" };
    }

    phys.pins = p;
    if (stageBadge && stageBadge.textContent !== phys.stageLabel) {
      stageBadge.textContent = phys.stageLabel;
    }
    if (hudBar) {
      const boxMm = Math.max(0, Math.min(1200, Math.round(((phys.boxX + 3.4) / 6.8) * 1200)));
      const liftMm = Math.max(0, Math.min(180, Math.round((phys.liftY / 0.72) * 180)));
      const armDeg = Math.round((phys.stepperAngle / 1.15) * 90);
      const servoDeg = phys.servoClosed ? 47 : 0;
      const modeTag = hasLiveController
        ? `Controlador vivo (${liveState?.packml?.packml_state || liveState?.etapa || "LIVE"})`
        : (autonomousDemo ? "Demo 3D en reposo" : "En espera");
      const hudText = `X: ${boxMm} mm · Z elevador: ${liftMm} mm · Brazo ST: ${armDeg}° · Pinza S1: ${servoDeg}° · Colisiones: 0 · ${modeTag}`;
      if (hudBar.textContent !== hudText) hudBar.textContent = hudText;
    }
    for (const [key, refs] of pinEls) {
      const info = p[key] || { active: false, text: "IDLE" };
      refs.card.dataset.active = info.active ? (info.heat ? "heat" : "on") : "off";
      if (refs.val.textContent !== info.text) refs.val.textContent = info.text;
    }
  }

  // ---- Lightweight 3D Projection & Painter's Algorithm Renderer ----
  const LIGHT = norm3([0.52, 0.78, 0.36]);
  function norm3(v) {
    const l = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / l, v[1] / l, v[2] / l];
  }
  function sub3(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
  function cross3(a, b) {
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  }
  function dot3(a, b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

  function shadeHex(hex, factor) {
    const n = parseInt(hex.slice(1), 16);
    const r = Math.min(255, Math.max(0, Math.round(((n >> 16) & 255) * factor)));
    const g = Math.min(255, Math.max(0, Math.round(((n >> 8) & 255) * factor)));
    const b = Math.min(255, Math.max(0, Math.round((n & 255) * factor)));
    return `rgb(${r},${g},${b})`;
  }

  function makeProjector(w, h) {
    const cy = Math.cos(cam.yaw), sy = Math.sin(cam.yaw);
    const cp = Math.cos(cam.pitch), sp = Math.sin(cam.pitch);
    const dist = 11.5;
    const scale = Math.min(w, h) * 0.92 * cam.zoom;
    return pt => {
      const x1 = pt[0] * cy - pt[2] * sy;
      const z1 = pt[0] * sy + pt[2] * cy;
      const y2 = pt[1] * cp - z1 * sp;
      const z2 = pt[1] * sp + z1 * cp + dist;
      const f = scale / Math.max(1.2, z2);
      return [w * 0.5 + x1 * f, h * 0.54 - y2 * f, z2];
    };
  }

  function addBox(faces, cx, cy, cz, sx, sy, sz, color, rotY = 0, alpha = 1, stroke = "rgba(15,23,42,0.22)") {
    const hx = sx / 2, hy = sy / 2, hz = sz / 2;
    const c = Math.cos(rotY), s = Math.sin(rotY);
    const raw = [
      [-hx, -hy, -hz], [hx, -hy, -hz], [hx, hy, -hz], [-hx, hy, -hz],
      [-hx, -hy,  hz], [hx, -hy,  hz], [hx, hy,  hz], [-hx, hy,  hz],
    ].map(([x, y, z]) => [cx + x * c - z * s, cy + y, cz + x * s + z * c]);
    const quads = [
      [0, 3, 2, 1], [4, 5, 6, 7],
      [0, 1, 5, 4], [2, 3, 7, 6],
      [0, 4, 7, 3], [1, 2, 6, 5],
    ];
    for (const q of quads) {
      const pts = q.map(i => raw[i]);
      const n = norm3(cross3(sub3(pts[1], pts[0]), sub3(pts[2], pts[0])));
      const lit = 0.48 + 0.55 * Math.max(0, dot3(n, LIGHT));
      faces.push({ pts, fill: shadeHex(color, lit), alpha, stroke });
    }
  }

  function render3D() {
    const rect = canvas.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const w = Math.max(320, Math.round(rect.width));
    const h = Math.max(240, Math.round(rect.height));
    if (canvas.width !== w * dpr || canvas.height !== h * dpr) {
      canvas.width = w * dpr;
      canvas.height = h * dpr;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    // Smooth camera interpolation.
    cam.yaw += (cam.targetYaw - cam.yaw) * 0.14;
    cam.pitch += (cam.targetPitch - cam.pitch) * 0.14;
    cam.zoom += (cam.targetZoom - cam.zoom) * 0.14;

    const isDark = document.documentElement.dataset.theme === "dark"
      || (document.documentElement.dataset.theme !== "light" && window.matchMedia("(prefers-color-scheme: dark)").matches);

    // Subtle engineering studio background gradient.
    const bg = ctx.createLinearGradient(0, 0, 0, h);
    if (isDark) {
      bg.addColorStop(0, "#0f172a");
      bg.addColorStop(1, "#1e293b");
    } else {
      bg.addColorStop(0, "#f8fafc");
      bg.addColorStop(1, "#e2e8f0");
    }
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, w, h);

    const proj = makeProjector(w, h);

    // Floor reference grid.
    ctx.strokeStyle = isDark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.08)";
    ctx.lineWidth = 1;
    for (let gx = -5; gx <= 5; gx += 1) {
      const a = proj([gx, -0.45, -3.2]), b = proj([gx, -0.45, 3.2]);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }
    for (let gz = -3; gz <= 3; gz += 1) {
      const a = proj([-5, -0.45, gz]), b = proj([5, -0.45, gz]);
      ctx.beginPath(); ctx.moveTo(a[0], a[1]); ctx.lineTo(b[0], b[1]); ctx.stroke();
    }

    const faces = [];

    // 1. Conveyor structural rails & legs (MB GPIO 13).
    addBox(faces, 0, -0.04, 0, 8.2, 0.24, 1.55, "#334155");
    addBox(faces, 0, 0.10, -0.78, 8.2, 0.16, 0.12, "#64748b");
    addBox(faces, 0, 0.10,  0.78, 8.2, 0.16, 0.12, "#64748b");
    for (const lx of [-3.6, -1.2, 1.2, 3.6]) {
      addBox(faces, lx, -0.25, -0.62, 0.14, 0.42, 0.14, "#475569");
      addBox(faces, lx, -0.25,  0.62, 0.14, 0.42, 0.14, "#475569");
    }
    // Animated conveyor rollers.
    for (let rx = -3.7; rx <= 3.7; rx += 0.48) {
      const phaseTint = (Math.sin(phys.beltPhase + rx * 2.2) > 0) ? "#94a3b8" : "#cbd5e1";
      addBox(faces, rx, 0.09, 0, 0.16, 0.08, 1.32, phaseTint);
    }

    // 2. Wrapping Gantry Frame (center station x = 0).
    addBox(faces, -0.95, 1.15, -0.82, 0.16, 2.35, 0.16, "#1e293b");
    addBox(faces,  0.95, 1.15, -0.82, 0.16, 2.35, 0.16, "#1e293b");
    addBox(faces,  0.00, 2.28, -0.82, 2.08, 0.16, 0.18, "#0f766e");
    addBox(faces,  0.00, 2.24, -0.20, 0.22, 0.14, 1.35, "#334155");

    // 3. Linear Actuator (AL GPIO 16/17) & Rotary Turntable (ME GPIO 25/26).
    const liftH = 0.24 + phys.liftY;
    addBox(faces, 0, -0.28 + liftH / 2, 0, 0.34, liftH, 0.34, "#475569");
    addBox(faces, 0, 0.09 + phys.liftY, 0, 1.32, 0.09, 1.32, "#0d9488", phys.boxAngle);

    // 4. Overhead Servo Clamp (S1 GPIO 27) & Pressure Sensor head (SP GPIO 39).
    const spActive = Boolean(phys.pins.SP?.active);
    addBox(faces, 0, 1.92 - phys.liftY * 0.22, 0, 0.42, 0.22, 0.42, spActive ? "#22c55e" : "#475569");
    const jawSpread = phys.servoClosed ? 0.28 : 0.46;
    addBox(faces, -jawSpread, 1.72 - phys.liftY * 0.22, 0, 0.08, 0.28, 0.18, "#f59e0b");
    addBox(faces,  jawSpread, 1.72 - phys.liftY * 0.22, 0, 0.08, 0.28, 0.18, "#f59e0b");

    // 5. Stepper Film Arm (ST 28BYJ-48 GPIO 23,21,22,19) & Stretch Film Roll.
    const armX = 1.05 - Math.sin(phys.stepperAngle) * 0.35;
    const armZ = -0.35 + Math.cos(phys.stepperAngle) * 0.45;
    addBox(faces, armX, 1.12, armZ, 0.14, 1.25, 0.14, "#64748b");
    addBox(faces, armX - 0.12, 1.05, armZ, 0.24, 0.82, 0.24, "#e0f2fe", 0, 0.85);

    // 6. Nichrome Thermal Cutter (HN GPIO 14).
    const hnColor = phys.nichromeGlow > 0.2 ? "#ff5722" : "#64748b";
    addBox(faces, 0.88, 0.95, 0.62, 0.08, 0.95, 0.08, hnColor);

    // 7. Cardboard Box + Real Tag Color + Translucent Stretch Film Shell.
    addBox(faces, phys.boxX, phys.boxY + 0.36, 0, 0.92, 0.72, 0.86, "#c2925a", phys.boxAngle);
    const tagHex = TAG_COLORS[phys.tag] || "#d94848";
    addBox(faces, phys.boxX, phys.boxY + 0.73, 0, 0.38, 0.03, 0.28, tagHex, phys.boxAngle);
    if (phys.wrapLayers > 0.05) {
      addBox(
        faces,
        phys.boxX,
        phys.boxY + 0.36,
        0,
        0.98,
        0.64 * Math.min(1, 0.35 + phys.wrapLayers * 0.65),
        0.92,
        "#bae6fd",
        phys.boxAngle,
        0.16 + phys.wrapLayers * 0.26,
        "rgba(56,189,248,0.45)"
      );
    }

    // 8. Real ESP32 DevKit v1 & L298N Control Cabinet mounted on front-right rail.
    addBox(faces, 2.75, 0.08, 1.75, 2.10, 0.10, 1.15, "#065f46"); // PCB substrate
    addBox(faces, 2.15, 0.18, 1.72, 0.55, 0.12, 0.42, "#1e293b"); // ESP32-WROOM shield
    addBox(faces, 2.85, 0.20, 1.72, 0.44, 0.18, 0.44, "#991b1b"); // L298N heatsink driver
    addBox(faces, 3.45, 0.19, 1.72, 0.38, 0.16, 0.48, "#1d4ed8"); // 4-ch Relay + ULN2003

    // 9. Optical IR Sensor Housings (IR1, IR2, IR7, IR6).
    const irPositions = [
      { key: "IR1", x: -3.1, z: 0.82 },
      { key: "IR2", x: -0.75, z: 0.82 },
      { key: "IR7", x:  0.65, z: 0.82 },
      { key: "IR6", x:  3.1, z: 0.82 },
    ];
    for (const ir of irPositions) {
      const hit = Boolean(phys.pins[ir.key]?.active);
      addBox(faces, ir.x, 0.28, ir.z, 0.14, 0.22, 0.14, hit ? "#ef4444" : "#10b981");
    }

    // Painter's depth sort (back-to-front).
    const projected = faces.map(f => {
      const sp = f.pts.map(proj);
      const depth = (sp[0][2] + sp[1][2] + sp[2][2] + sp[3][2]) * 0.25;
      return { sp, depth, fill: f.fill, alpha: f.alpha, stroke: f.stroke };
    });
    projected.sort((a, b) => b.depth - a.depth);

    for (const poly of projected) {
      ctx.save();
      ctx.globalAlpha = poly.alpha;
      ctx.fillStyle = poly.fill;
      ctx.beginPath();
      ctx.moveTo(poly.sp[0][0], poly.sp[0][1]);
      ctx.lineTo(poly.sp[1][0], poly.sp[1][1]);
      ctx.lineTo(poly.sp[2][0], poly.sp[2][1]);
      ctx.lineTo(poly.sp[3][0], poly.sp[3][1]);
      ctx.closePath();
      ctx.fill();
      if (poly.stroke) {
        ctx.strokeStyle = poly.stroke;
        ctx.lineWidth = 0.8;
        ctx.stroke();
      }
      ctx.restore();
    }

    // Draw live IR laser beams across conveyor.
    for (const ir of irPositions) {
      const hit = Boolean(phys.pins[ir.key]?.active);
      const a = proj([ir.x, 0.30, 0.76]);
      const b = proj([ir.x, 0.30, -0.76]);
      ctx.save();
      ctx.strokeStyle = hit ? "rgba(239,68,68,0.9)" : "rgba(16,185,129,0.45)";
      ctx.lineWidth = hit ? 2.4 : 1.2;
      ctx.setLineDash(hit ? [] : [4, 4]);
      ctx.beginPath();
      ctx.moveTo(a[0], a[1]);
      ctx.lineTo(b[0], b[1]);
      ctx.stroke();
      ctx.restore();
    }

    // Incandescent heat glow around Nichrome wire when HN is energized.
    if (phys.nichromeGlow > 0.1) {
      const gPos = proj([0.88, 0.95, 0.62]);
      const rad = 26 * cam.zoom * phys.nichromeGlow;
      const grad = ctx.createRadialGradient(gPos[0], gPos[1], 2, gPos[0], gPos[1], rad);
      grad.addColorStop(0, `rgba(255,160,64,${0.85 * phys.nichromeGlow})`);
      grad.addColorStop(1, "rgba(255,87,34,0)");
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(gPos[0], gPos[1], rad, 0, Math.PI * 2);
      ctx.fill();
    }

    // Crisp 3D callout labels.
    ctx.font = "600 11px system-ui, -apple-system, sans-serif";
    ctx.textAlign = "center";
    const labels = [
      ["IR1 · G33", [-3.1, 0.56, 0.85]],
      ["IR2 · G32", [-0.75, 0.56, 0.85]],
      ["IR7 · G36", [0.65, 0.56, 0.85]],
      ["IR6 · G34", [3.1, 0.56, 0.85]],
      ["ESP32 + L298N", [2.75, 0.52, 1.75]],
    ];
    for (const [text, pos] of labels) {
      const pt = proj(pos);
      ctx.fillStyle = isDark ? "rgba(226,232,240,0.88)" : "rgba(15,23,42,0.78)";
      ctx.fillText(text, pt[0], pt[1]);
    }
  }

  function tick(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - lastFrame) / 1000));
    lastFrame = now;
    if (!document.hidden) {
      updatePhysics(dt);
      render3D();
    }
    window.requestAnimationFrame(tick);
  }
  window.requestAnimationFrame(tick);
})();
