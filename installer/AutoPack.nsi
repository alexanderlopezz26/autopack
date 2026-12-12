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

Function .onInit
  SetShellVarContext current
FunctionEnd

Section "AutoPack (obligatorio)" SEC_CORE
  ; Refuse an incompatible existing install before overwriting application files.
  IfFileExists "$INSTDIR\.runtime\python.exe" 0 runtime_checked
  ExecWait '"$INSTDIR\.runtime\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "La instalación existente utiliza otra versión de Python. Haz una copia de tus datos y desinstala esa versión antes de continuar."
    Abort
  ${EndIf}

runtime_checked:
  IfFileExists "$INSTDIR\.venv-core\Scripts\python.exe" 0 venv_checked
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "El entorno .venv-core existente usa otra versión de Python. No se reemplazó ni eliminó."
    Abort
  ${EndIf}

venv_checked:
  SetOutPath "$INSTDIR"
  File /r "${STAGING_ROOT}\app\*"

  SetOutPath "$PLUGINSDIR"
  File "${STAGING_ROOT}\python-3.14.11-amd64.exe"
  File "${STAGING_ROOT}\VC_redist.x64.exe"
  SetOutPath "$PLUGINSDIR\wheelhouse"
  File /r "${STAGING_ROOT}\wheelhouse\*"

  DetailPrint "Instalando el runtime de Microsoft Visual C++..."
  ExecWait '"$PLUGINSDIR\VC_redist.x64.exe" /install /quiet /norestart' $ExitCode
  ${If} $ExitCode != 0
  ${AndIf} $ExitCode != 1638
  ${AndIf} $ExitCode != 3010
    MessageBox MB_ICONSTOP "No se pudo instalar el runtime de Microsoft Visual C++ (código $ExitCode)."
    Abort
  ${EndIf}
  ${If} $ExitCode == 3010
    SetRebootFlag true
  ${EndIf}

  DetailPrint "Instalando CPython 3.14.11 en el directorio privado de AutoPack..."
  IfFileExists "$INSTDIR\.runtime\python.exe" runtime_ready
  ExecWait '"$PLUGINSDIR\python-3.14.11-amd64.exe" /quiet InstallAllUsers=0 TargetDir="$INSTDIR\.runtime" Include_launcher=0 Include_pip=1 Include_test=0 Include_tcltk=0 Include_doc=0 PrependPath=0 Shortcuts=0 AssociateFiles=0' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "No se pudo instalar el runtime privado de CPython (código $ExitCode)."
    Abort
  ${EndIf}

runtime_ready:
  ExecWait '"$INSTDIR\.runtime\python.exe" -c "import sys; raise SystemExit(0 if sys.version_info[:3] == (3,14,11) else 1)' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "El runtime privado no es CPython 3.14.11."
    Abort
  ${EndIf}

  DetailPrint "Creando el único entorno de Python de AutoPack..."
  IfFileExists "$INSTDIR\.venv-core\Scripts\python.exe" venv_ready
  ExecWait '"$INSTDIR\.runtime\python.exe" -m venv "$INSTDIR\.venv-core"' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "No se pudo crear el entorno privado .venv-core (código $ExitCode)."
    Abort
  ${EndIf}

venv_ready:
  DetailPrint "Instalando todas las dependencias desde el paquete local, sin Internet..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -m pip install --disable-pip-version-check --no-index --find-links "$PLUGINSDIR\wheelhouse" -r "$INSTDIR\requirements-core.txt"' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "No se pudieron instalar las dependencias incluidas. Vuelve a ejecutar este instalador para reparar la instalación."
    Abort
  ${EndIf}

  DetailPrint "Verificando dependencias..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -m pip check' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "La verificación de dependencias falló."
    Abort
  ${EndIf}

  DetailPrint "Verificando TensorFlow, OpenCV, NumPy, Pillow y PostgreSQL..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -c "import tensorflow, cv2, numpy, PIL, psycopg"' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "Una dependencia nativa no pudo iniciar. Revisa el runtime de Microsoft Visual C++."
    Abort
  ${EndIf}

  DetailPrint "Comprobando la compilación de AutoPack..."
  ExecWait '"$INSTDIR\.venv-core\Scripts\python.exe" -m compileall -q autopack main.py servidor_hmi.py' $ExitCode
  ${If} $ExitCode != 0
    MessageBox MB_ICONSTOP "La comprobación de los archivos Python falló."
    Abort
  ${EndIf}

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
  RMDir /r "$INSTDIR\.venv"
  Delete "$INSTDIR\requirements-ia.txt"
  Delete "$INSTDIR\instalar_ia.bat"
  Delete "$INSTDIR\Instalar AutoPack.cmd"
  Delete "$INSTDIR\instalar_autopack.ps1"

  !include "${STAGING_ROOT}\uninstall-files.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
