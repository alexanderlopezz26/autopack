"""Safe Windows PostgreSQL service discovery and startup for local AutoPack DSNs.

Only a single, identifiable PostgreSQL Windows service whose configured port
matches the saved loopback DSN may be started or recovered. The helper never
changes PostgreSQL configuration, edits a DSN, or restarts an active engine.
"""
from __future__ import annotations

import json
import os
import random
import re
import shutil
import socket
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class PostgresServiceResult:
    status: str
    message: str = ""
    service_name: str | None = None
    requested_port: int | None = None
    candidate_port: int | None = None


@dataclass(frozen=True)
class _ServiceInstance:
    name: str
    state: str
    pg_ctl: Path
    data_dir: Path
    port: int


def _is_windows() -> bool:
    return os.name == "nt"


def _connection_target(dsn: str) -> tuple[str, int] | None:
    from psycopg.conninfo import conninfo_to_dict

    values = conninfo_to_dict(dsn)
    host = (values.get("host") or "localhost").strip().lower()
    hostaddr = (values.get("hostaddr") or "").strip()
    port_text = (values.get("port") or "5432").strip()
    if host not in {"localhost", "127.0.0.1", "::1"} or "," in host or "," in port_text:
        return None
    if hostaddr:
        if "," in hostaddr:
            return None
        try:
            import ipaddress
            if not ipaddress.ip_address(hostaddr).is_loopback:
                return None
        except ValueError:
            return None
    if not port_text.isascii() or not port_text.isdecimal():
        return None
    port = int(port_text)
    if not 1 <= port <= 65535:
        return None
    return host, port


def _port_is_open(host: str, port: int) -> bool:
    addresses = ("127.0.0.1", "::1") if host == "localhost" else (host,)
    for address in addresses:
        family = socket.AF_INET6 if ":" in address else socket.AF_INET
        try:
            with socket.socket(family, socket.SOCK_STREAM) as client:
                client.settimeout(0.45)
                if client.connect_ex((address, port)) == 0:
                    return True
        except OSError:
            continue
    return False


