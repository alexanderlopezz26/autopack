from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_portable_launcher_is_self_contained_and_does_not_install_system_services():
    project = (ROOT / "launcher" / "AutoPack.Launcher.csproj").read_text(encoding="utf-8")
    launcher = (ROOT / "launcher" / "Program.cs").read_text(encoding="utf-8")
    manifest = (ROOT / "launcher" / "app.manifest").read_text(encoding="utf-8")

    assert "<OutputType>WinExe</OutputType>" in project
    assert "<TargetFramework>net10.0-windows</TargetFramework>" in project
    assert "<SelfContained>true</SelfContained>" in project
    assert "<PublishSingleFile>true</PublishSingleFile>" in project
    assert "<ApplicationIcon>AutoPack.ico</ApplicationIcon>" in project
    assert (ROOT / "launcher" / "AutoPack.ico").is_file()
    assert 'requestedExecutionLevel level="asInvoker"' in manifest
    assert "NotifyIcon" in launcher
    assert "AppIcon.Load()" in launcher
    assert "AutoScaleMode = AutoScaleMode.Dpi" in launcher
    assert "AutoSizeMode = AutoSizeMode.GrowAndShrink" in launcher
    assert '"--app=" + _url' in launcher
    assert "CreateNoWindow = true" in launcher
    assert "AUTOPACK_DATA_DIR" in launcher
    assert "launcher.json" in launcher
    assert "postgres-connection.dpapi" in launcher
    assert "CopyFileIfMissing" in launcher
    assert "File.Copy(source, temporary, false)" in launcher
    assert "File.Move(temporary, destination, false)" in launcher
    assert "if (!Directory.Exists(path))" in launcher
    assert "explorer.ArgumentList.Add(path)" in launcher
    assert "OpenOrStartRemoteAccess" in launcher
    assert "/api/remote/configure" in launcher
    assert "Get-AuthenticodeSignature" in launcher


def test_portable_runtime_bundles_python_and_repairs_only_its_own_packages():
    builder = (ROOT / "crear_portable_windows.ps1").read_text(encoding="utf-8")
    launcher = (ROOT / "launcher" / "Program.cs").read_text(encoding="utf-8")

    assert "python-3.14.11-embed-amd64.zip" in builder
    assert "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964" in builder.lower()
    assert "Lib\\site-packages" in builder
    assert "import site" in builder
    assert "AutoPack-portable-x64.zip" in builder
    assert ".sha256" in builder
    assert "git archive" in builder
    assert "--platform" in builder and "win_amd64" in builder
    assert "--no-compile" in builder
    assert "tensorflow\\include" in builder
    assert '$maxRelativeLength -gt 155' in builder
    assert '$pipVersion = "26.3"' in builder
    assert '("pip==" + $pipVersion)' in builder
    assert "Get-AuthenticodeSignature" in builder
    assert "VC_redist.x64.exe" in builder
    assert '"-m", "pip", "install"' in launcher
    assert "La reparación modifica únicamente el runtime de esta carpeta portable." in launcher


def test_persistent_data_is_outside_the_portable_application_and_legacy_import_is_non_destructive():
    paths = (ROOT / "autopack" / "paths.py").read_text(encoding="utf-8")
    credentials = (ROOT / "autopack" / "local_credentials.py").read_text(encoding="utf-8")
    server = (ROOT / "servidor_hmi.py").read_text(encoding="utf-8")
    launcher = (ROOT / "launcher" / "Program.cs").read_text(encoding="utf-8")

    assert "AUTOPACK_DATA_DIR" in paths
    assert "get_local_data_root" in credentials
    assert "--data-dir" in server
    assert "postgres-connection.dpapi" in launcher
    assert "registros" in launcher and "modelos" in launcher and "calibracion" in launcher
    assert "File.Copy(source, temporary, false)" in launcher
    assert "File.Move(temporary, destination, false)" in launcher
    assert 'FindArgumentValue(args, "--data-dir")' in launcher
    assert "AutoPack-smoke-test.log" in launcher
    assert 'FindArgumentValue(args, "--smoke-log")' in launcher
    assert "HTTP_STATUS=" in launcher
    assert "SHUTDOWN_HTTP_STATUS=" in launcher
    assert "Directory.Delete" not in launcher
    assert "Uninstall.exe" not in launcher


def test_legacy_nsis_installer_is_removed_from_source_and_ci():
    assert not (ROOT / "installer").exists()
    assert not (ROOT / "crear_build_windows.ps1").exists()
    assert not (ROOT / "docs" / "windows-installation.md").exists()

    workflow = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    builder = (ROOT / "crear_portable_windows.ps1").read_text(encoding="utf-8")
    assert "windows-portable" in workflow
    assert "setup-dotnet@" in workflow
    assert "Invoke-WindowsApp" in workflow
    assert "Invoke-WindowsApp" in builder
    assert "--self-test" in workflow
    assert "--smoke-test" in workflow
    assert '"--data-dir", $data, "--smoke-log", $smokeLog' in workflow
    assert "DATA_ROOT=" in workflow
    assert "HTTP_STATUS=200" in workflow
    assert "SHUTDOWN_HTTP_STATUS=200" in workflow
    assert "AutoPack-Setup-x64.exe" not in workflow
    assert "AutoPack-Setup-x64.exe" not in (ROOT / "iniciar_hmi.bat").read_text(encoding="utf-8")
    assert "AutoPack-Setup-x64.exe" not in (ROOT / "python_autopack.bat").read_text(encoding="utf-8")
    assert "nsis-dev/setup-nsis@" not in workflow
    assert "upload-artifact@" not in workflow


def test_portable_docs_explain_updates_first_run_and_machine_specific_credentials():
    guide = (ROOT / "docs" / "portable-windows.md").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    builder = (ROOT / "crear_portable_windows.ps1").read_text(encoding="utf-8")

    assert "AutoPack.exe" in guide
    assert "%LOCALAPPDATA%\\AutoPack\\data" in guide
    assert "DPAPI" in guide
    assert "is not deleted" in guide.lower()
    assert "cloudflare" in guide.lower()
    assert "AutoPack-portable-x64.zip" in readme
    assert "AutoPack-Setup-x64.exe" not in readme
    for forbidden in ("AGENTS.md", "DESIGN.md", "PORTFOLIO_GUIDE.md", "PROJECT_PLAN.md", "TASKS.md"):
        assert forbidden in builder
