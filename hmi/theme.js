(() => {
  "use strict";

  // The HMI opens on a dynamic loopback port. Cookies are host-scoped rather
  // than port-scoped, so they preserve the preference across HMI restarts.
  const preferenceKey = "autopack.theme.preference";
  const validPreferences = new Set(["system", "light", "dark"]);
  const systemPreference = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;
  const root = document.documentElement;

  function readCookie(name) {
    const prefix = encodeURIComponent(name) + "=";
    const entry = document.cookie.split(";").map(value => value.trim())
      .find(value => value.startsWith(prefix));
    if (!entry) return null;
    try {
      return decodeURIComponent(entry.slice(prefix.length));
    } catch {
      return null;
    }
  }

  function savePreference(value) {
    try {
      document.cookie = encodeURIComponent(preferenceKey) + "=" + encodeURIComponent(value)
        + "; Path=/; Max-Age=31536000; SameSite=Lax";
    } catch {
      // Cookies may be disabled; localStorage remains available as a fallback.
    }
    try {
      window.localStorage.setItem(preferenceKey, value);
    } catch {
      // Keep the selected appearance for this session if browser storage is unavailable.
    }
  }

  let preference = "system";
  const cookiePreference = readCookie(preferenceKey);
  if (validPreferences.has(cookiePreference)) {
    preference = cookiePreference;
  } else {
    try {
      const saved = window.localStorage.getItem(preferenceKey);
      if (validPreferences.has(saved)) preference = saved;
    } catch {
      // Storage may be unavailable in a restricted browser context.
    }
  }

  function applyPreference() {
    const systemTheme = systemPreference && systemPreference.matches ? "dark" : "light";
    root.dataset.theme = preference === "system" ? systemTheme : preference;
    root.dataset.themePreference = preference;
  }

  applyPreference();

  if (systemPreference) {
    const handleSystemChange = () => {
      if (preference === "system") applyPreference();
    };
    if (typeof systemPreference.addEventListener === "function") {
      systemPreference.addEventListener("change", handleSystemChange);
    } else if (typeof systemPreference.addListener === "function") {
      systemPreference.addListener(handleSystemChange);
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    const selector = document.getElementById("theme-select");
    if (!selector) return;

    selector.value = preference;
    selector.addEventListener("change", () => {
      const nextPreference = selector.value;
      if (!validPreferences.has(nextPreference)) {
        selector.value = preference;
        return;
      }
      preference = nextPreference;
      savePreference(preference);
      applyPreference();
      if (window.location.pathname !== "/remote-login") {
        fetch("/api/settings/ui", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ theme: preference }),
        }).catch(() => {});
      }
    });
  });
})();
