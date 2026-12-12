from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 5:
        print("Usage: install_dependencies.py APP_ROOT WHEELHOUSE LOG SUMMARY", file=sys.stderr)
        return 2

    app_root, wheelhouse, log_path, summary_path = map(Path, sys.argv[1:])
    requirements = app_root / "requirements-core.txt"
    if not requirements.is_file():
        print(f"Requirements file not found: {requirements}", file=sys.stderr)
        return 2
    if not wheelhouse.is_dir():
        print(f"Wheelhouse not found: {wheelhouse}", file=sys.stderr)
        return 2

    command = [
        sys.executable,
        "-m",
        "pip",
        "install",
        "--disable-pip-version-check",
        "--no-index",
        "--find-links",
        str(wheelhouse),
        "-r",
        str(requirements),
    ]

    try:
        with log_path.open("w", encoding="utf-8", errors="replace") as output:
            result = subprocess.run(
                command,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                text=True,
            )
    except OSError as exc:
        summary_path.write_text(f"Could not start pip: {exc}\n", encoding="utf-8")
        return 2

    if result.returncode == 0:
        summary_path.write_text("Offline dependency installation succeeded.\n", encoding="utf-8")
        return 0

    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        lines = [f"Could not read pip log: {exc}"]
    summary = [
        f"pip exited with code {result.returncode}.",
        *lines[-80:],
    ]
    summary_path.write_text("\n".join(summary) + "\n", encoding="utf-8")
    print("\n".join(summary), file=sys.stderr)
    return result.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
