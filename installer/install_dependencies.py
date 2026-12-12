from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def write_summary(path: Path, message: str) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(message.rstrip() + "\n", encoding="utf-8", errors="replace")
    except OSError as exc:
        print(f"Could not write dependency diagnostic: {exc}", file=sys.stderr)
    print(message, file=sys.stderr)


def main() -> int:
    temp_dir = Path(os.environ.get("TEMP", Path.cwd()))
    if len(sys.argv) != 5:
        write_summary(
            temp_dir / "AutoPack-Pip-Failure.txt",
            f"HELPER_ARGUMENT_ERROR: expected 4 arguments after script, received {len(sys.argv) - 1}.",
        )
        return 2

    app_root, wheelhouse, log_path, summary_path = map(Path, sys.argv[1:])
    requirements = app_root / "requirements-core.txt"

    # Always create a starting marker before checking any input paths.
    write_summary(
        summary_path,
        "\n".join(
            [
                "HELPER_STARTED",
                f"PYTHON={sys.executable}",
                f"APP_ROOT={app_root}",
                f"REQUIREMENTS_EXISTS={requirements.is_file()}",
                f"WHEELHOUSE_EXISTS={wheelhouse.is_dir()}",
                f"WHEEL_COUNT={len(list(wheelhouse.glob('*.whl')))}" if wheelhouse.is_dir() else "WHEEL_COUNT=0",
            ]
        ),
    )

    if not requirements.is_file():
        write_summary(summary_path, f"REQUIREMENTS_MISSING: {requirements}")
        return 2
    if not wheelhouse.is_dir():
        write_summary(summary_path, f"WHEELHOUSE_MISSING: {wheelhouse}")
        return 2
    wheels = sorted(wheelhouse.glob("*.whl"))
    if not wheels:
        write_summary(summary_path, f"WHEELHOUSE_EMPTY: {wheelhouse}")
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
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with log_path.open("w", encoding="utf-8", errors="replace") as output:
            result = subprocess.run(
                command,
                stdout=output,
                stderr=subprocess.STDOUT,
                check=False,
                text=True,
            )
    except OSError as exc:
        write_summary(summary_path, f"PIP_START_ERROR: {exc}")
        return 2

    if result.returncode == 0:
        write_summary(summary_path, "OFFLINE_INSTALL_SUCCEEDED")
        return 0

    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        lines = [f"Could not read pip log: {exc}"]
    summary = [
        f"PIP_EXIT_CODE={result.returncode}",
        *lines[-80:],
    ]
    write_summary(summary_path, "\n".join(summary))
    return result.returncode or 1


if __name__ == "__main__":
    raise SystemExit(main())
