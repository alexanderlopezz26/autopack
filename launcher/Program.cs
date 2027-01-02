using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Net;
using System.Net.Http;
using System.Net.Sockets;
using System.Runtime.InteropServices;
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

        if (args.Contains("--test-tray-menu", StringComparer.OrdinalIgnoreCase))
        {
            var previewDir = FindArgumentValue(args, "--menu-preview-dir");
            return ModernTrayMenu.RunSelfVerification(previewDir);
        }

        using var mutex = new Mutex(true, @"Local\AutoPack.Launcher.v1", out var createdNew);
        if (!createdNew)
        {
            MessageBox.Show(
                UiText.Pick(
                    "AutoPack ya está ejecutándose. Usa su icono junto al reloj para abrir la HMI o cerrar el servicio.",
                    "AutoPack is already running. Use its tray icon near the clock to open the HMI or stop the service."),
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

internal sealed record LauncherSettings(string DataDirectory, string Language = "es", string Theme = "system");

internal static class UiText
{
    public static string CurrentLanguage { get; set; } = "es";

    public static string NormalizeLanguage(string? value) =>
        string.Equals(value?.Trim(), "en", StringComparison.OrdinalIgnoreCase) ? "en" : "es";

    public static string NormalizeTheme(string? value) =>
        value?.Trim().ToLowerInvariant() switch
        {
            "light" => "light",
            "dark" => "dark",
            _ => "system"
        };

    public static bool IsEnglish => string.Equals(CurrentLanguage, "en", StringComparison.OrdinalIgnoreCase);

    public static string Pick(string es, string en) => IsEnglish ? en : es;
}

internal static class UiPreferencesSync
{
    public static (string Language, string Theme) ReadFromDataRoot(string dataRoot, string fallbackLang, string fallbackTheme)
    {
        var lang = UiText.NormalizeLanguage(fallbackLang);
        var theme = UiText.NormalizeTheme(fallbackTheme);
        try
        {
            var path = Path.Combine(dataRoot, "configuracion_hmi.json");
            if (!File.Exists(path))
                return (lang, theme);
            using var doc = JsonDocument.Parse(File.ReadAllText(path, Encoding.UTF8));
            if (doc.RootElement.TryGetProperty("ui", out var ui) && ui.ValueKind == JsonValueKind.Object)
            {
                if (ui.TryGetProperty("language", out var l) && l.ValueKind == JsonValueKind.String)
                    lang = UiText.NormalizeLanguage(l.GetString());
                if (ui.TryGetProperty("theme", out var t) && t.ValueKind == JsonValueKind.String)
                    theme = UiText.NormalizeTheme(t.GetString());
            }
        }
        catch { }
        return (lang, theme);
    }

    public static void WriteToDataRoot(string dataRoot, string language, string theme)
    {
        try
        {
            var path = Path.Combine(dataRoot, "configuracion_hmi.json");
            Dictionary<string, object?> root;
            if (File.Exists(path))
            {
                root = JsonSerializer.Deserialize<Dictionary<string, object?>>(File.ReadAllText(path, Encoding.UTF8))
                       ?? new Dictionary<string, object?>();
            }
            else
            {
                root = new Dictionary<string, object?>();
            }
            root["ui"] = new Dictionary<string, string>
            {
                ["language"] = UiText.NormalizeLanguage(language),
                ["theme"] = UiText.NormalizeTheme(theme)
            };
            Directory.CreateDirectory(dataRoot);
            var tmp = path + ".tmp";
            File.WriteAllText(tmp, JsonSerializer.Serialize(root, new JsonSerializerOptions { WriteIndented = true }), Encoding.UTF8);
            File.Move(tmp, path, true);
        }
        catch { }
    }
}

internal sealed class PreferencesForm : Form
{
    private readonly ComboBox _langCombo = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 220 };
    private readonly ComboBox _themeCombo = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 220 };
    private readonly Label _langLabel = new() { AutoSize = true };
    private readonly Label _themeLabel = new() { AutoSize = true };
    private readonly Button _saveBtn = new() { AutoSize = true, DialogResult = DialogResult.OK };
    private readonly Button _cancelBtn = new() { AutoSize = true, DialogResult = DialogResult.Cancel };

    public string SelectedLanguage => _langCombo.SelectedIndex == 1 ? "en" : "es";
    public string SelectedTheme => _themeCombo.SelectedIndex switch { 1 => "light", 2 => "dark", _ => "system" };

    public PreferencesForm(string currentLanguage, string currentTheme)
    {
        Icon = AppIcon.Load();
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedDialog;
        MaximizeBox = false;
        MinimizeBox = false;
        AutoScaleMode = AutoScaleMode.Dpi;
        Font = new Font("Segoe UI", 9.5F);
        AutoSize = true;
        AutoSizeMode = AutoSizeMode.GrowAndShrink;

        _langCombo.Items.AddRange(new object[] { "Español", "English" });
        _langCombo.SelectedIndex = UiText.NormalizeLanguage(currentLanguage) == "en" ? 1 : 0;

        var themeIdx = UiText.NormalizeTheme(currentTheme) switch { "light" => 1, "dark" => 2, _ => 0 };
        RebuildThemeItems(UiText.NormalizeLanguage(currentLanguage) == "en", themeIdx);

        var layout = new TableLayoutPanel
        {
            AutoSize = true,
            AutoSizeMode = AutoSizeMode.GrowAndShrink,
            Padding = new Padding(18),
            ColumnCount = 2,
            RowCount = 3
        };
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
        layout.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));

        _langLabel.Margin = new Padding(0, 6, 12, 10);
        _langCombo.Margin = new Padding(0, 2, 0, 10);
        _themeLabel.Margin = new Padding(0, 6, 12, 14);
        _themeCombo.Margin = new Padding(0, 2, 0, 14);

        layout.Controls.Add(_langLabel, 0, 0);
        layout.Controls.Add(_langCombo, 1, 0);
        layout.Controls.Add(_themeLabel, 0, 1);
        layout.Controls.Add(_themeCombo, 1, 1);

        var buttons = new FlowLayoutPanel
        {
            Dock = DockStyle.Fill,
            FlowDirection = FlowDirection.RightToLeft,
            AutoSize = true,
            WrapContents = false,
            Margin = new Padding(0, 4, 0, 0)
        };
        _saveBtn.Padding = new Padding(12, 5, 12, 5);
        _saveBtn.Margin = new Padding(8, 0, 0, 0);
        _cancelBtn.Padding = new Padding(12, 5, 12, 5);
        buttons.Controls.Add(_saveBtn);
        buttons.Controls.Add(_cancelBtn);
        layout.Controls.Add(buttons, 0, 2);
        layout.SetColumnSpan(buttons, 2);

        Controls.Add(layout);
        AcceptButton = _saveBtn;
        CancelButton = _cancelBtn;

        _langCombo.SelectedIndexChanged += (_, _) =>
        {
            var isEn = _langCombo.SelectedIndex == 1;
            var currentIdx = Math.Max(0, _themeCombo.SelectedIndex);
            RebuildThemeItems(isEn, currentIdx);
            ApplyLabels(isEn);
        };

        ApplyLabels(_langCombo.SelectedIndex == 1);
    }

    private void RebuildThemeItems(bool isEn, int selectedIndex)
    {
        _themeCombo.Items.Clear();
        _themeCombo.Items.AddRange(isEn
            ? new object[] { "System", "Light", "Dark" }
            : new object[] { "Sistema", "Claro", "Oscuro" });
        _themeCombo.SelectedIndex = Math.Clamp(selectedIndex, 0, 2);
    }

    private void ApplyLabels(bool isEn)
    {
        Text = isEn ? "AutoPack — Language & Theme" : "AutoPack — Idioma y tema";
        _langLabel.Text = isEn ? "Language:" : "Idioma:";
        _themeLabel.Text = isEn ? "Theme:" : "Tema:";
        _saveBtn.Text = isEn ? "Save" : "Guardar";
        _cancelBtn.Text = isEn ? "Cancel" : "Cancelar";
    }
}

