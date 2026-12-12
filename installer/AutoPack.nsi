Unicode true
!include "MUI2.nsh"
!include "LogicLib.nsh"

Name "AutoPack"
OutFile "${OUTPUT_FILE}"
InstallDir "$LOCALAPPDATA\Programs\AutoPack"
InstallDirRegKey HKCU "Software\AutoPack" "InstallDir"
RequestExecutionLevel admin
SetCompressor /SOLID lzma
ShowInstDetails show
ShowUninstDetails show

!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "Instalación de AutoPack"
!define MUI_WELCOMEPAGE_TEXT "AutoPack incluye CPython 3.14.11 y todas sus dependencias, incluida la visión IA de CPU. No requiere una instalación previa de Python ni conexión a Internet."
!define MUI_FINISHPAGE_TITLE "AutoPack está instalado"
!define MUI_FINISHPAGE_TEXT "La instalación terminó. Puedes iniciar AutoPack desde el acceso directo del escritorio o del menú Inicio."
!define MUI_FINISHPAGE_RUN "$INSTDIR\iniciar_hmi.bat"
!define MUI_FINISHPAGE_RUN_TEXT "Iniciar AutoPack ahora"

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Spanish"

Var ExitCode

!macro AbortInstall MESSAGE LABEL
  FileOpen $0 "$TEMP\AutoPack-Install.log" a
  FileWrite $0 "FAIL: ${MESSAGE}; exit=$ExitCode$\r$\n"
  FileClose $0
  IfSilent ${LABEL}
  MessageBox MB_ICONSTOP "${MESSAGE}"
${LABEL}:
  SetErrorLevel 1
  Abort
!macroend

Function .onInit
  SetShellVarContext current
  Delete "$TEMP\AutoPack-Install.log"
  Delete "$TEMP\AutoPack-Pip-Install.log"
  Delete "$TEMP\AutoPack-Pip-Failure.txt"
  FileOpen $0 "$TEMP\AutoPack-Install.log" w
  FileWrite $0 "START: AutoPack setup$\r$\n"
  FileClose $0
FunctionEnd

Section "AutoPack (obligatorio)" SEC_CORE
  ; Refuse an incompatible existing install before overwriting application files.
  IfFileExists "$INSTDIR\.runtime\python.exe" 0 runtime_checked
  ExecWait '"$INSTDIR\.runtime\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "La instalación existente utiliza otra versión de Python. Haz una copia de tus datos y desinstala esa versión antes de continuar." silent_error_runtime_version
  ${EndIf}

runtime_checked:
  IfFileExists "$INSTDIR\.venv-core\Scripts\python.exe" 0 venv_checked
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "El entorno .venv-core existente usa otra versión de Python. No se reemplazó ni eliminó." silent_error_venv_version
  ${EndIf}

venv_checked:
  SetOutPath "$INSTDIR"
  File /r "${STAGING_ROOT}\app\*"

  SetOutPath "$INSTDIR\.installer-cache"
  File "${STAGING_ROOT}\python-3.14.11-amd64.exe"
  File "${STAGING_ROOT}\VC_redist.x64.exe"
  SetOutPath "$INSTDIR\.installer-cache\wheelhouse"
  File /r "${STAGING_ROOT}\wheelhouse\*"

  DetailPrint "Instalando el runtime de Microsoft Visual C++..."
  ExecWait '"$INSTDIR\.installer-cache\VC_redist.x64.exe" /install /quiet /norestart' $ExitCode
  ${If} $ExitCode != 0
  ${AndIf} $ExitCode != 1638
  ${AndIf} $ExitCode != 3010
    !insertmacro AbortInstall "No se pudo instalar el runtime de Microsoft Visual C++ (código $ExitCode)." silent_error_vcredist
  ${EndIf}
  ${If} $ExitCode == 3010
    SetRebootFlag true
  ${EndIf}

  DetailPrint "Instalando CPython 3.14.11 en el directorio privado de AutoPack..."
  IfFileExists "$INSTDIR\.runtime\python.exe" runtime_ready
  ExecWait '"$INSTDIR\.installer-cache\python-3.14.11-amd64.exe" /quiet InstallAllUsers=0 TargetDir="$INSTDIR\.runtime" Include_launcher=0 Include_pip=1 Include_test=0 Include_tcltk=0 Include_doc=0 PrependPath=0 Shortcuts=0 AssociateFiles=0' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "No se pudo instalar el runtime privado de CPython (código $ExitCode)." silent_error_python_install
  ${EndIf}

runtime_ready:
  ExecWait '"$INSTDIR\.runtime\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "El runtime privado no es CPython 3.14.11." silent_error_python_version
  ${EndIf}

  DetailPrint "Creando el único entorno de Python de AutoPack..."
  IfFileExists "$INSTDIR\.venv-core\Scripts\python.exe" venv_ready
  ExecWait '"$INSTDIR\.runtime\python.exe" -m venv "$INSTDIR\.venv-core"' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "No se pudo crear el entorno privado .venv-core (código $ExitCode)." silent_error_venv_create
  ${EndIf}

venv_ready:
  DetailPrint "Instalando todas las dependencias desde el paquete local, sin Internet..."
  SetOutPath "$INSTDIR\.installer-cache"
  File "${STAGING_ROOT}\install_dependencies.py"
  IfFileExists "$INSTDIR\.installer-cache\install_dependencies.py" helper_exists 0
  !insertmacro AbortInstall "No se extrajo install_dependencies.py en el caché de instalación." silent_error_helper_missing
