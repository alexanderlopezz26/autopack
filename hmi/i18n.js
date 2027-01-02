(() => {
  "use strict";

  const STORAGE_KEY = "autopack.lang.preference";
  const VALID_LANGS = new Set(["es", "en"]);

  const DICT = {
    es: {
      "selector.language": "Idioma",
      "selector.language.aria": "Idioma de la interfaz",
      "selector.theme": "Tema",
      "selector.theme.aria": "Tema de apariencia",
      "theme.system": "Sistema",
      "theme.light": "Claro",
      "theme.dark": "Oscuro",
      "remote.title": "AutoPack | Acceso remoto",
      "remote.heading": "AutoPack Remoto",
      "remote.badge": "Solo monitoreo remoto",
      "remote.intro": "Introduce el PIN de 6 dígitos que muestra AutoPack en la PC para abrir la HMI de forma segura.",
      "remote.pin.label": "PIN de sesión",
      "remote.submit": "Entrar a la HMI",
      "remote.verifying": "Verificando PIN…",
      "remote.security_note": "Sesión de solo lectura por HTTPS: los mandos de maquinaria, calibración y configuración local permanecen bloqueados.",
      "remote.error.empty": "Introduce el PIN.",
      "remote.error.invalid": "PIN incorrecto.",
      "remote.error.rate_limit": "Demasiados intentos. Espera 5 minutos.",
      "remote.error.network": "No se pudo conectar con AutoPack.",
    },
    en: {
      "selector.language": "Language",
      "selector.language.aria": "Interface language",
      "selector.theme": "Theme",
      "selector.theme.aria": "Appearance theme",
      "theme.system": "System",
      "theme.light": "Light",
      "theme.dark": "Dark",
      "remote.title": "AutoPack | Remote Access",
      "remote.heading": "AutoPack Remote",
      "remote.badge": "Read-only remote monitoring",
      "remote.intro": "Enter the 6-digit PIN shown by AutoPack on the PC to securely open the HMI.",
      "remote.pin.label": "Session PIN",
      "remote.submit": "Open HMI",
      "remote.verifying": "Verifying PIN…",
      "remote.security_note": "Read-only HTTPS session: machinery controls, calibration, and local settings remain locked.",
      "remote.error.empty": "Enter the PIN.",
      "remote.error.invalid": "Incorrect PIN.",
      "remote.error.rate_limit": "Too many attempts. Wait 5 minutes.",
      "remote.error.network": "Could not connect to AutoPack.",
    },
  };

  // Exact Spanish -> English phrase map for static HTML and dynamic HMI messages.
  const PHRASE_MAP = {
    // Document titles & branding
    "AutoPack | HMI alternativa": "AutoPack | Alternative HMI",
    "AutoPack | Acceso remoto": "AutoPack | Remote Access",
    "Estación de emplayado": "Stretch-wrapping station",
    "Navegación principal": "Main navigation",
    "Vistas de AutoPack": "AutoPack views",

    // Sidebar tabs & header tools
    "Proceso": "Process",
    "Operaciones": "Operations",
    "Registro de envíos": "Shipment Log",
    "Calibración": "Calibration",
    "Diagnóstico": "Diagnostics",
    "Configuración": "Settings",
    "Conectando…": "Connecting…",
    "Conectado": "Connected",
    "Desconectado": "Disconnected",
    "Sin conexión": "Disconnected",
    "Controlador conectado": "Controller connected",
    "Tema": "Theme",
    "Tema de apariencia": "Appearance theme",
    "Idioma": "Language",
    "Idioma de la interfaz": "Interface language",
    "Sistema": "System",
    "Claro": "Light",
    "Oscuro": "Dark",
    "Manual": "Manual",
    "Automático": "Automatic",
    "Simulación CSV": "CSV Simulation",
    "Visión IA": "AI Vision",

    // View subtitles
    "Supervisión del ciclo de emplayado": "Wrapping cycle supervision",
    "Cajas completadas y registro del ciclo": "Completed boxes and cycle log",
    "Categorías, imágenes y entrenamiento local": "Categories, images, and local training",
    "Inspección visual, órdenes y eventos del banco": "Visual inspection, orders, and bench events",
    "Conexión de PostgreSQL y preferencias locales": "PostgreSQL connection and local preferences",
    "Simulación aislada, alarmas y revisión de ciclos": "Isolated simulation, alarms, and cycle review",

    // Main controls & summary
    "Mandos del sistema": "System controls",
    "Iniciar ciclo": "Start cycle",
    "Simular CSV": "Simulate CSV",
    "Procesa el lote CSV configurado sin webcam": "Processes the configured CSV batch without a webcam",
    "Restablecer": "Reset",
    "Paro de emergencia": "Emergency stop",
    "Resumen del ciclo": "Cycle summary",
    "Preparando conexión": "Preparing connection",
    "Esperando al controlador…": "Waiting for controller…",
    "Vueltas de emplaye": "Wrapping turns",
    "Tiempo del ciclo": "Cycle time",
    "Secuencia del proceso": "Process sequence",
    "Transporte": "Transport",
    "Sujeción": "Clamping",
    "Colocar film": "Apply film",
    "Emplayado": "Wrapping",
    "Corte": "Cutting",
    "Salida": "Exit",

    // Walkthrough
    "Recorrido guiado de una caja": "Guided box walkthrough",
    "Observa el movimiento, las señales y los actuadores durante las seis etapas": "Observe motion, signals, and actuators across all six stages",
    "Progreso del recorrido": "Walkthrough progress",
    "Vista guiada": "Guided view",
    "Proceso en vivo": "Live process",
    "Esquema animado de la estación de emplayado": "Animated diagram of the wrapping station",
    "Caja recorriendo la estación de emplayado": "Box moving through the wrapping station",
    "La caja avanza por la banda, se centra, se sujeta, recibe film, se emplaya y se dirige a la salida. Los indicadores reflejan las señales y actuadores del proceso.": "The box moves along the conveyor, centers, clamps, receives film, wraps, and exits. Indicators reflect process signals and actuators.",
    "Medicamentos en caja": "Boxed medication",
    "Visión": "Vision",
    "Enlace": "Link",
    "PRESIÓN": "PRESSURE",
    "Entrada": "Entry",
    "Centrado": "Centering",
    "Film": "Film",
    "SECUENCIA DE TRANSPORTE Y EMPLAYADO": "TRANSPORT AND WRAPPING SEQUENCE",
    "Recepción": "Receiving",
    "1. Transporte de entrada": "1. Entry transport",
    "2. Clasificación y centrado": "2. Classification and centering",
    "3. Elevación de la caja": "3. Box lifting",
    "4. Colocación del film": "4. Film application",
    "5. Vueltas y corte": "5. Turns and cutting",
    "6. Descenso y salida": "6. Lowering and exit",
    "IR1 detecta la caja y la banda MB la traslada hacia IR2.": "IR1 detects the box and conveyor MB moves it toward IR2.",
    "IR1 confirma la caja y MB la desplaza hacia la estación. IR2 confirma el punto de centrado.": "IR1 confirms the box and MB moves it to the station. IR2 confirms the centering point.",
    "La visión comprueba la etiqueta seleccionada. Cuando IR2 confirma el centro, MB se detiene para continuar con seguridad.": "Vision verifies the selected label. When IR2 confirms centering, MB stops to continue safely.",
    "SP debe superar el umbral de presión. AL eleva la caja y mantiene la posición antes de aplicar el film.": "SP must exceed the pressure threshold. AL lifts the box and holds position before applying film.",
    "ST avanza y regresa con el film. S1 abre la pinza para soltarlo; SP mantiene la caja sujeta.": "ST advances and returns with film. S1 opens the gripper to release it; SP keeps the box clamped.",
    "AL baja la caja. IR2 confirma el retorno a la banda; MB la traslada hasta que IR6 confirma la salida.": "AL lowers the box. IR2 confirms return to the conveyor; MB moves it until IR6 confirms exit.",
    "Sensores y visión": "Sensors & vision",
    "Actuadores": "Actuators",
    "Anterior": "Previous",
    "Reproducir secuencia": "Play sequence",
    "Pausar secuencia": "Pause sequence",
    "Siguiente etapa": "Next stage",
    "Siguiente": "Next",
    "Reiniciar": "Restart",
    "Vista didáctica; no envía órdenes al controlador.": "Educational view; does not send commands to the controller.",
    "Cuando el proceso está activo, el esquema sigue el estado real del simulador. En reposo, puedes recorrer la secuencia de referencia sin modificar el controlador.": "When the process is active, the diagram follows the live simulator state. At rest, you can step through the reference sequence without modifying the controller.",
    "Aplicación": "Application",
    "Aplicación de film": "Film application",
    "Banda transportadora": "Conveyor belt",
    "Brazo portapelícula": "Film carrier arm",
    "Caja rechazada": "Box rejected",
    "Ciclo completado": "Cycle completed",
    "Colocación de film": "Film placement",
    "Elevación y sujeción": "Lifting and clamping",
    "Esperando caja": "Waiting for box",
    "Estación en reposo": "Station idle",
    "Estado del controlador": "Controller status",
    "Hilo de corte": "Cutting wire",
    "Inspección": "Inspection",
    "Inspección de etiqueta": "Label inspection",
    "Inspección pendiente": "Inspection pending",
    "Las entradas proceden de la secuencia CSV.": "Inputs come from the CSV sequence.",
    "Las entradas se reciben desde el panel de sensores.": "Inputs are received from the sensor panel.",
    "Liberación de film": "Film release",
    "Preparación de descenso": "Preparing lowering",
    "Preparación de salida": "Preparing exit",
    "Preparación del giro": "Preparing rotation",
    "Presión": "Pressure",
    "Proceso detenido": "Process stopped",
    "Pulso de giro": "Rotation pulse",
    "Retorno del brazo": "Arm return",
    "Sujeción del film": "Film clamping",
    "Transportando al centro": "Transporting to center",
    "Transporte a salida": "Transporting to exit",

    // Sensors, Vision, Actuators panels
    "Sensores": "Sensors",
    "Entradas": "Inputs",
    "Salidas": "Outputs",
    "Mantén pulsado para detectar, IR7: 0.2 s entre pulsos.": "Press and hold to detect, IR7: 0.2 s between pulses.",
    "Lecturas automáticas desde el CSV.": "Automatic readings from CSV.",
    "Entrada de caja": "Box entry",
    "Centrado / descenso": "Centering / lowering",
    "Conteo de vueltas": "Turn counter",
    "Salida de caja": "Box exit",
    "Libre": "Clear",
    "Detectado": "Detected",
    "Detectada": "Detected",
    "Detectar": "Detect",
    "Presión de sujeción": "Clamping pressure",
    "Bajo umbral": "Below threshold",
    "En umbral": "At threshold",
    "Sobre umbral": "Above threshold",
    "Presión en ADC": "Pressure in ADC",
    "Valor numérico de presión": "Numeric pressure value",
    "Umbral": "Threshold",
    "Liberar, 0": "Release, 0",
    "Umbral, 900": "Threshold, 900",
    "Sujetar, 950": "Clamp, 950",
    "Webcam": "Webcam",
    "Usar visión artificial con webcam": "Use computer vision with webcam",
    "Cámara desactivada": "Camera disabled",
    "Cámara no disponible": "Camera unavailable",
    "Activa la webcam o selecciona una etiqueta para la prueba manual.": "Enable the webcam or select a label for manual testing.",
    "Vista actual de la webcam": "Current webcam view",
    "Etiqueta de prueba": "Test label",
    "Roja, Medicamentos en caja": "Red, Boxed medication",
    "Azul, Ampolletas": "Blue, Ampoules",
    "Verde, Soluciones": "Green, Solutions",
    "Caja sin etiqueta": "Unlabeled box",
    "Desconocida, Provocar rechazo": "Unknown, Trigger rejection",
    "Clasificación": "Classification",
    "Pendiente": "Pending",
    "Pendiente de clasificación": "Pending classification",
    "Sin caja": "No box",
    "Motor de emplaye": "Wrapping motor",
    "Actuador lineal": "Linear actuator",
    "Hilo de nicrom": "Nichrome wire",
    "Servo de pinza": "Gripper servo",
    "Stepper del brazo": "Arm stepper",
    "Detenido": "Stopped",
    "Activo": "Active",
    "Retenido": "Held",
    "Abierto": "Open",
    "Cerrado": "Closed",

    // Live process states & guides (app.js)
    "Listo para comenzar": "Ready to start",
    "Listo para iniciar un ciclo manual": "Ready to start a manual cycle",
    "Elige Iniciar ciclo para operar manualmente o Simular CSV para un lote.": "Choose Start cycle to operate manually or Simulate CSV for a batch.",
    "Inicia un ciclo con visión o elige Ciclo automático para simular las señales.": "Start a vision cycle or choose Automatic cycle to simulate signals.",
    "Ciclo automático": "Automatic cycle",
    "Ciclo automático con cajas detectadas por la webcam": "Automatic cycle with webcam-detected boxes",
    "Ciclo terminado. Pulsa Restablecer para preparar la siguiente caja.": "Cycle finished. Press Reset to prepare the next box.",
    "Pulsa Restablecer para preparar otro ciclo.": "Press Reset to prepare another cycle.",
    "Acercando film": "Approaching film",
    "Bajando caja": "Lowering box",
    "Elevando caja": "Lifting box",
    "Colocando film": "Applying film",
    "Cortando film": "Cutting film",
    "Retornando brazo": "Returning arm",
    "Preparando descenso": "Preparing lowering",
    "Preparando giro": "Preparing rotation",
    "Preparando la cámara": "Preparing camera",
    "Preparando salida": "Preparing exit",
    "Retira la caja": "Remove box",
    "Esperando caja en webcam": "Waiting for box on webcam",
    "Fallo de proceso": "Process fault",
    "Otra pestaña controla": "Controlled by another tab",
    "Cargando el modelo de clasificación…": "Loading classification model…",
    "Cargando modelo y abriendo webcam…": "Loading model and opening webcam…",
    "Comprobando la etiqueta de prueba seleccionada.": "Checking the selected test label.",
    "Caja registrada. Muestra el fondo vacío y después presenta la siguiente caja.": "Box recorded. Show empty background, then present the next box.",
    "Caja sobre la banda. Mantén IR6 libre hasta que comience el transporte.": "Box on conveyor. Keep IR6 clear until transport starts.",
    "El brazo está detenido. El motor de emplaye se activará enseguida.": "Arm is stopped. Wrapping motor will start shortly.",
    "El brazo lleva el film a la caja. Conserva SP en 900 o más.": "Arm brings film to the box. Keep SP at 900 or higher.",
    "El corte terminó. IR2 debe estar libre antes de iniciar el descenso.": "Cut completed. IR2 must be clear before lowering starts.",
    "El servo abre la pinza para liberar el film.": "Servo opens the gripper to release the film.",
    "El stepper vuelve al origen. Conserva la presión.": "Stepper returns to home. Maintain pressure.",
    "Esperando 2 segundos antes de abrir la pinza.": "Waiting 2 seconds before opening the gripper.",
    "Este lote utiliza los colores definidos en el CSV.": "This batch uses the colors defined in the CSV.",
    "Hilo de nicrom activo durante 2 segundos. El giro permanece detenido.": "Nichrome wire active for 2 seconds. Rotation remains stopped.",
    "La imagen no se muestra hasta recuperar la conexión.": "Image will not display until connection is restored.",
    "La pinza cierra antes del corte.": "Gripper closes before cutting.",
    "La presión debe ser un número entero entre 0 y 4095 ADC.": "Pressure must be an integer between 0 and 4095 ADC.",
    "No se pudo completar la orden": "Could not complete the command",
    "Presenta una caja. Nada o una lectura inestable no inician el ciclo.": "Present a box. Empty view or unstable readings will not start the cycle.",
    "Pulsa IR2 para centrar la caja y detener la banda. Puedes soltar IR1.": "Press IR2 to center the box and stop the conveyor. You can release IR1.",
    "Pulsa IR2 para confirmar que la caja volvió a la banda. Ya puedes bajar SP a 0.": "Press IR2 to confirm the box returned to the conveyor. You can lower SP to 0.",
    "Pulsa IR6 para detectar la caja en la salida y completar el ciclo.": "Press IR6 to detect the box at exit and complete the cycle.",
    "Pulsa y suelta IR7 una vez por vuelta. Mantén SP sobre el umbral.": "Press and release IR7 once per turn. Keep SP above threshold.",
    "Revisa el estado del proceso.": "Check process status.",
    "Revisa el mensaje de la cámara antes de continuar.": "Check the camera message before continuing.",
    "Revisa el último evento. Restablece las entradas antes de iniciar otro ciclo.": "Review the last event. Reset inputs before starting another cycle.",
    "No hay comunicación con Python. Si había un ciclo activo, el servidor lo detiene al perder contacto. Mantén abierta la ventana de iniciar_hmi.bat.": "No communication with Python. If a cycle was active, the server stops it on lost contact.",

    // Shipment Log / Inventory
    "Cajas completadas": "Completed boxes",
    "envíos registrados": "shipments logged",
    "Todavía no hay cajas registradas.": "No boxes logged yet.",
    "Solo se registra una caja al completar el ciclo. Las ejecuciones sin webcam se identifican como simuladas en el CSV.": "A box is logged only upon cycle completion. Runs without a webcam are marked as simulated in the CSV.",
    "Historial de esta ejecución": "Current session history",
    "Registro de eventos": "Event log",
    "Los cambios del proceso aparecerán aquí.": "Process changes will appear here.",
    "Se creará un registro CSV al iniciar.": "A CSV log will be created on start.",

    // Calibration
    "Visión artificial": "Computer vision",
    "Entrena las clases que necesita tu estación": "Train the classes your station needs",
    "Separa la clasificación de cajas del control de calidad. Cada modelo mantiene sus propias imágenes y versión activa.": "Separate box classification from quality control. Each model maintains its own images and active version.",
    "Tipo de calibración": "Calibration type",
    "Clasificación de cajas": "Box classification",
    "No conformidades": "Non-conformances",
    "Entrena los colores y la clase de fondo vacío que usa la webcam.": "Train the colors and empty-background class used by the webcam.",
    "Entrena una clase conforme y las clases de defecto que quieras detectar. La clasificación de caja permanece independiente.": "Train a conforming class and the defect classes you want to detect. Box classification remains independent.",
    "Clases e imágenes": "Classes & images",
    "Clases de calidad e imágenes": "Quality classes & images",
    "Elige una clase, selecciona varias imágenes y guárdalas juntas.": "Choose a class, select multiple images, and save them together.",
    "Incluye fotos de cajas conformes y varios ejemplos de cada defecto. Puedes quitar las clases que no use tu proceso.": "Include photos of conforming boxes and several examples of each defect. You can remove classes your process does not use.",
    "Clase seleccionada": "Selected class",
    "Selecciona imágenes para esta clase": "Select images for this class",
    "JPEG, PNG o WebP. Hasta 6 MB cada una.": "JPEG, PNG, or WebP. Up to 6 MB each.",
    "Guardar imágenes": "Save images",
    "Clases y muestras": "Classes and samples",
    "Añadir un tipo de caja": "Add a box type",
    "Añadir una clase de defecto": "Add a defect class",
    "Identificador": "Identifier",
    "Nombre visible": "Display name",
    "Añadir clase": "Add class",
    "Entrenamiento y validación": "Training & validation",
    "Detección y validación de defectos": "Defect detection & validation",
    "El sistema reserva imágenes para una primera comprobación. Usa fotos distintas, con variaciones de posición e iluminación.": "The system reserves images for initial verification. Use varied photos with different positions and lighting.",
    "Se reserva una parte de cada clase para una primera comprobación. Usa fotos distintas, con variaciones de posición e iluminación.": "Part of each class is reserved for initial verification. Use varied photos with different positions and lighting.",
    "Se reserva una parte de cada clase para validación. Usa al menos cinco imágenes por clase; se recomiendan diez o más, variadas y de distintas sesiones.": "Part of each class is reserved for validation. Use at least five images per class; ten or more varied images from different sessions are recommended.",
    "Sin modelo de defectos activo": "No active defect model",
    "Clasificador base de cajas en uso": "Default box classifier in use",
    "Prepara imágenes para cada clase.": "Prepare images for each class.",
    "Parámetros de entrenamiento y perfil": "Training parameters & profile",
    "Nombre del perfil (opcional)": "Profile name (optional)",
    "Ej. Cajas farmacéuticas v2": "e.g. Pharma boxes v2",
    "Épocas": "Epochs",
    "Tamaño de lote": "Batch size",
    "Tasa de aprendizaje": "Learning rate",
    "Entrenar candidato": "Train candidate",
    "Entrenar modelo de calidad": "Train quality model",
    "Activar modelo validado": "Activate validated model",
    "Aplicar candidato": "Apply candidate",
    "En calidad, una predicción dudosa envía la caja a revisión. Solo se activa un candidato con al menos 80 % de acierto y ningún defecto clasificado como conforme en su conjunto de validación. La validación con fotos reales de otras sesiones sigue siendo necesaria.": "In quality control, an uncertain prediction sends the box for review. A candidate is activated only with at least 80% accuracy and zero defects classified as conforming on its validation set. Real-world validation with photos from other sessions is still required.",
    "Aplicar cambia solo el clasificador de la webcam. El clasificador de calidad mantiene su propia versión.": "Applying changes only the webcam classifier. The quality classifier keeps its own version.",
    "Acierto de validación": "Validation accuracy",
    "Defectos marcados conformes": "Defects marked conforming",
    "Selecciona al menos una imagen": "Select at least one image",
    "Cada imagen debe pesar como máximo 6 MB": "Each image must be at most 6 MB",
    "No se pudo completar la calibración": "Could not complete calibration",
    "No se pudo leer el archivo": "Could not read file",
    "Etiqueta nueva": "New label",

    // Operations
    "Sin conectar": "Not connected",
    "Secciones de operaciones": "Operations sections",
    "Retrabajos": "Reworks",
    "Liberaciones": "Releases",
    "Órdenes y banco": "Orders & bench",
    "Visión artificial, pruebas controladas": "Computer vision, controlled tests",
    "Diagnóstico visual de cajas": "Visual box diagnostics",
    "Banco de cuatro casos": "Four-case test bench",
    "Comprueba una etiqueta correcta y tres defectos conocidos. La inspección se ejecuta automáticamente al abrir esta sección; no necesita webcam ni PostgreSQL.": "Checks one valid label and three known defects. Inspection runs automatically when opening this section; no webcam or PostgreSQL required.",
    "Preparando las muestras de inspección…": "Preparing inspection samples…",
    "Volver a ejecutar": "Run again",
    "Reintentar diagnóstico": "Retry diagnostics",
    "Resumen de resultados": "Results summary",
    "Generando imágenes y contrastando cada caja con el controlador…": "Generating images and checking each box against the controller…",
    "Los resultados proceden de imágenes sintéticas reproducibles. No representan una medición de precisión en cámara real.": "Results come from reproducible synthetic images. They do not represent real-camera accuracy.",
    "Inspección finalizada. Consulta el resultado individual de cada caso.": "Inspection finished. Review the individual result of each case.",
    "Total de casos": "Total cases",
    "Conforme": "Conforming",
    "Conformes": "Conforming",
    "No conforme": "Non-conforming",
    "No conformes": "Non-conforming",
    "Requiere revisión": "Review required",
    "Actualizar bandeja": "Refresh queue",
    "Consultando la bandeja de calidad…": "Querying quality queue…",
    "Caja pendiente": "Pending box",
    "Decisión": "Decision",
    "Selecciona una opción": "Select an option",
    "Enviar a retrabajo": "Send to rework",
    "Autorizar descarte": "Authorize scrap",
    "Operador": "Operator",
    "Motivo": "Reason",
    "Token de calidad": "Quality token",
    "Registrar decisión": "Record decision",
    "Reinspección de retrabajos": "Rework reinspection",
    "Consultando retrabajos…": "Querying reworks…",
    "Retrabajo pendiente": "Pending rework",
    "Imagen corregida (PNG, hasta 1 MiB)": "Corrected image (PNG, up to 1 MiB)",
    "Operador de reinspección": "Reinspection operator",
    "Token de calidad para reinspección": "Reinspection quality token",
    "Reinspeccionar": "Reinspect",
    "Liberación directa": "Direct release",
    "Consultando liberaciones…": "Querying releases…",
    "Caja con reinspección conforme": "Box with conforming reinspection",
    "Responsable de calidad": "Quality approver",
    "Motivo de liberación": "Release reason",
    "Token de aprobación": "Approval token",
    "Aprobar liberación directa": "Approve direct release",
    "Órdenes de embalaje": "Packing orders",
    "Orden": "Order",
    "Actualizar": "Refresh",
    "Consultando PostgreSQL…": "Querying PostgreSQL…",
    "Eventos de la orden": "Order events",
    "Banco ESP32": "ESP32 Bench",
    "No hay cajas pendientes de decisión.": "No boxes pending decision.",
    "No hay cajas pendientes de liberación.": "No boxes pending release.",
    "No hay retrabajos pendientes de reinspección.": "No reworks pending reinspection.",
    "Todavía no hay órdenes.": "No orders yet.",
    "No se pudo cargar la bandeja de calidad.": "Could not load quality queue.",
    "No se pudieron cargar los retrabajos.": "Could not load reworks.",
    "No se pudieron cargar las liberaciones.": "Could not load releases.",
    "PostgreSQL está disponible para las bandejas de operaciones.": "PostgreSQL is available for operations queues.",
    "PostgreSQL listo para las consultas de calidad y órdenes.": "PostgreSQL ready for quality and order queries.",
    "Inicia la HMI con PostgreSQL para consultar órdenes.": "Start the HMI with PostgreSQL to query orders.",
    "Los eventos MQTT del banco aparecen aquí cuando el gateway los guarda en PostgreSQL.": "Bench MQTT events appear here when the gateway stores them in PostgreSQL.",
    "No hay conexión con AutoPack.": "No connection to AutoPack.",
    "Registro de operaciones no disponible.": "Operations log unavailable.",
    "Registrando decisión…": "Recording decision…",
    "Registrando aprobación…": "Recording approval…",
    "Retrabajo registrado": "Rework recorded",
    "Verificación registrada. La caja está pendiente de liberación.": "Verification recorded. The box is pending release.",
    "Selecciona un PNG de hasta 1 MiB.": "Select a PNG up to 1 MiB.",
    "No se pudo leer el archivo.": "Could not read the file.",
    "Imagen no válida": "Invalid image",
    "Historial de reinspección": "Reinspection history",
    "Primeras 100 cajas": "First 100 boxes",
    "Primeros 100": "First 100",
    "Sin detalle": "No details",
    "Sin etiqueta detectable": "No detectable label",
    "Probando la conexión cifrada guardada…": "Testing saved encrypted connection…",
    "Probando servidor y esquema de AutoPack…": "Testing server and AutoPack schema…",
    "Revisa que PostgreSQL esté iniciado y que la configuración siga vigente.": "Verify that PostgreSQL is running and the configuration is still valid.",
    "Se quitó la conexión guardada de este equipo.": "Saved connection removed from this computer.",
    "Commissioning": "Commissioning",
    "OEE": "OEE",
    "Mantenimiento": "Maintenance",
    "Sin ciclos simulados": "No simulated cycles",
    "Remoto (solo monitoreo)": "Remote (monitoring only)",
    "Remoto": "Remote",
    "Integración cerrada (8 pasos)": "Closed-loop integration (8 steps)",
    "Contrato AutoPack ↔ VisionLineEdge": "AutoPack ↔ VisionLineEdge Contract",
    "Simulación autónoma · Sin dependencia obligatoria": "Autonomous simulation · Optional dependency",
    "Caso de inspección": "Inspection case",
    "Identificador de pieza (opcional)": "Part ID (optional)",
    "Ejecutar ciclo VisionLine (8 pasos)": "Run VisionLine cycle (8 steps)",
    "Secuencia ejecutada (8 pasos)": "Executed sequence (8 steps)",
    "Virtual Commissioning Determinista": "Deterministic Virtual Commissioning",
    "Biblioteca de 13 escenarios reproducibles": "13 Reproducible Commissioning Scenarios",
    "Origen: Simulado": "Source: Simulated",
    "Ejecutar los 13 escenarios": "Run all 13 scenarios",
    "Escenario individual": "Single scenario",
    "Ejecutar seleccionado": "Run selected",
    "Diagnóstico del modelo de estados (16 etapas + mapeo PackML)": "State model diagnostics (16 stages + PackML mapping)",
    "Interfaz de entradas y salidas (I/O Contract)": "Input/Output Interface (I/O Contract)",
    "Telemetría real del simulador": "Real simulator telemetry",
    "OEE y datos de producción con filtros": "OEE & production metrics with filters",
    "Periodo": "Period",
    "Todo el historial": "All history",
    "Hoy": "Today",
    "Últimas 24 h": "Last 24 h",
    "Últimos 7 días": "Last 7 days",
    "Últimos 30 días": "Last 30 days",
    "Lote": "Batch",
    "Todos los lotes": "All batches",
    "Turno": "Shift",
    "Todos los turnos": "All shifts",
    "Actualizar OEE": "Refresh OEE",
    "Lote activo (próximos ciclos)": "Active batch (next cycles)",
    "Turno activo": "Active shift",
    "Aplicar lote y turno": "Apply batch & shift",
    "Operación y Confiabilidad": "Operations & Reliability",
    "Diagnóstico por componente y mantenimiento": "Component diagnostics & maintenance",
    "Modo operacional normal": "Normal operational mode",
    "Modo MAINTENANCE activo": "MAINTENANCE mode active",
    "Activar modo MAINTENANCE": "Enable MAINTENANCE mode",
    "Salir de modo MAINTENANCE": "Exit MAINTENANCE mode",
    "Causas de paros (Pareto)": "Stop causes (Pareto)",
    "Alarmas recurrentes": "Recurring alarms",
    "Registrar intervención de mantenimiento": "Log maintenance intervention",
    "Técnico / operador": "Technician / operator",
    "Componente": "Component",
    "Tipo de intervención": "Intervention type",
    "Duración (min)": "Duration (min)",
    "Acción realizada": "Action taken",
    "Guardar intervención": "Save intervention",
    "Historial de intervenciones": "Intervention history",
    "Guías documentadas de recuperación": "Documented recovery playbooks",
    "Registro de actividad remota y bloqueos de seguridad": "Remote activity log & security blocks",
    "Cerrar sesión remota": "Sign out remote session",
    "Exportar reporte JSON": "Export JSON report",
    "Inspector de evidencia del escenario": "Scenario evidence inspector",
    "Matriz de evaluación de comandos (tiempo real)": "Command evaluation matrix (real time)",
    "Tabla completa de mapeo: 16 estados secuenciales ↔ PackML": "Full mapping table: 16 sequence states ↔ PackML",
    "Probar secuencia PLC I/O": "Test PLC I/O sequence",
    "Sondear OPC UA local (127.0.0.1)": "Probe local OPC UA (127.0.0.1)",
    "Comprobar compuerta física": "Check physical control gate",
    "Exportar ciclos CSV": "Export cycles CSV",
    "Fórmulas y unidades verificadas (ISO 22400)": "Verified formulas & units (ISO 22400)",
    "Tendencia diaria de fallos": "Daily fault trend",
    "Historial de fallas observadas": "Observed fault history",
    "Ejecuta escenarios estandarizados con condiciones iniciales, secuencia esperada, fidelidad del gemelo digital y huella determinista verificable.": "Runs standardized scenarios with initial conditions, expected sequence, digital twin fidelity checks, and repeatable SHA-256 fingerprints.",
    "Calculado únicamente con ciclos, tiempos y paros realmente ejecutados en el simulador. Si no hay ciclos en el filtro, se muestra «Sin datos».": "Calculated exclusively from real simulated cycles, timings, and stops. When no cycles match the filter, 'No data' is shown.",
    "Alcance técnico: el detector visual está especializado en cajas kraft y etiquetas en posiciones definidas; requiere validación independiente con imágenes reales de planta.": "Technical scope: the visual detector is specialized for kraft boxes and defined label positions; independent validation on real plant images is still required.",
    "Sin datos": "No data",
    "Se reintentará la conexión guardada automáticamente.": "Saved connection will be retried automatically.",
    "Gemelo Digital 3D": "3D Digital Twin",
    "Gemelo Digital 3D y Electrónica ESP32": "3D Digital Twin & ESP32 Electronics",
    "Ensamble 3D en tiempo real (CODIGO_BANDA_NUEVO.ino)": "Real-time 3D assembly (CODIGO_BANDA_NUEVO.ino)",
    "Arrastra para rotar en 3D · Rueda del ratón para zoom · Sincronizado 1:1 con sensores y actuadores en vivo.": "Drag to rotate in 3D · Mouse wheel to zoom · Synced 1:1 with live sensors and actuators.",
    "Demo 3D interactiva": "Interactive 3D demo",
    "Demo 3D: Activa": "3D Demo: Active",
    "Isométrica": "Isometric",
    "Superior": "Top view",
    "Mapa de pines ESP32 + Drivers": "ESP32 + Drivers pin map",
    "Guía rápida de uso (3 pasos)": "Quick start guide (3 steps)",
    "OEE en vivo": "Live OEE",
    "Acceso remoto (celular)…": "Remote access (mobile)…",
    "Cargando catálogo de commissioning…": "Loading commissioning catalog…",
    "Cargando contrato VisionLineEdge…": "Loading VisionLineEdge contract…",
    "Cargando registro de actividad remota…": "Loading remote activity log…",
    "Consultando datos reales del simulador…": "Querying real simulator data…",
    "Controladores · OPC UA · MQTT · ESP32": "Controllers · OPC UA · MQTT · ESP32",
    "Estado diagnóstico por componente de la celda": "Cell component diagnostic status",
    "Estado AutoPack": "AutoPack state",
    "Estado PackML": "PackML state",
    "Estado seguro": "Safe state",
    "Fidelidad Gemelo": "Twin fidelity",
    "Huella": "Fingerprint",
    "Intervenciones": "Interventions",
    "Fallos": "Faults",
    "Duración": "Duration",
    "Categoría": "Category",
    "Código": "Code",
    "Grupo": "Group",
    "Nodo OPC UA": "OPC UA node",
    "Origen": "Source",
    "Paso": "Step",
    "Paso 1 de 6": "Step 1 of 6",
    "Preventivo": "Preventive",
    "Limpieza": "Cleaning",
    "Reemplazo": "Replacement",
    "Restablecimiento": "Reset",
    "Resultado (PackML)": "Result (PackML)",
    "Resultados de escenarios de virtual commissioning": "Virtual commissioning scenario results",
    "Señal": "Signal",
    "Señales digitales registradas, etapas y marcador de alarma": "Recorded digital signals, stages, and alarm marker",
    "Sin fallas registradas todavía.": "No faults recorded yet.",
    "Tabla de señales de entrada y salida de AutoPack": "AutoPack input/output signal table",
    "Tag PLC": "PLC tag",
    "Tiempo muerto": "Downtime",
    "Tipo": "Type",
    "Transiciones permitidas": "Allowed transitions",
    "Turno T1 (06–14)": "Shift T1 (06–14)",
    "Turno T2 (14–22)": "Shift T2 (14–22)",
    "Turno T3 (22–06)": "Shift T3 (22–06)",
    "Espera / Límite": "Wait / Limit",
    "Estado": "Status",
    "Etapa": "Stage",
    "Etiqueta:": "Label:",
    "Fecha (UTC)": "Date (UTC)",
    "0 pasos": "0 steps",
    "Pulsa «Ejecutar los 13 escenarios» para generar evidencia determinista.": "Click 'Run all 13 scenarios' to generate deterministic evidence.",
    "Las operaciones de control de maquinaria, calibración y configuración local se bloquean automáticamente (HTTP 403) en sesiones remotas.": "Machine control, calibration, and local configuration operations are automatically blocked (HTTP 403) in remote sessions.",
    "Modo predeterminado: simulado. La seguridad de máquina reside fuera de la aplicación web.": "Default mode: simulated. Machine safety resides outside the web application.",
    "Ejecuta el ciclo completo de 8 pasos: detección de producto → solicitud de inspección → recepción de ID/receta → inspección VisionLine → resultado → decisión del controlador simulado → registro → evidencia en HMI. Los fallos o timeouts llevan la celda a estado seguro REVISION (PackML HELD).": "Runs the complete 8-step cycle: product detection → inspection request → ID/recipe receipt → VisionLine inspection → result → simulated controller decision → log → HMI evidence. Faults or timeouts put the cell in safe REVISION (PackML HELD) state.",
    "X: 0 mm · Z elevador: 0 mm · Brazo ST: 0° · Pinza S1: 47° · Colisiones: 0 · Demo 3D en reposo": "X: 0 mm · Z lift: 0 mm · Arm ST: 0° · Gripper S1: 47° · Collisions: 0 · 3D Demo idle",

    // Settings
    "Categorías de configuración": "Settings categories",
    "Conexión y PostgreSQL": "Connection & PostgreSQL",
    "Simulación": "Simulation",
    "Acceso remoto": "Remote access",
    "Estado del sistema": "System status",
    "Conexiones activas": "Active connections",
    "Revisa los servicios ya configurados. Solo abre la conexión de PostgreSQL si necesitas cambiarla.": "Review already configured services. Only open PostgreSQL connection settings if you need to change them.",
    "Estado de conexiones": "Connection status",
    "Controlador local": "Local controller",
    "HMI y simulador de estación": "HMI and station simulator",
    "Comprobando": "Checking",
    "Base de datos PostgreSQL": "PostgreSQL database",
    "Comprobando conexión guardada…": "Checking saved connection…",
    "Configuración local": "Local configuration",
    "Conexión PostgreSQL": "PostgreSQL Connection",
    "Conecta una base preparada para consultar las cajas y órdenes pendientes. La HMI valida esta conexión automáticamente al iniciar. Puedes actualizarla o cambiarla aquí.": "Connect a prepared database to query pending boxes and orders. The HMI validates this connection automatically on startup. You can update or change it here.",
    "Probar instancia local detectada": "Test detected local instance",
    "Conexiones probadas y guardadas": "Tested and saved connections",
    "Reconectar": "Reconnect",
    "Quitar guardada": "Remove saved",
    "Conectar o cambiar PostgreSQL": "Connect or change PostgreSQL",
    "Servidor": "Host",
    "Puerto": "Port",
    "Base de datos": "Database",
    "Usuario": "User",
    "Contraseña": "Password",
    "Seguridad TLS": "TLS Security",
    "Sin TLS (solo servidor local)": "No TLS (local server only)",
    "Exigir TLS": "Require TLS",
    "Recordar conexión cifrada en este equipo (Windows)": "Remember encrypted connection on this computer (Windows)",
    "Probar y conectar": "Test and connect",
    "La contraseña se protege con DPAPI de Windows y solo puede recuperarla el mismo usuario de Windows. La HMI comprueba el esquema y nunca ejecuta migraciones automáticamente. Desmarca “Recordar” para usar la conexión solo hasta cerrar la HMI.": "The password is protected with Windows DPAPI and can only be recovered by the same Windows user. The HMI verifies the schema and never runs migrations automatically. Uncheck “Remember” to use the connection only until the HMI closes.",
    "Preparar PostgreSQL paso a paso": "Set up PostgreSQL step by step",

    // Settings: Simulation
    "Parámetros del proceso": "Process parameters",
    "Configuración de simulación": "Simulation settings",
    "Edita aquí los tiempos, vueltas y presiones que anteriormente se modificaban en": "Edit the timings, turns, and pressures previously configured in",
    "Umbral de presión (SP)": "Pressure threshold (SP)",
    "Presión simulada": "Simulated pressure",
    "Entrada IR1 (s)": "IR1 entry (s)",
    "Centrado IR2 (s)": "IR2 centering (s)",
    "Presión SP (s)": "SP pressure (s)",
    "Intervalo IR7 por vuelta (s)": "IR7 interval per turn (s)",
    "Bajada IR2 (s)": "IR2 lowering (s)",
    "Salida IR6 (s)": "IR6 exit (s)",
    "Guardar parámetros": "Save parameters",
    "Restaurar CSV por defecto": "Restore default CSV",
    "Guardando parámetros de simulación…": "Saving simulation parameters…",
    "Parámetros guardados. Se aplicarán en el próximo ciclo simulado.": "Parameters saved. They will apply on the next simulated cycle.",
    "Restaurando valores del CSV…": "Restoring CSV values…",
    "Valores restaurados desde datos/simulacion_hmi.csv.": "Values restored from datos/simulacion_hmi.csv.",
    "No se pudo guardar la configuración": "Could not save settings",
    "No se pudo restaurar": "Could not restore",

    // Settings: Vision
    "Clasificación y modelos": "Classification & models",
    "Visión IA y perfiles": "AI Vision & profiles",
    "Selecciona el perfil de modelo entrenado que utilizará la webcam y ajusta el nivel mínimo de confianza para aceptar una clasificación.": "Select the trained model profile used by the webcam and adjust the minimum confidence threshold to accept a classification.",
    "Perfil de modelo activo": "Active model profile",
    "Modelo base (demo por defecto)": "Base model (default demo)",
    "Nivel de confianza mínimo": "Minimum confidence level",
    "Aplicar configuración IA": "Apply AI settings",
    "Aplicando configuración de visión IA…": "Applying AI vision settings…",
    "Perfil y umbral de confianza actualizados.": "Profile and confidence threshold updated.",
    "No se pudo aplicar la configuración IA": "Could not apply AI settings",
    "Sin etiquetas detectadas para este perfil.": "No labels detected for this profile.",

    // Settings: Remote Access
    "Monitoreo desde celular": "Mobile monitoring",
    "Acceso remoto seguro (HTTPS)": "Secure remote access (HTTPS)",
    "Solo local (127.0.0.1)": "Local only (127.0.0.1)",
    "Activo (HTTPS)": "Active (HTTPS)",
    "El túnel utiliza Cloudflare Quick Tunnel (gratuito, sin cuenta ni tarjeta) protegido con un PIN de 6 dígitos por sesión. Por seguridad, solo se activa o detiene desde el icono de AutoPack junto al reloj de Windows.": "The tunnel uses Cloudflare Quick Tunnel (free, no account or card required) protected with a 6-digit session PIN. For security, it is only enabled or stopped from the AutoPack tray icon next to the Windows clock.",
    "Enlace HTTPS activo": "Active HTTPS link",
    "PIN de 6 dígitos (solo visible en esta PC)": "6-digit PIN (visible only on this PC)",
    "Copiar enlace y PIN": "Copy link & PIN",
    "Actualizar estado": "Refresh status",
    "Copiado al portapapeles.": "Copied to clipboard.",
    "No se pudo copiar automáticamente; selecciona el enlace manualmente.": "Could not copy automatically; please select the link manually.",
    "Estado actualizado.": "Status updated.",

    // Footer
    "Sin conexión al prototipo físico": "Not connected to physical prototype",
    "Ayuda del proceso": "Process help",
    "En manual, mantén los sensores pulsados o usa las teclas 1, 2, 7 y 6. Ajusta SP para sujetar la caja. Escape solicita paro. Para ejecutar el lote configurado, desactiva la webcam y pulsa Simular CSV. Puedes elegir el lote y la receta al abrir la HMI con --boxes y --config.": "In manual mode, hold the sensors or use keys 1, 2, 7, and 6. Adjust SP to clamp the box. Escape requests stop. To run the configured batch, disable the webcam and press Simulate CSV. You can choose the batch and recipe when launching the HMI with --boxes and --config.",

    // Diagnostics & Lab
    "Secciones de diagnóstico": "Diagnostics sections",
    "Banco": "Bench",
    "Indicadores": "Metrics",
    "Laboratorio": "Lab",
    "Banco de simulación": "Simulation bench",
    "Escenario": "Scenario",
    "Ejecutar escenario": "Run scenario",
    "Actualizar registro": "Refresh log",
    "Secuencia sintética JSON": "Synthetic JSON sequence",
    "Reproducir sin guardar": "Play without saving",
    "Cargando registro…": "Loading log…",
    "Alarma del banco": "Bench alarm",
    "Ciclo registrado": "Recorded cycle",
    "Comparar recetas en el laboratorio": "Compare recipes in the lab",
    "Mapa de arquitectura": "Architecture map",
    "Selecciona o ejecuta un ciclo.": "Select or run a cycle.",
    "Sin ciclo": "No cycle",
    "La misma vista animada sigue el ciclo registrado: ubicación y etiqueta de caja, señales activas, actuadores, film y vueltas.": "The same animated view follows the recorded cycle: box location and label, active signals, actuators, film, and turns.",
    "Reproducción de eventos y señales": "Event and signal playback",
    "Reproduce debajo de la estación el recorrido de la caja, sensores, actuadores y alarmas, solo lectura": "Replays box travel, sensors, actuators, and alarms below the station (read-only)",
    "Ejecuta un escenario en el banco o selecciona un ciclo registrado. Aquí aparecerá su reproducción con el esquema de la estación, la gráfica de señales y el registro de eventos.": "Run a bench scenario or select a recorded cycle. Its playback with the station diagram, signal chart, and event log will appear here.",
    "Reproducir eventos": "Play events",
    "Velocidad": "Speed",
    "Tiempo en el ciclo": "Time in cycle",
    "Nivel alto indica detección, presión en umbral u orden del actuador según el carril. Selecciona un tiempo en la gráfica o con el deslizador.": "High level indicates detection, threshold pressure, or actuator command per lane. Select a time on the chart or with the slider.",
    "Indicadores de simulación": "Simulation metrics",
    "Tiempo acumulado por etapa": "Cumulative time per stage",
    "Duración media por escenario": "Average duration per scenario",
    "Alarmas por código": "Alarms by code",
    "Laboratorio de recetas": "Recipe laboratory",
    "Ensayos simulados, aislados del proceso y del historial": "Simulated trials, isolated from live process and history",
    "Escenarios por receta": "Scenarios per recipe",
    "Receta candidata": "Candidate recipe",
    "Repeticiones por escenario y receta": "Repetitions per scenario and recipe",
    "Comparar recetas": "Compare recipes",
    "Volver a cargar configuración": "Reload configuration",
    "Preparando el laboratorio…": "Preparing laboratory…",
    "Comparación de duración y resultados": "Duration and results comparison",
    "Segundos simulados. Las repeticiones usan las mismas señales. Las barras comparten escala.": "Simulated seconds. Repetitions use the same signals. Bars share scale.",
    "Tiempos por etapa": "Stage timings",
    "Segundos simulados por ciclo, incluidos los fallos. Una etapa sin tiempo registrado aporta 0 s.": "Simulated seconds per cycle, including faults. Stages without recorded time contribute 0 s.",
    "Descargar resultados JSON": "Download JSON results",
  };

  const PATTERN_MAP = [
    [/^Paso (\d+) de (\d+)$/, "Step $1 of $2"],
    [/^(\d+)\s+EVENTOS$/i, "$1 EVENTS"],
    [/^(\d+)\s+EVENTO$/i, "$1 EVENT"],
    [/^Categorías:\s*(.+)$/, "Categories: $1"],
    [/^(\d+)\s+pasos$/, "$1 steps"],
    [/^Umbral,\s*(\d+)$/, "Threshold, $1"],
    [/^Liberar,\s*(\d+)$/, "Release, $1"],
    [/^Sujetar,\s*(\d+)$/, "Clamp, $1"],
    [/^Etiqueta:\s*(.+)$/, "Label: $1"],
    [/^Proceso activo:\s*(.+)$/, "Active process: $1"],
    [/^Proceso, etapa\s+(.+)$/, "Process, stage $1"],
    [/^Perfil entrenado \(([^)]+)\)$/, "Trained profile ($1)"],
    [/^(.+) \(no disponible\)$/, "$1 (unavailable)"],
    [/^Mantener (IR\d) pulsado$/, "Hold $1 pressed"],
  ];

  const originalNodeText = new WeakMap();
  const originalAttrs = new WeakMap();
  const TRANSLATED_ATTRS = ["title", "aria-label", "placeholder", "alt"];
  let currentLang = "es";
  let isApplying = false;
  let observer = null;

  function readCookie(name) {
    const prefix = encodeURIComponent(name) + "=";
    const entry = document.cookie.split(";").map(v => v.trim()).find(v => v.startsWith(prefix));
    if (!entry) return null;
    try {
      return decodeURIComponent(entry.slice(prefix.length));
    } catch {
      return null;
    }
  }

  function saveLocalLang(lang) {
    try {
      document.cookie = encodeURIComponent(STORAGE_KEY) + "=" + encodeURIComponent(lang)
        + "; Path=/; Max-Age=31536000; SameSite=Lax";
    } catch { /* ignore */ }
    try {
      window.localStorage.setItem(STORAGE_KEY, lang);
    } catch { /* ignore */ }
  }

  function syncServerLang(lang) {
    try {
      fetch("/api/settings/ui", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: lang }),
      }).catch(() => {});
    } catch { /* ignore */ }
  }

  function detectInitialLang() {
    const fromCookie = readCookie(STORAGE_KEY);
    if (VALID_LANGS.has(fromCookie)) return fromCookie;
    try {
      const saved = window.localStorage.getItem(STORAGE_KEY);
      if (VALID_LANGS.has(saved)) return saved;
    } catch { /* ignore */ }
    return "es";
  }

  function translateText(raw, lang) {
    if (lang !== "en" || !raw) return raw;
    const trimmed = raw.trim();
    if (!trimmed) return raw;
    let translated = PHRASE_MAP[trimmed];
    if (!translated) {
      for (const [regex, replacement] of PATTERN_MAP) {
        if (regex.test(trimmed)) {
          translated = trimmed.replace(regex, replacement);
          break;
        }
      }
    }
    if (!translated) return raw;
    const lead = raw.match(/^\s*/)[0];
    const trail = raw.match(/\s*$/)[0];
    return lead + translated + trail;
  }

  function t(key, fallback) {
    const table = DICT[currentLang] || DICT.es;
    if (Object.prototype.hasOwnProperty.call(table, key)) {
      return table[key];
    }
    if (Object.prototype.hasOwnProperty.call(DICT.es, key)) {
      return DICT.es[key];
    }
    return fallback !== undefined ? fallback : key;
  }

  function translateElementAttributes(el, lang) {
    if (!(el instanceof Element)) return;
    let saved = originalAttrs.get(el);
    if (!saved) {
      saved = {};
      originalAttrs.set(el, saved);
    }
    for (const attr of TRANSLATED_ATTRS) {
      if (!el.hasAttribute(attr)) continue;
      if (saved[attr] === undefined) {
        saved[attr] = el.getAttribute(attr);
      }
      const next = lang === "es" ? saved[attr] : translateText(saved[attr], lang);
      if (el.getAttribute(attr) !== next) {
        el.setAttribute(attr, next);
      }
    }
  }

  function applyExplicitI18n(root, lang) {
    const nodes = root.querySelectorAll ? root.querySelectorAll("[data-i18n]") : [];
    for (const node of nodes) {
      const key = node.getAttribute("data-i18n");
      if (!key) continue;
      const val = t(key);
      if (val && node.textContent !== val) {
        node.textContent = val;
      }
    }
    const ariaNodes = root.querySelectorAll ? root.querySelectorAll("[data-i18n-aria-label]") : [];
    for (const node of ariaNodes) {
      const key = node.getAttribute("data-i18n-aria-label");
      if (!key) continue;
      const val = t(key);
      if (val && node.getAttribute("aria-label") !== val) {
        node.setAttribute("aria-label", val);
      }
    }
  }

  function walkAndTranslate(root, lang) {
    if (!root) return;
    const skipTags = new Set(["SCRIPT", "STYLE", "CODE", "PRE"]);
    if (root instanceof Element && skipTags.has(root.tagName)) return;

    if (root instanceof Element) {
      translateElementAttributes(root, lang);
    }

    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let node = walker.nextNode();
    while (node) {
      if (node.nodeType === Node.ELEMENT_NODE) {
        if (!skipTags.has(node.tagName)) {
          translateElementAttributes(node, lang);
        }
      } else if (node.nodeType === Node.TEXT_NODE) {
        const parent = node.parentElement;
        if (parent && !skipTags.has(parent.tagName) && !parent.hasAttribute("data-i18n") && !parent.hasAttribute("data-i18n-ignore")) {
          if (!originalNodeText.has(node)) {
            originalNodeText.set(node, node.nodeValue);
          }
          const base = originalNodeText.get(node);
          const next = lang === "es" ? base : translateText(base, lang);
          if (node.nodeValue !== next) {
            node.nodeValue = next;
          }
        }
      }
      node = walker.nextNode();
    }
  }

  function applyLanguage(lang, { persist = false, syncServer = false } = {}) {
    const normalized = VALID_LANGS.has(lang) ? lang : "es";
    currentLang = normalized;
    document.documentElement.lang = normalized;
    document.documentElement.dataset.lang = normalized;
    if (persist) {
      saveLocalLang(normalized);
      if (syncServer) syncServerLang(normalized);
    }

    const selector = document.getElementById("lang-select");
    if (selector && selector.value !== normalized) {
      selector.value = normalized;
    }

    if (document.body) {
      isApplying = true;
      try {
        const titleEl = document.querySelector("title");
        if (titleEl) {
          if (!originalNodeText.has(titleEl)) originalNodeText.set(titleEl, titleEl.textContent);
          const baseTitle = originalNodeText.get(titleEl);
          document.title = normalized === "es" ? baseTitle : translateText(baseTitle, normalized);
        }
        applyExplicitI18n(document, normalized);
        walkAndTranslate(document.body, normalized);
      } finally {
        if (observer) observer.takeRecords();
        isApplying = false;
      }
    }

    document.dispatchEvent(new CustomEvent("autopack:langchange", { detail: { lang: normalized } }));
  }

  function startObserver() {
    if (observer || !document.body || typeof MutationObserver !== "function") return;
    observer = new MutationObserver(mutations => {
      if (isApplying) return;
      isApplying = true;
      try {
        for (const m of mutations) {
          if (m.type === "characterData") {
            const node = m.target;
            const parent = node.parentElement;
            if (parent && !["SCRIPT", "STYLE", "CODE", "PRE"].includes(parent.tagName) && !parent.hasAttribute("data-i18n")) {
              originalNodeText.set(node, node.nodeValue);
              if (currentLang === "en") {
                const next = translateText(node.nodeValue, "en");
                if (node.nodeValue !== next) node.nodeValue = next;
              }
            }
          } else if (m.type === "childList") {
            for (const added of m.addedNodes) {
              if (added.nodeType === Node.TEXT_NODE) {
                const parent = added.parentElement;
                if (parent && !["SCRIPT", "STYLE", "CODE", "PRE"].includes(parent.tagName) && !parent.hasAttribute("data-i18n")) {
                  originalNodeText.set(added, added.nodeValue);
                  if (currentLang === "en") {
                    const next = translateText(added.nodeValue, "en");
                    if (added.nodeValue !== next) added.nodeValue = next;
                  }
                }
              } else if (added.nodeType === Node.ELEMENT_NODE) {
                applyExplicitI18n(added, currentLang);
                if (currentLang === "en") {
                  walkAndTranslate(added, "en");
                }
              }
            }
          }
        }
      } finally {
        if (observer) observer.takeRecords();
        isApplying = false;
      }
    });
    observer.observe(document.body, { childList: true, characterData: true, subtree: true });
  }

  currentLang = detectInitialLang();
  document.documentElement.lang = currentLang;
  document.documentElement.dataset.lang = currentLang;

  window.AutoPackI18n = {
    DICT,
    PHRASE_MAP,
    getLanguage: () => currentLang,
    setLanguage: (lang) => applyLanguage(lang, { persist: true, syncServer: true }),
    t,
    translateText: (text) => translateText(text, currentLang),
  };

  document.addEventListener("DOMContentLoaded", () => {
    const selector = document.getElementById("lang-select");
    if (selector) {
      selector.value = currentLang;
      selector.addEventListener("change", () => {
        if (!VALID_LANGS.has(selector.value)) {
          selector.value = currentLang;
          return;
        }
        applyLanguage(selector.value, { persist: true, syncServer: true });
      });
    }
    applyLanguage(currentLang, { persist: false, syncServer: false });
    startObserver();

    // Sync with server-stored preference if no explicit local override was set yet,
    // or if the launcher updated configuracion_hmi.json.
    if (window.location.pathname !== "/remote-login") {
      fetch("/api/settings").then(r => r.ok ? r.json() : null).then(data => {
        const serverLang = data && data.ui && data.ui.language;
        if (VALID_LANGS.has(serverLang) && !readCookie(STORAGE_KEY) && !window.localStorage.getItem(STORAGE_KEY)) {
          applyLanguage(serverLang, { persist: true, syncServer: false });
        }
      }).catch(() => {});
    }
  });
})();
