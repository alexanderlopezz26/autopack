// Muestro el estado y mando las entradas al servidor.
const $ = (selector) => document.querySelector(selector);
const cliente = crypto.randomUUID();
let ultimo = null;
let conectado = false;
let cambiando = false;
let pendientes = 0;
let cola = Promise.resolve();
let eventosAnteriores = "";
let peticionPresion;
let errorOrden = "";
const entradas = { ir: {IR1: false, IR2: false, IR6: false, IR7: false}, presion: 0, etiqueta: "rojo" };

const etapas = {
  ESPERA_VISION: ["Esperando caja en webcam", 0, "Presenta una caja. Nada o una lectura inestable no inician el ciclo."],
  ESPERA_RETIRO: ["Retira la caja", 6, "Caja registrada. Muestra el fondo vacío y después presenta la siguiente caja."],
  APAGADO: ["Listo para comenzar", -1, "Elige Iniciar ciclo para operar manualmente o Simular CSV para un lote."],
  ESPERA: ["Esperando caja", 0, "Mantén IR1 para detectar una caja en la entrada."],
  CENTRADO: ["Transportando", 0, "Pulsa IR2 para centrar la caja y detener la banda. Puedes soltar IR1."],
  CLASIFICAR: ["Inspeccionando", 1, "Comprobando la etiqueta de prueba seleccionada."],
  PRESION: ["Elevando caja", 1, "Suelta IR2 y aumenta SP hasta 900 o más. Mantén la presión durante el emplayado."],
  BRAZO_AVANCE: ["Acercando film", 2, "El brazo lleva el film a la caja. Conserva SP en 900 o más."],
  ESPERA_FILM: ["Colocando film", 2, "Esperando 2 segundos antes de abrir la pinza."],
  SOLTAR: ["Soltando film", 2, "El servo abre la pinza para liberar el film."],
  BRAZO_RETORNO: ["Retornando brazo", 2, "El stepper vuelve al origen. Conserva la presión."],
  ESPERA_GIRO: ["Preparando giro", 2, "El brazo está detenido. El motor de emplaye se activará enseguida."],
  GIRO: ["Emplayando", 3, "Pulsa y suelta IR7 una vez por vuelta. Mantén SP sobre el umbral."],
  SUJETAR_FILM: ["Sujetando film", 4, "La pinza cierra antes del corte."],
  CORTE: ["Cortando film", 4, "Hilo de nicrom activo durante 2 segundos. El giro permanece detenido."],
  ESPERA_BAJADA: ["Preparando descenso", 5, "El corte terminó. IR2 debe estar libre antes de iniciar el descenso."],
  BAJADA: ["Bajando caja", 5, "Pulsa IR2 para confirmar que la caja volvió a la banda. Ya puedes bajar SP a 0."],
  ESPERA_SALIDA: ["Preparando salida", 5, "Caja sobre la banda. Mantén IR6 libre hasta que comience el transporte."],
  SALIDA: ["Transportando salida", 5, "Pulsa IR6 para detectar la caja en la salida y completar el ciclo."],
  FINALIZADO: ["Ciclo completado", 6, "Ciclo terminado. Pulsa Restablecer para preparar la siguiente caja."],
  FALLO: ["Fallo de proceso", -1, "Revisa el último evento. Restablece las entradas antes de iniciar otro ciclo."],
  EMERGENCIA: ["Paro de emergencia", -1, "Pulsa Restablecer para preparar otro ciclo."],
};

function aviso(texto) {
  $("#aviso").textContent = texto;
  $("#aviso").hidden = !texto;
  $("#guia").hidden = Boolean(texto);
}

