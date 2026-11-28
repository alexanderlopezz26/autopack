(() => {
  const panel = document.getElementById("operations-panel");
  const select = document.getElementById("operations-order");
  const status = document.getElementById("operations-status");
  const cycles = document.getElementById("operations-cycles");
  const events = document.getElementById("operations-events");
  const bench = document.getElementById("operations-bench");
  const outcomes = {
    pending: "pendiente", running: "en ejecución", closed: "cerrada", completed: "completada",
    rejected: "rechazada", aborted: "abortada", review: "revisión"
  };
  let request = 0;

  async function read(url) {
    const response = await fetch(url);
    if (!response.ok) throw new Error("Registro de operaciones no disponible.");
    return response.json();
  }

  function item(text) {
    const node = document.createElement("li");
    node.textContent = text;
    return node;
  }

  async function refresh() {
    const sequence = ++request;
    const selected = select.value;
    try {
      const [{orders}, benchHistory] = await Promise.all([read("/api/orders"), read("/api/bench")]);
      if (sequence !== request) return;
      bench.replaceChildren(...benchHistory.events.map(event => item(
        `${event.device} · ${event.boot}:${event.sequence} · ${event.recorded_at}`)));
      if (!benchHistory.events.length) bench.append(item("Todavía no hay eventos de banco."));
      select.replaceChildren(...orders.map(order => new Option(
        `${String(order.created_at).slice(0, 16)} UTC · ${order.id.slice(0, 8)} · ${outcomes[order.status]}`, order.id)));
      if (orders.some(order => order.id === selected)) select.value = selected;
      panel.hidden = false;
      if (!select.value) {
        status.textContent = "Todavía no hay órdenes.";
        cycles.replaceChildren();
        events.replaceChildren();
        return;
      }
      const path = `/api/orders/${encodeURIComponent(select.value)}`;
      const [order, history] = await Promise.all([read(path), read(`${path}/events`)]);
      if (sequence !== request) return;
      const rate = order.completed_per_simulated_hour;
      status.textContent = `${order.completed} completadas · ${order.rejected} rechazadas · ${order.aborted} abortadas · ${order.review} en revisión · ${order.simulated_seconds.toFixed(1)} s simulados`
        + (rate === null ? "" : ` · ${rate.toFixed(1)} cajas/h simulada`);
      cycles.replaceChildren(...order.cycles.map(cycle => item(
        `${cycle.position}. ${cycle.color} · ${outcomes[cycle.status]}`
          + (cycle.inspection ? ` · ${cycle.inspection.reason}` : ""))));
      events.replaceChildren(...history.events.map(event => item(
        `Caja ${event.position} · ${event.state} · ${event.detail}`)));
    } catch (error) {
      if (sequence === request && !panel.hidden) status.textContent = error.message;
    }
  }

  document.getElementById("operations-refresh").addEventListener("click", refresh);
  select.addEventListener("change", refresh);
  refresh();
})();
