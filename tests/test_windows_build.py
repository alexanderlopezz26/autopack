from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_windows_installer_is_non_destructive_and_checks_dependencies():
    installer = (ROOT / "instalar_autopack.ps1").read_text(encoding="utf-8")
    assert "3.15" in installer and "Build -lt 2" in installer
    assert "requirements-core.txt" in installer
    assert "pip" in installer and '"check"' in installer
    assert "compileall" in installer
    assert "pytest" in installer
    assert "no se eliminará ni reemplazará" in installer.lower()
    assert "-SkipTests" in installer
    assert "autopack.operations migrate" not in installer
    assert "Start-Service" not in installer
    assert "Stop-Service" not in installer


def test_windows_build_archives_only_tracked_files_and_checks_for_secrets():
    builder = (ROOT / "crear_build_windows.ps1").read_text(encoding="utf-8")
    assert '"archive"' in builder
    assert '"HEAD"' in builder
    assert "Get-FileHash" in builder
    assert "System.IO.Compression.FileSystem" in builder
    assert ".autopack-local/" in builder
    assert ".venv" in builder
    assert "modelos/" in builder
    assert r"secrets\.h" in builder
    assert "AutoPack-Windows-" in builder


def test_windows_installation_entrypoints_and_theme_are_included():
    assert (ROOT / "Instalar AutoPack.cmd").is_file()
    assert (ROOT / "instalar_autopack.ps1").is_file()
    assert (ROOT / "crear_build_windows.ps1").is_file()
    assert (ROOT / "docs/windows-installation.md").is_file()
    assert (ROOT / "hmi/theme.js").is_file()
    assert (ROOT / "hmi/themes.css").is_file()
    assert (ROOT / "tests/test_hmi_theme.py").is_file()


def test_ci_keeps_full_postgres_suite_and_tests_clean_windows_package():
    workflow = (ROOT / ".github/workflows/checks.yml").read_text(encoding="utf-8")
    assert "AUTOPACK_TEST_DSN" in workflow
    assert "image: postgres:18" in workflow
    assert "windows-package:" in workflow
    assert "runs-on: windows-latest" in workflow
    assert "crear_build_windows.ps1" in workflow
    assert "instalar_autopack.ps1" in workflow
    assert "python -m pytest -q" in workflow
    assert "actions/upload-artifact@v6" in workflow
    assert "AutoPack-Windows-Package" in workflow