async function solicitar(ruta, datos) {
  const abortar = new AbortController();
  const limite = setTimeout(() => abortar.abort(), 2000);
  try {
    const respuesta = await fetch(ruta, {
      method: datos ? "POST" : "GET",
      headers: datos ? {"Content-Type": "application/json"} : {},
      body: datos ? JSON.stringify(datos) : undefined,
      signal: abortar.signal,
    });
    const contenido = await respuesta.json();
    if (!respuesta.ok) throw new Error(contenido.error || "No se pudo completar la orden");
    conectado = true;
    mostrar(contenido);
  } catch (error) {
    if (error.name === "TypeError" || error.name === "AbortError") {
      conectado = false;
      document.body.dataset.etapa = "SIN_CONEXION";
      $("#vista-camara").hidden = true;
      $("#camera-placeholder").hidden = false;
      $("#camera-titulo").textContent = "Sin comunicación";
      $("#camera-ayuda").textContent = "La imagen no se muestra hasta recuperar la conexión.";
      liberar(false);
      $("#conexion").textContent = "Sin conexión";
      $("#led-conexion").className = "led rojo";
      document.querySelectorAll("button:not([role=tab]), input, select").forEach(elemento => {
        if (!elemento.closest("#vista-operations, #vista-configuracion, #diagnostics-view")) elemento.disabled = true;
      });
      // Oculto las lecturas si se pierde la conexión.
      $("#estado").textContent = "Sin comunicación";
      document.querySelectorAll("[data-actuador]").forEach(tarjeta => {
        tarjeta.classList.remove("activo");
        tarjeta.querySelector(".led").className = "led";
        tarjeta.querySelector("strong").textContent = "sin datos";
      });
      document.querySelectorAll(".indicador").forEach(indicador => {
        indicador.classList.remove("encendido");
        indicador.querySelector("i").className = "led";
        indicador.querySelector("span").textContent = "Sin datos";
      });
      aviso("No hay comunicación con Python. Si había un ciclo activo, el servidor lo detiene al perder contacto. Mantén abierta la ventana de iniciar_hmi.bat.");
    } else {
      errorOrden = error.message;
      aviso(error.message);
    }
  } finally {
    clearTimeout(limite);
  }
}

// Mando las pulsaciones en orden: presionar y luego soltar.
function encolar(ruta, datos) {
  pendientes++;
  cola = cola.then(() => solicitar(ruta, datos)).finally(() => pendientes--);
  return cola;
}

function enviarEntradas() {
  if (!conectado || !ultimo || ultimo.modo === "csv") return;
  const datos = {cliente, version: ultimo.version, ir: {...entradas.ir}, presion: entradas.presion, etiqueta: entradas.etiqueta};
  encolar("/api/entradas", datos);
}

function puedeEditar() {
  return conectado && !cambiando && ultimo && ultimo.modo !== "csv" && !ultimo.emergencia &&
    (ultimo.etapa === "APAGADO" || ultimo.activo) &&
    (!ultimo.propietario || ultimo.propietario === cliente);
}

function cambiarIR(nombre, detecta) {
  if (detecta && (!puedeEditar() || (nombre === "IR1" && ultimo?.ia))) return;
  if (entradas.ir[nombre] === detecta) return;
  entradas.ir[nombre] = detecta;
  enviarEntradas();
}

function liberar(enviar = true) {
  for (const nombre in entradas.ir) entradas.ir[nombre] = false;
  if (enviar) enviarEntradas();
}

