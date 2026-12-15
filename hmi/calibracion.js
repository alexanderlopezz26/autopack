const $cal = selector => document.querySelector(selector);
const calibrationProfiles = [...document.querySelectorAll("[data-profile]")];
let calibrationProfile = "producto";
let calibrationStates = {};
let calibrationLoading = false;
let uploadingImages = false;

function calibrationBase(profile = calibrationProfile) {
  return profile === "calidad" ? "/api/calibracion/calidad" : "/api/calibracion";
}

async function calibrationAPI(action = "", data, profile = calibrationProfile) {
  const endpoint = calibrationBase(profile) + (action ? `/${action}` : "");
  const response = await fetch(endpoint, data ? {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data),
  } : {});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "No se pudo completar la calibración");
  return result;
}

function renderCalibrationMetrics(state) {
  const list = $cal("#cal-metricas");
  const metrics = state.validacion;
  list.replaceChildren();
  if (metrics) {
    const entries = [
      ["Acierto de validación", `${(metrics.accuracy * 100).toFixed(0)}%`],
    ];
    if (calibrationProfile === "calidad") {
      entries.push(["Defectos marcados conformes", `${(metrics.tasa_falsa_conformidad * 100).toFixed(0)}%`]);
      for (const [name, result] of Object.entries(metrics.categorias ?? {})) {
        entries.push([`Acierto, ${state.categorias.find(category => category.id === name)?.nombre ?? name}`,
          `${(result.recall * 100).toFixed(0)}% (${result.aciertos}/${result.muestras})`]);
      }
    }
    for (const [label, value] of entries) {
      const wrapper = document.createElement("div");
      const term = document.createElement("dt"); term.textContent = label;
      const description = document.createElement("dd"); description.textContent = value;
      wrapper.append(term, description); list.append(wrapper);
    }
    list.hidden = false;
  } else {
    const latest = state.metricas;
    if (latest) {
      for (const [key, value] of Object.entries(latest)) {
        const wrapper = document.createElement("div");
        const term = document.createElement("dt"); term.textContent = key.replaceAll("_", " ");
        const description = document.createElement("dd"); description.textContent = Number(value).toFixed(3);
        wrapper.append(term, description); list.append(wrapper);
      }
      list.hidden = false;
    } else list.hidden = true;
  }
}

function renderCalibrationClasses(state) {
  const selected = $cal("#cal-categoria").value;
  const choices = $cal("#cal-categoria");
  const rows = $cal("#cal-conteos");
  choices.replaceChildren(); rows.replaceChildren();
  for (const category of state.categorias) {
    choices.add(new Option(category.nombre, category.id));
    const row = document.createElement("li");
    const description = document.createElement("span");
    const name = document.createElement("strong"); name.textContent = category.nombre;
    const count = document.createElement("small"); count.textContent = `${category.imagenes} imágenes guardadas`;
    description.append(name, count); row.append(description);
    if (calibrationProfile === "calidad" && category.id !== "conforme") {
      const remove = document.createElement("button");
      remove.type = "button"; remove.textContent = "Quitar";
      remove.setAttribute("aria-label", `Quitar la clase ${category.nombre} y sus imágenes`);
      remove.addEventListener("click", () => calibrationAction(() => calibrationAPI("eliminar_categoria", {id: category.id})));
      row.append(remove);
    }
    rows.append(row);
  }
  if (state.categorias.some(category => category.id === selected)) choices.value = selected;
  updateSelectedImageCount();
}

function updateSelectedImageCount() {
  const state = calibrationStates[calibrationProfile];
  const selected = state?.categorias.find(category => category.id === $cal("#cal-categoria").value);
  $cal("#cal-image-count").textContent = selected ? `${selected.imagenes} guardadas` : "";
}