internal static class LauncherSettingsStore
{
    private static string SettingsDirectory =>
        Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "AutoPack");

    private static string SettingsPath => Path.Combine(SettingsDirectory, "launcher.json");

    public static void Save(LauncherSettings settings)
    {
        Directory.CreateDirectory(SettingsDirectory);
        var temporary = SettingsPath + ".tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(settings, new JsonSerializerOptions { WriteIndented = true }));
        File.Move(temporary, SettingsPath, true);
    }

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
                    saved = saved with
                    {
                        Language = UiText.NormalizeLanguage(saved.Language),
                        Theme = UiText.NormalizeTheme(saved.Theme)
                    };
                    UiText.CurrentLanguage = saved.Language;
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

            var settings = new LauncherSettings(dataRoot, form.SelectedLanguage, "system");
            UiText.CurrentLanguage = settings.Language;
            Save(settings);
            UiPreferencesSync.WriteToDataRoot(dataRoot, settings.Language, settings.Theme);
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
    private readonly ComboBox _langCombo = new() { DropDownStyle = ComboBoxStyle.DropDownList, Width = 160 };
    private readonly CheckBox _import = new()
    {
        Text = "Copiar datos de una instalación anterior (el original no se elimina)",
        AutoSize = true
    };

    public string DataDirectory => _dataPath.Text.Trim();
    public string LegacyDirectory => _legacyPath.Text.Trim();
    public bool ImportLegacy => _import.Checked;
    public string SelectedLanguage => _langCombo.SelectedIndex == 1 ? "en" : "es";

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
        _langCombo.Items.AddRange(new object[] { "Español", "English" });
        _langCombo.SelectedIndex = UiText.IsEnglish ? 1 : 0;
        _langCombo.Anchor = AnchorStyles.Right;
        _langCombo.Margin = new Padding(0, 4, 0, 6);
        layout.Controls.Add(heading, 0, 0);
        layout.Controls.Add(_langCombo, 1, 0);

        var description = new Label
        {
            Text = "Esta configuración se guarda en este usuario de Windows. La aplicación puede estar en cualquier disco; tus datos permanecerán fuera de la carpeta portable y no se borrarán al actualizarla.",
            AutoSize = true,
            MaximumSize = new Size(contentWidth, 0),
            Margin = new Padding(0, 4, 0, 14)
        };
        layout.Controls.Add(description, 0, 1);
        layout.SetColumnSpan(description, 2);

        var dataFolderLabel = new Label { Text = "Carpeta persistente de datos", AutoSize = true, Margin = new Padding(0, 0, 0, 4) };
        layout.Controls.Add(dataFolderLabel, 0, 2);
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

        void ApplyFirstRunLanguage()
        {
            var isEn = _langCombo.SelectedIndex == 1;
            Text = isEn ? "AutoPack Initial Setup" : "Configuración inicial de AutoPack";
            heading.Text = isEn ? "Welcome to AutoPack" : "Bienvenido a AutoPack";
            description.Text = isEn
                ? "This configuration is saved for this Windows user. The app can run from any drive; your data stays outside the portable folder and is preserved across updates."
                : "Esta configuración se guarda en este usuario de Windows. La aplicación puede estar en cualquier disco; tus datos permanecerán fuera de la carpeta portable y no se borrarán al actualizarla.";
            dataFolderLabel.Text = isEn ? "Persistent data folder" : "Carpeta persistente de datos";
            browseData.Text = isEn ? "Browse…" : "Examinar…";
            _import.Text = isEn
                ? "Copy data from a previous installation (the original is preserved)"
                : "Copiar datos de una instalación anterior (el original no se elimina)";
            browseLegacy.Text = isEn ? "Source…" : "Origen…";
            note.Text = isEn
                ? "On another PC this wizard will appear again. Re-validate PostgreSQL under Settings → PostgreSQL Connection because DPAPI is bound to the Windows user. To reuse AI vision, copy your model into modelos\\cajas inside this data folder. AutoPack does not install or modify PostgreSQL."
                : "En otra PC aparecerá este asistente de nuevo. Vuelve a validar PostgreSQL en Configuración → Conexión PostgreSQL porque DPAPI está ligada al usuario de Windows. Para reutilizar la visión IA, copia tu modelo a modelos\\cajas dentro de esta carpeta de datos. AutoPack no instala ni modifica PostgreSQL.";
            start.Text = isEn ? "Save and continue" : "Guardar y continuar";
            cancel.Text = isEn ? "Cancel" : "Cancelar";
        }

        _langCombo.SelectedIndexChanged += (_, _) => ApplyFirstRunLanguage();
        ApplyFirstRunLanguage();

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
    private readonly SynchronizationContext _uiContext;
    private readonly ModernTrayMenu _menu;
    private readonly NotifyIcon _tray;
    private readonly ToolStripMenuItem _openItem;
    private readonly ToolStripMenuItem _restartItem;
    private readonly ToolStripMenuItem _remoteToggleItem;
    private readonly ToolStripMenuItem _remoteStopItem;
    private readonly ToolStripMenuItem _prefsItem;
    private readonly ToolStripMenuItem _dataFolderItem;
    private readonly ToolStripMenuItem _logsItem;
    private readonly ToolStripMenuItem _exitItem;
    private LauncherSettings _settings;
    private Process? _server;
    private RemoteTunnelHost? _remoteTunnel;
    private int _port;
    private string? _token;
    private string? _url;
    private bool _remoteStarting;
    private bool _closing;

    public TrayApplicationContext(string portableRoot, LauncherSettings settings)
    {
        _portableRoot = Path.GetFullPath(portableRoot);
        _appRoot = Path.Combine(_portableRoot, "app");
        _dataRoot = Path.GetFullPath(settings.DataDirectory);
        _uiContext = SynchronizationContext.Current ?? new WindowsFormsSynchronizationContext();

        var (syncedLang, syncedTheme) = UiPreferencesSync.ReadFromDataRoot(_dataRoot, settings.Language, settings.Theme);
        _settings = settings with { Language = syncedLang, Theme = syncedTheme };
        UiText.CurrentLanguage = _settings.Language;

        Directory.CreateDirectory(Path.Combine(_dataRoot, "logs"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "registros"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "modelos"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "calibracion"));
        Directory.CreateDirectory(Path.Combine(_dataRoot, "mqtt"));

        _menu = new ModernTrayMenu();
        _menu.ThemePreference = _settings.Theme;
        _openItem = _menu.AddAction("", TrayGlyph.Launch, () => DispatchAction(OpenHmi), isPrimary: true);
        _restartItem = _menu.AddAction("", TrayGlyph.Restart, () => DispatchAction(RestartServer));
        _menu.AddSeparator();
        _remoteToggleItem = _menu.AddAction("", TrayGlyph.Remote, () => DispatchAction(OpenOrStartRemoteAccess));
        _remoteStopItem = _menu.AddAction("", TrayGlyph.Disconnect, () => DispatchAction(() => StopRemoteAccess()));
        _remoteStopItem.Visible = false;
        _menu.AddSeparator();
        _prefsItem = _menu.AddAction("", TrayGlyph.Settings, () => DispatchAction(OpenPreferences));
        _dataFolderItem = _menu.AddAction("", TrayGlyph.Folder, () => DispatchAction(() => OpenPath(_dataRoot)));
        _logsItem = _menu.AddAction("", TrayGlyph.Log, () => DispatchAction(() => OpenPath(Path.Combine(_dataRoot, "logs"))));
        _menu.AddSeparator();
        _exitItem = _menu.AddAction("", TrayGlyph.Exit, () => DispatchAction(ExitApplication), isDestructive: true);
        ApplyMenuLabels();

        _tray = new NotifyIcon
        {
            Icon = AppIcon.Load(),
            Text = UiText.Pick("AutoPack - iniciando", "AutoPack - starting"),
            Visible = true
        };
        _tray.DoubleClick += (_, _) => OpenHmi();
        _tray.MouseUp += (_, e) =>
        {
            if (e.Button != MouseButtons.Right)
                return;
            if (_menu.Visible)
                _menu.Close(ToolStripDropDownCloseReason.AppClicked);
            else
            {
                SyncPreferencesFromDisk();
                _menu.ShowAtCursor();
            }
        };

        StartServer(openAfterStart: true);
    }

    private void SyncPreferencesFromDisk()
    {
        var (lang, theme) = UiPreferencesSync.ReadFromDataRoot(_dataRoot, _settings.Language, _settings.Theme);
        if (lang != _settings.Language || theme != _settings.Theme)
        {
            _settings = _settings with { Language = lang, Theme = theme };
            UiText.CurrentLanguage = lang;
            _menu.ThemePreference = theme;
            ApplyMenuLabels();
            try { LauncherSettingsStore.Save(_settings); } catch { }
        }
    }

    private void ApplyMenuLabels()
    {
        _openItem.Text = UiText.Pick("Abrir AutoPack", "Open AutoPack");
        _restartItem.Text = UiText.Pick("Reiniciar servicio", "Restart service");
        if (_remoteStarting)
            _remoteToggleItem.Text = UiText.Pick("Iniciando acceso remoto…", "Starting remote access…");
        else if (_remoteTunnel is { IsRunning: true })
            _remoteToggleItem.Text = UiText.Pick("Ver enlace remoto / PIN…", "View remote link / PIN…");
        else
            _remoteToggleItem.Text = UiText.Pick("Acceso remoto (celular)…", "Remote access (mobile)…");
        _remoteStopItem.Text = UiText.Pick("Detener acceso remoto", "Stop remote access");
        _prefsItem.Text = UiText.Pick("Idioma y tema…", "Language & theme…");
        _dataFolderItem.Text = UiText.Pick("Abrir carpeta de datos", "Open data folder");
        _logsItem.Text = UiText.Pick("Ver registro", "View logs");
        _exitItem.Text = UiText.Pick("Detener AutoPack y salir", "Stop AutoPack and exit");
        _menu.ApplyTheme();
    }

    private void OpenPreferences()
    {
        SyncPreferencesFromDisk();
        using var dialog = new PreferencesForm(_settings.Language, _settings.Theme);
        if (dialog.ShowDialog() != DialogResult.OK)
            return;
        _settings = _settings with { Language = dialog.SelectedLanguage, Theme = dialog.SelectedTheme };
        UiText.CurrentLanguage = _settings.Language;
        _menu.ThemePreference = _settings.Theme;
        ApplyMenuLabels();
        try { LauncherSettingsStore.Save(_settings); } catch { }
        UiPreferencesSync.WriteToDataRoot(_dataRoot, _settings.Language, _settings.Theme);
        if (!string.IsNullOrWhiteSpace(_url))
        {
            var rootUrl = _url.Split("/?")[0];
            var lang = _settings.Language;
            var theme = _settings.Theme;
            Task.Run(() =>
            {
                try
                {
                    using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(2) };
                    using var content = new StringContent(
                        JsonSerializer.Serialize(new { language = lang, theme }),
                        Encoding.UTF8, "application/json");
                    client.PostAsync(rootUrl + "/api/settings/ui", content).GetAwaiter().GetResult();
                }
                catch { }
            });
        }
    }

    private void DispatchAction(Action action)
    {
        _menu.Close(ToolStripDropDownCloseReason.ItemClicked);
        _uiContext.Post(_ =>
        {
            if (!_closing || action == ExitApplication)
                action();
        }, null);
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

            SetTrayStatus(UiText.Pick("AutoPack - en ejecución", "AutoPack - running"));
            if (openAfterStart)
                OpenHmi();
            _tray.ShowBalloonTip(
                3500,
                UiText.Pick("AutoPack está listo", "AutoPack is ready"),
                UiText.Pick(
                    "La HMI está abierta en una ventana independiente. AutoPack seguirá en segundo plano junto al reloj.",
                    "The HMI is open in a standalone window. AutoPack will stay running in the system tray."),
                ToolTipIcon.Info);
        }
        catch (Exception ex)
        {
            SetTrayStatus(UiText.Pick("AutoPack - error de inicio", "AutoPack - startup error"));
            MessageBox.Show(ex.Message, UiText.Pick("No se pudo iniciar AutoPack", "Could not start AutoPack"), MessageBoxButtons.OK, MessageBoxIcon.Error);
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

        if (_remoteStarting)
        {
            MessageBox.Show("El túnel remoto de Cloudflare se está iniciando y verificando. Espera unos segundos.", "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Information);
            return;
        }

        var cloudflared = RemoteTunnelHost.FindExecutable(_portableRoot);
        var needDownload = cloudflared is null;
        if (needDownload)
        {
            var confirm = MessageBox.Show(
                "El acceso remoto utiliza Cloudflare Quick Tunnel (gratuito, sin cuenta ni tarjeta) para generar un enlace HTTPS temporal protegido con un PIN de 6 dígitos.\n\n" +
                "Se descargará el ejecutable oficial firmado de cloudflared en tu carpeta local de usuario (%LOCALAPPDATA%\\AutoPack\\tools). ¿Continuar?",
                "AutoPack: acceso remoto seguro", MessageBoxButtons.YesNo, MessageBoxIcon.Question);
            if (confirm != DialogResult.Yes)
                return;
        }

        _remoteStarting = true;
        _remoteToggleItem.Text = UiText.Pick("Iniciando acceso remoto…", "Starting remote access…");
        _remoteToggleItem.Enabled = false;
        SetTrayStatus(needDownload
            ? UiText.Pick("AutoPack - descargando cloudflared", "AutoPack - downloading cloudflared")
            : UiText.Pick("AutoPack - abriendo túnel HTTPS", "AutoPack - opening HTTPS tunnel"));

        var port = _port;
        var localUrl = _url!;
        var token = _token!;
        var logFile = Path.Combine(_dataRoot, "logs", "launcher.log");

        Task.Run(() =>
        {
            try
            {
                var exePath = cloudflared ?? RemoteTunnelHost.DownloadOfficialExecutable();
                _uiContext.Post(_ => SetTrayStatus("AutoPack - verificando túnel HTTPS"), null);
                var tunnel = RemoteTunnelHost.Start(exePath, port, localUrl, token, logFile);
                _uiContext.Post(_ =>
                {
                    _remoteStarting = false;
                    _remoteToggleItem.Enabled = true;
                    if (_closing || _server is null || _server.HasExited)
                    {
                        tunnel.Stop(localUrl, token);
                        tunnel.Dispose();
                        return;
                    }
                    _remoteTunnel = tunnel;
                    tunnel.UnexpectedDisconnect += () =>
                    {
                        _uiContext.Post(_ =>
                        {
                            if (_closing || !ReferenceEquals(_remoteTunnel, tunnel))
                                return;
                            StopRemoteAccess(quiet: true);
                            _tray.ShowBalloonTip(
                                4500,
                                UiText.Pick("Túnel remoto desconectado", "Remote tunnel disconnected"),
                                UiText.Pick(
                                    "La conexión de Cloudflare Tunnel se interrumpió y las sesiones remotas fueron revocadas. Puedes volver a iniciarlo desde el menú.",
                                    "The Cloudflare Tunnel connection dropped and remote sessions were revoked. You can restart it from the tray menu."),
                                ToolTipIcon.Warning);
                        }, null);
                    };
                    _remoteToggleItem.Text = UiText.Pick("Ver enlace remoto / PIN…", "View remote link / PIN…");
                    _menu.SetRemoteActive(true);
                    _remoteStopItem.Visible = true;
                    SetTrayStatus(tunnel.ExternalVerified
                        ? UiText.Pick("AutoPack - remoto activo", "AutoPack - remote active")
                        : UiText.Pick("AutoPack - esperando DNS remoto", "AutoPack - waiting for remote DNS"));
                    if (!tunnel.ExternalVerified)
                    {
                        tunnel.StartBackgroundVerification(verifiedTunnel =>
                        {
                            _uiContext.Post(_ =>
                            {
                                if (_closing || !ReferenceEquals(_remoteTunnel, verifiedTunnel) || !verifiedTunnel.IsRunning)
                                    return;
                                SetTrayStatus(UiText.Pick("AutoPack - remoto activo", "AutoPack - remote active"));
                                _tray.ShowBalloonTip(
                                    4000,
                                    UiText.Pick("Acceso remoto verificado (HTTPS 200)", "Remote access verified (HTTPS 200)"),
                                    UiText.Pick(
                                        $"El enlace ya responde externamente ({verifiedTunnel.VerifiedExternalMs} ms). Ya puedes abrirlo desde el celular.",
                                        $"The link now responds externally ({verifiedTunnel.VerifiedExternalMs} ms). You can open it from your phone."),
                                    ToolTipIcon.Info);
                            }, null);
                        }, logFile);
                    }
                    ShowRemoteDetails(tunnel);
                }, null);
            }
            catch (Exception ex)
            {
                _uiContext.Post(_ =>
                {
                    _remoteStarting = false;
                    _remoteToggleItem.Enabled = true;
                    StopRemoteAccess(quiet: true);
                    if (!_closing && _server is { HasExited: false })
                        SetTrayStatus(UiText.Pick("AutoPack - en ejecución", "AutoPack - running"));
                    MessageBox.Show(
                        UiText.Pick("No se pudo iniciar el acceso remoto.\n\n", "Could not start remote access.\n\n") + ex.Message,
                        "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Error);
                }, null);
            }
        });
    }

    private void StopRemoteAccess(bool quiet = false)
    {
        if (_remoteTunnel is not null)
        {
            try { _remoteTunnel.Stop(_url, _token); } catch { }
            _remoteTunnel.Dispose();
            _remoteTunnel = null;
        }
        _remoteToggleItem.Text = UiText.Pick("Acceso remoto (celular)…", "Remote access (mobile)…");
        _menu.SetRemoteActive(false);
        _remoteStopItem.Visible = false;
        if (!_closing && _server is { HasExited: false })
            SetTrayStatus(UiText.Pick("AutoPack - en ejecución", "AutoPack - running"));
        if (!quiet)
            _tray.ShowBalloonTip(
                2500,
                UiText.Pick("Acceso remoto detenido", "Remote access stopped"),
                UiText.Pick("AutoPack volvió al modo local exclusivo (127.0.0.1).", "AutoPack returned to local-only mode (127.0.0.1)."),
                ToolTipIcon.Info);
    }

    private static void ShowRemoteDetails(RemoteTunnelHost tunnel)
    {
        var verificationNote = tunnel.ExternalVerified
            ? UiText.Pick(
                $"Estado: verificado externamente ({tunnel.VerifiedExternalMs} ms, HTTP 200).",
                $"Status: verified externally ({tunnel.VerifiedExternalMs} ms, HTTP 200).")
            : UiText.Pick(
                "Estado: túnel iniciado, pero el DNS público de Cloudflare aún está propagándose. Si el navegador muestra error DNS, reintenta en 15-30 segundos.",
                "Status: tunnel started, but Cloudflare public DNS is still propagating. If the browser shows a DNS error, retry in 15-30 seconds.");
        var copy = MessageBox.Show(
            UiText.Pick(
                "Acceso remoto HTTPS activo para monitorear desde tu celular:\n\n" +
                "Enlace: " + tunnel.Url + "\n" +
                "PIN de 6 dígitos: " + tunnel.Pin + "\n" +
                verificationNote + "\n\n" +
                "El enlace es temporal y se desactiva automáticamente al cerrar AutoPack o elegir 'Detener acceso remoto'.\n\n" +
                "¿Copiar enlace y PIN al portapapeles?",
                "Active HTTPS remote access for mobile monitoring:\n\n" +
                "Link: " + tunnel.Url + "\n" +
                "6-digit PIN: " + tunnel.Pin + "\n" +
                verificationNote + "\n\n" +
                "This link is temporary and automatically deactivates when AutoPack closes or you choose 'Stop remote access'.\n\n" +
                "Copy link and PIN to clipboard?"),
            UiText.Pick("AutoPack: acceso remoto activo", "AutoPack: remote access active"),
            MessageBoxButtons.YesNo, MessageBoxIcon.Information);
        if (copy == DialogResult.Yes)
        {
            try
            {
                Clipboard.SetText(UiText.Pick(
                    $"AutoPack Remoto\nEnlace: {tunnel.Url}\nPIN: {tunnel.Pin}",
                    $"AutoPack Remote\nLink: {tunnel.Url}\nPIN: {tunnel.Pin}"));
            }
            catch { }
        }
    }

    private void OpenHmi()
    {
        if (string.IsNullOrWhiteSpace(_url))
        {
            MessageBox.Show(
                UiText.Pick(
                    "El servicio de AutoPack no está iniciado. Selecciona Reiniciar servicio en el menú del icono.",
                    "The AutoPack service is not running. Select Restart service from the tray icon menu."),
                "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Information);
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
            MessageBox.Show(
                UiText.Pick("No se pudo abrir la ventana de AutoPack.\n\n", "Could not open the AutoPack window.\n\n") + ex.Message,
                "AutoPack", MessageBoxButtons.OK, MessageBoxIcon.Warning);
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
        _menu.Close();
        _menu.Dispose();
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
            _menu.Close();
            _menu.Dispose();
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
                throw new DirectoryNotFoundException(UiText.Pick(
                    "La carpeta seleccionada no está disponible. No se creará una carpeta vacía.",
                    "The selected folder is unavailable. An empty folder will not be created."));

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

        var kerasCache = Path.Combine(Path.GetTempPath(), "AutoPack-keras-cache");
        try { Directory.CreateDirectory(kerasCache); } catch { }
        var verifyEnv = new Dictionary<string, string> { ["KERAS_HOME"] = kerasCache };
        var script = "import sys, pip, tensorflow, cv2, numpy, PIL, psycopg; " +
                     "assert sys.version_info[:3] == (3, 14, 11), sys.version; " +
                     "print('CPython', sys.version.split()[0], '| TensorFlow', tensorflow.__version__)";
        var result = ProcessRunner.Run(python, new[] { "-c", script }, app, TimeSpan.FromMinutes(3), verifyEnv);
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
        var kerasHome = Path.Combine(dataRoot, "cache", "keras");
        try { Directory.CreateDirectory(kerasHome); } catch { }
        start.Environment["KERAS_HOME"] = kerasHome;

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
    private static readonly string[] CloudflareAuthoritativeNs = { "kevin.ns.cloudflare.com", "marjory.ns.cloudflare.com" };
    private static readonly string[] DohEndpoints =
    {
        "https://cloudflare-dns.com/dns-query?name={0}&type=A",
        "https://dns.google/resolve?name={0}&type=A"
    };
    private readonly Process _process;
    private readonly CancellationTokenSource _monitorCts = new();
    private volatile bool _externalVerified;
    private volatile bool _stopping;
    private long _verifiedExternalMs;

    public event Action? UnexpectedDisconnect;

    public string Url { get; }
    public string Host { get; }
    public string Pin { get; }
    public string Protocol { get; }
    public bool ExternalVerified => _externalVerified;
    public long VerifiedExternalMs => Interlocked.Read(ref _verifiedExternalMs);
    public bool IsRunning => !_process.HasExited;

    private RemoteTunnelHost(Process process, string url, string host, string pin, string protocol, bool externalVerified, long verifiedExternalMs)
    {
        _process = process;
        Url = url;
        Host = host;
        Pin = pin;
        Protocol = protocol;
        _externalVerified = externalVerified;
        Interlocked.Exchange(ref _verifiedExternalMs, verifiedExternalMs);
        _process.Exited += (_, _) =>
        {
            if (!_stopping)
                UnexpectedDisconnect?.Invoke();
        };
    }

    public void StartBackgroundVerification(Action<RemoteTunnelHost> onVerified, string? logPath = null)
    {
        if (_externalVerified)
            return;
        var ct = _monitorCts.Token;
        Task.Run(() =>
        {
            WaitForPublicDns(Host, TimeSpan.FromMinutes(3), ct);
            if (ct.IsCancellationRequested || !IsRunning)
                return;
            var (verified, elapsedMs) = ProbeExternalLogin(Url, TimeSpan.FromSeconds(45), ct);
            if (!verified || ct.IsCancellationRequested || !IsRunning)
                return;
            Interlocked.Exchange(ref _verifiedExternalMs, elapsedMs);
            _externalVerified = true;
            if (!string.IsNullOrWhiteSpace(logPath))
            {
                try
                {
                    File.AppendAllText(logPath,
                        DateTimeOffset.UtcNow.ToString("O") + $" [RemoteTunnel] Background verification passed: HTTP 200 ({elapsedMs} ms) for {Host}" + Environment.NewLine);
                }
                catch { }
            }
            onVerified(this);
        }, ct);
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
            var sigEnv = new Dictionary<string, string> { ["CF_PATH"] = temp, ["PSModulePath"] = "" };
            var sigCheck = ProcessRunner.Run(
                "powershell.exe",
                new[] { "-NoProfile", "-NonInteractive", "-Command",
                        "$s = Get-AuthenticodeSignature -LiteralPath $env:CF_PATH; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Cloudflare') { exit 1 }" },
                toolsDir, TimeSpan.FromSeconds(30),
                sigEnv);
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

    public static bool VerifyAuthenticodeSignature(string exePath)
    {
        if (string.IsNullOrWhiteSpace(exePath) || !File.Exists(exePath))
            return false;
        var dir = Path.GetDirectoryName(exePath) ?? AppContext.BaseDirectory;
        var sigEnv = new Dictionary<string, string> { ["CF_PATH"] = exePath, ["PSModulePath"] = "" };
        var sigCheck = ProcessRunner.Run(
            "powershell.exe",
            new[] { "-NoProfile", "-NonInteractive", "-Command",
                    "$s = Get-AuthenticodeSignature -LiteralPath $env:CF_PATH; if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch 'Cloudflare') { exit 1 }" },
            dir, TimeSpan.FromSeconds(30),
            sigEnv);
        return sigCheck.Success;
    }

    public static RemoteTunnelHost Start(string cloudflaredPath, int port, string localUrl, string adminToken, string? logPath = null)
    {
        if (!VerifyAuthenticodeSignature(cloudflaredPath))
            throw new InvalidOperationException(UiText.Pick(
                "Se rechazó iniciar cloudflared.exe porque no pasó la verificación de firma Authenticode de Cloudflare.",
                "Refused to launch cloudflared.exe because its Cloudflare Authenticode signature could not be verified."));

        void Log(string message)
        {
            if (string.IsNullOrWhiteSpace(logPath))
                return;
            try { File.AppendAllText(logPath, DateTimeOffset.UtcNow.ToString("O") + " [RemoteTunnel] " + message + Environment.NewLine); }
            catch { }
        }

        Exception? lastFailure = null;
        foreach (var protocol in new[] { "http2", "quic" })
        {
            try
            {
                return StartWithProtocol(cloudflaredPath, port, localUrl, adminToken, protocol, Log);
            }
            catch (Exception ex)
            {
                lastFailure = ex;
                Log($"Protocol {protocol} attempt failed: {ex.Message}");
                if (ex.Message.Contains("429", StringComparison.OrdinalIgnoreCase))
                    throw;
            }
        }
        throw lastFailure ?? new InvalidOperationException("No se pudo establecer el túnel HTTPS de Cloudflare.");
    }

    private static RemoteTunnelHost StartWithProtocol(
        string cloudflaredPath,
        int port,
        string localUrl,
        string adminToken,
        string protocol,
        Action<string> log)
    {
        var start = new ProcessStartInfo(cloudflaredPath)
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            WindowStyle = ProcessWindowStyle.Hidden,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        foreach (var arg in new[] { "tunnel", "--no-autoupdate", "--protocol", protocol, "--url", $"http://127.0.0.1:{port}" })
            start.ArgumentList.Add(arg);

        var process = new Process { StartInfo = start, EnableRaisingEvents = true };
        var urlFound = new TaskCompletionSource<string>(TaskCreationOptions.RunContinuationsAsynchronously);
        var registered = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        var exited = new TaskCompletionSource<int>(TaskCreationOptions.RunContinuationsAsynchronously);
        var lastError = "";
        void Inspect(string? line)
        {
            if (string.IsNullOrWhiteSpace(line))
                return;
            var match = TunnelUrlRegex.Match(line);
            if (match.Success)
                urlFound.TrySetResult(match.Value);
            if (line.Contains("Registered tunnel connection", StringComparison.OrdinalIgnoreCase))
                registered.TrySetResult(true);
            if (line.Contains("429", StringComparison.OrdinalIgnoreCase) ||
                line.Contains("failed", StringComparison.OrdinalIgnoreCase) ||
                line.Contains("ERR ", StringComparison.OrdinalIgnoreCase))
            {
                lastError = line.Trim();
            }
        }
        process.OutputDataReceived += (_, e) => Inspect(e.Data);
        process.ErrorDataReceived += (_, e) => Inspect(e.Data);
        process.Exited += (_, _) => exited.TrySetResult(process.ExitCode);
        if (!process.Start())
            throw new InvalidOperationException("No se pudo iniciar cloudflared.");
        process.BeginOutputReadLine();
        process.BeginErrorReadLine();

        var first = Task.WhenAny(urlFound.Task, exited.Task, Task.Delay(TimeSpan.FromSeconds(25))).GetAwaiter().GetResult();
        if (first != urlFound.Task)
        {
            try { if (!process.HasExited) process.Kill(true); } catch { }
            process.Dispose();
            log($"Start failed ({protocol}): {lastError}");
            if (lastError.Contains("429", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Cloudflare limitó temporalmente la creación de túneles rápidos (HTTP 429). Espera 1-2 minutos e inténtalo de nuevo.");
            throw new TimeoutException(string.IsNullOrWhiteSpace(lastError)
                ? $"Cloudflare Quick Tunnel ({protocol}) no devolvió un enlace HTTPS en 25 segundos. Verifica tu conexión a Internet."
                : $"Cloudflare Quick Tunnel ({protocol}) no pudo iniciar: {lastError}");
        }

        var remoteUrl = urlFound.Task.Result;
        var host = new Uri(remoteUrl).Host;
        var pin = RandomNumberGenerator.GetInt32(100000, 1000000).ToString();
        ConfigureServer(localUrl, adminToken, enabled: true, host: host, pin: pin);
        log($"Tunnel URL assigned ({protocol}): {remoteUrl}");

        var regCompleted = Task.WhenAny(registered.Task, exited.Task, Task.Delay(TimeSpan.FromSeconds(18))).GetAwaiter().GetResult();
        if (process.HasExited)
        {
            ConfigureServer(localUrl, adminToken, enabled: false, host: null, pin: null);
            process.Dispose();
            throw new InvalidOperationException($"cloudflared ({protocol}) terminó inesperadamente durante la conexión: {lastError}");
        }
        if (regCompleted != registered.Task)
        {
            try { if (!process.HasExited) process.Kill(true); } catch { }
            ConfigureServer(localUrl, adminToken, enabled: false, host: null, pin: null);
            process.Dispose();
            throw new TimeoutException($"cloudflared ({protocol}) no registró una conexión estable con el borde de Cloudflare.");
        }

        // Check public DNS via DoH (HTTPS/443, immune to UDP/53 blocks and Windows negative cache) before probing.
        var dnsReady = WaitForPublicDns(host, TimeSpan.FromSeconds(20), CancellationToken.None);
        log($"Initial public DNS (DoH/NS) ready={dnsReady} for {host}");

        // Always probe external HTTPS login endpoint directly with retries.
        var (verified, elapsedMs) = ProbeExternalLogin(remoteUrl, TimeSpan.FromSeconds(dnsReady ? 18 : 10), CancellationToken.None);
        log($"Initial external HTTPS probe verified={verified} ({elapsedMs} ms, protocol={protocol})");
        return new RemoteTunnelHost(process, remoteUrl, host, pin, protocol, verified, elapsedMs);
    }

    private static bool WaitForPublicDns(string host, TimeSpan maxWait, CancellationToken ct)
    {
        var deadline = DateTime.UtcNow + maxWait;
        using var http = new HttpClient { Timeout = TimeSpan.FromSeconds(4) };
        http.DefaultRequestHeaders.Accept.ParseAdd("application/dns-json");
        http.DefaultRequestHeaders.UserAgent.ParseAdd("AutoPack-Portable/1.2");

        while (DateTime.UtcNow < deadline && !ct.IsCancellationRequested)
        {
            foreach (var template in DohEndpoints)
            {
                if (ct.IsCancellationRequested)
                    return false;
                try
                {
                    var url = string.Format(template, Uri.EscapeDataString(host));
                    using var resp = http.GetAsync(url, ct).GetAwaiter().GetResult();
                    if (resp.IsSuccessStatusCode)
                    {
                        var body = resp.Content.ReadAsStringAsync(ct).GetAwaiter().GetResult();
                        using var doc = JsonDocument.Parse(body);
                        var status = doc.RootElement.TryGetProperty("Status", out var st) ? st.GetInt32() : -1;
                        if (status == 0 && doc.RootElement.TryGetProperty("Answer", out var ans) &&
                            ans.ValueKind == JsonValueKind.Array && ans.GetArrayLength() > 0)
                        {
                            return true;
                        }
                    }
                }
                catch { }
            }

            if (ProbeAuthoritativeUdpOnce(host))
                return true;

            try { Task.Delay(2000, ct).GetAwaiter().GetResult(); } catch { return false; }
        }
        return false;
    }

    private static bool ProbeAuthoritativeUdpOnce(string host)
    {
        var query = BuildDnsAQuery(host);
        foreach (var ns in CloudflareAuthoritativeNs)
        {
            try
            {
                var ip = Dns.GetHostAddresses(ns).FirstOrDefault(a => a.AddressFamily == AddressFamily.InterNetwork);
                if (ip is null)
                    continue;
                using var udp = new UdpClient();
                udp.Client.ReceiveTimeout = 1500;
                udp.Send(query, query.Length, new IPEndPoint(ip, 53));
                IPEndPoint? remote = null;
                var resp = udp.Receive(ref remote);
                if (resp.Length >= 12)
                {
                    var rcode = resp[3] & 0x0F;
                    var ancount = (resp[6] << 8) | resp[7];
                    if (rcode == 0 && ancount > 0)
                        return true;
                }
            }
            catch { }
        }
        return false;
    }

    private static byte[] BuildDnsAQuery(string host)
    {
        using var ms = new MemoryStream();
        ms.Write(new byte[] { 0x42, 0x42, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00 });
        foreach (var label in host.Split('.'))
        {
            var bytes = Encoding.ASCII.GetBytes(label);
            ms.WriteByte((byte)bytes.Length);
            ms.Write(bytes);
        }
        ms.WriteByte(0x00);
        ms.Write(new byte[] { 0x00, 0x01, 0x00, 0x01 }); // QTYPE=A, QCLASS=IN
        return ms.ToArray();
    }

    private static (bool Verified, long ElapsedMs) ProbeExternalLogin(string remoteUrl, TimeSpan maxWait, CancellationToken ct)
    {
        var deadline = DateTime.UtcNow + maxWait;
        using var client = new HttpClient { Timeout = TimeSpan.FromSeconds(5) };
        while (DateTime.UtcNow < deadline && !ct.IsCancellationRequested)
        {
            var sw = Stopwatch.StartNew();
            try
            {
                using var response = client.GetAsync(remoteUrl + "/remote-login", ct).GetAwaiter().GetResult();
                sw.Stop();
                if (response.StatusCode == HttpStatusCode.OK)
                    return (true, sw.ElapsedMilliseconds);
            }
            catch { }
            try { Task.Delay(1500, ct).GetAwaiter().GetResult(); } catch { return (false, 0); }
        }
        return (false, 0);
    }

    public void Stop(string? localUrl, string? adminToken)
    {
        _stopping = true;
        try { _monitorCts.Cancel(); } catch { }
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
        try { _monitorCts.Cancel(); } catch { }
        try { if (!_process.HasExited) _process.Kill(true); } catch { }
        _process.Dispose();
        _monitorCts.Dispose();
    }
}

internal enum TrayGlyph { Launch, Restart, Remote, Disconnect, Settings, Folder, Log, Exit }

internal sealed record TrayItemMeta(TrayGlyph Glyph, bool IsPrimary, bool IsDestructive);

internal sealed record TrayMenuPalette(
    bool IsDark,
    Color Surface,
    Color Border,
    Color Text,
    Color MutedText,
    Color HoverFill,
    Color Separator,
    Color Accent,
    Color DestructiveText,
    Color DestructiveHoverFill);

internal static class TrayNativeMethods
{
    private const int DwmwaUseImmersiveDarkMode = 20;
    private const int DwmwaWindowCornerPreference = 33;
    private const int DwmwcpRound = 2;

    [DllImport("user32.dll")]
    [return: MarshalAs(UnmanagedType.Bool)]
    public static extern bool SetForegroundWindow(IntPtr hWnd);

    [DllImport("dwmapi.dll")]
    private static extern int DwmSetWindowAttribute(IntPtr hwnd, int attr, ref int attrValue, int attrSize);

    public static void ApplyWindows11Frame(IntPtr handle, bool isDark)
    {
        if (handle == IntPtr.Zero)
            return;
        try
        {
            var dark = isDark ? 1 : 0;
            DwmSetWindowAttribute(handle, DwmwaUseImmersiveDarkMode, ref dark, sizeof(int));
            var corner = DwmwcpRound;
            DwmSetWindowAttribute(handle, DwmwaWindowCornerPreference, ref corner, sizeof(int));
        }
        catch { }
    }

    public static bool IsWindowsDarkTheme()
    {
        try
        {
            var value = Registry.GetValue(
                @"HKEY_CURRENT_USER\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
                "AppsUseLightTheme", 0);
            return value is int i && i == 0;
        }
        catch
        {
            return true;
        }
    }
}

internal sealed class ModernTrayMenu : ContextMenuStrip
{
    private bool _remoteActive;
    private TrayMenuPalette _palette;
    [System.ComponentModel.DesignerSerializationVisibility(System.ComponentModel.DesignerSerializationVisibility.Hidden)]
    public string ThemePreference { get; set; } = "system";

    public TrayMenuPalette Palette => _palette;

    public ModernTrayMenu()
    {
        ShowImageMargin = false;
        ShowCheckMargin = false;
        DropShadowEnabled = true;
        AutoClose = true;
        Padding = new Padding(0, 6, 0, 6);
        _palette = CreatePalette(TrayNativeMethods.IsWindowsDarkTheme());
        Renderer = new ModernTrayMenuRenderer(this);
        ApplyTheme();
    }

    public ToolStripMenuItem AddAction(string text, TrayGlyph glyph, Action onClick, bool isPrimary = false, bool isDestructive = false)
    {
        var item = new ToolStripMenuItem(text)
        {
            Tag = new TrayItemMeta(glyph, isPrimary, isDestructive),
            AutoSize = false,
            Size = new Size(LogicalToDeviceUnits(256), LogicalToDeviceUnits(34)),
            Padding = new Padding(0)
        };
        item.Click += (_, _) => onClick();
        Items.Add(item);
        return item;
    }

    public void AddSeparator()
    {
        Items.Add(new ToolStripSeparator { AutoSize = false, Size = new Size(LogicalToDeviceUnits(256), LogicalToDeviceUnits(11)) });
    }

    public void SetRemoteActive(bool active)
    {
        _remoteActive = active;
        Invalidate();
    }

    public bool RemoteActive => _remoteActive;

    public void ApplyTheme(bool? forceDark = null)
    {
        var isDark = forceDark ?? ThemePreference switch
        {
            "dark" => true,
            "light" => false,
            _ => TrayNativeMethods.IsWindowsDarkTheme()
        };
        _palette = CreatePalette(isDark);
        BackColor = _palette.Surface;
        ForeColor = _palette.Text;

        var fontFamily = HasFont("Segoe UI Variable Text") ? "Segoe UI Variable Text" : "Segoe UI";
        Font = new Font(fontFamily, 9.5F, FontStyle.Regular);
        var primaryFont = new Font(fontFamily, 9.5F, FontStyle.Bold);
        var itemWidth = LogicalToDeviceUnits(310);
        foreach (ToolStripItem item in Items)
        {
            if (item is ToolStripSeparator)
                continue;
            var meta = item.Tag as TrayItemMeta;
            var f = meta is { IsPrimary: true } ? primaryFont : Font;
            var measured = TextRenderer.MeasureText(item.Text ?? "", f).Width + LogicalToDeviceUnits(96);
            if (measured > itemWidth)
                itemWidth = measured;
        }
        MinimumSize = new Size(itemWidth, 0);
        var itemHeight = LogicalToDeviceUnits(36);
        var sepHeight = LogicalToDeviceUnits(11);

        foreach (ToolStripItem item in Items)
        {
            if (item is ToolStripSeparator)
            {
                item.Size = new Size(itemWidth, sepHeight);
                continue;
            }
            item.Size = new Size(itemWidth, itemHeight);
            var meta = item.Tag as TrayItemMeta;
            item.Font = meta is { IsPrimary: true } ? primaryFont : Font;
            item.ForeColor = meta is { IsDestructive: true } ? _palette.DestructiveText : _palette.Text;
        }

        if (IsHandleCreated)
            TrayNativeMethods.ApplyWindows11Frame(Handle, isDark);
        Invalidate();
    }

    protected override void OnHandleCreated(EventArgs e)
    {
        base.OnHandleCreated(e);
        TrayNativeMethods.ApplyWindows11Frame(Handle, _palette.IsDark);
    }

    public void ShowAtCursor()
    {
        ApplyTheme();
        PerformLayout();
        var cursor = Cursor.Position;
        var workingArea = Screen.FromPoint(cursor).WorkingArea;
        var location = ComputeClampedLocation(cursor, GetPreferredSize(Size.Empty), workingArea);
        Show(location);
        TrayNativeMethods.SetForegroundWindow(Handle);
    }

    public static Point ComputeClampedLocation(Point anchor, Size menuSize, Rectangle workingArea)
    {
        const int margin = 8;
        var x = anchor.X;
        var y = anchor.Y - menuSize.Height;

        if (y < workingArea.Top + margin)
            y = anchor.Y;
        if (x + menuSize.Width > workingArea.Right - margin)
            x = workingArea.Right - menuSize.Width - margin;
        if (x < workingArea.Left + margin)
            x = workingArea.Left + margin;
        if (y + menuSize.Height > workingArea.Bottom - margin)
            y = workingArea.Bottom - menuSize.Height - margin;
        if (y < workingArea.Top + margin)
            y = workingArea.Top + margin;

        return new Point(x, y);
    }

    private static bool HasFont(string name)
    {
        using var family = new FontFamily(name);
        return string.Equals(family.Name, name, StringComparison.OrdinalIgnoreCase);
    }

    private static TrayMenuPalette CreatePalette(bool isDark)
    {
        return isDark
            ? new TrayMenuPalette(
                IsDark: true,
                Surface: Color.FromArgb(30, 36, 43),
                Border: Color.FromArgb(52, 63, 75),
                Text: Color.FromArgb(238, 243, 248),
                MutedText: Color.FromArgb(143, 160, 178),
                HoverFill: Color.FromArgb(44, 55, 68),
                Separator: Color.FromArgb(50, 60, 72),
                Accent: Color.FromArgb(56, 189, 129),
                DestructiveText: Color.FromArgb(255, 168, 176),
                DestructiveHoverFill: Color.FromArgb(66, 36, 43))
            : new TrayMenuPalette(
                IsDark: false,
                Surface: Color.FromArgb(252, 253, 255),
                Border: Color.FromArgb(212, 222, 232),
                Text: Color.FromArgb(28, 40, 54),
                MutedText: Color.FromArgb(92, 111, 130),
                HoverFill: Color.FromArgb(235, 242, 249),
                Separator: Color.FromArgb(222, 230, 238),
                Accent: Color.FromArgb(22, 128, 88),
                DestructiveText: Color.FromArgb(180, 35, 54),
                DestructiveHoverFill: Color.FromArgb(252, 234, 237));
    }

    public static int RunSelfVerification(string? previewDir)
    {
        var results = new List<string>();
        try
        {
            // 1. Clamping tests: bottom/top/left/right taskbar & multi-monitor negative coordinates
            var size = new Size(256, 240);
            var primary = new Rectangle(0, 0, 1920, 1032);
            var pBottom = ComputeClampedLocation(new Point(1860, 1030), size, primary);
            if (!primary.Contains(new Rectangle(pBottom, size))) throw new InvalidOperationException("Bottom taskbar clamp failed");

            var topTaskbar = new Rectangle(0, 48, 1920, 1032);
            var pTop = ComputeClampedLocation(new Point(1860, 50), size, topTaskbar);
            if (!topTaskbar.Contains(new Rectangle(pTop, size))) throw new InvalidOperationException("Top taskbar clamp failed");

            var leftMonitor = new Rectangle(-1920, 0, 1920, 1040);
            var pMulti = ComputeClampedLocation(new Point(-10, 1035), size, leftMonitor);
            if (!leftMonitor.Contains(new Rectangle(pMulti, size))) throw new InvalidOperationException("Multi-monitor clamp failed");
            results.Add("CLAMPING_CHECKS=PASS");

            using var menu = new ModernTrayMenu();
            var clickCount = 0;
            var openItem = menu.AddAction("Abrir AutoPack", TrayGlyph.Launch, () => clickCount++, isPrimary: true);
            menu.AddAction("Reiniciar servicio", TrayGlyph.Restart, () => { });
            menu.AddSeparator();
            var remoteItem = menu.AddAction("Acceso remoto (celular)…", TrayGlyph.Remote, () => { });
            var stopRemote = menu.AddAction("Detener acceso remoto", TrayGlyph.Disconnect, () => { });
            stopRemote.Visible = false;
            menu.AddSeparator();
            menu.AddAction("Abrir carpeta de datos", TrayGlyph.Folder, () => { });
            menu.AddAction("Ver registro", TrayGlyph.Log, () => { });
            menu.AddSeparator();
            menu.AddAction("Detener AutoPack y salir", TrayGlyph.Exit, () => { }, isDestructive: true);

            // 2. Render both Dark & Light theme previews if requested
            if (!string.IsNullOrWhiteSpace(previewDir))
            {
                Directory.CreateDirectory(previewDir);
                foreach (var (isDark, fileName) in new[] { (true, "tray-menu-dark.png"), (false, "tray-menu-light.png") })
                {
                    menu.ApplyTheme(isDark);
                    menu.SetRemoteActive(isDark);
                    remoteItem.Text = isDark ? "Ver enlace remoto / PIN…" : "Acceso remoto (celular)…";
                    stopRemote.Visible = isDark;
                    menu.Show(new Point(200, 200));
                    Application.DoEvents();
                    using var bmp = new Bitmap(menu.Width, menu.Height);
                    menu.DrawToBitmap(bmp, new Rectangle(Point.Empty, menu.Size));
                    bmp.Save(Path.Combine(previewDir, fileName), System.Drawing.Imaging.ImageFormat.Png);
                    menu.Close();
                    Application.DoEvents();
                }
                remoteItem.Text = "Acceso remoto (celular)…";
                stopRemote.Visible = false;
                menu.SetRemoteActive(false);
                results.Add("THEME_PREVIEWS=SAVED");
            }

            // 3. 35 consecutive rapid open/close cycles (alternating theme, Escape, item click, toggle)
            for (var i = 0; i < 35; i++)
            {
                menu.ApplyTheme(i % 2 == 0);
                menu.Show(new Point(120 + (i % 5) * 10, 120 + (i % 5) * 10));
                Application.DoEvents();
                if (!menu.Visible)
                    throw new InvalidOperationException($"Menu failed to open on cycle {i + 1}");
                if (i % 3 == 0)
                    openItem.PerformClick();
                else
                    menu.Close(ToolStripDropDownCloseReason.Keyboard);
                Application.DoEvents();
                if (menu.Visible)
                    throw new InvalidOperationException($"Menu failed to close on cycle {i + 1}");
            }
            results.Add($"OPEN_CLOSE_CYCLES=35_PASS; ITEM_CLICKS={clickCount}");
            Console.WriteLine(string.Join(Environment.NewLine, results));
            return 0;
        }
        catch (Exception ex)
        {
            Console.Error.WriteLine("TRAY_MENU_VERIFY_ERROR=" + ex);
            return 1;
        }
    }
}

internal sealed class ModernTrayMenuRenderer : ToolStripRenderer
{
    private readonly ModernTrayMenu _menu;

    public ModernTrayMenuRenderer(ModernTrayMenu menu) => _menu = menu;

    protected override void OnRenderToolStripBackground(ToolStripRenderEventArgs e)
    {
        using var brush = new SolidBrush(_menu.Palette.Surface);
        e.Graphics.FillRectangle(brush, e.AffectedBounds);
    }

    protected override void OnRenderToolStripBorder(ToolStripRenderEventArgs e)
    {
        using var pen = new Pen(_menu.Palette.Border, 1f);
        var rect = new Rectangle(0, 0, e.AffectedBounds.Width - 1, e.AffectedBounds.Height - 1);
        e.Graphics.DrawRectangle(pen, rect);
    }

    protected override void OnRenderMenuItemBackground(ToolStripItemRenderEventArgs e)
    {
        if (!e.Item.Selected || !e.Item.Enabled)
            return;
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var meta = e.Item.Tag as TrayItemMeta;
        var fill = meta is { IsDestructive: true } ? _menu.Palette.DestructiveHoverFill : _menu.Palette.HoverFill;
        var rect = new Rectangle(6, 2, e.Item.Width - 12, e.Item.Height - 4);
        using var path = RoundedRect(rect, 6);
        using var brush = new SolidBrush(fill);
        g.FillPath(brush, path);
    }

    protected override void OnRenderItemText(ToolStripItemTextRenderEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        var meta = e.Item.Tag as TrayItemMeta;
        var iconSize = _menu.LogicalToDeviceUnits(15);
        var iconX = _menu.LogicalToDeviceUnits(16);
        var iconY = (e.Item.Height - iconSize) / 2;
        var textColor = !e.Item.Enabled
            ? _menu.Palette.MutedText
            : meta is { IsDestructive: true } ? _menu.Palette.DestructiveText : _menu.Palette.Text;

        if (meta is not null)
            DrawGlyph(g, meta.Glyph, new Rectangle(iconX, iconY, iconSize, iconSize), textColor);

        var textX = iconX + iconSize + _menu.LogicalToDeviceUnits(12);
        var textRect = new Rectangle(textX, 0, e.Item.Width - textX - _menu.LogicalToDeviceUnits(14), e.Item.Height);
        TextRenderer.DrawText(g, e.Text, e.TextFont, textRect, textColor,
            TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);

        if (meta is { Glyph: TrayGlyph.Remote } && _menu.RemoteActive)
        {
            var dotSize = _menu.LogicalToDeviceUnits(7);
            var dotX = e.Item.Width - _menu.LogicalToDeviceUnits(20);
            var dotY = (e.Item.Height - dotSize) / 2;
            using var dotBrush = new SolidBrush(_menu.Palette.Accent);
            g.FillEllipse(dotBrush, dotX, dotY, dotSize, dotSize);
        }
    }

    protected override void OnRenderSeparator(ToolStripSeparatorRenderEventArgs e)
    {
        var y = e.Item.Height / 2;
        using var pen = new Pen(_menu.Palette.Separator, 1f);
        e.Graphics.DrawLine(pen, 12, y, e.Item.Width - 12, y);
    }

    private static void DrawGlyph(Graphics g, TrayGlyph glyph, Rectangle r, Color color)
    {
        using var pen = new Pen(color, Math.Max(1.4f, r.Width / 10f))
        {
            StartCap = LineCap.Round,
            EndCap = LineCap.Round,
            LineJoin = LineJoin.Round
        };
        var l = r.Left + 1;
        var t = r.Top + 1;
        var w = r.Width - 2;
        var h = r.Height - 2;
        switch (glyph)
        {
            case TrayGlyph.Launch:
                g.DrawRectangle(pen, l, t + h / 4, w * 3 / 4, h * 3 / 4);
                g.DrawLine(pen, l + w / 2, t + h / 2, l + w, t);
                g.DrawLine(pen, l + w * 2 / 3, t, l + w, t);
                g.DrawLine(pen, l + w, t, l + w, t + h / 3);
                break;
            case TrayGlyph.Restart:
                g.DrawArc(pen, l, t, w, h, 35, 290);
                g.DrawLine(pen, l + w - 1, t + 1, l + w - 1, t + h / 3 + 1);
                g.DrawLine(pen, l + w - 1, t + h / 3 + 1, l + w * 2 / 3, t + h / 3 + 1);
                break;
            case TrayGlyph.Remote:
                g.DrawEllipse(pen, l, t, w, h);
                g.DrawLine(pen, l, t + h / 2, l + w, t + h / 2);
                g.DrawEllipse(pen, l + w / 4, t, w / 2, h);
                break;
            case TrayGlyph.Disconnect:
                g.DrawEllipse(pen, l, t, w, h);
                g.DrawLine(pen, l + 2, t + 2, l + w - 2, t + h - 2);
                break;
            case TrayGlyph.Settings:
                g.DrawEllipse(pen, l + w / 4, t + h / 4, w / 2, h / 2);
                g.DrawEllipse(pen, l + 1, t + 1, w - 2, h - 2);
                break;
            case TrayGlyph.Folder:
                g.DrawPolygon(pen, new[]
                {
                    new Point(l, t + 2), new Point(l + w * 2 / 5, t + 2), new Point(l + w / 2, t + h / 4),
                    new Point(l + w, t + h / 4), new Point(l + w, t + h), new Point(l, t + h)
                });
                break;
            case TrayGlyph.Log:
                g.DrawRectangle(pen, l + 1, t, w - 2, h);
                g.DrawLine(pen, l + 4, t + h / 3, l + w - 4, t + h / 3);
                g.DrawLine(pen, l + 4, t + h * 2 / 3, l + w - 5, t + h * 2 / 3);
                break;
            case TrayGlyph.Exit:
                g.DrawArc(pen, l, t + 1, w, h - 1, -55, 290);
                g.DrawLine(pen, l + w / 2, t, l + w / 2, t + h / 2);
                break;
        }
    }

    private static GraphicsPath RoundedRect(Rectangle rect, int radius)
    {
        var d = radius * 2;
        var path = new GraphicsPath();
        path.AddArc(rect.Left, rect.Top, d, d, 180, 90);
        path.AddArc(rect.Right - d, rect.Top, d, d, 270, 90);
        path.AddArc(rect.Right - d, rect.Bottom - d, d, d, 0, 90);
        path.AddArc(rect.Left, rect.Bottom - d, d, d, 90, 90);
        path.CloseFigure();
        return path;
    }
}