const pestanas = [...document.querySelectorAll(".pestanas [role=tab], #pestana-configuracion")];
const ayudaProceso = document.getElementById("process-operating-help");
function actualizarAyudaProceso(pestana) {
  if (!ayudaProceso) return;
  ayudaProceso.hidden = pestana?.id !== "pestana-proceso";
  if (ayudaProceso.hidden) ayudaProceso.open = false;
}
pestanas.forEach((pestana, indice) => {
  pestana.addEventListener("click", () => {
    if (pestana.getAttribute("aria-selected") === "true") return;
    if (Object.values(entradas.ir).some(Boolean)) liberar();
    for (const otra of pestanas) {
      const seleccionada = otra === pestana;
      otra.setAttribute("aria-selected", String(seleccionada));
      otra.tabIndex = seleccionada ? 0 : -1;
      document.getElementById(otra.getAttribute("aria-controls")).hidden = !seleccionada;
    }
    actualizarAyudaProceso(pestana);
    window.scrollTo(0, 0);
  });
  pestana.addEventListener("keydown", evento => {
    const destinos = {
      ArrowLeft: (indice + pestanas.length - 1) % pestanas.length,
      ArrowRight: (indice + 1) % pestanas.length,
      Home: 0,
      End: pestanas.length - 1,
    };
    const destino = pestanas[destinos[evento.key]];
    if (!destino) return;
    evento.preventDefault();
    destino.click();
    destino.focus({preventScroll: true});
  });
});
actualizarAyudaProceso(pestanas.find(pestana => pestana.getAttribute("aria-selected") === "true"));

document.querySelectorAll("[data-ir]").forEach(boton => {
  // Detecto cuando se suelta, incluso fuera del botón.
  boton.addEventListener("pointerdown", evento => {
    if (evento.button !== 0) return;
    evento.preventDefault();
    boton.setPointerCapture(evento.pointerId);
    cambiarIR(boton.dataset.ir, true);
  });
  for (const tipo of ["pointerup", "pointercancel", "lostpointercapture"]) {
    boton.addEventListener(tipo, () => cambiarIR(boton.dataset.ir, false));
  }
  boton.addEventListener("keydown", evento => {
    if ([" ", "Enter"].includes(evento.key)) {
      evento.preventDefault();
      cambiarIR(boton.dataset.ir, true);
    }
  });
  boton.addEventListener("keyup", evento => {
    if ([" ", "Enter"].includes(evento.key)) {
      evento.preventDefault();
      cambiarIR(boton.dataset.ir, false);
    }
  });
  boton.addEventListener("blur", () => cambiarIR(boton.dataset.ir, false));
  boton.addEventListener("contextmenu", evento => evento.preventDefault());
});

const teclas = {"1": "IR1", "2": "IR2", "6": "IR6", "7": "IR7"};
document.addEventListener("keydown", evento => {
  if (evento.key === "Escape") { evento.preventDefault(); parar(); return; }
  if ($("#vista-proceso").hidden) return;
  if (evento.target.matches("input, select, textarea") || evento.ctrlKey || evento.altKey || evento.metaKey) return;
  if (teclas[evento.key]) { evento.preventDefault(); cambiarIR(teclas[evento.key], true); }
});
document.addEventListener("keyup", evento => {
  if (teclas[evento.key]) cambiarIR(teclas[evento.key], false);
});
window.addEventListener("blur", () => liberar());
document.addEventListener("visibilitychange", () => { if (document.hidden) liberar(); });
window.addEventListener("pagehide", () => {
  if (ultimo?.activo && ultimo.propietario === cliente) {
    // Al cerrar la pantalla pido paro; el servidor también revisa el contacto.
    fetch("/api/parar", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}", keepalive: true}).catch(() => {});
  }
});

