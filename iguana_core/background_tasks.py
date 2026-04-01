import json
import os
from pathlib import Path
import subprocess
import time


def _build_task_id():
    return f"task-{int(time.time())}-{os.urandom(4).hex()}"


def _load_task_records(background_task_store):
    if not background_task_store.is_file():
        return []

    try:
        payload = json.loads(background_task_store.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    task_records = payload.get("tasks", [])
    return task_records if isinstance(task_records, list) else []


def _save_task_records(background_task_store, task_records, *, max_background_tasks):
    normalized_records = [record for record in task_records if isinstance(record, dict)][:max_background_tasks]
    background_task_store.write_text(
        json.dumps({"tasks": normalized_records}, indent=2, ensure_ascii=True),
        encoding="utf-8",
    )


def _is_process_running(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False

    if os.name == "nt":
        completed = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return completed.returncode == 0 and str(pid) in completed.stdout

    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def _refresh_task_records(task_records):
    refreshed_records = []
    for record in task_records:
        updated_record = dict(record)
        if updated_record.get("status") == "running" and not _is_process_running(updated_record.get("pid")):
            updated_record["status"] = "finished"
            updated_record["finished_at"] = updated_record.get("finished_at") or time.strftime("%Y-%m-%d %H:%M:%S")
        refreshed_records.append(updated_record)
    return refreshed_records


def _select_task_record(task_records, task_id):
    if task_id:
        for record in task_records:
            if record.get("task_id") == task_id:
                return record
        raise ValueError(f"Background task not found: {task_id}")

    if not task_records:
        raise ValueError("No background tasks are available.")
    return task_records[0]


def _tail_log(log_path, *, tail_lines, max_background_log_chars):
    if not log_path.is_file():
        return "No log file is available for this task yet."

    log_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    selected_lines = log_lines[-max(1, int(tail_lines or 80)):]
    log_text = "\n".join(selected_lines).strip()
    if len(log_text) > max_background_log_chars:
        log_text = log_text[-max_background_log_chars:].lstrip()
        log_text = "... [truncated]\n" + log_text
    return log_text or "No log output has been captured yet."


def _read_log_excerpt(log_path, *, max_background_log_chars):
    if not log_path.is_file():
        return ""

    excerpt_text = _tail_log(log_path, tail_lines=1, max_background_log_chars=max_background_log_chars)
    excerpt_lines = [line.strip() for line in excerpt_text.splitlines() if line.strip()]
    if not excerpt_lines:
        return ""

    last_line = excerpt_lines[-1]
    if last_line.startswith("..."):
        return ""
    if last_line in {"No log output has been captured yet.", "No log file is available for this task yet."}:
        return ""
    return last_line


def _build_task_update_activity(record, *, log_excerpt):
    task_identifier = record.get("task_id", "unknown")
    status = record.get("status", "unknown")
    label = record.get("name") or record.get("command") or "unnamed"
    activity = f"Background task {task_identifier} [{status}] {label}"
    cwd = record.get("cwd")
    if cwd:
        activity += f" | {cwd}"
    if log_excerpt:
        activity += f" | {log_excerpt}"
    return activity


def _was_updated_recently(record, *, max_age_seconds=30):
    for field_name in ("finished_at", "created_at"):
        raw_value = record.get(field_name)
        if not isinstance(raw_value, str) or not raw_value.strip():
            continue

        try:
            event_time = time.mktime(time.strptime(raw_value.strip(), "%Y-%m-%d %H:%M:%S"))
        except ValueError:
            continue

        if time.time() - event_time <= max_age_seconds:
            return True

    return False


def _stop_process(pid):
    if not isinstance(pid, int) or pid <= 0:
        return False

    if os.name == "nt":
        completed = subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        return completed.returncode == 0

    try:
        os.kill(pid, 15)
    except OSError:
        return False
    return True


def manage_background_task(
    action,
    task_id="",
    command="",
    path=".",
    name="",
    tail_lines=80,
    *,
    background_task_store,
    background_task_log_dir,
    ensure_runtime_root_fn,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    max_background_tasks,
    max_background_log_chars,
):
    normalized_action = str(action or "").strip().lower()
    if normalized_action not in {"start", "list", "logs", "stop"}:
        raise ValueError("Background task action must be one of start, list, logs, or stop.")

    ensure_runtime_root_fn()
    background_task_log_dir.mkdir(parents=True, exist_ok=True)
    task_records = _refresh_task_records(_load_task_records(background_task_store))

    if normalized_action == "start":
        if not isinstance(command, str) or not command.strip():
            raise ValueError("The command argument must be a non-empty string when starting a background task.")

        resolved_path = resolve_workspace_path_fn(path or ".")
        if not resolved_path.exists():
            raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_path)}")
        working_directory = resolved_path if resolved_path.is_dir() else resolved_path.parent

        task_identifier = _build_task_id()
        log_path = background_task_log_dir / f"{task_identifier}.log"
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        with log_path.open("w", encoding="utf-8") as log_handle:
            popen_kwargs = {
                "cwd": os.fspath(working_directory),
                "stdout": log_handle,
                "stderr": subprocess.STDOUT,
                "stdin": subprocess.DEVNULL,
                "text": True,
                "shell": True,
                "env": env,
            }
            if os.name == "nt":
                popen_kwargs["creationflags"] = (
                    getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                    | getattr(subprocess, "CREATE_NO_WINDOW", 0)
                )
            else:
                popen_kwargs["start_new_session"] = True

            process = subprocess.Popen(command, **popen_kwargs)
            process._child_created = False

        task_record = {
            "task_id": task_identifier,
            "name": str(name or "").strip(),
            "command": command.strip(),
            "cwd": format_workspace_path_fn(working_directory),
            "pid": process.pid,
            "status": "running",
            "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "log_path": os.fspath(log_path),
        }
        task_records.insert(0, task_record)
        _save_task_records(background_task_store, task_records, max_background_tasks=max_background_tasks)
        return (
            f"Started background task {task_identifier}\n"
            f"Name: {task_record['name'] or 'unnamed'}\n"
            f"PID: {process.pid}\n"
            f"Working directory: {task_record['cwd']}\n"
            f"Command: {task_record['command']}"
        )

    if normalized_action == "list":
        _save_task_records(background_task_store, task_records, max_background_tasks=max_background_tasks)
        if not task_records:
            return "No background tasks have been started."

        output_lines = ["Background tasks:"]
        for record in task_records[:max_background_tasks]:
            output_lines.append(
                f"- {record.get('task_id', 'unknown')} [{record.get('status', 'unknown')}] "
                f"{record.get('name') or record.get('command', '')} | {record.get('cwd', '.')}"
            )
        return "\n".join(output_lines)

    selected_record = _select_task_record(task_records, task_id)
    log_path = Path(selected_record.get("log_path", "")) if selected_record.get("log_path") else None

    if normalized_action == "logs":
        _save_task_records(background_task_store, task_records, max_background_tasks=max_background_tasks)
        output_lines = [
            f"Task: {selected_record.get('task_id', 'unknown')}",
            f"Status: {selected_record.get('status', 'unknown')}",
            f"Command: {selected_record.get('command', '')}",
            "Logs:",
            _tail_log(log_path, tail_lines=tail_lines, max_background_log_chars=max_background_log_chars),
        ]
        return "\n".join(output_lines)

    stopped = False
    previous_status = selected_record.get("status", "unknown")
    if selected_record.get("status") == "running":
        stopped = _stop_process(selected_record.get("pid"))

    selected_record["status"] = "stopped" if stopped else selected_record.get("status", "unknown")
    selected_record["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _save_task_records(background_task_store, task_records, max_background_tasks=max_background_tasks)
    return (
        f"Stopped background task {selected_record.get('task_id', 'unknown')}\n"
        f"Previous status: {previous_status}\n"
        f"Command: {selected_record.get('command', '')}"
    )


def poll_background_task_updates(
    previous_snapshot=None,
    *,
    background_task_store,
    ensure_runtime_root_fn,
    max_background_tasks,
    max_background_log_chars,
):
    ensure_runtime_root_fn()
    task_records = _refresh_task_records(_load_task_records(background_task_store))
    _save_task_records(background_task_store, task_records, max_background_tasks=max_background_tasks)

    snapshot = {}
    updates = []
    previous_snapshot = previous_snapshot if isinstance(previous_snapshot, dict) else {}

    for record in task_records[:max_background_tasks]:
        task_identifier = record.get("task_id")
        if not isinstance(task_identifier, str) or not task_identifier:
            continue

        log_path_value = record.get("log_path")
        log_path = Path(log_path_value) if isinstance(log_path_value, str) and log_path_value else None
        log_excerpt = _read_log_excerpt(log_path, max_background_log_chars=max_background_log_chars) if log_path else ""
        signature = {
            "status": str(record.get("status", "unknown") or "unknown"),
            "log_excerpt": log_excerpt,
        }
        snapshot[task_identifier] = signature

        previous_signature = previous_snapshot.get(task_identifier)
        if previous_signature == signature:
            continue
        if previous_signature is None and signature["status"] != "running" and not _was_updated_recently(record):
            continue

        updates.append(
            {
                "tool_name": "manage_background_task",
                "status": "background-update",
                "arguments": {"action": "poll", "task_id": task_identifier},
                "activity": _build_task_update_activity(record, log_excerpt=log_excerpt),
                "task_id": task_identifier,
                "task_status": signature["status"],
                "log_excerpt": log_excerpt,
                "cwd": record.get("cwd", ""),
                "name": record.get("name", ""),
            }
        )

    return {"snapshot": snapshot, "updates": updates}