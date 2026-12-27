# AutoPack Portable for Windows (x64)

## What Is Distributed

The Windows 10/11 x64 distribution is **`AutoPack-portable-x64.zip`** (plus `AutoPack-portable-x64.zip.sha256`). Extract the full ZIP to a folder—for example `D:\Apps\AutoPack-portable-x64`—and run **`AutoPack.exe`**. There is no NSIS installer, Windows service, mandatory shortcut, or installation registry entry.

Package contents:

- `AutoPack.exe`: self-contained WinForms launcher without a console window, with system-tray icon and local server supervisor.
- `runtime\`: embedded CPython 3.14.11 and pinned binary dependencies including TensorFlow CPU, OpenCV, Pillow, and `psycopg`.
- `app\`: AutoPack application code, web HMI, static assets, sample CSV recipes, bundled default vision model, and documentation.

The target machine does not require Python, Git, Node.js, .NET, NSIS, or PostgreSQL to run the local simulation. The package runs as the current user, does not request elevation on startup, and does not install or modify system services.

## First Run & Persistent Data

On first launch, a setup dialog lets you choose the language (Español / English) and where persistent data is stored. The default location is:

```text
%LOCALAPPDATA%\AutoPack\data
```

Launcher settings are saved separately in `%LOCALAPPDATA%\AutoPack\launcher.json`. Replacing the portable application folder with a newer version never overwrites models, calibrations, training images, profiles, logs, or PostgreSQL connection settings.

You can also choose a different folder (for example on a secondary drive). AutoPack manages these subdirectories inside the chosen data directory:

- `registros\`: local CSV inventory history and diagnostic SQLite databases.
- `modelos\`: box classification models and trained quality models.
- `calibracion\`: calibration categories and training datasets.
- `mqtt\`: local MQTT bench credentials.
- `postgres-connection.dpapi`: Windows DPAPI-encrypted PostgreSQL DSN for the current user.
- `logs\`: launcher and HMI server logs.

Before importing data from an older installation, close its HMI and stop its server so SQLite databases and logs are not actively written during the copy. If a previous installation path is detected, the wizard offers to copy known local data non-destructively (never moving or deleting source files and never overwriting existing destination files; each file is written to a temporary file first and moved atomically).

**Do not delete the data folder when upgrading the portable package.** Only replace the portable application folder; the launcher remembers your persistent data path and reuses it.

### Moving to Another PC or Windows Account

The portable folder can be copied to another computer. A new Windows user gets their own first-run wizard and persistent data directory. Models and datasets can be transferred by copying files.

Saved PostgreSQL connections use **DPAPI** and are bound to the Windows account that created them. They are not portable across accounts or machines: re-enter and validate the PostgreSQL connection under **Settings → PostgreSQL Connection**. If a `.dpapi` file from another account cannot be decrypted, AutoPack preserves it with a `.unreadable-<id>` suffix and frees the active filename for a new connection. Never copy passwords into plain text files or Git.

## Starting, Opening & Stopping

1. Extract the full ZIP archive. Do not run `AutoPack.exe` from inside the ZIP preview.
2. Launch `AutoPack.exe`.
3. Wait for the launcher to verify the embedded runtime and start the HMI server.
4. The HMI opens in a standalone Edge or Chrome app window (falling back to the default browser) while the server stays running in the background.
5. Closing the browser window does not stop AutoPack. Use the tray icon next to the clock to reopen the HMI, restart the server, open the data folder, or view logs.
6. To shut down cleanly, choose **Stop AutoPack and exit** from the tray menu.

The HMI server listens strictly on `127.0.0.1`. The launcher generates a random per-session token so it only terminates the server process it started.

## Dependencies & Runtime Repair

The embedded CPython runtime and all Python dependencies are bundled. Under normal operation nothing is downloaded or installed on startup.

Before opening the HMI, the launcher validates the Python version, native imports, and package consistency. If a package is missing or damaged, it offers to repair only `runtime\` inside the portable folder (requires Internet access and never modifies system Python installations).

The portable archive also bundles the official Microsoft Visual C++ x64 redistributable (Authenticode-verified at build time). Only if a required Microsoft runtime DLL is missing does the launcher ask explicit permission and trigger UAC to run the official redistributable.

## Updating or Removing

To update:

1. Choose **Stop AutoPack and exit** from the tray menu.
2. Keep the persistent data directory chosen on first run.
3. Extract the new `AutoPack-portable-x64.zip` into a new folder or replace the stopped portable folder.
4. Run the new `AutoPack.exe`. The launcher automatically reconnects to your persistent data directory.

The data directory is not deleted when updating or removing the portable application folder. To uninstall, stop AutoPack and manually delete the portable application folder.

## PostgreSQL & Optional Remote Access (Cloudflare Quick Tunnel + PIN)

PostgreSQL is strictly optional and external. AutoPack never installs, stops, upgrades, reconfigures, creates databases, or runs migrations automatically. Local recovery only starts a single unambiguously identified local PostgreSQL Windows service whose configured port matches the saved profile.

Local loopback mode (`127.0.0.1`) is always the default and remote access **never** starts automatically. To monitor from a phone while the PC runs AutoPack, open the tray menu and select **Remote access (phone)…**:

- Uses **Cloudflare Quick Tunnel** (free, no Cloudflare account, domain, or payment method required) with `--protocol http2` and automatic fallback to `--protocol quic`. If `cloudflared.exe` is not yet present, the launcher asks permission to download Cloudflare's official Authenticode-signed binary to `%LOCALAPPDATA%\AutoPack\tools\cloudflared.exe`.
- Verifies public DNS propagation via **DNS-over-HTTPS (DoH)** (`cloudflare-dns.com` / `dns.google` over HTTPS/443, avoiding UDP/53 blocks and negative Windows DNS caching) followed by a live HTTPS probe against `/remote-login`.
- Monitors the `cloudflared` child process for unexpected disconnects: if the tunnel drops, the launcher immediately notifies the local server to revoke all remote sessions and updates the tray status.
- Generates a temporary `https://<subdomain>.trycloudflare.com` URL and a random **6-digit PIN** valid only for that session.
- The server enforces exact tunnel `Host` matching, PIN login at `/remote-login` (`HttpOnly; SameSite=Lax; Secure` revocable server-side session token with 5/5-min rate limiting), HTTPS `Origin` checks on `POST` (CSRF protection), **read-only remote monitoring** (blocking live machine control `/api/iniciar`, `/api/simular`, `/api/entradas`, `/api/parar`, `/api/restablecer`, `/api/vision`, calibration, simulation/vision settings, maintenance mode, PostgreSQL management, and `/api/shutdown` with `HTTP 403`), and records all remote activity in `%LOCALAPPDATA%\AutoPack\data\logs\remote_audit.jsonl` (viewable locally via `GET /api/remote/activity`).
- Selecting **Stop remote access** or **Stop AutoPack and exit** terminates `cloudflared.exe` and immediately invalidates all remote sessions.

Never expose local PostgreSQL ports to the Internet.

## Building Locally from Source

Build machine requirements:

- Windows x64, Git, Python x64 3.10+ with `pip`, `.NET 10 SDK`, and Internet access for downloading embedded CPython and pinned wheels.

From the repository root in PowerShell 7:

```powershell
pwsh -NoProfile -ExecutionPolicy Bypass -File .\crear_portable_windows.ps1
```

Outputs:

- `artifacts\portable\AutoPack-portable-x64.zip`
- `artifacts\portable\AutoPack-portable-x64.zip.sha256`
- `artifacts\portable\build-metadata.json`

The script packages only Git-tracked source files, rejects tracked local/sensitive files and internal development documents, verifies the official CPython embeddable SHA-256, installs Windows x64 wheels for CPython 3.14.11, and publishes the self-contained `.NET 10` launcher.