function ajustarPresion(valor) {
  if (!puedeEditar()) return;
  if (!Number.isInteger(valor) || valor < 0 || valor > 4095) {
    aviso("La presión debe ser un número entero entre 0 y 4095 ADC.");
    $("#presion-numero").value = entradas.presion;
    return;
  }
  entradas.presion = valor;
  $("#presion").value = valor;
  $("#presion-numero").value = valor;
  clearTimeout(peticionPresion);
  peticionPresion = setTimeout(enviarEntradas, 35);
}
$("#presion").addEventListener("input", evento => ajustarPresion(Number(evento.target.value)));
$("#presion-numero").addEventListener("input", evento => {
  if (evento.target.value !== "" && evento.target.validity.valid) ajustarPresion(Number(evento.target.value));
});
$("#presion-numero").addEventListener("change", evento => ajustarPresion(evento.target.value === "" ? NaN : Number(evento.target.value)));
document.querySelectorAll("[data-presion]").forEach(boton => boton.addEventListener("click", () => ajustarPresion(Number(boton.dataset.presion))));
$("#etiqueta").addEventListener("change", evento => { entradas.etiqueta = evento.target.value; enviarEntradas(); });
// Espero la respuesta de Python antes de habilitar los controles.
async function cambiarCiclo(ruta, datos) {
  if (cambiando || !conectado || !ultimo) return;
  errorOrden = "";
  cambiando = true;
  $(".mandos").setAttribute("aria-busy", "true");
  mostrar(ultimo);
  await encolar(ruta, datos);
  cambiando = false;
  $(".mandos").setAttribute("aria-busy", "false");
  if (conectado) mostrar(ultimo);
}
$("#inicio").addEventListener("click", () => cambiarCiclo("/api/iniciar", {cliente, ia: $("#usar-ia").checked}));
$("#simular").addEventListener("click", () => cambiarCiclo("/api/simular", {cliente, ia: $("#usar-ia").checked}));
$("#reset").addEventListener("click", () => { liberar(false); cambiarCiclo("/api/restablecer", {}); });
const remoteLogoutEl = $("#remote-logout-btn");
if (remoteLogoutEl) {
  remoteLogoutEl.addEventListener("click", async () => {
    remoteLogoutEl.disabled = true;
    try {
      await fetch("/api/remote/logout", {
        method: "POST",
        headers: {"Content-Type": "application/json"},
        body: "{}",
      });
    } catch (_) {}
    window.location.replace("/remote-login");
  });
}
function parar() {
  if (!conectado) return;
  liberar(false);
  // El paro se manda sin esperar la cola.
  solicitar("/api/parar", {});
}
$("#paro").addEventListener("click", parar);
$("#usar-ia").addEventListener("change", evento => cambiarCiclo("/api/vision", {ia: evento.target.checked}));
// La imagen y la clasificación llegan desde Python.
setInterval(() => {
  if (conectado && ultimo?.ia && ultimo.camara?.lista) {
    $("#vista-camara").src = `/api/camara.jpg?t=${Date.now()}`;
  }
}, 500);