function updateCalibrationCopy(state) {
  const quality = calibrationProfile === "calidad";
  $cal("#cal-profile-help").textContent = quality
    ? "Entrena una clase conforme y las clases de defecto que quieras detectar. La clasificación de caja permanece independiente."
    : "Entrena los colores y la clase de fondo vacío que usa la webcam.";
  $cal("#cal-data-title").textContent = quality ? "Clases de calidad e imágenes" : "Clases e imágenes";
  $cal("#cal-data-help").textContent = quality
    ? "Incluye fotos de cajas conformes y varios ejemplos de cada defecto. Puedes quitar las clases que no use tu proceso."
    : "Elige una clase, selecciona varias imágenes y guárdalas juntas.";
  $cal("#cal-add-class-title").textContent = quality ? "Añadir una clase de defecto" : "Añadir un tipo de caja";
  $cal("#cal-id").placeholder = quality ? "cinta_abierta" : "etiqueta_nueva";
  $cal("#cal-nombre").placeholder = quality ? "Cinta abierta" : "Etiqueta nueva";
  $cal("#cal-trainer-title").textContent = quality ? "Detección y validación de defectos" : "Entrenamiento y validación";
  $cal("#cal-trainer-help").textContent = quality
    ? "Se reserva una parte de cada clase para validación. Usa al menos cinco imágenes por clase; se recomiendan diez o más, variadas y de distintas sesiones."
    : "Se reserva una parte de cada clase para una primera comprobación. Usa fotos distintas, con variaciones de posición e iluminación.";
  $cal("#cal-safety-note").textContent = quality
    ? "Una predicción dudosa envía la caja a revisión. El candidato solo se activa con al menos 80 % de acierto y ningún defecto clasificado como conforme en la validación. Esto no sustituye la evaluación con fotos reales de otras sesiones."
    : "Aplicar cambia solo el clasificador de la webcam. El clasificador de calidad mantiene su propia versión.";
  $cal("#cal-entrenar").textContent = quality ? "Entrenar modelo de calidad" : "Entrenar candidato";
  $cal("#cal-aplicar").textContent = quality ? "Activar modelo validado" : "Aplicar candidato";
  const noVision = state && !state.vision_disponible;
  const runtime = $cal("#cal-vision-runtime");
  runtime.hidden = !noVision;
  if (noVision) runtime.textContent = "Este entorno puede preparar las categorías y guardar imágenes, pero no incluye TensorFlow para entrenar y ejecutar la visión. Inicia AutoPack con el entorno de visión indicado en la guía del proyecto.";
}

async function updateCalibration() {
  if (calibrationLoading) return;
  const profile = calibrationProfile;
  calibrationLoading = true;
  try {
    const state = await calibrationAPI("", undefined, profile);
    const previous = calibrationStates[profile];
    if (profile !== calibrationProfile) {
      calibrationStates[profile] = state;
      return;
    }
    if (!previous || JSON.stringify(previous.categorias) !== JSON.stringify(state.categorias)) renderCalibrationClasses(state);
    calibrationStates[profile] = state;
    updateCalibrationCopy(state);
    const quality = profile === "calidad";
    if (state.version_activa) {
      $cal("#cal-model-state").dataset.state = "active";
      $cal("#cal-model-label").textContent = quality
        ? `Modelo de calidad activo, ${state.version_activa.slice(0, 8)}`
        : `Clasificador de cajas activo, ${state.version_activa.slice(0, 8)}`;
    } else {
      $cal("#cal-model-state").dataset.state = "inactive";
      $cal("#cal-model-label").textContent = quality ? "Sin modelo de defectos activo" : "Clasificador base de cajas en uso";
    }
    $cal("#cal-estado").textContent = state.mensaje;
    renderCalibrationMetrics(state);
    const locked = Boolean(ultimo?.activo || state.fase === "entrenando" || uploadingImages || !conectado);
    document.querySelectorAll("#vista-calibracion input, #vista-calibracion select, #vista-calibracion button")
      .forEach(element => element.disabled = locked || (element.id === "cal-entrenar" && !state.vision_disponible));
    const validation = state.validacion;
    const safeToApply = !quality || (validation?.accuracy >= 0.8 && validation?.tasa_falsa_conformidad === 0);
    $cal("#cal-aplicar").disabled = locked || state.fase !== "terminado" || !safeToApply;
  } catch (error) {
    if (profile === calibrationProfile) $cal("#cal-error").textContent = error.message;
  } finally {
    calibrationLoading = false;
    if (profile !== calibrationProfile) updateCalibration();
  }
}

