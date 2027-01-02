[CmdletBinding()]
param(
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "artifacts\portable"),
    [string]$PythonPath = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$pythonVersion = "3.14.11"
$embedUrl = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip"
$embedSha256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
$pipVersion = "26.3"
$vcRedistUrl = "https://aka.ms/vc14/vc_redist.x64.exe"

function Invoke-Checked {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList,
        [Parameter(Mandatory = $true)][string]$Description
    )
    & $FilePath @ArgumentList
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        throw ("{0} terminó con código {1}." -f $Description, $code)
    }
}

function Invoke-WindowsApp {
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [Parameter(Mandatory = $true)][string[]]$ArgumentList,
        [Parameter(Mandatory = $true)][string]$Description
    )
    $psi = [System.Diagnostics.ProcessStartInfo]::new($FilePath)
    $psi.UseShellExecute = $false
    foreach ($arg in $ArgumentList) { $null = $psi.ArgumentList.Add($arg) }
    $proc = [System.Diagnostics.Process]::Start($psi)
    $proc.WaitForExit()
    if ($proc.ExitCode -ne 0) {
        throw ("{0} terminó con código {1}." -f $Description, $proc.ExitCode)
    }
}

function Invoke-DownloadFile {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination
    )
    $curl = Get-Command "curl.exe" -ErrorAction SilentlyContinue
    if ($curl) {
        & $curl.Source -fSL --retry 5 --retry-all-errors --retry-delay 2 --speed-limit 10000 --speed-time 30 -o $Destination $Url
        if ($LASTEXITCODE -eq 0) { return }
    }
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
}

function Get-VerifiedDownload {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination,
        [Parameter(Mandatory = $true)][string]$ExpectedSha256
    )
    Write-Host ("Descargando y verificando {0}..." -f [IO.Path]::GetFileName($Destination)) -ForegroundColor Cyan
    Invoke-DownloadFile -Url $Url -Destination $Destination
    $actual = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $ExpectedSha256) {
        Remove-Item -LiteralPath $Destination -Force -ErrorAction SilentlyContinue
        throw ("La verificación SHA-256 falló para {0}." -f $Url)
    }
}

$repositoryRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$git = Get-Command "git.exe" -ErrorAction SilentlyContinue
if (-not $git) { $git = Get-Command "git" -ErrorAction SilentlyContinue }
if (-not $git) { throw "Se requiere Git para preparar el portable desde el código rastreado." }

& $git.Source -C $repositoryRoot rev-parse --is-inside-work-tree | Out-Null
if ($LASTEXITCODE -ne 0) { throw "La carpeta no pertenece a un repositorio Git." }
$commit = (& $git.Source -C $repositoryRoot rev-parse --short=12 HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($commit)) {
    throw "No se pudo identificar el commit del portable."
}

