from pathlib import Path

import pytest

from autopack import postgres_service as service


@pytest.fixture(autouse=True)
def simulate_windows(monkeypatch):
    monkeypatch.setattr(service, "_is_windows", lambda: True)


def instance(port=5432, state="Stopped"):
    return service._ServiceInstance(
        "postgresql-x64-18", state,
        Path(r"C:\Program Files\PostgreSQL\18\bin\pg_ctl.exe"),
        Path(r"C:\Program Files\PostgreSQL\18\data"),
        port,
    )


def test_remote_database_never_inspects_or_starts_windows_services(monkeypatch):
    monkeypatch.setattr(service, "_discover_instances",
                        lambda: (_ for _ in ()).throw(AssertionError("Remote DSN must not inspect services.")))
    result = service.ensure_local_postgres(
        "host=db.internal port=5432 dbname=autopack user=operator")
    assert result.status == "not_applicable"


def test_open_loopback_port_never_attempts_service_start(monkeypatch):
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: True)
    monkeypatch.setattr(service, "_discover_instances",
                        lambda: (_ for _ in ()).throw(AssertionError("An active port must not inspect services.")))
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=5432 dbname=autopack user=operator")
    assert result.status == "ready"
    assert result.requested_port == 5432


def test_port_mismatch_reports_candidate_without_starting_or_rewriting_profile(monkeypatch):
    candidate = instance(port=5432)
    changes = []
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [candidate])
    monkeypatch.setattr(service, "_change_service",
                        lambda current, recover: changes.append((current, recover)) or True)
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=55432 dbname=autopack user=operator")
    assert result.status == "port_mismatch"
    assert result.requested_port == 55432
    assert result.candidate_port == 5432
    assert result.service_name == candidate.name
    assert changes == []


def test_stopped_matching_service_is_started_only_after_engine_absence_is_confirmed(monkeypatch):
    candidate = instance(port=55432, state="Stopped")
    changes = []
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [candidate])
    monkeypatch.setattr(service, "_pg_ctl_state", lambda current: "stopped")
    monkeypatch.setattr(service, "_matching_process_state", lambda current: "absent")
    monkeypatch.setattr(service, "_change_service",
                        lambda current, recover: changes.append((current, recover)) or True)
    monkeypatch.setattr(service, "_wait_for_port", lambda host, port: True)
    result = service.ensure_local_postgres(
        "host=localhost port=55432 dbname=autopack user=operator")
    assert result.status == "started"
    assert changes == [(candidate, False)]


def test_stale_running_service_is_recovered_only_when_pg_ctl_and_process_query_confirm_absence(monkeypatch):
    candidate = instance(port=5432, state="Running")
    changes = []
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [candidate])
    monkeypatch.setattr(service, "_pg_ctl_state", lambda current: "stopped")
    monkeypatch.setattr(service, "_matching_process_state", lambda current: "absent")
    monkeypatch.setattr(service, "_change_service",
                        lambda current, recover: changes.append((current, recover)) or True)
    monkeypatch.setattr(service, "_wait_for_port", lambda host, port: True)
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=5432 dbname=autopack user=operator")
    assert result.status == "recovered"
    assert changes == [(candidate, True)]


@pytest.mark.parametrize(
    ("pg_state", "process_state", "expected"),
    [
        ("running", "present", "engine_active_unreachable"),
        ("stopped", "present", "engine_active_unreachable"),
        ("unknown", "absent", "state_unverified"),
        ("stopped", "unknown", "state_unverified"),
    ],
)
def test_active_or_ambiguous_engine_is_never_restarted(monkeypatch, pg_state, process_state, expected):
    candidate = instance(port=5432, state="Running")
    changes = []
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [candidate])
    monkeypatch.setattr(service, "_pg_ctl_state", lambda current: pg_state)
    monkeypatch.setattr(service, "_matching_process_state", lambda current: process_state)
    monkeypatch.setattr(service, "_change_service",
                        lambda current, recover: changes.append((current, recover)) or True)
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=5432 dbname=autopack user=operator")
    assert result.status == expected
    assert changes == []


def test_multiple_services_on_same_port_are_ambiguous_and_left_untouched(monkeypatch):
    first = instance(port=5432)
    second = service._ServiceInstance(
        "postgresql-x64-17", "Stopped", first.pg_ctl, first.data_dir, 5432)
    changes = []
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [first, second])
    monkeypatch.setattr(service, "_change_service",
                        lambda current, recover: changes.append(current) or True)
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=5432 dbname=autopack user=operator")
    assert result.status == "ambiguous"
    assert changes == []


def test_failed_service_start_is_reported_without_attempting_another_instance(monkeypatch):
    candidate = instance(port=5432, state="Stopped")
    monkeypatch.setattr(service, "_port_is_open", lambda host, port: False)
    monkeypatch.setattr(service, "_discover_instances", lambda: [candidate])
    monkeypatch.setattr(service, "_pg_ctl_state", lambda current: "stopped")
    monkeypatch.setattr(service, "_matching_process_state", lambda current: "absent")
    monkeypatch.setattr(service, "_change_service", lambda current, recover: False)
    result = service.ensure_local_postgres(
        "host=127.0.0.1 port=5432 dbname=autopack user=operator")
    assert result.status == "start_failed"
    assert "no solicitó elevación" in result.message


def test_service_transition_revalidates_engine_state_immediately_before_windows_actions(monkeypatch):
    candidate = instance(port=5432, state="Running")
    captured = {}

    def run_script(script, variables, timeout):
        captured["script"] = script
        captured["variables"] = variables
        captured["timeout"] = timeout
        return "started"

    monkeypatch.setattr(service, "_powershell", run_script)
    assert service._change_service(candidate, recover=True) is True
    script = captured["script"]
    assert "& $pgCtl status -D $dataDir" in script
    assert "$LASTEXITCODE -ne 3" in script
    assert "Get-CimInstance -ClassName Win32_Process" in script
    assert "IndexOf($dataDir" in script
    assert "Stop-Service -Name $name" in script
    assert "Start-Service -Name $name" in script
    assert captured["variables"]["AUTOPACK_PG_SERVICE"] == candidate.name
    assert captured["variables"]["AUTOPACK_PG_ACTION"] == "recover"
    assert captured["variables"]["AUTOPACK_PG_CTL"] == str(candidate.pg_ctl)
    assert captured["variables"]["AUTOPACK_PG_DATA_DIR"] == str(candidate.data_dir)
    assert captured["timeout"] == 42.0