def _powershell(script: str, variables: dict[str, str] | None = None, timeout: float = 12.0) -> str:
    executable = shutil.which("pwsh") or shutil.which("powershell.exe") or shutil.which("powershell")
    if not executable:
        raise RuntimeError("Windows PowerShell no está disponible.")
    environment = os.environ.copy()
    if Path(executable).name.lower() == "powershell.exe":
        # Avoid PowerShell 7 PSModulePath leaking into Windows PowerShell 5.1.
        environment.pop("PSModulePath", None)
    environment.update(variables or {})
    command = "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; " + script
    result = subprocess.run(
        [executable, "-NoProfile", "-NonInteractive", "-Command", command],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, env=environment,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode != 0:
        raise RuntimeError((result.stderr or result.stdout or "Falló una consulta de servicio de Windows.").strip())
    return result.stdout.strip()


def _discover_instances() -> list[_ServiceInstance]:
    script = r"""
$ErrorActionPreference = 'Stop'
$items = @(Get-CimInstance -ClassName Win32_Service -ErrorAction Stop |
  Where-Object { $_.PathName -match '(?i)pg_ctl\.exe.*runservice' } |
  ForEach-Object {
    [pscustomobject]@{
      name = [string]$_.Name
      state = [string]$_.State
      path_name = [string]$_.PathName
    }
  })
if ($items.Count -eq 0) { Write-Output '[]' }
else { ConvertTo-Json -InputObject $items -Compress -Depth 3 }
"""
    raw = _powershell(script)
    try:
        records: Any = json.loads(raw or "[]")
    except json.JSONDecodeError as error:
        raise RuntimeError("Windows devolvió una lista de servicios PostgreSQL no interpretable.") from error
    if isinstance(records, dict):
        records = [records]
    if not isinstance(records, list):
        raise RuntimeError("La lista de servicios PostgreSQL tiene un formato inesperado.")

    instances: list[_ServiceInstance] = []
    for record in records:
        if not isinstance(record, dict):
            continue
        name = str(record.get("name", ""))
        state = str(record.get("state", "")).strip()
        command = str(record.get("path_name", "")).strip()
        if not re.fullmatch(r"[A-Za-z0-9_.-]{1,128}", name):
            continue
        executable_match = re.match(r'^\s*(?:"([^"]+)"|(\S+))', command)
        data_match = re.search(r'(?i)(?:^|\s)-D\s+(?:"([^"]+)"|([^\s]+))', command)
        if not executable_match or not data_match:
            continue
        # pg_ctl runservice supports -o overrides. Their effective options can
        # change the configured port, so do not guess when one is present.
        after_executable = command[executable_match.end():]
        if re.search(r"(?i)(?:^|\s)-o(?:\s|=)", after_executable):
            continue
        pg_ctl = Path(executable_match.group(1) or executable_match.group(2))
        data_dir = Path(data_match.group(1) or data_match.group(2))
        postgres = pg_ctl.with_name("postgres.exe")
        if pg_ctl.name.lower() != "pg_ctl.exe" or not pg_ctl.is_file() or not postgres.is_file():
            continue
        if not data_dir.is_absolute() or not data_dir.is_dir():
            continue
        result = subprocess.run(
            [str(postgres), "-D", str(data_dir), "-C", "port"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            continue
        try:
            port = int(result.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            continue
        if 1 <= port <= 65535:
            instances.append(_ServiceInstance(name, state, pg_ctl, data_dir, port))
    return instances


def _pg_ctl_state(instance: _ServiceInstance) -> str:
    result = subprocess.run(
        [str(instance.pg_ctl), "status", "-D", str(instance.data_dir)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=8, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode == 0:
        return "running"
    if result.returncode == 3:
        return "stopped"
    return "unknown"


def _matching_process_state(instance: _ServiceInstance) -> str:
    script = r"""
$ErrorActionPreference = 'Stop'
$target = [IO.Path]::GetFullPath($env:AUTOPACK_PG_DATA_DIR).TrimEnd('\', '/')
$processes = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='postgres.exe'" -ErrorAction Stop)
$unknown = $false
foreach ($process in $processes) {
  $command = [string]$process.CommandLine
  if ([string]::IsNullOrWhiteSpace($command)) { $unknown = $true; continue }
  if ($command.IndexOf($target, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
    Write-Output 'present'
    exit 0
  }
}
if ($unknown) { Write-Output 'unknown' } else { Write-Output 'absent' }
"""
    try:
        value = _powershell(script, {"AUTOPACK_PG_DATA_DIR": str(instance.data_dir)}).strip().lower()
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return "unknown"
    return value if value in {"present", "absent", "unknown"} else "unknown"


def _change_service(instance: _ServiceInstance, recover: bool) -> bool:
    script = r"""
$ErrorActionPreference = 'Stop'
$name = $env:AUTOPACK_PG_SERVICE
$action = $env:AUTOPACK_PG_ACTION
$pgCtl = $env:AUTOPACK_PG_CTL
$dataDir = [IO.Path]::GetFullPath($env:AUTOPACK_PG_DATA_DIR).TrimEnd('\', '/')

# Recheck immediately before changing the Windows service to reduce the
# discovery-to-action race. Any active or unobservable process aborts.
& $pgCtl status -D $dataDir *> $null
if ($LASTEXITCODE -ne 3) {
  throw 'El motor PostgreSQL ya está activo o su estado cambió; no se modificó el servicio.'
}
$processes = @(Get-CimInstance -ClassName Win32_Process -Filter "Name='postgres.exe'" -ErrorAction Stop)
foreach ($process in $processes) {
  $commandLine = [string]$process.CommandLine
  if ([string]::IsNullOrWhiteSpace($commandLine)) {
    throw 'No se puede comprobar un proceso postgres.exe; no se modificó el servicio.'
  }
  if ($commandLine.IndexOf($dataDir, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
    throw 'El proceso PostgreSQL asociado está activo; no se modificó el servicio.'
  }
}

$service = Get-Service -Name $name -ErrorAction Stop
if ($service.Status -notin @('Running', 'Stopped')) {
  throw 'El servicio cambió a un estado no esperado.'
}
if ($service.Status -eq 'Running') {
  if ($action -ne 'recover') { throw 'El servicio cambió de estado; no se modificó.' }
  Stop-Service -Name $name -ErrorAction Stop
}
$deadline = (Get-Date).AddSeconds(15)
do {
  $service = Get-Service -Name $name -ErrorAction Stop
  if ($service.Status -eq 'Stopped') { break }
  if ((Get-Date) -ge $deadline) { throw 'El servicio no terminó de detenerse.' }
  Start-Sleep -Milliseconds 250
} while ($true)
Start-Service -Name $name -ErrorAction Stop
$deadline = (Get-Date).AddSeconds(20)
do {
  $service = Get-Service -Name $name -ErrorAction Stop
  if ($service.Status -eq 'Running') { Write-Output 'started'; exit 0 }
  if ((Get-Date) -ge $deadline) { throw 'El servicio no llegó al estado Running.' }
  Start-Sleep -Milliseconds 250
} while ($true)
"""
    try:
        _powershell(script, {
            "AUTOPACK_PG_SERVICE": instance.name,
            "AUTOPACK_PG_ACTION": "recover" if recover else "start",
            "AUTOPACK_PG_CTL": str(instance.pg_ctl),
            "AUTOPACK_PG_DATA_DIR": str(instance.data_dir),
        }, timeout=42.0)
        return True
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return False


def _wait_for_port(host: str, port: int, timeout: float = 20.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _port_is_open(host, port):
            return True
        time.sleep(0.25)
    return _port_is_open(host, port)


def ensure_local_postgres(dsn: str) -> PostgresServiceResult:
    """Start/recover only the unambiguous local service matching the DSN port."""
    if not _is_windows():
        return PostgresServiceResult("not_applicable")
    try:
        target = _connection_target(dsn)
    except Exception:
        return PostgresServiceResult("dsn_unreadable", "No se pudo interpretar el perfil PostgreSQL. No se modificó ningún servicio.")
    if target is None:
        return PostgresServiceResult("not_applicable")
    host, requested_port = target

    if _port_is_open(host, requested_port):
        return PostgresServiceResult("ready", requested_port=requested_port)

    try:
        instances = _discover_instances()
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        return PostgresServiceResult(
            "inspection_failed",
            "No se pudo comprobar con seguridad el servicio PostgreSQL de Windows. "
            "No se modificó ningún servicio. " + str(error)[:180],
            requested_port=requested_port,
        )

    if not instances:
        return PostgresServiceResult(
            "service_not_found",
            f"No hay una instancia PostgreSQL de Windows identificable para el puerto {requested_port}. "
            "No se inició ningún servicio.",
            requested_port=requested_port,
        )

    matching = [instance for instance in instances if instance.port == requested_port]
    if len(matching) > 1:
        return PostgresServiceResult(
            "ambiguous",
            f"Hay varias instancias PostgreSQL configuradas en el puerto {requested_port}. "
            "No se inició ni reinició ninguna.",
            requested_port=requested_port,
        )
    if not matching:
        ports = sorted({instance.port for instance in instances})
        if len(instances) == 1:
            instance = instances[0]
            return PostgresServiceResult(
                "port_mismatch",
                f"El perfil guardado apunta al puerto {requested_port}, pero la instancia PostgreSQL "
                f"'{instance.name}' está configurada en el puerto {instance.port}. "
                "No se cambió el perfil ni se inició otra instancia. Puedes probar la instancia local "
                "detectada; AutoPack solo guardará el nuevo puerto si valida el esquema completo.",
                service_name=instance.name, requested_port=requested_port, candidate_port=instance.port,
            )
        listed = ", ".join(f"{item.name}: {item.port}" for item in instances[:4])
        return PostgresServiceResult(
            "ambiguous",
            f"Ninguna instancia coincide con el puerto {requested_port}. Instancias detectadas: {listed}. "
            "No se inició ninguna.",
            requested_port=requested_port,
        )

    instance = matching[0]
    try:
        pg_state = _pg_ctl_state(instance)
        process_state = _matching_process_state(instance)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return PostgresServiceResult(
            "state_unverified",
            f"No se pudo comprobar el estado real de la instancia '{instance.name}'. Por seguridad no se modificó.",
            service_name=instance.name, requested_port=requested_port,
        )
    if pg_state == "running" or process_state == "present":
        return PostgresServiceResult(
            "engine_active_unreachable",
            f"La instancia '{instance.name}' tiene un motor PostgreSQL activo, pero no acepta conexiones "
            f"en 127.0.0.1:{requested_port}. No se reinició. Revisa listen_addresses y la configuración de red.",
            service_name=instance.name, requested_port=requested_port,
        )
    if pg_state != "stopped" or process_state != "absent":
        return PostgresServiceResult(
            "state_unverified",
            f"No se pudo confirmar que la instancia '{instance.name}' esté detenida. "
            "Por seguridad no se inició ni reinició.",
            service_name=instance.name, requested_port=requested_port,
        )

    recover = instance.state.casefold() == "running"
    if instance.state.casefold() not in {"running", "stopped"}:
        return PostgresServiceResult(
            "state_unverified",
            f"El servicio '{instance.name}' está en un estado no esperado ({instance.state}). "
            "No se modificó.",
            service_name=instance.name, requested_port=requested_port,
        )
    if not _change_service(instance, recover=recover):
        action = "recuperar" if recover else "iniciar"
        return PostgresServiceResult(
            "start_failed",
            f"Windows no permitió {action} el servicio '{instance.name}'. "
            "Verifica que tu usuario tenga permiso para iniciar servicios; AutoPack no solicitó elevación.",
            service_name=instance.name, requested_port=requested_port,
        )
    if not _wait_for_port(host, requested_port):
        return PostgresServiceResult(
            "start_timeout",
            f"El servicio '{instance.name}' quedó iniciado, pero PostgreSQL no abrió el puerto "
            f"{requested_port} dentro del tiempo de espera. Revisa el registro del servidor.",
            service_name=instance.name, requested_port=requested_port,
        )
    status = "recovered" if recover else "started"
    verb = "recuperó" if recover else "inició"
    return PostgresServiceResult(
        status,
        f"AutoPack {verb} de forma segura la instancia PostgreSQL local '{instance.name}' "
        f"en el puerto {requested_port}.",
        service_name=instance.name, requested_port=requested_port,
    )


def _is_transient_db_error(error: Exception) -> bool:
    """Return True for startup/network errors where bounded retry is safe."""
    text = str(error).lower()
    non_transient = (
        "password authentication failed",
        "authentication failed",
        "does not exist",
        "permission denied",
        "ssl is required",
        "no pg_hba.conf entry",
    )
    if any(token in text for token in non_transient):
        return False
    transient = (
        "starting up",
        "in recovery mode",
        "connection refused",
        "could not connect",
        "connection failed",
        "timeout",
        "timed out",
        "server closed the connection",
        "connection reset",
        "network is unreachable",
        "cannot assign requested address",
    )
    return any(token in text for token in transient) or error.__class__.__name__ == "OperationalError"


def connect_with_recovery(
    dsn: str,
    check_fn: Callable[[], T],
    *,
    max_attempts: int = 4,
    base_delay: float = 0.5,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[T, PostgresServiceResult]:
    """Ensure local PostgreSQL is running and retry transient startup/network errors with backoff."""
    attempts = max(1, int(max_attempts))
    service_result = ensure_local_postgres(dsn)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            return check_fn(), service_result
        except Exception as error:
            last_error = error
            if attempt + 1 >= attempts or not _is_transient_db_error(error):
                raise
            if attempt == 0 and service_result.status not in {"port_mismatch", "ambiguous", "dsn_unreadable"}:
                service_result = ensure_local_postgres(dsn)
            delay = base_delay * (2 ** attempt) + random.uniform(0.0, 0.25)
            sleep_fn(delay)
    assert last_error is not None
    raise last_error
