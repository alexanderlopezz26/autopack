# Changelog

All notable changes to **AutoPack** are documented in this file. Prebuilt Windows x64 portable archives are published under [GitHub Releases](https://github.com/alexanderlopezz26/autopack/releases).

## v1.0.1 — 2026-12-22

### Added
- MIT `LICENSE`, `SECURITY.md`, `.gitattributes`, and `ruff.toml` linting configuration.
- Automated tag-triggered Windows x64 portable release workflow (`.github/workflows/release.yml`).
- Build-time guard in `crear_portable_windows.ps1` rejecting internal development documents from portable payloads.
- Ruff static checks and `pytest-cov` coverage reporting in GitHub Actions CI.

### Improved
- Standardized bilingual `README.md` (Spanish) and `README.en.md` (English) with verified controller state-machine documentation, Mermaid architecture diagram, highlights, and technical scope.
- Translated `docs/portable-windows.md` to English for consistent technical documentation across `docs/`.

### Verification
- Automated CI checks: `ruff check`, `pip check`, Python bytecode compilation, HMI JS syntax checks (`node --check`), full `pytest` suite against PostgreSQL 18 on CPython 3.14.11, and Windows x64 portable self-test and smoke-test.

## v1.0.0 — 2026-12-22

### Added
- Full ES / EN internationalization across the web HMI, remote login page, and Windows `.NET 10` system-tray launcher, with persisted language and System / Light / Dark theme preferences.
- Strict Content Security Policy (CSP), opt-in mobile monitoring via Cloudflare Quick Tunnel + 6-digit PIN, and safe local PostgreSQL recovery with backoff.
- Self-contained Windows x64 portable distribution (`AutoPack-portable-x64.zip`) bundling embedded CPython 3.14.11, TensorFlow CPU, OpenCV, Pillow, `psycopg`, and the default Keras H5 box-classification model.