function mostrar(datos) {
  if (ultimo && (datos.version < ultimo.version || (datos.version === ultimo.version && datos.tiempo < ultimo.tiempo))) return;
  if (!ultimo || datos.version !== ultimo.version) {
    entradas.ir = Object.fromEntries(Object.entries(datos.sensores).filter(([id]) => id !== "SP").map(([id, sensor]) => [id, sensor.detecta]));
    entradas.presion = datos.sensores.SP.valor;
    entradas.etiqueta = datos.etiqueta;
    $("#presion").value = entradas.presion;
    $("#presion-numero").value = entradas.presion;
    $("#etiqueta").value = entradas.etiqueta;
  }
  ultimo = datos;
  if (datos.oee) {
    const oeeEl = $("#oee-global");
    const detEl = $("#oee-detalle");
    if (datos.oee.has_data && datos.oee.overall_pct !== null && datos.oee.overall_pct !== undefined) {
      if (oeeEl) oeeEl.textContent = `${Number(datos.oee.overall_pct).toFixed(1)}%`;
      if (detEl) detEl.textContent = `D ${datos.oee.availability_pct}% / R ${datos.oee.performance_pct}% / C ${datos.oee.quality_pct}%`;
    } else {
      if (oeeEl) oeeEl.textContent = "Sin datos";
      if (detEl) detEl.textContent = "Sin ciclos simulados";
    }
  }
  document.dispatchEvent(new CustomEvent("autopack:statechange", {detail: datos}));
  mostrarContexto(datos);
  const ajeno = datos.propietario && datos.propietario !== cliente;
  const soloLecturaRemota = Boolean(datos.remote_read_only);
  const enMantenimiento = Boolean(datos.maintenance_mode);
  const remoteLogoutBtn = $("#remote-logout-btn");
  if (remoteLogoutBtn) remoteLogoutBtn.hidden = !soloLecturaRemota;
  $("#conexion").textContent = soloLecturaRemota ? "Remoto (solo monitoreo)" : ajeno ? "Otra pestaña controla" : "Controlador conectado";
  $("#led-conexion").className = "led verde";
  $("#inicio").disabled = cambiando || soloLecturaRemota || enMantenimiento || datos.etapa !== "APAGADO";
  $("#simular").disabled = cambiando || soloLecturaRemota || enMantenimiento || datos.etapa !== "APAGADO";
  $("#reset").disabled = cambiando || soloLecturaRemota || datos.activo;
  $("#paro").disabled = soloLecturaRemota || datos.emergencia;
  document.querySelectorAll("#vista-proceso [data-ir], #vista-proceso input, #vista-proceso select, #vista-proceso [data-presion]").forEach(elemento => elemento.disabled = soloLecturaRemota || !puedeEditar());
  $("#etiqueta").disabled = soloLecturaRemota || !puedeEditar() || datos.activo || datos.ia;
  if (!cambiando) $("#usar-ia").checked = datos.ia;
  $("#usar-ia").disabled = cambiando || soloLecturaRemota || datos.activo;
  if (datos.ia) $("[data-ir=IR1]").disabled = true;
  $("#etiqueta-manual").hidden = datos.ia;
  $("#vista-camara").hidden = !datos.ia || !datos.camara?.lista;
  $("#estado-camara").hidden = !datos.ia;
  $("#estado-camara").textContent = datos.camara?.error
    ? `Error: ${datos.camara.error}` : !datos.camara?.lista ? "Cargando modelo y abriendo webcam…"
    : `Lectura: ${datos.camara.clase}, puntuación ${(datos.camara.puntuacion * 100).toFixed(0)}%, estable: ${datos.camara.estable}`;
  $("#total-cajas").textContent = datos.inventario.total;
  mostrarInventario(datos.inventario);

  const [nombre, paso, guiaBase] = etapas[datos.etapa] || [datos.etapa, -1, "Revisa el estado del proceso."];
  const guia = guiaBase.replaceAll("900", String(datos.umbral));
  const packmlTag = datos.packml?.packml_state ? ` · PackML: ${datos.packml.packml_state}` : "";
  $("#estado").textContent = `${nombre}${packmlTag}`;
  $("#estado").style.color = ["FALLO", "EMERGENCIA"].includes(datos.etapa) ? "var(--rojo)" : "var(--azul)";
  $("#modo").textContent = soloLecturaRemota ? "Remoto" : enMantenimiento ? "Mantenimiento" : (datos.modo === "csv" ? "CSV" : "Manual");
  $(".sensores > .ayuda").textContent = datos.modo === "csv"
    ? "Lecturas automáticas desde el CSV."
    : "Mantén pulsado para detectar, IR7: 0.2 s entre pulsos.";
  $("#objetivo").textContent = datos.objetivo;
  $("#umbral-escala").textContent = datos.umbral;
  if (datos.modo === "csv" && datos.activo && !["ESPERA_VISION", "ESPERA_RETIRO"].includes(datos.etapa)) {
    $("#guia").textContent = "Simulación automática en curso.";
    $("#presion").value = datos.sensores.SP.valor;
    $("#presion-numero").value = datos.sensores.SP.valor;
  } else if (datos.modo === "csv" && datos.etapa === "FINALIZADO") {
    $("#guia").textContent = datos.motivo;
  } else {
    $("#guia").textContent = datos.etapa === "APAGADO" && datos.ia
      ? "Inicia un ciclo con visión o elige Ciclo automático para simular las señales."
      : guia;
  }
  $("#vueltas").textContent = datos.vueltas;
  $("#tiempo").textContent = `${String(Math.floor(datos.tiempo / 60)).padStart(2,"0")}:${(datos.tiempo % 60).toFixed(1).padStart(4,"0")}`;
  document.querySelectorAll("#pasos li").forEach((elemento, i) => { elemento.classList.toggle("actual", i === paso); if (i === paso) elemento.setAttribute("aria-current", "step"); else elemento.removeAttribute("aria-current"); elemento.classList.toggle("completo", i < paso); });
  aviso(["FALLO", "EMERGENCIA"].includes(datos.etapa) ? [datos.motivo, guia].filter(Boolean).join(", ") : errorOrden);

  for (const [id, sensor] of Object.entries(datos.sensores)) {
    const indicador = id === "SP" ? $("#indicador-sp") : $(`[data-sensor="${id}"] .indicador`);
    indicador.classList.toggle("encendido", sensor.detecta);
    indicador.querySelector("i").className = `led ${sensor.detecta ? "verde" : "rojo"}`;
    indicador.querySelector("span").textContent = id === "SP" ? (sensor.detecta ? "Umbral alcanzado" : "Bajo umbral") : (sensor.detecta ? "Detectando" : "Libre");
    if (id !== "SP") {
      $(`[data-sensor="${id}"] .lectura b`).textContent = sensor.valor;
      $(`[data-ir="${id}"]`).setAttribute("aria-pressed", String(sensor.detecta));
    }
  }
  for (const [id, actuador] of Object.entries(datos.actuadores)) {
    const tarjeta = $(`[data-actuador="${id}"]`);
    const activo = !["DETENIDO", "RETENIDO"].includes(actuador.estado);
    tarjeta.classList.toggle("activo", activo);
    tarjeta.querySelector(".led").className = `led ${activo ? "verde" : "rojo"}`;
    tarjeta.querySelector("strong").textContent = actuador.estado.toLowerCase();
  }
  $("#detalle-servo").textContent = `${datos.servo}°`;
  $("#detalle-stepper").textContent = `${datos.stepper} pasos`;
  $("#categoria").textContent = datos.categoria;
  $("#archivo").textContent = datos.registro ? `Registro CSV: ${datos.registro}` : "Se creará un registro CSV al iniciar.";
  const huella = JSON.stringify(datos.eventos);
  if (huella !== eventosAnteriores) {
    eventosAnteriores = huella;
    $("#num-eventos").textContent = `${datos.eventos.length} EVENTOS`;
    $("#eventos").replaceChildren();
    for (const evento of [...datos.eventos].reverse()) {
      const fila = document.createElement("li");
      const tiempo = document.createElement("time");
      tiempo.textContent = `${evento.tiempo.toFixed(1)} s`;
      const mensaje = document.createElement("span");
      mensaje.textContent = evento.mensaje;
      fila.append(tiempo, mensaje);
      $("#eventos").append(fila);
    }
    if (!datos.eventos.length) { const fila = document.createElement("li"); fila.className = "vacio"; fila.textContent = "Los cambios del proceso aparecerán aquí."; $("#eventos").append(fila); }
  }
}

