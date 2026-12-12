[CmdletBinding()]
param(
    [switch]$SkipTests,
    [switch]$NoDesktopShortcut
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-CheckedNative {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList
    )
    & $FilePath @ArgumentList
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw ("El comando '{0}' terminó con código {1}." -f $FilePath, $code)
    }
}

function Get-PythonVersion {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$PrefixArguments = @()
    )
    $arguments = @()
    $arguments += $PrefixArguments
    $arguments += @("-c", "import sys; print('%d.%d.%d' % sys.version_info[:3])")
    $output = & $FilePath @arguments
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw "No se pudo consultar la versión del intérprete Python."
    }
    try {
        return [version]$output.Trim()
    } catch {
        throw ("La versión de Python devuelta no se pudo interpretar: {0}" -f $output)
    }
}

function Assert-SupportedPython {
    param([Parameter(Mandatory = $true)][version]$Version)
    if (($Version.Major -ne 3) -or ($Version.Minor -ne 15) -or ($Version.Build -lt 2)) {
        throw ("AutoPack requiere CPython 3.15.2 o posterior dentro de la serie 3.15. Se detectó {0}." -f $Version)
    }
}

$projectRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$requirements = Join-Path $projectRoot "requirements-core.txt"
$venvDirectory = Join-Path $projectRoot ".venv-core"
$venvPython = Join-Path $venvDirectory "Scripts\python.exe"

foreach ($requiredPath in @(
    $requirements,
    (Join-Path $projectRoot "servidor_hmi.py"),
    (Join-Path $projectRoot "iniciar_hmi.bat"),
    (Join-Path $projectRoot "hmi\theme.js"),
    (Join-Path $projectRoot "hmi\themes.css")
)) {
    if (-not (Test-Path -LiteralPath $requiredPath -PathType Leaf)) {
        throw ("Falta un archivo requerido de AutoPack: {0}" -f $requiredPath)
    }
}

if (Test-Path -LiteralPath $venvPython -PathType Leaf) {
    Write-Host "Se reutilizará el entorno .venv-core existente; no se eliminará ni reemplazará." -ForegroundColor Cyan
    $python = $venvPython
    $pythonVersion = Get-PythonVersion -FilePath $python
    Assert-SupportedPython -Version $pythonVersion
} else {
    $launcher = Get-Command "py.exe" -ErrorAction SilentlyContinue
    if ($launcher) {
        $pythonCommand = $launcher.Source
        $prefixArguments = @("-3.15")
    } else {
        $pythonCommandInfo = Get-Command "python.exe" -ErrorAction SilentlyContinue
        if (-not $pythonCommandInfo) {
            throw "No se encontró Python. Instala CPython 3.15.2 x64 y vuelve a ejecutar este instalador."
        }
        $pythonCommand = $pythonCommandInfo.Source
        $prefixArguments = @()
    }

    $pythonVersion = Get-PythonVersion -FilePath $pythonCommand -PrefixArguments $prefixArguments
    Assert-SupportedPython -Version $pythonVersion

    Write-Host ("Creando entorno virtual .venv-core con Python {0}..." -f $pythonVersion) -ForegroundColor Cyan
    $createArguments = @()
    $createArguments += $prefixArguments
    $createArguments += @("-m", "venv", $venvDirectory)
    Invoke-CheckedNative -FilePath $pythonCommand -ArgumentList $createArguments
    if (-not (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
        throw "Python terminó sin crear .venv-core\Scripts\python.exe."
    }
    $python = $venvPython
}

Write-Host "Instalando las dependencias principales fijadas..." -ForegroundColor Cyan
Invoke-CheckedNative -FilePath $python -ArgumentList @("-m", "pip", "install", "--only-binary=:all:", "-r", $requirements)

Write-Host "Comprobando dependencias..." -ForegroundColor Cyan
Invoke-CheckedNative -FilePath $python -ArgumentList @("-m", "pip", "check")

Write-Host "Compilando el código Python..." -ForegroundColor Cyan
Invoke-CheckedNative -FilePath $python -ArgumentList @("-m", "compileall", "-q", "autopack", "main.py", "servidor_hmi.py", "tests")

$node = Get-Command "node.exe" -ErrorAction SilentlyContinue
if ($node) {
    Write-Host "Validando sintaxis JavaScript de la HMI..." -ForegroundColor Cyan
    Get-ChildItem -LiteralPath (Join-Path $projectRoot "hmi") -Filter "*.js" -File | ForEach-Object {
        Invoke-CheckedNative -FilePath $node.Source -ArgumentList @("--check", $_.FullName)
    }
} else {
    Write-Host "Node.js no está instalado; se omite la comprobación local de sintaxis JavaScript (CI la ejecuta)." -ForegroundColor Yellow
}

if (-not $SkipTests) {
    Write-Host "Ejecutando las pruebas del proyecto..." -ForegroundColor Cyan
    Invoke-CheckedNative -FilePath $python -ArgumentList @("-m", "pytest", "-q")
} else {
    Write-Host "Pruebas omitidas por solicitud; el CI ejecuta la suite completa." -ForegroundColor Yellow
}

if (-not $NoDesktopShortcut) {
    try {
        $desktop = [Environment]::GetFolderPath("Desktop")
        if (-not [string]::IsNullOrWhiteSpace($desktop)) {
            $launcherPath = Join-Path $projectRoot "iniciar_hmi.bat"
            $shortcutPath = Join-Path $desktop "AutoPack HMI.lnk"
            $shell = New-Object -ComObject WScript.Shell
            $shortcut = $shell.CreateShortcut($shortcutPath)
            $shortcut.TargetPath = $env:ComSpec
            $shortcut.Arguments = '/c "' + $launcherPath + '"'
            $shortcut.WorkingDirectory = $projectRoot
            $shortcut.Description = "Iniciar la interfaz local de AutoPack"
            $shortcut.Save()
            Write-Host "Acceso directo creado en el escritorio." -ForegroundColor Green
        }
    } catch {
        Write-Warning ("No se pudo crear el acceso directo; puedes usar iniciar_hmi.bat. Detalle: {0}" -f $_.Exception.Message)
    }
}

Write-Host ""
Write-Host "AutoPack quedó instalado." -ForegroundColor Green
Write-Host "Inicia el proyecto con iniciar_hmi.bat o con el acceso directo del escritorio."
Write-Host "El instalador no instala ni configura PostgreSQL y no ejecuta migraciones."
