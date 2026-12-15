(() => {
  const groups = ["operations", "diagnostics", "settings"];

  function buttonsFor(group) {
    return [...document.querySelectorAll(`[data-subview-group="${group}"][data-subview-target]`)];
  }

  function activate(group, target, moveFocus = false) {
    const buttons = buttonsFor(group);
    const selected = buttons.find(button => button.dataset.subviewTarget === target);
    if (!selected) return false;

    for (const button of buttons) {
      const active = button === selected;
      button.setAttribute("aria-selected", String(active));
      button.tabIndex = active ? 0 : -1;
      const panel = document.getElementById(button.getAttribute("aria-controls"));
      if (panel) panel.hidden = !active;
    }

    document.dispatchEvent(new CustomEvent("autopack:subviewchange", {
      detail: {group, target},
    }));

    if (moveFocus) selected.focus({preventScroll: true});
    return true;
  }

  for (const group of groups) {
    const buttons = buttonsFor(group);
    buttons.forEach((button, index) => {
      button.addEventListener("click", () => activate(group, button.dataset.subviewTarget));
      button.addEventListener("keydown", event => {
        const next = {
          ArrowLeft: (index + buttons.length - 1) % buttons.length,
          ArrowRight: (index + 1) % buttons.length,
          Home: 0,
          End: buttons.length - 1,
        }[event.key];

        if (next === undefined) return;
        event.preventDefault();
        const destination = buttons[next];
        activate(group, destination.dataset.subviewTarget, true);
      });
    });
  }

  document.querySelectorAll("[data-open-subview]").forEach(button => {
    button.addEventListener("click", () => {
      const target = button.dataset.openSubview;
      const group = target.startsWith("diagnostics-") ? "diagnostics" : "operations";
      if (!activate(group, target, true)) return;
      const tab = buttonsFor(group).find(item => item.dataset.subviewTarget === target);
      tab?.scrollIntoView({block: "nearest", inline: "nearest"});
    });
  });
})();