// Actualizo el estado de la pantalla con cadencia adaptativa (150ms activo, 800ms en reposo, pausa en segundo plano).
let pollTimer = null;
async function refrescar() {
  if (document.hidden || pendientes) return;
  if (ultimo?.activo && ultimo.modo === "csv" && ultimo.propietario === cliente) {
    encolar("/api/contacto", {cliente, version: ultimo.version});
  } else if (!$("#vista-proceso").hidden && puedeEditar()) enviarEntradas();
  else encolar("/api/estado");
}
function programarRefresco() {
  if (pollTimer) clearTimeout(pollTimer);
  if (document.hidden) return;
  const intervalo = ultimo?.activo ? 150 : 800;
  pollTimer = setTimeout(async () => {
    pollTimer = null;
    await refrescar();
    programarRefresco();
  }, intervalo);
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) {
    refrescar();
    programarRefresco();
  }
});
solicitar("/api/estado").then(programarRefresco);

// El contacto se manda aparte para que no espere otras peticiones.
let contactoPendiente = false;
setInterval(async () => {
  if (contactoPendiente || !ultimo?.activo || ultimo.propietario !== cliente) return;
  contactoPendiente = true;
  const abortar = new AbortController();
  const limite = setTimeout(() => abortar.abort(), 1500);
  try {
    const respuesta = await fetch("/api/contacto", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({cliente, version: ultimo.version}), signal: abortar.signal,
    });
    await respuesta.arrayBuffer();
  } catch (_) {
    // Si no vuelve el contacto, el servidor pide paro.
  } finally {
    clearTimeout(limite);
    contactoPendiente = false;
  }
}, 500);


