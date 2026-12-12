[CmdletBinding()]
param(
    [string]$OutputDirectory = (Join-Path $PSScriptRoot "dist")
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

$pythonVersion = "3.14.11"
$pythonUrl = "https://www.python.org/ftp/python/3.14.11/python-3.14.11-amd64.exe"
$pythonSha256 = "6151191bc5710e215e92edd214056313415330105e563c8028b78054539dabae"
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

function Get-VerifiedDownload {
    param(
        [Parameter(Mandatory = $true)][string]$Url,
        [Parameter(Mandatory = $true)][string]$Destination,
        [Parameter(Mandatory = $true)][string]$ExpectedSha256
    )
    Write-Host ("Descargando {0}..." -f [IO.Path]::GetFileName($Destination)) -ForegroundColor Cyan
    Invoke-WebRequest -Uri $Url -OutFile $Destination -UseBasicParsing
    $actual = (Get-FileHash -LiteralPath $Destination -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($actual -ne $ExpectedSha256) {
        Remove-Item -LiteralPath $Destination -Force -ErrorAction SilentlyContinue
        throw ("La verificación SHA-256 falló para {0}." -f $Url)
    }
}

$repositoryRoot = [IO.Path]::GetFullPath($PSScriptRoot)
$git = Get-Command "git.exe" -ErrorAction SilentlyContinue
if (-not $git) { $git = Get-Command "git" -ErrorAction SilentlyContinue }
if (-not $git) { throw "Se requiere Git para crear el instalador desde un commit rastreado." }

& $git.Source -C $repositoryRoot rev-parse --is-inside-work-tree | Out-Null
if ($LASTEXITCODE -ne 0) { throw "La carpeta no pertenece a un repositorio Git." }
$commit = (& $git.Source -C $repositoryRoot rev-parse --short=12 HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($commit)) {
    throw "No se pudo identificar el commit de la build."
}

# Never package tracked local data, credentials, environments, or symbolic links.
$treeLines = & $git.Source -C $repositoryRoot ls-tree -r HEAD
if ($LASTEXITCODE -ne 0) { throw "No se pudo inspeccionar el árbol Git." }
foreach ($line in $treeLines) {
    if ($line -match '^120000 blob ') {
        throw "La distribución no admite enlaces simbólicos; revisa el árbol Git."
    }
    $tab = $line.IndexOf([char]9)
    if ($tab -lt 0) { continue }
    $trackedPath = $line.Substring($tab + 1).Replace("\", "/")
    if ($trackedPath -match '(?i)(^|/)(\.autopack-local|\.venv[^/]*|\.runtime|\.aws|modelos|datasets|registros|calibracion)(/|$)' -or
        ($trackedPath -match '(^|/)\.env($|\.)' -and $trackedPath -ne ".env.example") -or
        $trackedPath -match '(?i)(^|/)[^/]+\.secret$|(^|/)[^/]+\.(pem|key|p12|pfx)$|(^|/)secrets\.h$|(^|/)sdkconfig$') {
        throw ("Se bloqueó una ruta local o sensible rastreada: {0}" -f $trackedPath)
    }
}

$outputRoot = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $outputRoot -Force | Out-Null
$installerPath = Join-Path $outputRoot "AutoPack-Setup-x64.exe"
$checksumPath = $installerPath + ".sha256"
$stage = Join-Path ([IO.Path]::GetTempPath()) ("autopack-build-" + [guid]::NewGuid().ToString("N"))
$stagedInstallerPath = Join-Path $stage "AutoPack-Setup-x64.exe"
$sourceArchive = Join-Path $stage "source.zip"
$sourceRoot = Join-Path $stage "source"
$payloadRoot = Join-Path $stage "payload"
$appRoot = Join-Path $payloadRoot "app"
$wheelhouse = Join-Path $payloadRoot "wheelhouse"
$pythonInstaller = Join-Path $payloadRoot "python-3.14.11-amd64.exe"
$vcRedist = Join-Path $payloadRoot "VC_redist.x64.exe"

try {
    New-Item -ItemType Directory -Path $sourceRoot, $payloadRoot, $appRoot, $wheelhouse -Force | Out-Null

    Write-Host ("Preparando fuentes rastreadas del commit {0}..." -f $commit) -ForegroundColor Cyan
    & $git.Source -C $repositoryRoot archive --format=zip "--prefix=AutoPack/" "--output=$sourceArchive" HEAD
    if ($LASTEXITCODE -ne 0) { throw "git archive no pudo preparar el código rastreado." }
    Expand-Archive -LiteralPath $sourceArchive -DestinationPath $sourceRoot -Force
    $archiveRoot = Join-Path $sourceRoot "AutoPack"
    if (-not (Test-Path -LiteralPath $archiveRoot -PathType Container)) {
        throw "El archivo fuente no contiene la carpeta raíz esperada AutoPack/."
    }
    foreach ($entry in Get-ChildItem -LiteralPath $archiveRoot -Force) {
        Copy-Item -LiteralPath $entry.FullName -Destination $appRoot -Recurse -Force
    }

    foreach ($relative in @(".github", ".gitignore", ".gitattributes", "tests", "firmware",
                            "installer", "crear_build_windows.ps1")) {
        $path = Join-Path $appRoot $relative
        if (Test-Path -LiteralPath $path) {
            Remove-Item -LiteralPath $path -Recurse -Force
        }
    }

    Copy-Item -LiteralPath (Join-Path $repositoryRoot "installer\install_dependencies.py") -Destination (Join-Path $payloadRoot "install_dependencies.py") -Force

    $files = @(Get-ChildItem -LiteralPath $appRoot -File -Recurse | Sort-Object FullName)
    $directories = @(Get-ChildItem -LiteralPath $appRoot -Directory -Recurse |
        Sort-Object @{ Expression = { $_.FullName.Length }; Descending = $true })
    if (-not ($files | Where-Object { $_.Name -eq "servidor_hmi.py" })) {
        throw "El paquete no contiene servidor_hmi.py."
    }
    if (-not ($files | Where-Object { $_.Name -eq "requirements-core.txt" })) {
        throw "El paquete no contiene requirements-core.txt."
    }

    $uninstallCommands = New-Object "System.Collections.Generic.List[string]"
    foreach ($file in $files) {
        $relative = $file.FullName.Substring($appRoot.TrimEnd('\').Length + 1).Replace("/", "\")
        $uninstallCommands.Add(('Delete "$INSTDIR\' + $relative + '"'))
    }
    foreach ($directory in $directories) {
        $relative = $directory.FullName.Substring($appRoot.TrimEnd('\').Length + 1).Replace("/", "\")
        $uninstallCommands.Add(('RMDir "$INSTDIR\' + $relative + '"'))
    }
    $uninstallInclude = Join-Path $payloadRoot "uninstall-files.nsh"
    $utf8 = New-Object System.Text.UTF8Encoding($true)
    [IO.File]::WriteAllText($uninstallInclude, [string]::Join([Environment]::NewLine, $uninstallCommands), $utf8)

    Get-VerifiedDownload -Url $pythonUrl -Destination $pythonInstaller -ExpectedSha256 $pythonSha256

    Write-Host "Descargando Microsoft Visual C++ Redistributable x64..." -ForegroundColor Cyan
    Invoke-WebRequest -Uri $vcRedistUrl -OutFile $vcRedist -UseBasicParsing
    $signature = Get-AuthenticodeSignature -LiteralPath $vcRedist
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "CN=Microsoft Corporation") {
        throw "El instalador de Visual C++ no tiene una firma válida de Microsoft."
    }

    $makensisCommand = Get-Command "makensis.exe" -ErrorAction SilentlyContinue
    if (-not $makensisCommand) {
        $programFilesX86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
        $candidates = @(
            (Join-Path $programFilesX86 "NSIS\makensis.exe"),
            (Join-Path $env:ProgramFiles "NSIS\makensis.exe"),
            (Join-Path $env:LOCALAPPDATA "Programs\NSIS\makensis.exe")
        ) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) }
        if ($candidates) {
            $makensisPath = $candidates[0]
        } else {
            throw "Falta NSIS 3.13. Instálalo una sola vez con: winget install --exact --id NSIS.NSIS"
        }
    } else {
        $makensisPath = $makensisCommand.Source
    }

    $nsisVersion = (& $makensisPath -VERSION 2>&1 | Out-String).Trim()
    if ($LASTEXITCODE -ne 0 -or $nsisVersion -notmatch '3\.13') {
        throw ("Se requiere NSIS 3.13; se detectó: {0}" -f $nsisVersion)
    }
    Write-Host ("Usando NSIS {0}..." -f $nsisVersion) -ForegroundColor Cyan

    $buildPythonCommand = Get-Command "python.exe" -ErrorAction SilentlyContinue
    if (-not $buildPythonCommand) {
        throw "Para compilar AutoPack se necesita un CPython x64 disponible como python.exe. El equipo donde se instala AutoPack no necesita Python."
    }
    $python = $buildPythonCommand.Source
    $buildVersion = (& $python -I -c "import sys; print('.'.join(map(str, sys.version_info[:3])))").Trim()
    if ($LASTEXITCODE -ne 0 -or $buildVersion -notmatch '^3\.(10|11|12|13|14|15)\.') {
        throw ("Se requiere un Python 3.10+ funcional para preparar las ruedas. Se detectó {0}." -f $buildVersion)
    }
    $buildBits = (& $python -I -c "import struct; print(struct.calcsize('P') * 8)").Trim()
    if ($LASTEXITCODE -ne 0 -or $buildBits -ne "64") {
        throw "La compilación requiere un Python x64."
    }
    Invoke-Checked -FilePath $python -ArgumentList @("-m", "pip", "--version") -Description "Comprobación de pip"

    $targetWheelArguments = @(
        "--only-binary=:all:",
        "--platform", "win_amd64",
        "--python-version", "3.14.11",
        "--implementation", "cp",
        "--abi", "cp314",
        "--disable-pip-version-check"
    )
    Write-Host "Descargando ruedas binarias para CPython 3.14 x64 en Windows..." -ForegroundColor Cyan
    $downloadArguments = @("-m", "pip", "download") + $targetWheelArguments + @(
        "--dest", $wheelhouse, "-r", (Join-Path $appRoot "requirements-core.txt")
    )
    Invoke-Checked -FilePath $python -ArgumentList $downloadArguments -Description "Descarga offline de dependencias"

    Write-Host "Comprobando el wheelhouse usando solo los archivos descargados..." -ForegroundColor Cyan
    $wheelhouseCheck = Join-Path $stage "wheelhouse-check"
    New-Item -ItemType Directory -Path $wheelhouseCheck -Force | Out-Null
    $verifyArguments = @("-m", "pip", "download") + $targetWheelArguments + @(
        "--no-index", "--find-links", $wheelhouse,
        "--dest", $wheelhouseCheck, "-r", (Join-Path $appRoot "requirements-core.txt")
    )
    Invoke-Checked -FilePath $python -ArgumentList $verifyArguments -Description "Resolución offline de dependencias"

    Write-Host "Compilando un único instalador autocontenido..." -ForegroundColor Cyan
    $scriptPath = Join-Path $repositoryRoot "installer\AutoPack.nsi"
    Invoke-Checked -FilePath $makensisPath -ArgumentList @(
        "/V2",
        ("/DSTAGING_ROOT=" + $payloadRoot),
        ("/DOUTPUT_FILE=" + $stagedInstallerPath),
        $scriptPath
    ) -Description "Compilación NSIS"

    if (-not (Test-Path -LiteralPath $stagedInstallerPath -PathType Leaf)) {
        throw "NSIS no produjo AutoPack-Setup-x64.exe."
    }

    $hash = (Get-FileHash -LiteralPath $stagedInstallerPath -Algorithm SHA256).Hash.ToLowerInvariant()
    $stagedChecksum = Join-Path $stage "AutoPack-Setup-x64.exe.sha256"
    [IO.File]::WriteAllText($stagedChecksum, ("{0}  {1}{2}" -f $hash, [IO.Path]::GetFileName($installerPath), [Environment]::NewLine), [Text.Encoding]::ASCII)

    # Publish only after compilation succeeds, leaving any previous build intact on failure.
    Move-Item -LiteralPath $stagedInstallerPath -Destination $installerPath -Force
    Move-Item -LiteralPath $stagedChecksum -Destination $checksumPath -Force
    $sizeMb = [math]::Round((Get-Item -LiteralPath $installerPath).Length / 1MB, 1)

    Write-Host ""
    Write-Host ("Instalador: {0}" -f $installerPath) -ForegroundColor Green
    Write-Host ("Commit: {0}" -f $commit)
    Write-Host ("CPython incluido: {0}" -f $pythonVersion)
    Write-Host ("Ruedas incluidas: {0}" -f (Get-ChildItem -LiteralPath $wheelhouse -File).Count)
    Write-Host ("Tamaño: {0} MB" -f $sizeMb)
    Write-Host ("SHA-256: {0}" -f $hash)
} finally {
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
    }
}
