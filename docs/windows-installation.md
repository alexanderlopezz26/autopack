# Instalación de AutoPack en Windows

## Requisitos

- Windows 10/11 x64.
- CPython **3.15.2 o posterior de la serie 3.15**, instalado y disponible mediante py -3.15 o python.
- Conexión a Internet durante la primera instalación para descargar las dependencias fijadas desde PyPI.
- Git solo es necesario para crear un paquete desde el código fuente; no es necesario para instalar un ZIP de build.

El paquete instala la aplicación y sus dependencias Python principales. **No contiene ni instala PostgreSQL**, no crea bases de datos, no modifica servicios de Windows y no ejecuta migraciones. Usa una instancia PostgreSQL existente y configura la conexión dentro de la HMI.

## Instalación con el paquete de CI

1. Descarga el artefacto **AutoPack-Windows-Package** desde la ejecución de GitHub Actions que corresponda al commit que deseas instalar.
2. Extrae AutoPack-Windows-<commit>.zip en una carpeta donde tengas permisos de escritura.
3. Opcionalmente, verifica el SHA-256 comparando el ZIP con el archivo .sha256 que viene junto a él.
4. Ejecuta **Instalar AutoPack.cmd**. PowerShell crea .venv-core, instala requirements-core.txt, comprueba dependencias, compila Python y ejecuta pytest.
5. Al finalizar, abre AutoPack con el acceso directo creado en el escritorio o ejecuta iniciar_hmi.bat.

El instalador no necesita permisos de administrador. Si Windows muestra una advertencia por la política local, el archivo CMD invoca Windows PowerShell con -ExecutionPolicy Bypass únicamente para ese proceso; no cambia la política del equipo.

## Instalación desde un clon del repositorio

Abre PowerShell en la raíz del repositorio y ejecuta:

    .\instalar_autopack.ps1

También puedes hacer doble clic en **Instalar AutoPack.cmd**.

Opciones avanzadas:

    .\instalar_autopack.ps1 -NoDesktopShortcut

    .\instalar_autopack.ps1 -SkipTests -NoDesktopShortcut

El instalador reutiliza un .venv-core válido y no elimina ni sustituye automáticamente un entorno existente. Si el entorno existente no usa la versión de Python requerida, informa del problema y se detiene; no lo borra.

## Tema de la HMI

En la cabecera, selecciona **Sistema**, **Claro** u **Oscuro**. Sistema sigue prefers-color-scheme del sistema operativo y actualiza la interfaz si el sistema cambia. Las selecciones manuales permanecen activas hasta que selecciones otra opción o regreses a Sistema. La preferencia visual se guarda localmente en el navegador; no incluye credenciales ni información de la base de datos.

## Dependencias opcionales de visión

La instalación principal utiliza requirements-core.txt. La integración heredada con TensorFlow/H5 continúa separada y se instala con el procedimiento de instalar_ia.bat y requirements-ia.txt. Los modelos y conjuntos de imágenes locales no se incluyen en el paquete de instalación.

## Crear el ZIP localmente

Desde una copia de trabajo con Git y con los cambios confirmados en un commit:

    .\crear_build_windows.ps1

El ZIP y su suma SHA-256 se escriben en dist\. El empaquetador usa git archive, de modo que incluye archivos rastreados del commit y no empaqueta entornos virtuales, credenciales DPAPI, datos locales ignorados, modelos, datasets ni archivos sin seguimiento.