$treeLines = & $git.Source -C $repositoryRoot ls-tree -r HEAD
if ($LASTEXITCODE -ne 0) { throw "No se pudo inspeccionar el árbol Git." }
foreach ($line in $treeLines) {
    if ($line -match '^120000 blob ') {
        throw "La distribución no admite enlaces simbólicos; revisa el árbol Git."
    }
    $tab = $line.IndexOf([char]9)
    if ($tab -lt 0) { continue }
    $trackedPath = $line.Substring($tab + 1).Replace("\", "/")
    if ($trackedPath -in @("modelos/cajas/keras_model.h5", "modelos/cajas/labels.txt")) {
        continue
    }
    if ($trackedPath -match '(?i)(^|/)(\.autopack-local|\.venv[^/]*|\.runtime|\.aws|modelos|datasets|registros|calibracion)(/|$)' -or
        ($trackedPath -match '(^|/)\.env($|\.)' -and $trackedPath -ne ".env.example") -or
        $trackedPath -match '(?i)(^|/)[^/]+\.secret$|(^|/)[^/]+\.(pem|key|p12|pfx)$|(^|/)secrets\.h$|(^|/)sdkconfig$') {
        throw ("Se bloqueó una ruta local o sensible rastreada: {0}" -f $trackedPath)
    }
}

if (-not [string]::IsNullOrWhiteSpace($PythonPath)) {
    $buildPython = $PythonPath
} else {
    $pythonCandidates = @(Get-Command "python.exe" -All -ErrorAction SilentlyContinue |
        Where-Object { $_.Source -notlike "*\WindowsApps\*" })
    if ($pythonCandidates.Count -gt 0) {
        $buildPython = $pythonCandidates[0].Source
    } else {
        $pythonCommand = Get-Command "python.exe" -ErrorAction SilentlyContinue
        if (-not $pythonCommand) { throw "Se necesita Python x64 3.10 o posterior con pip en el equipo de construcción." }
        $buildPython = $pythonCommand.Source
    }
}
$buildVersion = (& $buildPython -I -c "import sys; print('.'.join(map(str, sys.version_info[:3])))").Trim()
if ($LASTEXITCODE -ne 0 -or $buildVersion -notmatch '^3\.(10|11|12|13|14|15)\.') {
    throw ("Se requiere Python 3.10+ x64 para preparar el portable. Se detectó {0}." -f $buildVersion)
}
$buildBits = (& $buildPython -I -c "import struct; print(struct.calcsize('P') * 8)").Trim()
if ($LASTEXITCODE -ne 0 -or $buildBits -ne "64") { throw "La construcción requiere Python x64." }
Invoke-Checked -FilePath $buildPython -ArgumentList @("-m", "pip", "--version") -Description "Comprobación de pip"

$dotnetCandidates = @(
    (Join-Path $env:LOCALAPPDATA "Microsoft\dotnet\dotnet.exe"),
    (Join-Path $env:ProgramFiles "dotnet\dotnet.exe")
)
foreach ($cmd in @(Get-Command "dotnet.exe" -All -ErrorAction SilentlyContinue; Get-Command "dotnet" -All -ErrorAction SilentlyContinue)) {
    if ($cmd -and $cmd.Source) { $dotnetCandidates += $cmd.Source }
}
$dotnetExe = $null
foreach ($candidate in ($dotnetCandidates | Where-Object { $_ -and (Test-Path -LiteralPath $_) } | Select-Object -Unique)) {
    $sdks = & $candidate --list-sdks 2>$null
    if ($LASTEXITCODE -eq 0 -and (@($sdks) | Where-Object { $_ -match '^10\.' })) {
        $dotnetExe = $candidate
        break
    }
}
if (-not $dotnetExe) {
    throw "Se requiere .NET 10 SDK para compilar AutoPack.exe. El equipo donde se usa el portable no necesita .NET."
}

$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$zipPath = Join-Path $outputRoot "AutoPack-portable-x64.zip"
$checksumPath = $zipPath + ".sha256"
$stage = Join-Path ([IO.Path]::GetTempPath()) ("autopack-portable-" + [guid]::NewGuid().ToString("N"))
$sourceArchive = Join-Path $stage "source.zip"
$sourceRoot = Join-Path $stage "source"
$packageRoot = Join-Path $stage "AutoPack-portable-x64"
$appRoot = Join-Path $packageRoot "app"
$runtimeRoot = Join-Path $packageRoot "runtime"
$wheelhouse = Join-Path $stage "wheelhouse"
$sitePackages = Join-Path $runtimeRoot "Lib\site-packages"
$embedPackage = Join-Path $stage "python-3.14.11-embed-amd64.zip"
$stagedZip = Join-Path $stage "AutoPack-portable-x64.zip"
$vcRedist = Join-Path $stage "VC_redist.x64.exe"

try {
    New-Item -ItemType Directory -Path $sourceRoot, $appRoot, $wheelhouse, $sitePackages -Force | Out-Null

    Write-Host ("Preparando fuentes rastreadas del commit {0}..." -f $commit) -ForegroundColor Cyan
    & $git.Source -C $repositoryRoot archive --format=zip "--prefix=AutoPack/" "--output=$sourceArchive" HEAD
    if ($LASTEXITCODE -ne 0) { throw "git archive no pudo preparar las fuentes." }
    Expand-Archive -LiteralPath $sourceArchive -DestinationPath $sourceRoot -Force
    $archiveRoot = Join-Path $sourceRoot "AutoPack"
    if (-not (Test-Path -LiteralPath $archiveRoot -PathType Container)) {
        throw "El archivo fuente no contiene la carpeta raíz AutoPack/."
    }

    foreach ($entry in Get-ChildItem -LiteralPath $archiveRoot -Force) {
        Copy-Item -LiteralPath $entry.FullName -Destination $appRoot -Recurse -Force
    }
    foreach ($relative in @(
        ".github", ".gitignore", ".gitattributes", "tests", "firmware",
        "launcher", "installer", "crear_portable_windows.ps1", "crear_build_windows.ps1",
        "iniciar_hmi.bat", "python_autopack.bat", "dist", "ruff.toml"
    )) {
        $path = Join-Path $appRoot $relative
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Recurse -Force
        }
    }

    foreach ($forbidden in @("AGENTS.md", "DESIGN.md", "PORTFOLIO_GUIDE.md", "PROJECT_PLAN.md", "TASKS.md")) {
        if (Test-Path -LiteralPath (Join-Path $appRoot $forbidden)) {
            throw ("Se detectó un documento interno de desarrollo en el payload portable: {0}" -f $forbidden)
        }
    }

    foreach ($required in @("servidor_hmi.py", "requirements-core.txt", "autopack", "hmi", "datos")) {
        if (-not (Test-Path -LiteralPath (Join-Path $appRoot $required))) {
            throw ("Falta contenido esencial en el paquete: {0}" -f $required)
        }
    }

    # Include the local default box classification model (kept outside Git) when present on the build machine.
    $localModelDir = Join-Path $repositoryRoot "modelos\cajas"
    $localH5 = Join-Path $localModelDir "keras_model.h5"
    $localLabels = Join-Path $localModelDir "labels.txt"
    if ((Test-Path -LiteralPath $localH5 -PathType Leaf) -and (Test-Path -LiteralPath $localLabels -PathType Leaf)) {
        $bundledModelDir = Join-Path $appRoot "modelos\cajas"
        New-Item -ItemType Directory -Path $bundledModelDir -Force | Out-Null
        Copy-Item -LiteralPath $localH5 -Destination (Join-Path $bundledModelDir "keras_model.h5") -Force
        Copy-Item -LiteralPath $localLabels -Destination (Join-Path $bundledModelDir "labels.txt") -Force
        Write-Host "Modelo de visión por defecto incluido en app\modelos\cajas\." -ForegroundColor Cyan
    }

    Get-VerifiedDownload -Url $embedUrl -Destination $embedPackage -ExpectedSha256 $embedSha256
    Expand-Archive -LiteralPath $embedPackage -DestinationPath $runtimeRoot -Force

    $pthFile = Get-ChildItem -LiteralPath $runtimeRoot -Filter "python*._pth" -File | Select-Object -First 1
    if (-not $pthFile) { throw "El paquete embebible de Python no contiene el archivo ._pth esperado." }
    $pthLines = @(
        "python314.zip",
        ".",
        "Lib\site-packages",
        "..\app",
        "import site"
    )
    [IO.File]::WriteAllLines($pthFile.FullName, $pthLines, [Text.Encoding]::ASCII)

    Write-Host "Descargando ruedas Windows x64 para CPython 3.14.11..." -ForegroundColor Cyan
    $targetArguments = @(
        "--only-binary=:all:",
        "--platform", "win_amd64",
        "--python-version", $pythonVersion,
        "--implementation", "cp",
        "--abi", "cp314",
        "--disable-pip-version-check"
    )
    $downloadArguments = @("-m", "pip", "download") + $targetArguments + @(
        "--dest", $wheelhouse,
        "-r", (Join-Path $appRoot "requirements-core.txt"),
        ("pip==" + $pipVersion)
    )
    Invoke-Checked -FilePath $buildPython -ArgumentList $downloadArguments -Description "Descarga de dependencias del portable"

    Write-Host "Instalando dependencias en el runtime embebido, sin modificar Python del equipo..." -ForegroundColor Cyan
    $installArguments = @("-m", "pip", "install", "--no-index", "--find-links", $wheelhouse,
        "--no-compile", "--target", $sitePackages) + $targetArguments + @(
        "-r", (Join-Path $appRoot "requirements-core.txt"),
        ("pip==" + $pipVersion)
    )
    Invoke-Checked -FilePath $buildPython -ArgumentList $installArguments -Description "Instalación cruzada en el runtime embebido"

    Write-Host "Eliminando cabeceras C++ de compilación y cachés para evitar rutas >260 caracteres en Windows..." -ForegroundColor Cyan
    foreach ($pruneRel in @("tensorflow\include", "tensorflow\xla_aot_runtime_src")) {
        $prunePath = Join-Path $sitePackages $pruneRel
        if (Test-Path -LiteralPath $prunePath) {
            Remove-Item -LiteralPath $prunePath -Recurse -Force
        }
    }

    $portablePython = Join-Path $runtimeRoot "python.exe"
    $previousDontWriteBytecode = $env:PYTHONDONTWRITEBYTECODE
    $env:PYTHONDONTWRITEBYTECODE = "1"
    try {
        Invoke-Checked -FilePath $portablePython -ArgumentList @(
            "-B", "-c", "import sys, pip, tensorflow, cv2, numpy, PIL, psycopg; assert sys.version_info[:3] == (3,14,11); print('Python', sys.version.split()[0], 'TensorFlow', tensorflow.__version__)"
        ) -Description "Verificación del runtime embebido"
        Invoke-Checked -FilePath $portablePython -ArgumentList @("-B", "-m", "pip", "check") -Description "Verificación de dependencias del portable"
    }
    finally {
        $env:PYTHONDONTWRITEBYTECODE = $previousDontWriteBytecode
    }

    Write-Host "Publicando el lanzador WinForms autocontenido..." -ForegroundColor Cyan
    $launcherPublish = Join-Path $stage "launcher-publish"
    Invoke-Checked -FilePath $dotnetExe -ArgumentList @(
        "publish", (Join-Path $repositoryRoot "launcher\AutoPack.Launcher.csproj"),
        "-c", "Release", "-r", "win-x64", "--self-contained", "true",
        "-p:PublishSingleFile=true", "-p:IncludeNativeLibrariesForSelfExtract=true",
        "-o", $launcherPublish
    ) -Description "Publicación de AutoPack.exe"

    foreach ($entry in Get-ChildItem -LiteralPath $launcherPublish -Force) {
        if ($entry.Extension -ieq ".pdb") { continue }
        Copy-Item -LiteralPath $entry.FullName -Destination $packageRoot -Recurse -Force
    }
    $launcherExe = Join-Path $packageRoot "AutoPack.exe"
    if (-not (Test-Path -LiteralPath $launcherExe -PathType Leaf)) {
        throw "No se generó AutoPack.exe."
    }
    $previousDontWriteBytecode = $env:PYTHONDONTWRITEBYTECODE
    $env:PYTHONDONTWRITEBYTECODE = "1"
    try {
        Invoke-WindowsApp -FilePath $launcherExe -ArgumentList @("--self-test") -Description "Autoprueba del lanzador compilado"
    }
    finally {
        $env:PYTHONDONTWRITEBYTECODE = $previousDontWriteBytecode
    }

    Get-ChildItem -LiteralPath $sitePackages -Directory -Filter "__pycache__" -Recurse -ErrorAction SilentlyContinue |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

    $maxRelativeLength = 0
    $longestRelative = ""
    $stagePrefixLength = $stage.Length + 1
    Get-ChildItem -LiteralPath $packageRoot -Recurse -File | ForEach-Object {
        $rel = $_.FullName.Substring($stagePrefixLength)
        if ($rel.Length -gt $maxRelativeLength) {
            $maxRelativeLength = $rel.Length
            $longestRelative = $rel
        }
    }
    Write-Host ("Ruta relativa más larga en el ZIP: {0} caracteres ({1})" -f $maxRelativeLength, $longestRelative) -ForegroundColor Cyan
    if ($maxRelativeLength -gt 155) {
        throw ("Se detectó una ruta interna demasiado larga ({0} > 155) que podría fallar en el Explorador de Windows: {1}" -f $maxRelativeLength, $longestRelative)
    }

    Write-Host "Preparando runtime oficial de Microsoft Visual C++ (solo se ejecuta si se necesita)..." -ForegroundColor Cyan
    Invoke-DownloadFile -Url $vcRedistUrl -Destination $vcRedist
    $signature = Get-AuthenticodeSignature -LiteralPath $vcRedist
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "CN=Microsoft Corporation") {
        throw "El redistribuible de Visual C++ no tiene una firma válida de Microsoft."
    }
    $prerequisites = Join-Path $packageRoot "prerequisites"
    New-Item -ItemType Directory -Path $prerequisites -Force | Out-Null
    Copy-Item -LiteralPath $vcRedist -Destination (Join-Path $prerequisites "VC_redist.x64.exe") -Force

    $quickStart = @"
