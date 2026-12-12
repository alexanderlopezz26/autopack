# Instalación de AutoPack en Windows

## Un único instalador

El archivo **AutoPack-Setup-x64.exe** instala la aplicación completa en Windows 10/11 x64. Incluye:

- CPython 3.14.11 x64, aislado del Python que pueda tener el equipo.
- Un solo entorno virtual: `.venv-core`.
- Las dependencias fijadas para la HMI, simulación, PostgreSQL, OpenCV, Pillow y TensorFlow CPU.
- Las ruedas binarias necesarias para instalar sin Internet.
- El runtime oficial de Microsoft Visual C++ x64, necesario para las bibliotecas nativas de visión.

No requiere Python, Git, Node.js ni conexión a Internet en el equipo de destino. El instalador solicita elevación de Windows para poder registrar o actualizar el runtime compartido de Microsoft Visual C++. No instala ni modifica PostgreSQL.

El CI compila y prueba el instalador en una máquina Windows limpia, pero no lo sube como artefacto porque el EXE de visión IA supera la cuota incluida en GitHub Free. Para generar el archivo en el PC de desarrollo:

1. Instala NSIS 3.13 una sola vez con `winget install --exact --id NSIS.NSIS`.
2. Abre PowerShell en la raíz del repositorio actualizado y ejecuta ` .\crear_build_windows.ps1` (sin espacio inicial).
3. El archivo `dist\AutoPack-Setup-x64.exe` y `dist\AutoPack-Setup-x64.exe.sha256` quedarán listos para copiar a la PC de destino.
4. Comprueba el SHA-256 con el archivo lateral y ejecuta el EXE. Acepta el aviso de Windows para instalar el runtime de Visual C++.
5. Al finalizar, inicia AutoPack con el acceso directo del escritorio o el menú Inicio.

La instalación predeterminada queda en `%LOCALAPPDATA%\Programs\AutoPack`. El instalador no modifica PATH ni otras instalaciones de Python.

## Un solo Python en todo el proyecto

El proyecto usa CPython **3.14.11** tanto para HMI, simulación, integraciones PostgreSQL, OpenCV y visión IA como para pruebas. Todas las dependencias viven en `.venv-core`. Ya no se requiere un segundo Python ni otro archivo de requisitos o instalador para TensorFlow.

TensorFlow se instala en modo CPU. No se instala CUDA, cuDNN ni otro entorno para GPU. El modelo H5 y los datos de entrenamiento siguen siendo archivos locales del usuario y no se incluyen en el instalador.

## Datos y actualizaciones

Las actualizaciones en la misma carpeta reutilizan el runtime y el entorno privado, actualizan el código y las dependencias, y conservan los datos locales. La desinstalación elimina el código y los entornos privados, pero **no elimina** perfiles de conexión, registros, calibraciones, modelos, datasets ni archivos que no pertenezcan a la distribución. Si queda información local, la carpeta de AutoPack permanece para que el usuario decida qué hacer con ella.

El perfil PostgreSQL cifrado con DPAPI es específico de la cuenta de Windows. Para utilizar el perfil que se guardó en una copia anterior del repositorio, copia `.autopack-local\postgres-connection.dpapi` desde esa copia a `.autopack-local` en la carpeta instalada, usando la misma cuenta de Windows. El instalador no incluye credenciales ni mueve ese archivo automáticamente.

## PostgreSQL

PostgreSQL continúa siendo un servicio independiente. La instalación no instala ni inicia servidores, no cambia puertos o servicios, no crea bases de datos ni ejecuta migraciones. La conexión se configura y valida explícitamente en la HMI.

## Crear el instalador

En un Windows 10/11 x64 de desarrollo se necesita Git, un Python 3.10+ x64 con pip y NSIS 3.13. El script descarga las ruedas objetivo para CPython 3.14.11 con etiquetas de plataforma explícitas, así que no necesitas instalar otra versión de Python solo para compilar. Instala NSIS una sola vez:

```powershell
winget install --exact --id NSIS.NSIS
```

Después, abre PowerShell en la raíz del repositorio y ejecuta:

```powershell
.\crear_build_windows.ps1
```

El script descarga el instalador oficial de CPython 3.14.11 y verifica su SHA-256, comprueba la firma de Microsoft del redistribuible VC++, y usa pip para resolver y descargar las ruedas binarias para CPython 3.14.11/Windows x64. Luego comprueba que el wheelhouse satisface los requisitos sin acceso a Internet y compila el EXE con NSIS 3.13. El equipo donde se instala AutoPack no necesita Python.

Se generan:

- `dist\AutoPack-Setup-x64.exe`
- `dist\AutoPack-Setup-x64.exe.sha256`

El paquete se construye desde `git archive HEAD`; por eso no incorpora archivos sin seguimiento, archivos ignorados, perfiles DPAPI, entornos locales, bases de datos, modelos ni datasets. El empaquetador falla si detecta datos sensibles rastreados en Git.

## Pruebas de CI

El flujo de Windows compila el instalador, lo instala en una ruta limpia, valida la versión privada de Python, ejecuta `pip check`, importa TensorFlow/OpenCV/Pillow/NumPy/psycopg, compila Python, prueba JavaScript, ejecuta la suite de pruebas y comprueba la respuesta HTTP de la HMI. Finalmente desinstala AutoPack y comprueba que los datos locales de prueba sobreviven.

El instalador no está firmado con Authenticode. Comprueba el hash del artefacto y descárgalo únicamente desde las ejecuciones oficiales del repositorio.
