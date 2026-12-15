using System.Diagnostics;
using System.Drawing;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;
using Microsoft.Win32;
using System.Windows.Forms;

namespace AutoPack.Launcher;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        var portableRoot = AppContext.BaseDirectory;

        if (args.Contains("--self-test", StringComparer.OrdinalIgnoreCase))
        {
            var result = PortableRuntime.Verify(portableRoot);
            var diagnostic = result.Success
                ? "AutoPack runtime verified. " + result.Output
                : "AutoPack runtime verification failed. Exit=" + result.ExitCode + Environment.NewLine + result.Output;
            try
            {
                var log = Path.Combine(Path.GetTempPath(), "AutoPack-self-test.log");
                File.WriteAllText(log, diagnostic + Environment.NewLine, Encoding.UTF8);
            }
            catch { }
            Console.Error.WriteLine(diagnostic);
            return result.Success ? 0 : 1;
        }

        if (args.Contains("--smoke-test", StringComparer.OrdinalIgnoreCase))
        {
            var dataRoot = FindArgumentValue(args, "--data-dir")
                ?? Environment.GetEnvironmentVariable("AUTOPACK_DATA_DIR");
            if (string.IsNullOrWhiteSpace(dataRoot))
                dataRoot = Path.Combine(Path.GetTempPath(), "AutoPack-Smoke-" + Guid.NewGuid().ToString("N"));

            var diagnosticPath = FindArgumentValue(args, "--smoke-log")
                ?? Path.Combine(Path.GetTempPath(), "AutoPack-smoke-test.log");
            return ServerHost.SmokeTest(portableRoot, dataRoot, diagnosticPath);
        }

        using var mutex = new Mutex(true, @"Local\AutoPack.Launcher.v1", out var createdNew);
        if (!createdNew)
        {
            MessageBox.Show(
                "AutoPack ya está ejecutándose. Usa su icono junto al reloj para abrir la HMI o cerrar el servicio.",
                "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 0;
        }

        var settings = LauncherSettingsStore.LoadOrConfigure(portableRoot);
        if (settings is null)
            return 0;

        Application.Run(new TrayApplicationContext(portableRoot, settings));
        return 0;
    }

    private static string? FindArgumentValue(string[] args, string flag)
    {
        var index = Array.FindIndex(args, item => string.Equals(item, flag, StringComparison.OrdinalIgnoreCase));
        return index >= 0 && index + 1 < args.Length ? args[index + 1] : null;
    }
}

internal sealed record LauncherSettings(string DataDirectory);

internal static class LauncherSettingsStore
{
    private static string SettingsDirectory =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AutoPack");

    private static string SettingsPath => Path.Combine(SettingsDirectory, "launcher.json");

