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

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    errorEl.textContent = "";
    const pin = pinInput.value.trim();
    if (!pin) {
      errorEl.textContent = msg("remote.error.empty", "Introduce el PIN.");
      return;
    }
    submitBtn.disabled = true;
    try {
      const res = await fetch("/api/remote/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ pin }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (res.status === 429) {
          errorEl.textContent = msg("remote.error.rate_limit", data.error || "Demasiados intentos. Espera 5 minutos.");
        } else {
          errorEl.textContent = msg("remote.error.invalid", data.error || "PIN incorrecto.");
        }
        pinInput.select();
        return;
      }
      window.location.replace("/?vista=operaciones");
    } catch {
      errorEl.textContent = msg("remote.error.network", "No se pudo conectar con AutoPack.");
    } finally {
      submitBtn.disabled = false;
    }
  });
})();
