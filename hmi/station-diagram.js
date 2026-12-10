(() => {
  const guide = document.querySelector(".walkthrough-visual svg");
  const host = document.getElementById("diagnostics-machine-host");
  if (!guide || !host) return;

  const replay = guide.cloneNode(true);
  replay.classList.add("diagnostics-station");
  const ids = new Map();
  [replay, ...replay.querySelectorAll("[id]")].filter(element => element.id).forEach(element => {
    const previous = element.id;
    const next = previous.replace(/^walkthrough-/, "diagnostics-");
    ids.set(previous, next);
    element.id = next;
  });
  for (const element of [replay, ...replay.querySelectorAll("*")]) {
    for (const attribute of [...element.attributes]) {
      const value = attribute.value
        .replace(/url\(#([^)]+)\)/g, (match, id) => `url(#${ids.get(id) ?? id})`)
        .replace(/(^|\s)(walkthrough-[\w-]+)/g, (match, space, id) => `${space}${ids.get(id) ?? id}`)
        .replace(/^#(walkthrough-[\w-]+)$/, (match, id) => `#${ids.get(id) ?? id}`);
      if (value !== attribute.value) element.setAttribute(attribute.name, value);
    }
  }
  host.replaceChildren(replay);

  const labels = {
    rojo: {name: "Medicamentos en caja", color: "#d85e67"},
    azul: {name: "Ampolletas", color: "#68a8ec"},
    verde: {name: "Soluciones", color: "#65c69b"},
    sin_etiqueta: {name: "Caja sin etiqueta", color: "#aab4c0"},
    nada: {name: "Sin caja", color: "#8d98a6"},
    "medicamentos en caja": {name: "Medicamentos en caja", color: "#d85e67"},
    ampolletas: {name: "Ampolletas", color: "#68a8ec"},
    soluciones: {name: "Soluciones", color: "#65c69b"},
    "caja sin etiqueta": {name: "Caja sin etiqueta", color: "#aab4c0"},
  };
  function updateLabel(svg, value) {
    const key = String(value ?? "").trim().toLowerCase();
    const info = labels[key] ?? (key && key !== "pendiente"
      ? {name: String(value), color: "#d8b47f"}
      : {name: "Pendiente de clasificación", color: "#8d98a6"});
    svg.querySelector("[data-part='tag-name']").textContent = info.name;
    svg.querySelector("[data-part='tag-swatch']").setAttribute("fill", info.color);
    svg.querySelector(".walkthrough-box-label").style.fill = info.color;
  }
  function updateStage(svg, index) {
    svg.querySelectorAll("[data-station-index]").forEach(marker => {
      const station = Number(marker.dataset.stationIndex);
      marker.dataset.state = station === index ? "current" : station < index ? "done" : "upcoming";
    });
  }
  updateLabel(guide, "rojo");
  updateLabel(replay, "rojo");
  window.AutoPackStationDiagram = {guide, replay, updateLabel, updateStage};
})();
