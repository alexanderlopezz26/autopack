(() => {
  "use strict";

  // The HMI opens on a dynamic loopback port. Cookies are host-scoped rather
  // than port-scoped, so they preserve the preference across HMI restarts.
  const preferenceKey = "autopack.theme.preference";
  const validPreferences = new Set(["system", "light", "dark"]);
  const indexMap = { system: 0, light: 1, dark: 2 };
  const systemPreference = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-color-scheme: dark)")
    : null;
  const reducedMotion = typeof window.matchMedia === "function"
    ? window.matchMedia("(prefers-reduced-motion: reduce)")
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

  function effectiveMode(pref) {
    const systemTheme = systemPreference && systemPreference.matches ? "dark" : "light";
    return pref === "system" ? systemTheme : pref;
  }

  function applyPreference() {
    const systemTheme = systemPreference && systemPreference.matches ? "dark" : "light";
    root.dataset.theme = preference === "system" ? systemTheme : preference;
    root.dataset.themePreference = preference;
    const meta = document.querySelector('meta[name="color-scheme"]');
    if (meta) meta.setAttribute("content", preference === "system" ? "light dark" : preference);
    const selector = document.getElementById("theme-select");
    if (selector && selector.value !== preference) selector.value = preference;
    document.querySelectorAll(".theme-segmented").forEach(group => {
      group.dataset.activeIndex = String(indexMap[preference] ?? 0);
    });
    document.querySelectorAll("button[data-theme-option]").forEach(btn => {
      btn.setAttribute("aria-pressed", btn.dataset.themeOption === preference ? "true" : "false");
    });
  }

  function setPreferenceWithReveal(nextPreference, originEvent, originEl) {
    if (!validPreferences.has(nextPreference)) return;
    const prevEff = effectiveMode(preference);
    const nextEff = effectiveMode(nextPreference);
    preference = nextPreference;
    savePreference(preference);

    const canTransition =
      prevEff !== nextEff &&
      (originEvent || originEl) &&
      typeof document.startViewTransition === "function" &&
      !(reducedMotion && reducedMotion.matches);

    if (canTransition) {
      let x = window.innerWidth / 2;
      let y = 36;
      if (originEvent && typeof originEvent.clientX === "number" && originEvent.detail > 0) {
        x = originEvent.clientX;
        y = originEvent.clientY;
      } else if (originEl && typeof originEl.getBoundingClientRect === "function") {
        const r = originEl.getBoundingClientRect();
        x = r.left + r.width / 2;
        y = r.top + r.height / 2;
      }
      const endRadius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
      root.classList.add("theme-transitioning");
      try {
        const vt = document.startViewTransition(() => applyPreference());
        vt.ready.then(() => {
          document.documentElement.animate(
            { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${endRadius}px at ${x}px ${y}px)`] },
            { duration: 420, easing: "cubic-bezier(0.22, 1, 0.36, 1)", pseudoElement: "::view-transition-new(root)" }
          );
        }).catch(() => {});
        vt.finished.finally(() => root.classList.remove("theme-transitioning"));
      } catch {
        root.classList.remove("theme-transitioning");
        applyPreference();
      }
    } else {
      applyPreference();
    }

    if (window.location.pathname !== "/remote-login") {
      fetch("/api/settings/ui", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ theme: preference }),
      }).catch(() => {});
    }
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

  window.addEventListener("storage", ev => {
    if (ev.key === preferenceKey && validPreferences.has(ev.newValue)) {
      preference = ev.newValue;
      applyPreference();
    }
  });

  document.addEventListener("DOMContentLoaded", () => {
    applyPreference();
    const selector = document.getElementById("theme-select");
    if (selector) {
      selector.value = preference;
      selector.addEventListener("change", () => {
        if (!validPreferences.has(selector.value)) {
          selector.value = preference;
          return;
        }
        setPreferenceWithReveal(selector.value, null, selector);
      });
    }
    document.querySelectorAll("button[data-theme-option]").forEach(btn => {
      btn.addEventListener("click", ev => setPreferenceWithReveal(btn.dataset.themeOption, ev, btn));
    });
  });
})();
