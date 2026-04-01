from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent
WEB_DIR = PROJECT_ROOT / "web"
REQUIREMENTS_FILE = PROJECT_ROOT / "requirements.txt"


def npm_command() -> str:
    return "npm.cmd" if sys.platform.startswith("win") else "npm"


def ensure_command_exists(command: str) -> None:
    if shutil.which(command) is None:
        raise SystemExit(f"Required command not found: {command}")


def run_command(command: list[str], *, cwd: Path, name: str) -> None:
    print(f"==> {name}")
    completed = subprocess.run(command, cwd=cwd)
    if completed.returncode != 0:
        raise SystemExit(completed.returncode)


def install() -> None:
    if not REQUIREMENTS_FILE.is_file():
        raise SystemExit(f"Missing requirements file: {REQUIREMENTS_FILE}")
    if not WEB_DIR.is_dir():
        raise SystemExit(f"Missing web directory: {WEB_DIR}")

    npm = npm_command()
    ensure_command_exists(npm)

    run_command(
        [sys.executable, "-m", "pip", "install", "--upgrade", "pip"],
        cwd=PROJECT_ROOT,
        name="Upgrade pip",
    )
    run_command(
        [sys.executable, "-m", "pip", "install", "-r", str(REQUIREMENTS_FILE)],
        cwd=PROJECT_ROOT,
        name="Install Python dependencies",
    )
    run_command([npm, "install"], cwd=WEB_DIR, name="Install WebUI dependencies")
    run_command(
        [sys.executable, "-m", "playwright", "install", "chromium"],
        cwd=PROJECT_ROOT,
        name="Install Playwright Chromium",
    )


def run() -> None:
    run_command([sys.executable, str(PROJECT_ROOT / "start.py")], cwd=PROJECT_ROOT, name="Launch Iguana")


def test() -> None:
    run_command([sys.executable, str(PROJECT_ROOT / "regression_suite.py")], cwd=PROJECT_ROOT, name="Run regression suite")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Iguana developer workflow helper.")
    parser.add_argument(
        "command",
        choices=("install", "run", "test"),
        help="install dependencies, launch Iguana, or run the regression suite",
    )
    return parser


def main() -> None:
    args = build_parser().parse_args()
    if args.command == "install":
        install()
        return
    if args.command == "run":
        run()
        return
    test()


if __name__ == "__main__":
    main()