helper_exists:
  IfFileExists "$INSTDIR\requirements-core.txt" requirements_exists 0
  !insertmacro AbortInstall "No se encontró requirements-core.txt en la carpeta instalada." silent_error_requirements_missing
requirements_exists:
  IfFileExists "$INSTDIR\.installer-cache\wheelhouse\*.whl" wheelhouse_exists 0
  !insertmacro AbortInstall "El caché no contiene las ruedas de dependencias." silent_error_wheelhouse_missing
wheelhouse_exists:
  FileOpen $0 "$TEMP\AutoPack-Install.log" a
  FileWrite $0 "HELPER_PATH=$INSTDIR\.installer-cache\install_dependencies.py; REQUIREMENTS=$INSTDIR\requirements-core.txt; WHEELHOUSE=$INSTDIR\.installer-cache\wheelhouse$\r$\n"
  FileClose $0
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" "$INSTDIR\.installer-cache\install_dependencies.py" "$INSTDIR" "$INSTDIR\.installer-cache\wheelhouse" "$TEMP\AutoPack-Pip-Install.log" "$TEMP\AutoPack-Pip-Failure.txt"' $ExitCode
  ${If} $ExitCode != 0
    IfFileExists "$TEMP\AutoPack-Pip-Failure.txt" 0 pip_failure_log_missing
    FileOpen $1 "$TEMP\AutoPack-Pip-Failure.txt" r
    pip_failure_log_loop:
      ClearErrors
      FileRead $1 $2
      IfErrors pip_failure_log_done
      FileOpen $0 "$TEMP\AutoPack-Install.log" a
      FileWrite $0 "PIP: $2"
      FileClose $0
      Goto pip_failure_log_loop
    pip_failure_log_done:
    FileClose $1
    Goto pip_failure_log_ready
    pip_failure_log_missing:
    FileOpen $0 "$TEMP\AutoPack-Install.log" a
    FileWrite $0 "PIP: dependency helper failed without writing its diagnostic summary.$\r$\n"
    FileClose $0
    pip_failure_log_ready:
    !insertmacro AbortInstall "No se pudieron instalar las dependencias incluidas. Revisa AutoPack-Install.log para ver el detalle de pip." silent_error_dependencies
  ${EndIf}

  DetailPrint "Verificando dependencias..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -m pip check' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "La verificación de dependencias falló." silent_error_pip_check
  ${EndIf}

  DetailPrint "Verificando TensorFlow, OpenCV, NumPy, Pillow y PostgreSQL..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -c "import tensorflow, cv2, numpy, PIL, psycopg"' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "Una dependencia nativa no pudo iniciar. Revisa el runtime de Microsoft Visual C++." silent_error_native_import
  ${EndIf}

  DetailPrint "Comprobando la compilación de AutoPack..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -m compileall -q autopack main.py servidor_hmi.py' $ExitCode
  ${If} $ExitCode != 0
    !insertmacro AbortInstall "La comprobación de los archivos Python falló." silent_error_compile
  ${EndIf}

  ; Keep the large wheel cache only until setup has fully passed its checks.
  RMDir /r "$INSTDIR\.installer-cache"

  ; Remove only the old managed IA environment and obsolete setup scripts.
  RMDir /r "$INSTDIR\.venv"
  Delete "$INSTDIR\requirements-ia.txt"
  Delete "$INSTDIR\instalar_ia.bat"
  Delete "$INSTDIR\Instalar AutoPack.cmd"
  Delete "$INSTDIR\instalar_autopack.ps1"

  SetOutPath "$INSTDIR"
  CreateDirectory "$SMPROGRAMS\AutoPack"
  CreateShortcut "$SMPROGRAMS\AutoPack\AutoPack.lnk" "$INSTDIR\iniciar_hmi.bat" "" "$INSTDIR\iniciar_hmi.bat"
  CreateShortcut "$SMPROGRAMS\AutoPack\Desinstalar AutoPack.lnk" "$INSTDIR\Uninstall.exe"
  CreateShortcut "$DESKTOP\AutoPack.lnk" "$INSTDIR\iniciar_hmi.bat" "" "$INSTDIR\iniciar_hmi.bat"

  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\AutoPack" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoPack" "DisplayName" "AutoPack"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoPack" "DisplayVersion" "1.0"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoPack" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoPack" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd

Section "Uninstall"
  IfSilent uninstall_silent
  MessageBox MB_OK|MB_ICONINFORMATION "Se eliminará AutoPack y su entorno privado. Los perfiles cifrados, registros, modelos, calibraciones, datasets y otros datos locales se conservarán en: $INSTDIR"
uninstall_silent:
  Delete "$DESKTOP\AutoPack.lnk"
  Delete "$SMPROGRAMS\AutoPack\AutoPack.lnk"
  Delete "$SMPROGRAMS\AutoPack\Desinstalar AutoPack.lnk"
  RMDir "$SMPROGRAMS\AutoPack"
  DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\AutoPack"
  DeleteRegKey HKCU "Software\AutoPack"

  RMDir /r "$INSTDIR\.venv-core"
  RMDir /r "$INSTDIR\.runtime"
  RMDir /r "$INSTDIR\.installer-cache"
  RMDir /r "$INSTDIR\.venv"
  Delete "$INSTDIR\requirements-ia.txt"
  Delete "$INSTDIR\instalar_ia.bat"
  Delete "$INSTDIR\Instalar AutoPack.cmd"
  Delete "$INSTDIR\instalar_autopack.ps1"

  !include "${STAGING_ROOT}\uninstall-files.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
