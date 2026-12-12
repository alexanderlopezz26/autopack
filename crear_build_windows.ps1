[CmdletBinding()]
param(
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "dist")
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Invoke-GitChecked {
    param([string[]]$ArgumentList)
    & $script:gitCommand.Source @ArgumentList
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw ("Git terminó con código {0}: git {1}" -f $code, ($ArgumentList -join " "))
    }
}

$repositoryRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$gitCommand = Get-Command "git.exe" -ErrorAction SilentlyContinue
if (-not $gitCommand) {
    $gitCommand = Get-Command "git" -ErrorAction SilentlyContinue
}
if (-not $gitCommand) {
    throw "Se requiere Git para crear el paquete desde los archivos rastreados."
}

Invoke-GitChecked -ArgumentList @("-C", $repositoryRoot, "rev-parse", "--is-inside-work-tree")
$shortCommit = (& $gitCommand.Source -C $repositoryRoot rev-parse --short=12 HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($shortCommit)) {
    throw "No se pudo identificar el commit que se empaquetará."
}

$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$archiveName = "AutoPack-Windows-{0}.zip" -f $shortCommit
$archivePath = Join-Path $outputRoot $archiveName
$checksumPath = $archivePath + ".sha256"

if (Test-Path -LiteralPath $archivePath) {
    Remove-Item -LiteralPath $archivePath -Force
}
if (Test-Path -LiteralPath $checksumPath) {
    Remove-Item -LiteralPath $checksumPath -Force
}

Write-Host ("Creando paquete reproducible desde HEAD {0}..." -f $shortCommit) -ForegroundColor Cyan
Invoke-GitChecked -ArgumentList @(
    "-C", $repositoryRoot,
    "archive",
    "--format=zip",
    "--prefix=AutoPack/",
    "--output=$archivePath",
    "HEAD"
)

if (-not (Test-Path -LiteralPath $archivePath -PathType Leaf)) {
    throw "Git no produjo el archivo ZIP."
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::OpenRead($archivePath)
try {
    $entries = @($zip.Entries | ForEach-Object { $_.FullName })
    $requiredEntries = @(
        "AutoPack/README.md",
        "AutoPack/Instalar AutoPack.cmd",
        "AutoPack/instalar_autopack.ps1",
        "AutoPack/crear_build_windows.ps1",
        "AutoPack/iniciar_hmi.bat",
        "AutoPack/requirements-core.txt",
        "AutoPack/hmi/index.html",
        "AutoPack/hmi/theme.js",
        "AutoPack/hmi/themes.css",
        "AutoPack/servidor_hmi.py"
    )
    foreach ($required in $requiredEntries) {
        if ($entries -notcontains $required) {
            throw ("El paquete no contiene el archivo requerido: {0}" -f $required)
        }
    }

    foreach ($entry in $entries) {
        if ($entry.EndsWith("/")) { continue }
        $relative = $entry.Substring("AutoPack/".Length)
        $sensitivePath = $false
        if ($relative -match '(?i)^(\.autopack-local/|\.venv[^/]*/|\.aws/|modelos/|datasets/)') {
            $sensitivePath = $true
        }
        if (($relative -match '(^|/)\.env($|\.)') -and ($relative -ne ".env.example")) {
            $sensitivePath = $true
        }
        if ($relative -match '(?i)(^|/)[^/]+\.secret$|(^|/)[^/]+\.(pem|key|p12|pfx)$|(^|/)secrets\.h$|(^|/)sdkconfig$') {
            $sensitivePath = $true
        }
        if ($sensitivePath) {
            throw ("Se bloqueó un archivo local o sensible dentro del paquete: {0}" -f $relative)
        }
    }
} finally {
    $zip.Dispose()
}

$hash = (Get-FileHash -LiteralPath $archivePath -Algorithm SHA256).Hash.ToLowerInvariant()
$checksumLine = "{0}  {1}{2}" -f $hash, $archiveName, [Environment]::NewLine
[IO.File]::WriteAllText($checksumPath, $checksumLine, [Text.Encoding]::ASCII)

Write-Host ("Paquete: {0}" -f $archivePath) -ForegroundColor Green
Write-Host ("SHA-256: {0}" -f $hash)
