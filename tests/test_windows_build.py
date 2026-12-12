from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_project_has_one_python_environment_and_one_complete_dependency_manifest():
    requirements = (ROOT / "requirements-core.txt").read_text(encoding="utf-8")
    assert "tensorflow-cpu==2.22.0" in requirements
    assert "Pillow==13.0.0" in requirements
    assert "opencv-python-headless==" in requirements
    assert not (ROOT / "requirements-ia.txt").exists()
    assert not (ROOT / "instalar_ia.bat").exists()

    launcher = (ROOT / "iniciar_hmi.bat").read_text(encoding="utf-8")
    assert ".venv-core\\Scripts\\python.exe" in launcher
    assert ".venv\\Scripts\\python.exe" not in launcher
    assert "3,14,11" in launcher

    helper = (ROOT / "python_autopack.bat").read_text(encoding="utf-8")
    assert ".venv-core\\Scripts\\python.exe" in helper
    assert "where.exe" not in helper
    assert "py.exe" not in helper
    assert "3,14,11" in helper


def test_nsis_installer_is_offline_and_preserves_user_data():
    script = (ROOT / "installer" / "AutoPack.nsi").read_text(encoding="utf-8")
    assert "RequestExecutionLevel admin" in script
    assert "python-3.14.11-amd64.exe" in script
    assert "VC_redist.x64.exe" in script
    assert ".venv-core" in script
    helper = (ROOT / "installer" / "install_dependencies.py").read_text(encoding="utf-8")
    assert "--no-index" in helper
    assert "wheelhouse" in script
    assert 'RMDir /r "$INSTDIR\\.venv"' in script
    assert 'Delete "$INSTDIR\\requirements-ia.txt"' in script
    assert 'Delete "$INSTDIR\\instalar_ia.bat"' in script
    assert "tensorflow, cv2, numpy, PIL, psycopg" in script
    assert "!macro AbortInstall MESSAGE LABEL" in script
    assert "IfSilent ${LABEL}" in script
    assert "SetErrorLevel 1" in script
    assert "AutoPack-Install.log" in script
    assert "install_dependencies.py" in script
    assert "AutoPack-Pip-Install.log" in script
    assert "AutoPack-Pip-Failure.txt" in script
    assert "HELPER_PATH=" in script
    assert "silent_error_helper_missing" in script
    assert "silent_error_requirements_missing" in script
    assert "$PLUGINSDIR" not in script
    assert 'IfFileExists "$INSTDIR\\.installer-cache\\wheelhouse\\*.whl" wheelhouse_exists 0' in script
    assert 'SetOutPath "$INSTDIR\\.installer-cache\\wheelhouse"' in script
    assert 'RMDir /r "$INSTDIR\\.installer-cache"' in script
    assert "WHEELHOUSE_EMPTY" in helper
    assert "pip_failure_log_loop:" in script
    assert 'SetOutPath "$INSTDIR\\.installer-cache"\n  File "${STAGING_ROOT}\\install_dependencies.py"' in script
    assert "pip_failure_log_missing:" in script
    assert "START: AutoPack setup" in script
    assert "uninstall-files.nsh" in script
    assert 'RMDir /r "$INSTDIR"' not in script
    assert 'RMDir /r "$INSTDIR\\.autopack-local"' not in script
    assert 'RMDir "$INSTDIR"' in script


def test_build_creates_one_setup_and_blocks_local_sensitive_files():
    builder = (ROOT / "crear_build_windows.ps1").read_text(encoding="utf-8")
    assert "AutoPack-Setup-x64.exe" in builder
    assert "python-3.14.11-amd64.exe" in builder
    assert "6151191bc5710e215e92edd214056313415330105e563c8028b78054539dabae" in builder
    assert 'Get-Command "python.exe"' in builder
    assert '"--platform", "win_amd64"' in builder
    assert '"--python-version", "3.14.11"' in builder
    assert '"--implementation", "cp"' in builder
    assert '"--abi", "cp314"' in builder
    assert "wheelhouse-check" in builder
    assert "buildPythonDir" not in builder
    assert "NSIS" in builder and "3.13" in builder
    assert "Get-Command \"makensis.exe\"" in builder
    assert "winget install --exact --id NSIS.NSIS" in builder
    assert "downloads.sourceforge.net" not in builder
    assert "Get-AuthenticodeSignature" in builder
    assert "archive --format=zip" in builder
    assert '--prefix=AutoPack/' in builder
    assert '$archiveRoot = Join-Path $sourceRoot "AutoPack"' in builder
    assert 'Test-Path -LiteralPath $archiveRoot -PathType Container' in builder
    assert 'Get-ChildItem -LiteralPath $archiveRoot -Force' in builder
    assert 'installer\\install_dependencies.py' in builder
    assert "ls-tree -r HEAD" in builder
    assert ".autopack-local" in builder
    assert "modelos" in builder
    assert "Get-FileHash" in builder
    assert ".sha256" in builder


def test_ci_installs_and_tests_the_compiled_exe_not_only_a_source_zip():
    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    assert "python-version: \"3.14.11\"" in workflow
    assert "Set up CPython for the Windows wheel build" in workflow
    assert "AutoPack-Setup-x64.exe" in workflow
    assert "nsis-dev/setup-nsis@" in workflow
    assert "upload-artifact@" not in workflow
    assert "Get-Content -LiteralPath $installerLog" in workflow
    assert "tensorflow" in workflow
    assert "pip check" in workflow
    assert "python -m pytest -q" in workflow
    assert '$fixtureRoot = Join-Path $env:RUNNER_TEMP "autopack-ci-test-fixtures"' in workflow
    assert "AUTOPACK_INSTALL_ROOT" in workflow
    assert "AUTOPACK_TEST_ROOT" in workflow
    assert "pytest.main([" in workflow
    assert "--rootdir={fixture_root}" in workflow
    assert 'sys.path.insert(0, str(fixture_root / "tests"))' in workflow
    assert "uninstall" in workflow.lower()
    assert "AutoPack-Test-Data" in workflow


def test_readme_and_windows_guide_describe_the_single_runtime():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    guide = (ROOT / "docs" / "windows-installation.md").read_text(encoding="utf-8")
    assert "CPython 3.14.11" in readme
    assert "AutoPack-Setup-x64.exe" in readme
    assert "requirements-ia.txt" not in readme
    assert "Python 3.11" not in readme
    assert "un solo" in guide.lower()
    assert "3.14.11" in guide
    assert "winget install --exact --id NSIS.NSIS" in guide


def test_offline_dependency_installer_reports_the_real_pip_failure():
    helper = (ROOT / "installer" / "install_dependencies.py").read_text(encoding="utf-8")
    assert 'sys.executable' in helper
    assert '"--no-index"' in helper
    assert '"--find-links"' in helper
    assert 'stdout=output' in helper
    assert 'stderr=subprocess.STDOUT' in helper
    assert 'lines[-80:]' in helper
    assert "HELPER_STARTED" in helper
    assert "REQUIREMENTS_EXISTS=" in helper
    assert "WHEELHOUSE_EXISTS=" in helper
    assert "WHEEL_COUNT=" in helper
