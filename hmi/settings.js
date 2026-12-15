(() => {
  "use strict";

  const simForm = document.getElementById("settings-sim-form");
  const simStatus = document.getElementById("settings-sim-status");
  const simReset = document.getElementById("settings-sim-reset");
  const visionForm = document.getElementById("settings-vision-form");
  const visionSlider = document.getElementById("settings-confidence");
  const visionOutput = document.getElementById("settings-confidence-value");
  const visionProfile = document.getElementById("settings-vision-profile");
  const visionCategories = document.getElementById("settings-vision-categories");
  const visionStatus = document.getElementById("settings-vision-status");
  const remoteBadge = document.getElementById("settings-remote-badge");
  const remoteDetails = document.getElementById("settings-remote-details");
  const remoteEmpty = document.getElementById("settings-remote-empty");
  const remoteUrl = document.getElementById("settings-remote-url");
  const remotePinWrap = document.getElementById("settings-remote-pin-wrap");
  const remotePin = document.getElementById("settings-remote-pin");
  const remoteCopy = document.getElementById("settings-remote-copy");
  const remoteRefresh = document.getElementById("settings-remote-refresh");
  const remoteStatus = document.getElementById("settings-remote-status");

  if (!simForm && !visionForm && !remoteBadge) return;

  let cachedProfiles = [];
  let cachedRemote = null;

  function renderProfileCategories() {
    if (!visionCategories || !visionProfile) return;
    const selected = cachedProfiles.find(item => item.id === visionProfile.value);
    if (!selected || !selected.categories || !selected.categories.length) {
      visionCategories.textContent = "Sin etiquetas detectadas para este perfil.";
      return;
    }
    visionCategories.textContent = "Categorías: " + selected.categories.join(", ");
  }

  function updateConfidenceLabel() {
    if (!visionSlider || !visionOutput) return;
    const pct = Math.round(Number(visionSlider.value) * 100);
    visionOutput.textContent = pct + " %";
  }

  function renderRemote(remote) {
    cachedRemote = remote;
    if (!remoteBadge) return;
    if (remote && remote.enabled && remote.url) {
      remoteBadge.textContent = "Activo (HTTPS)";
      remoteBadge.dataset.state = "connected";
      if (remoteDetails) remoteDetails.hidden = false;
      if (remoteEmpty) remoteEmpty.hidden = true;
      if (remoteUrl) {
        remoteUrl.textContent = remote.url;
        remoteUrl.href = remote.url;
      }
      if (remotePinWrap && remotePin) {
        const hasPin = Boolean(remote.can_manage && remote.pin);
        remotePinWrap.hidden = !hasPin;
        remotePin.textContent = hasPin ? remote.pin : "—";
      }
    } else {
      remoteBadge.textContent = "Solo local (127.0.0.1)";
      remoteBadge.dataset.state = "disconnected";
      if (remoteDetails) remoteDetails.hidden = true;
      if (remoteEmpty) remoteEmpty.hidden = false;
    }
  }

  async function loadAllSettings() {
    try {
      const response = await fetch("/api/settings");
      if (!response.ok) return;
      const data = await response.json();

      if (simForm && data.simulation) {
        for (const [key, value] of Object.entries(data.simulation)) {
          const field = simForm.elements.namedItem(key);
          if (field && "value" in field) field.value = String(value);
        }
      }

      if (data.vision) {
        if (visionSlider) {
          visionSlider.value = String(data.vision.confidence_threshold ?? 0.8);
          updateConfidenceLabel();
        }
        if (visionProfile && Array.isArray(data.vision.profiles)) {
          cachedProfiles = data.vision.profiles;
          visionProfile.innerHTML = "";
          for (const item of cachedProfiles) {
            const option = document.createElement("option");
            option.value = item.id;
            option.textContent = item.available ? item.name : `${item.name} (no disponible)`;
            option.disabled = !item.available;
            visionProfile.appendChild(option);
          }
          visionProfile.value = data.vision.active_profile || "default";
          renderProfileCategories();
        }
      }

      renderRemote(data.remote);
    } catch {
      // Keep current values if offline temporarily.
    }
  }

  if (visionSlider) {
    visionSlider.addEventListener("input", updateConfidenceLabel);
  }
  if (visionProfile) {
    visionProfile.addEventListener("change", renderProfileCategories);
  }

  if (simForm) {
    simForm.addEventListener("submit", async event => {
      event.preventDefault();
      if (simStatus) simStatus.textContent = "Guardando parámetros de simulación…";
      const payload = {};
      for (const element of simForm.elements) {
        if (element.name && "value" in element && element.type !== "submit" && element.type !== "button") {
          payload[element.name] = Number(element.value);
        }
      }
      try {
        const res = await fetch("/api/settings/simulation", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error || "No se pudo guardar la configuración");
        if (simStatus) simStatus.textContent = "Parámetros guardados. Se aplicarán en el próximo ciclo simulado.";
      } catch (error) {
        if (simStatus) simStatus.textContent = error.message;
      }
    });
  }

  if (simReset) {
    simReset.addEventListener("click", async () => {
      if (simStatus) simStatus.textContent = "Restaurando valores del CSV…";
      try {
        const res = await fetch("/api/settings/simulation", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ reset: true }),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error || "No se pudo restaurar");
        await loadAllSettings();
        if (simStatus) simStatus.textContent = "Valores restaurados desde datos/simulacion_hmi.csv.";
      } catch (error) {
        if (simStatus) simStatus.textContent = error.message;
      }
    });
  }

  if (visionForm) {
    visionForm.addEventListener("submit", async event => {
      event.preventDefault();
      if (visionStatus) visionStatus.textContent = "Aplicando configuración de visión IA…";
      const payload = {
        confidence_threshold: Number(visionSlider ? visionSlider.value : 0.8),
        active_profile: visionProfile ? visionProfile.value : "default",
      };
      try {
        const res = await fetch("/api/settings/vision", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        });
        const body = await res.json();
        if (!res.ok) throw new Error(body.error || "No se pudo aplicar la configuración IA");
        if (visionStatus) visionStatus.textContent = "Perfil y umbral de confianza actualizados.";
      } catch (error) {
        if (visionStatus) visionStatus.textContent = error.message;
      }
    });
  }

  if (remoteCopy) {
    remoteCopy.addEventListener("click", async () => {
      if (!cachedRemote || !cachedRemote.url) return;
      const text = cachedRemote.pin
        ? `AutoPack Remoto\nEnlace: ${cachedRemote.url}\nPIN: ${cachedRemote.pin}`
        : cachedRemote.url;
      try {
        await navigator.clipboard.writeText(text);
        if (remoteStatus) remoteStatus.textContent = "Copiado al portapapeles.";
      } catch {
        if (remoteStatus) remoteStatus.textContent = "No se pudo copiar automáticamente; selecciona el enlace manualmente.";
      }
    });
  }

  if (remoteRefresh) {
    remoteRefresh.addEventListener("click", () => {
      loadAllSettings();
      if (remoteStatus) remoteStatus.textContent = "Estado actualizado.";
    });
  }

  const settingsTab = document.getElementById("pestana-configuracion");
  if (settingsTab) {
    settingsTab.addEventListener("click", loadAllSettings);
  }
  document.addEventListener("autopack:subviewchange", event => {
    if (event.detail && event.detail.group === "settings") {
      loadAllSettings();
    }
  });
  loadAllSettings();
})();