// Muestro los envíos y eventos que devuelve el servidor.
let inventarioAnterior = "";
function mostrarInventario(inventario) {
  $("#conteo-nav").textContent = inventario.total;
  const huella = JSON.stringify(inventario.categorias);
  if (huella === inventarioAnterior) return;
  inventarioAnterior = huella;
  const filas = Object.entries(inventario.categorias).map(([tipo, cantidad]) => {
    const fila = document.createElement("li");
    const nombre = document.createElement("span");
    const total = document.createElement("strong");
    nombre.textContent = tipo; total.textContent = cantidad;
    fila.append(nombre, total); return fila;
  });
  if (!filas.length) {
    const vacio = document.createElement("li");
    vacio.className = "vacio"; vacio.textContent = "Todavía no hay cajas registradas.";
    filas.push(vacio);
  }
  $("#inventario-tipos").replaceChildren(...filas);
}
function mostrarContexto(datos) {
  document.body.dataset.etapa = datos.etapa;
  const imagen = datos.ia && datos.camara?.lista;
  $("#camera-placeholder").hidden = Boolean(imagen);
  $("#camera-titulo").textContent = !datos.ia ? "Cámara desactivada" : datos.camara?.error ? "Cámara no disponible" : "Preparando la cámara";
  $("#camera-ayuda").textContent = !datos.ia ? datos.modo === "csv" ? "Este lote utiliza los colores definidos en el CSV." : "Activa la webcam o selecciona una etiqueta para la prueba manual." : datos.camara?.error ? "Revisa el mensaje de la cámara antes de continuar." : "Cargando el modelo de clasificación…";
  $("#simular-texto").textContent = datos.ia ? "Ciclo automático" : "Simular CSV";
  $("#simular").title = datos.ia ? "Ciclo automático con cajas detectadas por la webcam" : "Procesa el lote CSV configurado sin webcam";
}
for (const tab of pestanas) tab.addEventListener("click", () => {
  const views = {
    "pestana-proceso": ["Proceso", "Supervisión del ciclo de emplayado"],
    "pestana-operaciones": ["Operaciones", "Inspección visual, órdenes y eventos del banco"],
    "pestana-configuracion": ["Configuración", "Conexión de PostgreSQL y preferencias locales"],
    "pestana-inventario": ["Registro de envíos", "Cajas completadas y registro del ciclo"],
    "pestana-calibracion": ["Calibración", "Categorías, imágenes y entrenamiento local"],
    "diagnostics-tab": ["Diagnóstico", "Simulación aislada, alarmas y revisión de ciclos"],
  };
  const [title, subtitle] = views[tab.id];
  const operations = tab.id === "pestana-operaciones";
  $("#titulo-vista").textContent = title;
  document.title = `AutoPack | ${title}`;
  $("#subtitulo-vista").textContent = subtitle;
  document.body.classList.toggle("operations-active", operations);
  document.body.classList.toggle("diagnostics-active", tab.id === "diagnostics-tab");
});
if (new URLSearchParams(window.location.search).get("vista") === "operaciones") {
  $("#pestana-operaciones").click();
}