async function calibrationAction(action) {
  $cal("#cal-error").textContent = "";
  try { await action(); } catch (error) { $cal("#cal-error").textContent = error.message; }
  await updateCalibration();
}

function selectCalibrationProfile(profile, focus = false) {
  calibrationProfile = profile;
  for (const button of calibrationProfiles) {
    const selected = button.dataset.profile === profile;
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
  }
  $cal("#calibration-workspace").setAttribute("aria-labelledby", profile === "calidad" ? "cal-profile-quality" : "cal-profile-product");
  const state = calibrationStates[profile];
  if (state) renderCalibrationClasses(state);
  else {
    $cal("#cal-categoria").replaceChildren();
    $cal("#cal-conteos").replaceChildren();
    $cal("#cal-image-count").textContent = "";
  }
  updateCalibrationCopy(state);
  if (focus) calibrationProfiles.find(button => button.dataset.profile === profile)?.focus();
  updateCalibration();
}

calibrationProfiles.forEach((button, index) => {
  button.addEventListener("click", () => selectCalibrationProfile(button.dataset.profile));
  button.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const next = event.key === "Home" ? 0 : event.key === "End" ? calibrationProfiles.length - 1
      : (index + (event.key === "ArrowRight" ? 1 : -1) + calibrationProfiles.length) % calibrationProfiles.length;
    selectCalibrationProfile(calibrationProfiles[next].dataset.profile, true);
  });
});

$cal("#cal-categoria").addEventListener("change", updateSelectedImageCount);
$cal("#cal-categoria-guardar").addEventListener("click", () => calibrationAction(async () => {
  const id = $cal("#cal-id").value.trim().toLowerCase();
  await calibrationAPI("categoria", {id, nombre: $cal("#cal-nombre").value});
  $cal("#cal-categoria").value = id;
  $cal("#cal-id").value = "";
  $cal("#cal-nombre").value = "";
}));
$cal("#cal-subir").addEventListener("click", () => calibrationAction(async () => {
  const files = [...$cal("#cal-imagenes").files];
  const profile = calibrationProfile;
  const category = $cal("#cal-categoria").value;
  if (!files.length) throw new Error("Selecciona al menos una imagen");
  uploadingImages = true;
  calibrationProfiles.forEach(button => button.disabled = true);
  try {
    for (let index = 0; index < files.length; index++) {
      if (files[index].size > 6 * 1024 * 1024) throw new Error("Cada imagen debe pesar como máximo 6 MB");
      $cal("#cal-upload-status").textContent = `Guardando imagen ${index + 1} de ${files.length}`;
      const encoded = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(new Error("No se pudo leer el archivo"));
        reader.readAsDataURL(files[index]);
      });
      await calibrationAPI("imagen", {categoria: category, imagen: encoded}, profile);
    }
    $cal("#cal-imagenes").value = "";
    $cal("#cal-upload-status").textContent = `${files.length} ${files.length === 1 ? "imagen guardada" : "imágenes guardadas"}`;
  } finally {
    uploadingImages = false;
    calibrationProfiles.forEach(button => button.disabled = false);
  }
}));
$cal("#cal-entrenar").addEventListener("click", () => calibrationAction(async () => {
  const quality = calibrationProfile === "calidad";
  if (!confirm(quality
    ? "¿Entrenar el candidato de calidad? No se activará hasta superar los controles de validación."
    : "¿Entrenar un candidato de cajas? El modelo activo permanecerá hasta que lo apliques.")) return;
  const profileNameInput = $cal("#cal-perfil-nombre");
  await calibrationAPI("entrenar", {
    epocas: Number($cal("#cal-epocas").value), lote: Number($cal("#cal-lote").value), tasa: Number($cal("#cal-tasa").value),
    nombre_perfil: profileNameInput ? profileNameInput.value.trim() : "",
  });
}));
$cal("#cal-aplicar").addEventListener("click", () => calibrationAction(async () => {
  if (confirm("¿Activar este modelo? El ciclo actual debe estar detenido.")) await calibrationAPI("aplicar", {});
}));
setInterval(() => { if (!$cal("#vista-calibracion").hidden) updateCalibration(); }, 1200);
$cal("#pestana-calibracion").addEventListener("click", updateCalibration);
