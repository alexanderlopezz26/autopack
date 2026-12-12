(() => {
  "use strict";

  const preferenceKey = "autopack.theme.preference";
  const validPreferences = new Set(["system", "light", "dark"]);
  const systemPreference = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;
  const root = document.documentElement;
  let preference = "system";

  try {
    const saved = window.localStorage.getItem(preferenceKey);
    if (validPreferences.has(saved)) preference = saved;
  } catch {
    // Storage may be unavailable in a restricted browser context. Theme still works for this session.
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
      try {
        window.localStorage.setItem(preferenceKey, preference);
      } catch {
        // Keep the selected appearance for this session if storage is unavailable.
      }
      applyPreference();
    });
  });
})();
