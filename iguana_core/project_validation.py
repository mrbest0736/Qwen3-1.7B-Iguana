import json
import os
from pathlib import Path
import py_compile
import shutil
import subprocess


def _truncate_output(text, *, max_validation_output_chars):
    cleaned_text = str(text or "").strip()
    if len(cleaned_text) <= max_validation_output_chars:
        return cleaned_text
    return cleaned_text[:max_validation_output_chars].rstrip() + "\n... [truncated]"


def _run_command(command, *, cwd, timeout_seconds, max_validation_output_chars):
    try:
        completed = subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
        )
    except FileNotFoundError as error:
        return {
            "status": "skipped",
            "exit_code": None,
            "output": f"Command not available: {command[0]}",
            "error": str(error),
        }
    except subprocess.TimeoutExpired as error:
        output_text = (error.stdout or "") + "\n" + (error.stderr or "")
        return {
            "status": "failed",
            "exit_code": None,
            "output": _truncate_output(output_text, max_validation_output_chars=max_validation_output_chars),
            "error": f"Validation command timed out after {timeout_seconds} seconds.",
        }

    combined_output = "\n".join(part for part in [completed.stdout.strip(), completed.stderr.strip()] if part)
    return {
        "status": "passed" if completed.returncode == 0 else "failed",
        "exit_code": completed.returncode,
        "output": _truncate_output(combined_output, max_validation_output_chars=max_validation_output_chars),
        "error": "",
    }


def _collect_python_targets(resolved_target, *, collect_search_files_fn):
    if resolved_target.is_file():
        return [resolved_target] if resolved_target.suffix == ".py" else []

    python_files = []
    for candidate_path in collect_search_files_fn(resolved_target):
        if candidate_path.suffix == ".py":
            python_files.append(candidate_path)
    return python_files


def _run_python_validation(python_targets, *, format_workspace_path_fn, max_validation_output_chars):
    if not python_targets:
        return {
            "label": "py_compile",
            "status": "skipped",
            "details": "No Python files were found for the selected target.",
        }

    failures = []
    for candidate_path in python_targets:
        try:
            py_compile.compile(os.fspath(candidate_path), doraise=True)
        except py_compile.PyCompileError as error:
            failures.append(
                f"{format_workspace_path_fn(candidate_path)}: {_truncate_output(error.msg, max_validation_output_chars=max_validation_output_chars)}"
            )

    if failures:
        return {
            "label": "py_compile",
            "status": "failed",
            "details": "\n".join(failures[:10]),
        }

    return {
        "label": "py_compile",
        "status": "passed",
        "details": f"Compiled {len(python_targets)} Python file(s) successfully.",
    }


def _load_package_json(package_root):
    package_file = package_root / "package.json"
    if not package_file.is_file():
        return None
    try:
        return json.loads(package_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _discover_package_root(resolved_target, workspace_root):
    starting_directory = resolved_target if resolved_target.is_dir() else resolved_target.parent
    for candidate_directory in [starting_directory, *starting_directory.parents]:
        if (candidate_directory / "package.json").is_file():
            return candidate_directory
        if candidate_directory == workspace_root:
            break

    web_directory = workspace_root / "web"
    if (web_directory / "package.json").is_file():
        return web_directory

    return None


def _select_package_manager(package_root, package_data):
    package_manager = str((package_data or {}).get("packageManager") or "").strip().lower()
    if package_manager.startswith("pnpm") and shutil.which("pnpm"):
        return "pnpm"
    if package_manager.startswith("yarn") and shutil.which("yarn"):
        return "yarn"
    if package_manager.startswith("npm") and shutil.which("npm"):
        return "npm"

    if (package_root / "pnpm-lock.yaml").is_file() and shutil.which("pnpm"):
        return "pnpm"
    if (package_root / "yarn.lock").is_file() and shutil.which("yarn"):
        return "yarn"
    if shutil.which("npm"):
        return "npm"
    return ""


def _select_package_script(package_data, profile):
    scripts = (package_data or {}).get("scripts", {})
    if not isinstance(scripts, dict):
        return ""

    if profile == "build":
        return "build" if "build" in scripts else ""
    if profile == "lint":
        return "lint" if "lint" in scripts else ""
    if profile == "test":
        return "test" if "test" in scripts else ""
    if profile == "frontend":
        for script_name in ("build", "lint", "test"):
            if script_name in scripts:
                return script_name
        return ""

    for script_name in ("build", "lint", "test"):
        if script_name in scripts:
            return script_name
    return ""


def run_project_validation(
    target=".",
    profile="auto",
    *,
    workspace_root,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    collect_search_files_fn,
    max_validation_output_chars,
    max_project_validation_seconds,
):
    normalized_profile = str(profile or "auto").strip().lower()
    if normalized_profile not in {"auto", "build", "lint", "test", "python", "frontend"}:
        raise ValueError("Validation profile must be one of auto, build, lint, test, python, or frontend.")

    resolved_target = resolve_workspace_path_fn(target or ".")
    if not resolved_target.exists():
        raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_target)}")

    checks = []

    if normalized_profile in {"auto", "python", "test"}:
        python_targets = _collect_python_targets(resolved_target, collect_search_files_fn=collect_search_files_fn)
        checks.append(
            _run_python_validation(
                python_targets,
                format_workspace_path_fn=format_workspace_path_fn,
                max_validation_output_chars=max_validation_output_chars,
            )
        )

    if normalized_profile in {"auto", "build", "lint", "test", "frontend"}:
        package_root = _discover_package_root(resolved_target, workspace_root)
        if package_root is not None:
            package_data = _load_package_json(package_root)
            script_name = _select_package_script(package_data, normalized_profile)
            package_manager = _select_package_manager(package_root, package_data)
            if script_name and package_manager:
                command_result = _run_command(
                    [package_manager, "run", script_name],
                    cwd=package_root,
                    timeout_seconds=max_project_validation_seconds,
                    max_validation_output_chars=max_validation_output_chars,
                )
                checks.append(
                    {
                        "label": f"{package_manager} run {script_name}",
                        "status": command_result["status"],
                        "details": command_result["output"] or command_result["error"] or "No output.",
                    }
                )
            else:
                checks.append(
                    {
                        "label": "frontend validation",
                        "status": "skipped",
                        "details": "No package script was available for the requested validation profile.",
                    }
                )

    active_checks = [check for check in checks if check["status"] != "skipped"]
    overall_status = "passed" if active_checks and all(check["status"] == "passed" for check in active_checks) else "failed"
    if not active_checks:
        overall_status = "no checks"

    output_lines = [
        f"Overall status: {overall_status}",
        f"Validation target: {format_workspace_path_fn(resolved_target)}",
        f"Profile: {normalized_profile}",
        "Checks:",
    ]
    output_lines.extend(f"- {check['label']}: {check['status']}" for check in checks)

    for check in checks:
        if check["details"]:
            output_lines.append("")
            output_lines.append(f"[{check['label']}]")
            output_lines.append(check["details"])

    return "\n".join(output_lines)