AUTOPACK PORTABLE - WINDOWS x64 (ESPAÑOL / ENGLISH)
===================================================

[ESPAÑOL]
1. Extrae toda la carpeta AutoPack-portable-x64 desde este ZIP. No ejecutes AutoPack.exe desde dentro del ZIP.
2. Abre AutoPack.exe. La primera ejecución te pedirá elegir idioma y dónde conservar modelos, calibraciones, conexiones y registros.
3. AutoPack abrirá la HMI en una ventana independiente y permanecerá en segundo plano junto al reloj de Windows.
4. Cambia idioma (Español / English) y tema (Sistema / Claro / Oscuro) en la HMI o desde el icono de bandeja.
5. Cierra la aplicación desde el menú del icono de bandeja: Detener AutoPack y salir.

[ENGLISH]
1. Extract the full AutoPack-portable-x64 folder from this ZIP. Do not run AutoPack.exe from inside the ZIP.
2. Open AutoPack.exe. First run lets you choose the language and where to store models, calibrations, connections, and logs.
3. AutoPack opens the HMI in a standalone window and stays running in the Windows system tray.
4. Switch language (Español / English) and theme (System / Light / Dark) in the HMI or from the tray icon.
5. Close the app from the tray icon menu: Stop AutoPack and exit.

El equipo destino no necesita Python, Git, Node, .NET ni NSIS. PostgreSQL sigue siendo opcional y externo.
The target PC does not need Python, Git, Node, .NET, or NSIS. PostgreSQL remains optional and external.
La carpeta de datos está fuera del portable y se conserva al sustituir o actualizar esta carpeta.
The data folder lives outside the portable directory and is preserved across updates.
SmartScreen e integridad: AutoPack.exe se compila en GitHub Actions sin certificado EV comercial, por lo que Windows SmartScreen puede mostrar advertencia en el primer arranque; verifica el archivo .sha256 y la atestación de procedencia en GitHub Releases.
SmartScreen & integrity: AutoPack.exe is built in GitHub Actions without a commercial EV certificate, so Windows SmartScreen may prompt on first run; verify the .sha256 checksum and GitHub Actions build provenance attestation in GitHub Releases.
"@
    [IO.File]::WriteAllText((Join-Path $packageRoot "LEEME-PRIMERO.txt"), $quickStart, (New-Object System.Text.UTF8Encoding($true)))

    Write-Host "Comprimiendo distribución portable..." -ForegroundColor Cyan
    Compress-Archive -LiteralPath $packageRoot -DestinationPath $stagedZip -CompressionLevel Optimal
    $hash = (Get-FileHash -LiteralPath $stagedZip -Algorithm SHA256).Hash.ToLowerInvariant()
    $stagedChecksum = Join-Path $stage "AutoPack-portable-x64.zip.sha256"
    [IO.File]::WriteAllText($stagedChecksum,
        ("{0}  {1}{2}" -f $hash, [IO.Path]::GetFileName($zipPath), [Environment]::NewLine),
        [Text.Encoding]::ASCII)

    Move-Item -LiteralPath $stagedZip -Destination $zipPath -Force
    Move-Item -LiteralPath $stagedChecksum -Destination $checksumPath -Force

    $metadata = [ordered]@{
        product = "AutoPack"
        commit = $commit
        built_at_utc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
        embedded_python = $pythonVersion
        zip_file = [IO.Path]::GetFileName($zipPath)
        sha256 = $hash
        size_bytes = (Get-Item -LiteralPath $zipPath).Length
        max_relative_path_length = $maxRelativeLength
    }
    $metadataPath = Join-Path $outputRoot "build-metadata.json"
    [IO.File]::WriteAllText($metadataPath, ($metadata | ConvertTo-Json -Depth 4) + [Environment]::NewLine, (New-Object System.Text.UTF8Encoding($false)))

    $sizeMb = [math]::Round((Get-Item -LiteralPath $zipPath).Length / 1MB, 1)
    Write-Host ""
    Write-Host ("Portable: {0}" -f $zipPath) -ForegroundColor Green
    Write-Host ("Commit: {0}" -f $commit)
    Write-Host ("CPython embebido: {0}" -f $pythonVersion)
    Write-Host ("Ruedas incluidas: {0}" -f (Get-ChildItem -LiteralPath $wheelhouse -Filter "*.whl" -File).Count)
    Write-Host ("Tamaño ZIP: {0} MB" -f $sizeMb)
    Write-Host ("SHA-256: {0}" -f $hash)
}
finally {
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}
