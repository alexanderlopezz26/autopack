# AutoPack portable para Windows

## Qué se distribuye

La distribución de Windows es **AutoPack-portable-x64.zip**. Extrae el ZIP completo a una carpeta, por ejemplo `D:\Apps\AutoPack-portable-x64`, y ejecuta `AutoPack.exe`. No existe un asistente de instalación, servicio de Windows, acceso directo obligatorio ni registro de instalación.

El paquete contiene:

- `AutoPack.exe`: lanzador WinForms autocontenido, sin consola, icono de bandeja y supervisor del servidor local.
- `runtime\`: CPython 3.14.11 embebido y sus dependencias fijadas, incluidas TensorFlow CPU, OpenCV, Pillow y psycopg.
- `app\`: código de AutoPack, HMI, recursos estáticos, recetas de demostración y documentación.

El equipo de destino no necesita Python, Git, Node.js, .NET, NSIS ni PostgreSQL para iniciar la simulación local. El paquete se ejecuta como el usuario actual y no solicita elevación para arrancar. No instala ni modifica servicios del sistema.

## Primera ejecución y datos persistentes

En la primera ejecución aparece un asistente para elegir dónde guardar los datos persistentes. La ubicación predeterminada es:

```text
%LOCALAPPDATA%\AutoPack\data
```

La configuración del lanzador se guarda por separado en `%LOCALAPPDATA%\AutoPack\launcher.json`. Por eso, reemplazar la carpeta portable por una versión nueva no sobrescribe modelos, calibraciones, imágenes de entrenamiento, perfiles, registros ni configuración de PostgreSQL.

También se puede seleccionar una carpeta distinta, por ejemplo en un disco secundario o una unidad externa. AutoPack crea y usa estas subcarpetas dentro del directorio seleccionado:

- `registros\`: historial local y bases SQLite de diagnóstico.
- `modelos\`: modelo de clasificación y modelos entrenados.
- `calibracion\`: categorías e imágenes de calibración.
- `mqtt\`: credenciales locales del banco MQTT.
- `postgres-connection.dpapi`: DSN cifrado con DPAPI para el usuario actual de Windows.
- `logs\`: registros del lanzador y del servidor HMI.

Antes de importar datos de una instalación anterior, cierra su HMI y detén su servidor para que los archivos SQLite y registros no estén escribiéndose durante la copia. Si se detecta la ruta de esa instalación, el asistente ofrece copiar los datos locales conocidos. La copia no mueve ni elimina el origen, y no sobrescribe archivos que ya existan en el destino; cada archivo se copia primero a un temporal y solo se publica completo. También puedes seleccionar manualmente la carpeta de una instalación anterior. Para reutilizar un modelo de visión en otro equipo, copia `modelos\\cajas\\keras_model.h5` y `modelos\\cajas\\labels.txt` dentro de la carpeta de datos seleccionada; las carpetas de calibración y modelos de calidad también viven bajo `modelos\\` y `calibracion\\`.

**No borres la carpeta de datos al actualizar el portable.** Solo sustituye la carpeta de aplicación. El lanzador recuerda la ruta de datos del usuario y la vuelve a utilizar.

### Otra computadora o cuenta de Windows

La carpeta de aplicación se puede copiar a otro equipo. Al ejecutarla allí, el usuario de Windows nuevo tendrá su propio asistente y podrá elegir una nueva carpeta de datos. Los modelos y datasets se pueden trasladar mediante copia de archivos.

Las conexiones guardadas usan DPAPI y están protegidas por la cuenta de Windows que las creó. No son credenciales portables: al cambiar de equipo o de usuario, vuelve a introducir y validar la conexión PostgreSQL desde **Configuración → Conexión PostgreSQL**. Si se copia un archivo DPAPI que la cuenta nueva no puede descifrar, AutoPack conserva el cifrado original con el sufijo `.unreadable-<id>` y deja libre el nombre activo para guardar una conexión nueva; no elimina ese respaldo. No copies contraseñas a archivos de texto ni al repositorio.

## Iniciar, abrir y detener

1. Extrae el ZIP completo. No ejecutes `AutoPack.exe` desde la vista interna del ZIP.
2. Ejecuta `AutoPack.exe`.
3. Espera a que el lanzador compruebe el runtime y arranque la HMI.
4. La HMI se abre en una ventana independiente de Edge o Chrome, en modo aplicación. El servidor permanece en segundo plano. Se necesita un navegador moderno: el lanzador intenta Edge o Chrome en modo aplicación y, si no encuentra ninguno, abre el navegador predeterminado.
5. Al cerrar la ventana del navegador, AutoPack sigue activo. Usa el icono de AutoPack junto al reloj para volver a abrir la HMI, reiniciar el servicio, abrir los datos o ver los registros.
6. Para apagarlo correctamente, elige **Detener AutoPack y salir** en el menú del icono.

El servidor HMI escucha únicamente en `127.0.0.1`. El lanzador genera un token aleatorio para detener solamente el proceso que él mismo inició. No detiene procesos Python ajenos ni servicios PostgreSQL que no correspondan a la conexión local seleccionada.

## Dependencias y reparación

El runtime de CPython y las dependencias Python están incluidas en el paquete. En condiciones normales no se descarga ni instala nada al iniciar AutoPack.

Antes de abrir la HMI, el lanzador valida la versión de Python, las importaciones nativas principales y la consistencia de los paquetes. Si falta una dependencia, ofrece una reparación desde PyPI. La reparación requiere Internet y modifica únicamente `runtime\` dentro de la carpeta portable; no instala paquetes en el Python del sistema. También se puede extraer de nuevo el ZIP íntegro para restaurar una carpeta dañada.

El portable incluye el redistribuible x64 oficial de Microsoft Visual C++ con firma Authenticode verificada al construir el paquete. El lanzador comprueba las dependencias nativas; solo si detecta la ausencia de una DLL de Microsoft pide permiso explícito y muestra UAC para ejecutar el redistribuible oficial. En un arranque normal no instala nada ni solicita elevación. No descargues DLL sueltas desde sitios de terceros.

## Actualizar o cambiar de ubicación

Para actualizar:

1. Selecciona **Detener AutoPack y salir** en el icono de bandeja.
2. Conserva la carpeta de datos que elegiste en la primera ejecución.
3. Extrae el nuevo `AutoPack-portable-x64.zip` en una carpeta de aplicación nueva o sustituye los archivos de la carpeta portable ya detenida.
4. Ejecuta el nuevo `AutoPack.exe`. El lanzador recupera la configuración del usuario de Windows y vuelve a abrir la misma carpeta persistente.

Se recomienda probar primero una versión nueva en otra carpeta y conservar la versión anterior hasta comprobar el arranque y la HMI. La carpeta de datos no se elimina al actualizar ni al retirar la carpeta portable. Para retirar AutoPack, detén el servicio y elimina manualmente solo la carpeta de aplicación. Los datos permanecen donde los elegiste.

## PostgreSQL y red

PostgreSQL es opcional y externo. El portable no instala, detiene, actualiza, cambia puertos, crea bases de datos ni ejecuta migraciones. La HMI permite configurar la conexión y valida el esquema antes de habilitar las funciones que dependen de PostgreSQL. La recuperación automática existente se limita a una instancia local inequívocamente identificada cuya configuración coincide con el puerto del perfil; no reinicia motores activos o ambiguos.

La HMI local no habilita acceso remoto por sí sola. No abras el puerto del servidor en el router ni cambies el enlace de escucha a `0.0.0.0`.

### Acceso desde el teléfono en una etapa futura

Cloudflare Quick Tunnels puede generar una URL HTTPS temporal `trycloudflare.com` para un servicio local sin cuenta de Cloudflare ni dominio propio ([documentación oficial](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)). La opción `--allowed-mail` permite limitar el acceso mediante un PIN enviado por correo; requiere `cloudflared` 2026.9.2 o posterior. Sin esa protección, cualquiera que obtenga el enlace podría acceder. El nombre cambia al volver a iniciar y no hay garantía de disponibilidad; la documentación limita cada túnel a 200 solicitudes simultáneas y no admite SSE.

Para un hostname estable, un túnel nombrado requiere una cuenta Cloudflare y un dominio alojado en Cloudflare ([prerrequisitos oficiales](https://developers.cloudflare.com/tunnel/get-started/)). Además, crear una organización Zero Trust Free exige introducir datos de pago aunque el plan no cobre ([guía oficial](https://developers.cloudflare.com/cloudflare-one/setup/)); no se debe asumir que esa variante es cardless.

AutoPack todavía no inicia Cloudflare Tunnel ni publica la HMI. Antes de habilitarlo habrá que integrar autenticación de extremo a extremo, validación de Host/Origin apropiada para proxy, política de acceso, controles CSRF y un apagado seguro del túnel. El modo local seguirá siendo el predeterminado. La conexión no debe exponerse directamente con la validación local actual.

Para una etapa futura con despliegue remoto permanente (fuera del alcance actual, sin desplegar nada todavía), las opciones gratuitas más viables dependen del rol del servidor: servicios PaaS con capa gratuita como Render o Koyeb (con suspensión por inactividad y límites de memoria incompatibles con TensorFlow pesado), o un túnel desde el equipo local cuando el cómputo de visión/hardware debe permanecer en sitio. En ningún caso debe exponerse PostgreSQL local a Internet ni desplegarse un backend remoto sin autenticación previa.

## Crear el portable en el equipo de desarrollo

Requisitos del equipo de construcción:

- Windows x64.
- Git.
- Python x64 3.10 o posterior con pip (Python 3.11.9 funciona).
- .NET 10 SDK.
- Internet para descargar el runtime embebible, las ruedas binarias y restaurar el SDK de .NET si hace falta.

No se necesita NSIS ni se genera un instalador tradicional.

Desde la raíz del repositorio, ejecuta en PowerShell 7:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

El script toma solo archivos rastreados por Git, bloquea datos locales o sensibles rastreados, verifica el SHA-256 del paquete embebible oficial de CPython, resuelve las ruedas binarias para Windows x64/CPython 3.14.11, comprueba las dependencias y publica el lanzador .NET autocontenido.

Produce:

- `dist\AutoPack-portable-x64.zip`
- `dist\AutoPack-portable-x64.zip.sha256`

El equipo de construcción no necesita ser el mismo que ejecutará el portable. El ZIP contiene el runtime de la aplicación. El CI compila el ZIP, lo extrae en una ruta limpia con espacios, ejecuta la autoprueba del lanzador y prueba el arranque HTTP y el cierre controlado. No sube el paquete grande como artefacto de Actions para evitar consumir la cuota de almacenamiento.

El SHA-256 del ZIP permite comprobar que el archivo no cambió durante la transferencia. El ejecutable no incluye firma Authenticode; Windows puede mostrar una advertencia de editor no reconocido. Comprueba el hash y utiliza únicamente paquetes generados por el repositorio oficial.

## Desarrollo desde el repositorio

El flujo de desarrollo con `.venv-core`, `iniciar_hmi.bat` y `servidor_hmi.py` se conserva. Si `AUTOPACK_DATA_DIR` no está definido, las rutas mantienen su ubicación de desarrollo histórica. El lanzador portable define esa variable para separar los datos del código.