    public static LauncherSettings? LoadOrConfigure(string portableRoot)
    {
        Directory.CreateDirectory(SettingsDirectory);
        if (File.Exists(SettingsPath))
        {
            try
            {
                var saved = JsonSerializer.Deserialize<LauncherSettings>(File.ReadAllText(SettingsPath));
                if (saved is not null && Path.IsPathFullyQualified(saved.DataDirectory))
                {
                    if (IsInside(portableRoot, saved.DataDirectory))
                        throw new IOException("La carpeta de datos no puede estar dentro de la carpeta portable. Elige una ubicación independiente para proteger los datos al actualizar.");
                    if (!Directory.Exists(saved.DataDirectory))
                    {
                        var choice = MessageBox.Show(
                            "No se encuentra la carpeta de datos que AutoPack utilizó anteriormente:\n\n" +
                            saved.DataDirectory + "\n\n" +
                            "Elige Sí para localizar la carpeta de datos existente, por ejemplo cuando el disco externo se desconectó. " +
                            "Elige No para seleccionar otra carpeta y crear/usar datos nuevos. Cancelar cerrará AutoPack sin cambiar la configuración.",
                            "AutoPack: no se encuentra la carpeta de datos",
                            MessageBoxButtons.YesNoCancel, MessageBoxIcon.Warning);
                        if (choice == DialogResult.Cancel)
                            return null;
                        if (choice == DialogResult.Yes)
                        {
                            using var dialog = new FolderBrowserDialog
                            {
                                SelectedPath = Directory.Exists(Path.GetDirectoryName(saved.DataDirectory))
                                    ? Path.GetDirectoryName(saved.DataDirectory)!
                                    : Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
                                ShowNewFolderButton = false,
                                Description = "Selecciona la carpeta de datos existente de AutoPack."
                            };
                            if (dialog.ShowDialog() != DialogResult.OK || !Directory.Exists(dialog.SelectedPath))
                                return null;
                            if (IsInside(portableRoot, dialog.SelectedPath))
                                throw new IOException("La carpeta de datos debe estar fuera de la carpeta portable.");
                            saved = saved with { DataDirectory = Path.GetFullPath(dialog.SelectedPath) };
                        }
                        else if (choice == DialogResult.No)
                        {
                            using var dialog = new FolderBrowserDialog
                            {
                                SelectedPath = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                ShowNewFolderButton = true,
                                Description = "Selecciona una carpeta para los datos nuevos de AutoPack."
                            };
                            if (dialog.ShowDialog() != DialogResult.OK)
                                return null;
                            if (IsInside(portableRoot, dialog.SelectedPath))
                                throw new IOException("La carpeta de datos debe estar fuera de la carpeta portable.");
                            var confirm = MessageBox.Show(
                                "AutoPack usará esta carpeta para datos nuevos o existentes. No se borrará ni modificará la carpeta del disco que falta. ¿Continuar?\n\n" + dialog.SelectedPath,
                                "AutoPack: confirmar nueva ubicación", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                            if (confirm != DialogResult.Yes)
                                return null;
                            saved = saved with { DataDirectory = Path.GetFullPath(dialog.SelectedPath) };
                        }
                        var temporary = SettingsPath + ".tmp";
                        File.WriteAllText(temporary, JsonSerializer.Serialize(saved, new JsonSerializerOptions { WriteIndented = true }));
                        File.Move(temporary, SettingsPath, true);
                    }
                    Directory.CreateDirectory(saved.DataDirectory);
                    VerifyWritable(saved.DataDirectory);
                    return saved;
                }
            }
            catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
            {
                MessageBox.Show(
                    "No se pudo leer la configuración local del lanzador. Se abrirá la configuración inicial.\n\n" + ex.Message,
                    "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        var defaultData = Path.Combine(SettingsDirectory, "data");
        var legacyInstall = FindLegacyInstall();
        using var form = new FirstRunForm(defaultData, legacyInstall);
        if (form.ShowDialog() != DialogResult.OK)
            return null;

        try
        {
            var dataRoot = Path.GetFullPath(form.DataDirectory);
            if (IsInside(portableRoot, dataRoot))
                throw new IOException("La carpeta de datos debe estar fuera de la carpeta portable para sobrevivir a las actualizaciones.");
            Directory.CreateDirectory(dataRoot);
            VerifyWritable(dataRoot);

            if (form.ImportLegacy && !string.IsNullOrWhiteSpace(form.LegacyDirectory))
                LegacyDataMigration.Copy(form.LegacyDirectory, dataRoot);

            var settings = new LauncherSettings(dataRoot);
            var temporary = SettingsPath + ".tmp";
            File.WriteAllText(temporary, JsonSerializer.Serialize(settings, new JsonSerializerOptions { WriteIndented = true }));
            File.Move(temporary, SettingsPath, true);
            return settings;
        }
        catch (Exception ex)
        {
            MessageBox.Show(
                "No se pudo preparar la carpeta de datos. Comprueba que tienes permiso de escritura.\n\n" + ex.Message,
                "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Error);
            return null;
        }
    }

    private static void VerifyWritable(string directory)
    {
        var probe = Path.Combine(directory, ".autopack-write-test-" + Guid.NewGuid().ToString("N"));
        File.WriteAllText(probe, "ok");
        File.Delete(probe);
    }

    private static bool IsInside(string parent, string candidate)
    {
        var relative = Path.GetRelativePath(Path.GetFullPath(parent), Path.GetFullPath(candidate));
        if (Path.IsPathRooted(relative))
            return false;
        return relative == "." ||
               (relative != ".." &&
                !relative.StartsWith(".." + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) &&
                !relative.StartsWith(".." + Path.AltDirectorySeparatorChar, StringComparison.OrdinalIgnoreCase));
    }

    private static string? FindLegacyInstall()
    {
        try
        {
            return Registry.GetValue(@"HKEY_CURRENT_USER\Software\AutoPack", "InstallDir", null) as string;
        }
        catch
        {
            return null;
        }
    }
}

internal sealed class FirstRunForm : Form
{
    private readonly TextBox _dataPath = new() { Dock = DockStyle.Fill };
    private readonly TextBox _legacyPath = new() { Dock = DockStyle.Fill };
    private readonly CheckBox _import = new()
    {
        Text = "Copiar datos de una instalación anterior (el original no se elimina)",
        AutoSize = true
    };

    public string DataDirectory => _dataPath.Text.Trim();
    public string LegacyDirectory => _legacyPath.Text.Trim();
    public bool ImportLegacy => _import.Checked;

    public FirstRunForm(string defaultData, string? legacyInstall)
    {
        Text = "Configuración inicial de AutoPack";
        Icon = AppIcon.Load();
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        ShowInTaskbar = true;
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 9.5F);
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;
        Padding = new Padding(4);

        var contentWidth = LogicalToDeviceUnits(620);
        var layout = new TableLayoutPanel
        {
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(18),
            ColumnCount = 2,
            RowCount = 8,
            MinimumSize = new Size(contentWidth + LogicalToDeviceUnits(36), 0)
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        for (var i = 0; i < 8; i++)
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));

        var heading = new Label
        {
            Text = "Bienvenido a AutoPack",
            Font = new Font("Segoe UI Semibold", 15F),
            AutoSize = true,
            Margin = new Padding(0, 0, 0, 6)
        };
        layout.Controls.Add(heading, 0, 0);
        layout.SetColumnSpan(heading, 2);

        var description = new Label
        {
            Text = "Esta configuración se guarda en este usuario de Windows. La aplicación puede estar en cualquier disco; tus datos permanecerán fuera de la carpeta portable y no se borrarán al actualizarla.",
            AutoSize = true,
            MaximumSize = new Size(contentWidth, 0),
            Margin = new Padding(0, 4, 0, 14)
        };
        layout.Controls.Add(description, 0, 1);
        layout.SetColumnSpan(description, 2);

        layout.Controls.Add(new Label { Text = "Carpeta persistente de datos", AutoSize = true, Margin = new Padding(0, 0, 0, 4) }, 0, 2);
        _dataPath.Text = defaultData;
        _dataPath.Anchor = AnchorStyles.Left | AnchorStyles.Right;
        _dataPath.Margin = new Padding(0, 2, 8, 10);
        layout.Controls.Add(_dataPath, 0, 3);
        var browseData = new Button
        {
            Text = "Examinar…",
            AutoSize = true,
            Padding = new Padding(8, 2, 8, 2),
            Margin = new Padding(0, 0, 0, 10)
        };
        browseData.Click += (_, _) => Browse(_dataPath);
        layout.Controls.Add(browseData, 1, 3);

        _import.Checked = !string.IsNullOrWhiteSpace(legacyInstall) && Directory.Exists(legacyInstall);
        _import.Margin = new Padding(0, 2, 0, 4);
        layout.Controls.Add(_import, 0, 4);
        layout.SetColumnSpan(_import, 2);
        _legacyPath.Text = legacyInstall ?? "";
        _legacyPath.Anchor = AnchorStyles.Left | AnchorStyles.Right;
        _legacyPath.Margin = new Padding(0, 2, 8, 8);
        layout.Controls.Add(_legacyPath, 0, 5);
        var browseLegacy = new Button
        {
            Text = "Origen…",
            AutoSize = true,
            Padding = new Padding(8, 2, 8, 2),
            Margin = new Padding(0, 0, 0, 8)
        };
        browseLegacy.Click += (_, _) => Browse(_legacyPath);
        layout.Controls.Add(browseLegacy, 1, 5);

        var note = new Label
        {
            Text = "En otra PC aparecerá este asistente de nuevo. Vuelve a validar PostgreSQL en Configuración → Conexión PostgreSQL porque DPAPI está ligada al usuario de Windows. Para reutilizar la visión IA, copia tu modelo a modelos\\cajas dentro de esta carpeta de datos. AutoPack no instala ni modifica PostgreSQL.",
            AutoSize = true,
            MaximumSize = new Size(contentWidth, 0),
            ForeColor = Color.DimGray,
            Margin = new Padding(0, 8, 0, 14)
        };
        layout.Controls.Add(note, 0, 6);
        layout.SetColumnSpan(note, 2);

        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.RightToLeft,
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            WrapContents = false,
            Margin = new Padding(0, 4, 0, 0)
        };
        var start = new Button
        {
            Text = "Guardar y continuar",
            AutoSize = true,
            Padding = new Padding(12, 5, 12, 5),
            Margin = new Padding(8, 0, 0, 0),
            DialogResult = DialogResult.OK
        };
        var cancel = new Button
        {
            Text = "Cancelar",
            AutoSize = true,
            Padding = new Padding(12, 5, 12, 5),
            Margin = new Padding(0),
            DialogResult = DialogResult.Cancel
        };
        buttons.Controls.Add(start);
        buttons.Controls.Add(cancel);
        layout.Controls.Add(buttons, 0, 7);
        layout.SetColumnSpan(buttons, 2);

        Controls.Add(layout);
        AcceptButton = start;
        CancelButton = cancel;
        _import.CheckedChanged += (_, _) =>
        {
            _legacyPath.Enabled = _import.Checked;
            browseLegacy.Enabled = _import.Checked;
        };
        _legacyPath.Enabled = _import.Checked;
        browseLegacy.Enabled = _import.Checked;
    }

    private void Browse(TextBox target)
    {
        using var dialog = new FolderBrowserDialog
        {
            SelectedPath = Directory.Exists(target.Text) ? target.Text : Environment.GetFolderPath(Environment.SpecialFolder.UserProfile),
            ShowNewFolderButton = true
        };
        if (dialog.ShowDialog(this) == DialogResult.OK)
            target.Text = dialog.SelectedPath;
    }
}

internal static class LegacyDataMigration
{
    public static void Copy(string legacyRoot, string destination)
    {
        if (!Directory.Exists(legacyRoot))
            return;

        foreach (var name in new[] { "registros", "modelos", "calibracion" })
            CopyDirectoryIfPresent(Path.Combine(legacyRoot, name), Path.Combine(destination, name));

        var local = Path.Combine(legacyRoot, ".autopack-local");
        var localSource = Directory.Exists(local) ? local : legacyRoot;

        var protectedDsn = Path.Combine(localSource, "postgres-connection.dpapi");
        var targetDsn = Path.Combine(destination, "postgres-connection.dpapi");
        CopyFileIfMissing(protectedDsn, targetDsn);

        foreach (var name in new[] { "mqtt", "demo-images" })
            CopyDirectoryIfPresent(Path.Combine(localSource, name), Path.Combine(destination, name));
    }

    private static void CopyDirectoryIfPresent(string source, string destination)
    {
        if (!Directory.Exists(source))
            return;
        Directory.CreateDirectory(destination);
        foreach (var directory in Directory.GetDirectories(source))
        {
            var target = Path.Combine(destination, Path.GetFileName(directory));
            CopyDirectoryIfPresent(directory, target);
        }
        foreach (var file in Directory.GetFiles(source))
            CopyFileIfMissing(file, Path.Combine(destination, Path.GetFileName(file)));
    }

    private static void CopyFileIfMissing(string source, string destination)
    {
        if (!File.Exists(source) || File.Exists(destination))
            return;

        Directory.CreateDirectory(Path.GetDirectoryName(destination)!);
        var temporary = destination + ".importing-" + Guid.NewGuid().ToString("N");
        try
        {
            File.Copy(source, temporary, false);
            try
            {
                File.Move(temporary, destination, false);
            }
            catch (IOException) when (File.Exists(destination))
            {
                // Another copy already supplied this file; never overwrite it.
            }
        }
        finally
        {
            try
            {
                if (File.Exists(temporary))
                    File.Delete(temporary);
            }
            catch
            {
                // A leftover temporary file is safer than touching existing user data.
            }
        }
    }
}

internal sealed class TrayApplicationContext : ApplicationContext
{
    private readonly string _portableRoot;
    private readonly string _appRoot;
    private readonly string _dataRoot;
    private readonly NotifyIcon _tray;
    private readonly ToolStripMenuItem _remoteToggleItem;
    private readonly ToolStripMenuItem _remoteStopItem;
    private Process? _server;
    private RemoteTunnelHost? _remoteTunnel;
    private int _port;
    private string? _token;
    private string? _url;
    private bool _closing;

    public TrayApplicationContext(string portableRoot, LauncherSettings settings)
    {
        _portableRoot = Path.GetFullPath(portableRoot);
        _appRoot = Path.Combine(_portableRoot, "app");
        _dataRoot = Path.GetFullPath(settings.DataDirectory);

        Directory.CreateDirectory(Path.Combine(_dataRoot, "logs"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "registros"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "modelos"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "calibracion"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "mqtt"));

        var menu = new ContextMenuStrip();
        menu.Items.Add("Abrir AutoPack", null, (_, _) => OpenHmi());
        menu.Items.Add("Reiniciar servicio", null, (_, _) => RestartServer());
        menu.Items.Add(new ToolStripSeparator());
        _remoteToggleItem = new ToolStripMenuItem("Acceso remoto (celular)…", null, (_, _) => OpenOrStartRemoteAccess());
        _remoteStopItem = new ToolStripMenuItem("Detener acceso remoto", null, (_, _) => StopRemoteAccess()) { Visible = false };
        menu.Items.Add(_remoteToggleItem);
        menu.Items.Add(_remoteStopItem);
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Abrir carpeta de datos", null, (_, _) => OpenPath(_dataRoot));
        menu.Items.Add("Ver registro", null, (_, _) => OpenPath(Path.Combine(_dataRoot, "logs")));
        menu.Items.Add(new ToolStripSeparator());
        menu.Items.Add("Detener AutoPack y salir", null, (_, _) => ExitApplication());

        _tray = new NotifyIcon
        {
            Icon = AppIcon.Load(),
            Text = "AutoPack - iniciando",
            ContextMenuStrip = menu,
            Visible = true
        };
        _tray.DoubleClick += (_, _) => OpenHmi();

        StartServer(openAfterStart: true);
    }

    private void StartServer(bool openAfterStart)
    {
        if (_server is { HasExited: false })
        {
            if (openAfterStart)
                OpenHmi();
            return;
        }

        try
        {
            SetTrayStatus("AutoPack - comprobando runtime");
            var verification = PortableRuntime.Verify(_portableRoot);
            if (!verification.Success && PortableRuntime.NeedsVCRuntime(verification.Output))
            {
                var installRuntime = MessageBox.Show(
                    "Una dependencia nativa requiere el runtime oficial de Microsoft Visual C++ x64. " +
                    "AutoPack puede iniciar su instalador firmado; Windows mostrará una solicitud UAC si hace falta. " +
                    "No se cambiarán servicios ni configuraciones de PostgreSQL.\n\n¿Continuar?",
                    "AutoPack: runtime de Microsoft", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                if (installRuntime != DialogResult.Yes)
                    throw new InvalidOperationException("La instalación del runtime de Microsoft fue cancelada. AutoPack no inició el servidor y no hizo cambios.");
                var result = PortableRuntime.InstallVCRuntime(_portableRoot);
                if (!result.Success)
                    throw new InvalidOperationException("No se pudo instalar el runtime de Microsoft.\n\n" + result.Output);
                verification = PortableRuntime.Verify(_portableRoot);
            }
            if (!verification.Success)
            {
                var choice = MessageBox.Show(
                    "El runtime portátil está incompleto o alguna dependencia Python no pudo cargarse.\n\n" +
                    verification.Output + "\n\n¿Intentar reparar los paquetes desde PyPI? Se requiere Internet. " +
                    "La reparación modifica únicamente el runtime de esta carpeta portable.",
                    "AutoPack: reparar runtime", MessageBoxButtons.YesNo, MessageBoxIcon.Warning);
                if (choice != DialogResult.Yes)
                    throw new InvalidOperationException("No se pudo validar el runtime. Extrae de nuevo el ZIP portable o acepta la reparación.");

                SetTrayStatus("AutoPack - reparando dependencias");
                var repair = PortableRuntime.Repair(_portableRoot);
                if (!repair.Success)
                    throw new InvalidOperationException("La reparación no terminó correctamente.\n\n" + repair.Output);
                verification = PortableRuntime.Verify(_portableRoot);
                if (!verification.Success)
                    throw new InvalidOperationException("El runtime sigue sin superar la verificación.\n\n" + verification.Output);
            }

            SetTrayStatus("AutoPack - iniciando HMI");
            _server = ServerHost.Start(_portableRoot, _dataRoot, out _port, out _token, out _url);
            _server.EnableRaisingEvents = true;
            _server.Exited += (_, _) =>
            {
                if (_closing)
                    return;
                BeginInvokeStatus("AutoPack - servicio detenido");
                _url = null;
                _token = null;
            };

            SetTrayStatus("AutoPack - en ejecución");
            if (openAfterStart)
                OpenHmi();
            _tray.ShowBalloonTip(3500, "AutoPack está listo", "La HMI está abierta en una ventana independiente. AutoPack seguirá en segundo plano junto al reloj.", ToolTipIcon.Info);
        }
        catch (Exception ex)
        {
            SetTrayStatus("AutoPack - error de inicio");
            MessageBox.Show(ex.Message, "No se pudo iniciar AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void RestartServer()
    {
        StopServer();
        StartServer(openAfterStart: true);
    }

    private void StopServer()
    {
        StopRemoteAccess(quiet: true);
        if (_server is null)
            return;
        try
        {
            ServerHost.Stop(_server, _url, _token);
        }
        catch (Exception ex)
        {
            try
            {
                File.AppendAllText(Path.Combine(_dataRoot, "logs", "launcher.log"),
                    DateTimeOffset.UtcNow + " Stop warning: " + ex + Environment.NewLine);
            }
            catch
            {
                // The selected data drive may be temporarily unavailable.
            }
        }
        _server.Dispose();
        _server = null;
        _url = null;
        _token = null;
        SetTrayStatus("AutoPack - detenido");
    }

    private void OpenOrStartRemoteAccess()
    {
        if (_server is null || _server.HasExited || string.IsNullOrWhiteSpace(_url) || string.IsNullOrWhiteSpace(_token))
        {
            MessageBox.Show("Inicia primero el servicio de AutoPack antes de activar el acceso remoto.", "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }

        if (_remoteTunnel is { IsRunning: true })
        {
            ShowRemoteDetails(_remoteTunnel);
            return;
        }

        var cloudflared = RemoteTunnelHost.FindExecutable(_portableRoot);
        if (cloudflared is null)
        {
            var confirm = MessageBox.Show(
                "El acceso remoto utiliza Cloudflare Quick Tunnel (gratuito, sin cuenta ni tarjeta) para generar un enlace HTTPS temporal protegido con un PIN de 6 dígitos.\n\n" +
                "Se descargará el ejecutable oficial firmado de cloudflared en tu carpeta local de usuario (%LOCALAPPDATA%\\AutoPack\\tools). ¿Continuar?",
                "AutoPack: acceso remoto seguro", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (confirm != DialogResult.Yes)
                return;
            try
            {
                SetTrayStatus("AutoPack - descargando cloudflared");
                cloudflared = RemoteTunnelHost.DownloadOfficialExecutable();
            }
            catch (Exception ex)
            {
                SetTrayStatus("AutoPack - en ejecución");
                MessageBox.Show("No se pudo descargar o verificar cloudflared.\n\n" + ex.Message, "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Error);
                return;
            }
        }

        try
        {
            SetTrayStatus("AutoPack - abriendo túnel HTTPS");
            _remoteTunnel = RemoteTunnelHost.Start(cloudflared, _port, _url, _token);
            _remoteToggleItem.Text = "Ver enlace remoto / PIN…";
            _remoteStopItem.Visible = true;
            SetTrayStatus("AutoPack - remoto activo");
            ShowRemoteDetails(_remoteTunnel);
        }
        catch (Exception ex)
        {
            StopRemoteAccess(quiet: true);
            SetTrayStatus("AutoPack - en ejecución");
            MessageBox.Show("No se pudo iniciar el acceso remoto.\n\n" + ex.Message, "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }

    private void StopRemoteAccess(bool quiet = false)
    {
        if (_remoteTunnel is null)
            return;
        try
        {
            _remoteTunnel.Stop(_url, _token);
        }
        catch { }
        _remoteTunnel.Dispose();
        _remoteTunnel = null;
        _remoteToggleItem.Text = "Acceso remoto (celular)…";
        _remoteStopItem.Visible = false;
        if (!_closing && _server is { HasExited: false })
            SetTrayStatus("AutoPack - en ejecución");
        if (!quiet)
            _tray.ShowBalloonTip(2500, "Acceso remoto detenido", "AutoPack volvió al modo local exclusivo (127.0.0.1).", ToolTipIcon.Info);
    }

    private static void ShowRemoteDetails(RemoteTunnelHost tunnel)
    {
        var copy = MessageBox.Show(
            "Acceso remoto HTTPS activo para monitorear desde tu celular:\n\n" +
            "Enlace: " + tunnel.Url + "\n" +
            "PIN de 6 dígitos: " + tunnel.Pin + "\n\n" +
            "El enlace es temporal y se desactiva automáticamente al cerrar AutoPack o elegir 'Detener acceso remoto'.\n\n" +
            "¿Copiar enlace y PIN al portapapeles?",
            "AutoPack: acceso remoto activo", MessageBoxButtons.YesNo, MessageBoxIcon.Information);
        if (copy == DialogResult.Yes)
        {
            try
            {
                Clipboard.SetText($"AutoPack Remoto\nEnlace: {tunnel.Url}\nPIN: {tunnel.Pin}");
            }
            catch { }
        }
    }

    private void OpenHmi()
    {
        if (string.IsNullOrWhiteSpace(_url))
        {
            MessageBox.Show("El servicio de AutoPack no está iniciado. Selecciona Reiniciar servicio en el menú del icono.", "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }

        try
        {
            var browser = FindBrowser();
            if (browser is null)
            {
                Process.Start(new ProcessStartInfo(_url) { UseShellExecute = true });
                return;
            }

            var start = new ProcessStartInfo(browser) { UseShellExecute = false };
            start.ArgumentList.Add("--new-window");
            start.ArgumentList.Add("--app=" + _url);
            Process.Start(start);
        }
        catch (Exception ex)
        {
            MessageBox.Show("No se pudo abrir la ventana de AutoPack.\n\n" + ex.Message, "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }

    private static string? FindBrowser()
    {
        var candidates = new[]
        {
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Microsoft", "Edge", "Application", "msedge.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "Google", "Chrome", "Application", "chrome.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86), "Google", "Chrome", "Application", "chrome.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Google", "Chrome", "Application", "chrome.exe")
        };
        return candidates.FirstOrDefault(File.Exists);
    }

    private void ExitApplication()
    {
        _closing = true;
        StopServer();
        _tray.Visible = false;
        _tray.Dispose();
        ExitThread();
    }

    protected override void Dispose(bool disposing)
    {
        if (disposing)
        {
            _closing = true;
            StopServer();
            _tray.Visible = false;
            _tray.Dispose();
        }
        base.Dispose(disposing);
    }

    private void SetTrayStatus(string text)
    {
        if (text.Length > 63)
            text = text[..63];
        _tray.Text = text;
    }

    private void BeginInvokeStatus(string text)
    {
        try
        {
            if (_closing)
                return;
            _tray.Text = text.Length > 63 ? text[..63] : text;
        }
        catch
        {
            // The process may exit while Windows is tearing down the tray icon.
        }
    }

    private static void OpenPath(string path)
    {
        try
        {
            if (!Directory.Exists(path))
                throw new DirectoryNotFoundException("La carpeta seleccionada no está disponible. No se creará una carpeta vacía.");

            var explorer = new ProcessStartInfo(
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Windows), "explorer.exe"))
            {
                UseShellExecute = false
            };
            explorer.ArgumentList.Add(path);
            Process.Start(explorer);
        }
        catch (Exception ex)
        {
            MessageBox.Show(ex.Message, "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
    }
}

internal sealed record CommandResult(bool Success, int ExitCode, string Output);

internal static class PortableRuntime
{
    public static CommandResult Verify(string root)
    {
        var python = Path.Combine(root, "runtime", "python.exe");
        var app = Path.Combine(root, "app");
        if (!File.Exists(python) || !File.Exists(Path.Combine(root, "runtime", "pythonw.exe")) ||
            !File.Exists(Path.Combine(app, "servidor_hmi.py")) ||
            !File.Exists(Path.Combine(app, "requirements-core.txt")))
            return new CommandResult(false, 2, "Faltan archivos del runtime o de la aplicación. Extrae de nuevo el ZIP completo.");

        var script = "import sys, pip, tensorflow, cv2, numpy, PIL, psycopg; " +
                     "assert sys.version_info[:3] == (3, 14, 11), sys.version; " +
                     "print('CPython', sys.version.split()[0], '| TensorFlow', tensorflow.__version__)";
        var result = ProcessRunner.Run(python, new[] { "-c", script }, app, TimeSpan.FromMinutes(3));
        if (!result.Success)
            return result;
        return ProcessRunner.Run(python, new[] { "-m", "pip", "check" }, app, TimeSpan.FromMinutes(2));
    }

    public static bool NeedsVCRuntime(string output)
    {
        var value = output.ToLowerInvariant();
        return value.Contains("vcruntime") || value.Contains("msvcp140") ||
               value.Contains("dll load failed") || value.Contains("specified module could not be found");
    }

    public static CommandResult InstallVCRuntime(string root)
    {
        var installer = Path.Combine(root, "prerequisites", "VC_redist.x64.exe");
        if (!File.Exists(installer))
            return new CommandResult(false, 2, "No se encontró el redistribuible incluido en el portable.");

        try
        {
            using var process = Process.Start(new ProcessStartInfo(installer)
            {
                UseShellExecute = true,
                Verb = "runas",
                Arguments = "/install /passive /norestart"
            });
            if (process is null)
                return new CommandResult(false, -1, "Windows no pudo iniciar el redistribuible.");
            if (!process.WaitForExit((int)TimeSpan.FromMinutes(10).TotalMilliseconds))
            {
                process.Kill(true);
                return new CommandResult(false, -1, "El instalador de Microsoft excedió el tiempo de espera.");
            }
            return process.ExitCode is 0 or 1638 or 3010
                ? new CommandResult(true, process.ExitCode, "Microsoft Visual C++ Redistributable: " + process.ExitCode)
                : new CommandResult(false, process.ExitCode, "El redistribuible terminó con código " + process.ExitCode);
        }
        catch (Exception ex)
        {
            return new CommandResult(false, -1, ex.Message);
        }
    }

    public static CommandResult Repair(string root)
    {
        var python = Path.Combine(root, "runtime", "python.exe");
        var app = Path.Combine(root, "app");
        var requirements = Path.Combine(app, "requirements-core.txt");
        return ProcessRunner.Run(python,
            new[] { "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
                    "--only-binary=:all:", "-r", requirements },
            app, TimeSpan.FromMinutes(20));
    }
}

internal static class ProcessRunner
{
    public static CommandResult Run(string executable, IEnumerable<string> arguments, string workingDirectory, TimeSpan timeout,
                                    IDictionary<string, string>? environment = null)
    {
        var start = new ProcessStartInfo(executable)
        {
            WorkingDirectory = workingDirectory,
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (var argument in arguments)
            start.ArgumentList.Add(argument);
        if (environment is not null)
        {
            foreach (var pair in environment)
                start.Environment[pair.Key] = pair.Value;
        }

        try
        {
            using var process = new Process { StartInfo = start };
            process.Start();
            var stdout = process.StandardOutput.ReadToEndAsync();
            var stderr = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit((int)timeout.TotalMilliseconds))
            {
                process.Kill(true);
                return new CommandResult(false, -1, "Tiempo de espera agotado al ejecutar " + Path.GetFileName(executable));
            }
            Task.WaitAll(stdout, stderr);
            var output = (stdout.Result + Environment.NewLine + stderr.Result).Trim();
            return new CommandResult(process.ExitCode == 0, process.ExitCode, output);
        }
        catch (Exception ex)
        {
            return new CommandResult(false, -1, ex.ToString());
        }
    }
}

internal static class ServerHost
{
    public static Process Start(string root, string dataRoot, out int port, out string token, out string url)
    {
        var app = Path.Combine(root, "app");
        var python = Path.Combine(root, "runtime", "python.exe");
        port = FindFreePort();
        token = Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant();
        url = $"http://127.0.0.1:{port}/?vista=operaciones";

        foreach (var folder in new[] { "logs", "registros", "modelos", "calibracion", "mqtt" })
            Directory.CreateDirectory(Path.Combine(dataRoot, folder));
        var logPath = Path.Combine(dataRoot, "logs", "hmi.log");
        var start = new ProcessStartInfo(python)
        {
            WorkingDirectory = app,
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (var argument in new[]
        {
            "servidor_hmi.py", "--puerto", port.ToString(), "--vista", "operaciones",
            "--data-dir", dataRoot, "--registros", Path.Combine(dataRoot, "registros"),
        })
            start.ArgumentList.Add(argument);

        foreach (var name in new[]
        {
            "AUTOPACK_DSN", "AUTOPACK_SHUTDOWN_TOKEN", "PGPASSWORD", "AUTOPACK_MQTT_PASSWORD"
        })
            start.Environment.Remove(name);
        start.Environment["AUTOPACK_DATA_DIR"] = dataRoot;
        start.Environment["AUTOPACK_SHUTDOWN_TOKEN"] = token;

        var process = new Process { StartInfo = start, EnableRaisingEvents = true };
        var logLock = new object();
        void WriteLog(string? line)
        {
            if (line is null)
                return;
            try
            {
                lock (logLock)
                    File.AppendAllText(logPath, DateTimeOffset.UtcNow.ToString("O") + " " + line + Environment.NewLine);
            }
            catch
            {
                // Do not crash the launcher if the external data drive is unavailable.
            }
        }
        process.OutputDataReceived += (_, e) => WriteLog(e.Data);
        process.ErrorDataReceived += (_, e) =>
        {
            if (e.Data is not null)
                WriteLog("ERR " + e.Data);
        };
        if (!process.Start())
            throw new InvalidOperationException("Windows no pudo iniciar el servicio de AutoPack.");
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(2) };
        var healthUrl = $"http://127.0.0.1:{port}/";
        for (var attempt = 0; attempt < 60; attempt++)
        {
            if (process.HasExited)
                throw new InvalidOperationException("El servidor terminó durante el arranque. Revisa el registro:\n" + logPath);
            try
            {
                using var response = client.GetAsync(healthUrl).GetAwaiter().GetResult();
                if (response.StatusCode == HttpStatusCode.OK)
                    return process;
            }
            catch (HttpRequestException) { }
            catch (TaskCanceledException) { }
            Thread.Sleep(500);
        }

        try { process.Kill(true); } catch { }
        throw new TimeoutException("La HMI no respondió en 30 segundos. Revisa el registro:\n" + logPath);
    }

    public static int? Stop(Process process, string? url, string? token)
    {
        if (process.HasExited)
            return null;
        int? shutdownStatus = null;
        if (!string.IsNullOrWhiteSpace(url) && !string.IsNullOrWhiteSpace(token))
        {
            var rootUrl = url.Split("/?")[0];
            try
            {
                using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
                using var content = new StringContent(JsonSerializer.Serialize(new { token }), Encoding.UTF8, "application/json");
                using var response = client.PostAsync(rootUrl + "/api/shutdown", content).GetAwaiter().GetResult();
                shutdownStatus = (int)response.StatusCode;
            }
            catch
            {
                // Fall back to terminating only the child process owned by this launcher.
            }
        }

        if (!process.WaitForExit(8000))
        {
            try { process.Kill(true); } catch { }
            process.WaitForExit(3000);
        }
        return shutdownStatus;
    }

    public static int SmokeTest(string root, string dataRoot, string diagnosticPath)
    {
        var effectiveDataRoot = Path.GetFullPath(dataRoot);
        var fullDiagnosticPath = Path.GetFullPath(diagnosticPath);
        var recordsDirectory = Path.Combine(effectiveDataRoot, "registros");
        void WriteDiagnostic(string message)
        {
            Console.Error.WriteLine(message);
            try
            {
                var diagnosticDir = Path.GetDirectoryName(fullDiagnosticPath);
                if (!string.IsNullOrEmpty(diagnosticDir))
                    Directory.CreateDirectory(diagnosticDir);
                File.AppendAllText(fullDiagnosticPath, message + Environment.NewLine, Encoding.UTF8);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("DIAGNOSTIC_WRITE_ERROR=" + ex.Message);
            }
        }

        try
        {
            var diagnosticDir = Path.GetDirectoryName(fullDiagnosticPath);
            if (!string.IsNullOrEmpty(diagnosticDir))
                Directory.CreateDirectory(diagnosticDir);
            if (File.Exists(fullDiagnosticPath))
                File.Delete(fullDiagnosticPath);
            Directory.CreateDirectory(effectiveDataRoot);
            foreach (var folder in new[] { "logs", "registros", "modelos", "calibracion", "mqtt" })
                Directory.CreateDirectory(Path.Combine(effectiveDataRoot, folder));
            WriteDiagnostic("DATA_ROOT=" + effectiveDataRoot);
            WriteDiagnostic("RECORDS_BEFORE_START=" + Directory.Exists(recordsDirectory));

            var check = PortableRuntime.Verify(root);
            if (!check.Success)
            {
                WriteDiagnostic("RUNTIME_FAILED=" + check.Output);
                return 10;
            }

            var process = Start(root, effectiveDataRoot, out var port, out var token, out var url);
            using (process)
            {
                WriteDiagnostic("LISTEN_URL=" + url);
                WriteDiagnostic("SERVER_PID=" + process.Id);
                using (var client = new HttpClient { Timeout = TimeSpan.FromSeconds(5) })
                using (var response = client.GetAsync($"http://127.0.0.1:{port}/").GetAwaiter().GetResult())
                {
                    WriteDiagnostic("HTTP_STATUS=" + (int)response.StatusCode);
                    if (response.StatusCode != HttpStatusCode.OK)
                        return 14;
                }
                WriteDiagnostic("RECORDS_AFTER_START=" + Directory.Exists(recordsDirectory));
                var shutdownStatus = Stop(process, url, token);
                WriteDiagnostic("SHUTDOWN_HTTP_STATUS=" + (shutdownStatus?.ToString() ?? "NONE"));
                WriteDiagnostic("SERVER_EXITED=" + process.HasExited + "; EXIT_CODE=" + process.ExitCode);
                WriteDiagnostic("RECORDS_AFTER_STOP=" + Directory.Exists(recordsDirectory));
                if (!Directory.Exists(recordsDirectory))
                    return 13;
                if (shutdownStatus != (int)HttpStatusCode.OK)
                    return 15;
                return process.HasExited && process.ExitCode == 0 ? 0 : 11;
            }
        }
        catch (Exception ex)
        {
            WriteDiagnostic("SMOKE_EXCEPTION=" + ex);
            return 12;
        }
    }

    private static int FindFreePort()
    {
        using var listener = new System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0);
        listener.Start();
        return ((System.Net.IPEndPoint)listener.LocalEndpoint).Port;
    }
}

internal static class AppIcon
{
    public static Icon Load()
    {
        try
        {
            var exePath = Environment.ProcessPath;
            if (!string.IsNullOrWhiteSpace(exePath) && File.Exists(exePath))
            {
                var icon = Icon.ExtractAssociatedIcon(exePath);
                if (icon is not null)
                    return icon;
            }
        }
        catch { }
        return SystemIcons.Application;
    }
}

internal sealed class RemoteTunnelHost : IDisposable
{
    private static readonly Regex TunnelUrlRegex = new(@"https://[a-z0-9-]+\.trycloudflare\.com", RegexOptions.IgnoreCase | RegexOptions.Compiled);
    private readonly Process _process;

    public string Url { get; }
    public string Host { get; }
    public string Pin { get; }
    public bool IsRunning => !_process.HasExited;

    private RemoteTunnelHost(Process process, string url, string host, string pin)
    {
        _process = process;
        Url = url;
        Host = host;
        Pin = pin;
    }

    public static string? FindExecutable(string portableRoot)
    {
        var candidates = new[]
        {
            Path.Combine(portableRoot, "prerequisites", "cloudflared.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AutoPack", "tools", "cloudflared.exe"),
            Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles), "cloudflared", "cloudflared.exe")
        };
        foreach (var path in candidates)
        {
            if (File.Exists(path))
                return path;
        }
        var pathEnv = Environment.GetEnvironmentVariable("PATH") ?? "";
        foreach (var dir in pathEnv.Split(Path.PathSeparator, StringSplitOptions.RemoveEmptyEntries))
        {
            var candidate = Path.Combine(dir.Trim(), "cloudflared.exe");
            if (File.Exists(candidate))
                return candidate;
        }
        return null;
    }

    public static string DownloadOfficialExecutable()
    {
        var toolsDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AutoPack", "tools");
        Directory.CreateDirectory(toolsDir);
        var target = Path.Combine(toolsDir, "cloudflared.exe");
        var temp = target + ".downloading-" + Guid.NewGuid().ToString("N");
        try
        {
            using (var client = new HttpClient { Timeout = TimeSpan.FromMinutes(3) })
            {
                client.DefaultRequestHeaders.UserAgent.ParseAdd("AutoPack-Portable/1.0");
                using var stream = client.GetStreamAsync("https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe").GetAwaiter().GetResult();
                using var file = File.Create(temp);
                stream.CopyTo(file);
            }
            var sigCheck = ProcessRunner.Run(
                "powershell.exe",
                new[] { "-NoProfile", "-NonInteractive", "-Command",
                        "$s = Get-AuthenticodeSignature -LiteralPath $env:CF_PATH; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Cloudflare') { exit 1 }" },
                toolsDir, TimeSpan.FromSeconds(30),
                new Dictionary<string, string> { ["CF_PATH"] = temp });
            if (!sigCheck.Success)
                throw new InvalidOperationException("El ejecutable descargado de cloudflared no pasó la verificación de firma digital de Cloudflare.");
            File.Move(temp, target, true);
            return target;
        }
        finally
        {
            try { if (File.Exists(temp)) File.Delete(temp); } catch { }
        }
    }

    public static RemoteTunnelHost Start(string cloudflaredPath, int port, string localUrl, string adminToken)
    {
        var start = new ProcessStartInfo(cloudflaredPath)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (var arg in new[] { "tunnel", "--no-autoupdate", "--url", $"http://127.0.0.1:{port}" })
            start.ArgumentList.Add(arg);

        var process = new Process { StartInfo = start };
        var urlFound = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        var registered = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        void Inspect(string? line)
        {
            if (string.IsNullOrWhiteSpace(line))
                return;
            var match = TunnelUrlRegex.Match(line);
            if (match.Success)
                urlFound.TrySetResult(match.Value);
            if (line.Contains("Registered tunnel connection", StringComparison.OrdinalIgnoreCase))
                registered.TrySetResult(true);
        }
        process.OutputDataReceived += (_, e) => Inspect(e.Data);
        process.ErrorDataReceived += (_, e) => Inspect(e.Data);
        if (!process.Start())
            throw new InvalidOperationException("No se pudo iniciar cloudflared.");
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        if (!urlFound.Task.Wait(TimeSpan.FromSeconds(30)))
        {
            try { process.Kill(true); } catch { }
            process.Dispose();
            throw new TimeoutException("Cloudflare Quick Tunnel no devolvió un enlace HTTPS en 30 segundos. Verifica tu conexión a Internet.");
        }

        var remoteUrl = urlFound.Task.Result;
        var host = new Uri(remoteUrl).Host;
        var pin = RandomNumberGenerator.GetInt32(100000, 1000000).ToString();
        ConfigureServer(localUrl, adminToken, enabled: true, host: host, pin: pin);

        // Wait briefly for Cloudflare edge registration & DNS propagation before showing the link.
        registered.Task.Wait(TimeSpan.FromSeconds(15));
        WaitForPublicDnsReady(remoteUrl, TimeSpan.FromSeconds(25));
        return new RemoteTunnelHost(process, remoteUrl, host, pin);
    }

    private static void WaitForPublicDnsReady(string remoteUrl, TimeSpan maxWait)
    {
        var deadline = DateTime.UtcNow + maxWait;
        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(3) };
        while (DateTime.UtcNow < deadline)
        {
            try
            {
                using var response = client.GetAsync(remoteUrl + "/remote-login").GetAwaiter().GetResult();
                if (response.StatusCode == HttpStatusCode.OK)
                    return;
            }
            catch { }
            Thread.Sleep(1500);
        }
    }

    public void Stop(string? localUrl, string? adminToken)
    {
        if (!string.IsNullOrWhiteSpace(localUrl) && !string.IsNullOrWhiteSpace(adminToken))
        {
            try { ConfigureServer(localUrl, adminToken, enabled: false, host: null, pin: null); } catch { }
        }
        try
        {
            if (!_process.HasExited)
            {
                _process.Kill(true);
                _process.WaitForExit(3000);
            }
        }
        catch { }
    }

    private static void ConfigureServer(string localUrl, string adminToken, bool enabled, string? host, string? pin)
    {
        var rootUrl = localUrl.Split("/?")[0];
        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        using var content = new StringContent(
            JsonSerializer.Serialize(new { token = adminToken, enabled, host, pin }),
            Encoding.UTF8, "application/json");
        using var response = client.PostAsync(rootUrl + "/api/remote/configure", content).GetAwaiter().GetResult();
        if (!response.IsSuccessStatusCode)
            throw new InvalidOperationException("El servidor local rechazó la configuración de acceso remoto (" + (int)response.StatusCode + ").");
    }

    public void Dispose()
    {
        try { if (!_process.HasExited) _process.Kill(true); } catch { }
        _process.Dispose();
    }
}
