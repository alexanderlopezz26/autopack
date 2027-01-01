(() => {
  "use strict";

  const form = document.getElementById("login-form");
  const pinInput = document.getElementById("pin");
  const submitBtn = document.getElementById("submit");
  const errorEl = document.getElementById("error");
  if (!form || !pinInput || !submitBtn || !errorEl) return;

  function msg(key, fallback) {
    return window.AutoPackI18n ? window.AutoPackI18n.t(key, fallback) : fallback;
  }

  function clearError() {
    errorEl.textContent = "";
    pinInput.removeAttribute("aria-invalid");
  }

  function showError(text) {
    errorEl.textContent = text;
    pinInput.setAttribute("aria-invalid", "true");
  }

  pinInput.addEventListener("input", () => {
    if (errorEl.textContent) clearError();
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    clearError();
    const pin = pinInput.value.trim();
    if (!pin) {
      showError(msg("remote.error.empty", "Introduce el PIN."));
      pinInput.focus();
      return;
    }
    const originalLabel = submitBtn.textContent;
    submitBtn.disabled = true;
    submitBtn.setAttribute("aria-busy", "true");
    submitBtn.textContent = msg("remote.verifying", "Verificando PIN…");
    try {
      const res = await fetch("/api/remote/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 429) {
          showError(msg("remote.error.rate_limit", data.error || "Demasiados intentos. Espera 5 minutos."));
        } else {
          showError(msg("remote.error.invalid", data.error || "PIN incorrecto."));
        }
        pinInput.select();
        return;
      }
      window.location.replace("/?vista=operaciones");
    } catch {
      showError(msg("remote.error.network", "No se pudo conectar con AutoPack."));
    } finally {
      submitBtn.disabled = false;
      submitBtn.removeAttribute("aria-busy");
      submitBtn.textContent = msg("remote.submit", originalLabel || "Entrar a la HMI");
    }
  });
})();
