import hashlib
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from difflib import unified_diff


def load_pending_file_edit_state(*, ensure_runtime_root_fn, pending_file_edit_store, pending_file_edit_version, max_pending_file_edits):
    ensure_runtime_root_fn()
    if not pending_file_edit_store.is_file():
        return {"version": pending_file_edit_version, "edits": []}

    try:
        stored_state = json.loads(pending_file_edit_store.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": pending_file_edit_version, "edits": []}

    if not isinstance(stored_state, dict):
        return {"version": pending_file_edit_version, "edits": []}

    raw_edits = stored_state.get("edits", [])
    if not isinstance(raw_edits, list):
        raw_edits = []

    normalized_edits = []
    for edit in raw_edits:
        if not isinstance(edit, dict):
            continue

        preview_id = str(edit.get("preview_id") or "").strip()
        path_value = str(edit.get("path") or "").strip()
        if not preview_id or not path_value:
            continue

        normalized_edits.append(
            {
                "preview_id": preview_id,
                "session_id": str(edit.get("session_id") or "terminal").strip() or "terminal",
                "path": path_value,
                "content": edit.get("content", "") if isinstance(edit.get("content", ""), str) else "",
                "created_at": str(edit.get("created_at") or "").strip(),
                "exists_before": bool(edit.get("exists_before", False)),
                "changed_line_count": int(edit.get("changed_line_count", 0) or 0),
                "diff": str(edit.get("diff") or ""),
                "action_type": str(edit.get("action_type") or "file_edit").strip() or "file_edit",
                "validation": edit.get("validation", []),
            }
        )

    return {"version": pending_file_edit_version, "edits": normalized_edits[-max_pending_file_edits:]}


def save_pending_file_edit_state(state, *, ensure_runtime_root_fn, pending_file_edit_store):
    ensure_runtime_root_fn()
    pending_file_edit_store.write_text(
        json.dumps(state, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def build_file_diff_preview(path_value, old_text, new_text, exists_before):
    from_label = f"a/{path_value}" if exists_before else "/dev/null"
    to_label = f"b/{path_value}"
    diff_lines = list(
        unified_diff(
            old_text.splitlines(),
            new_text.splitlines(),
            fromfile=from_label,
            tofile=to_label,
            lineterm="",
        )
    )
    if not diff_lines:
        return "", 0

    changed_line_count = sum(
        1
        for line in diff_lines
        if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))
    )
    return "\n".join(diff_lines), changed_line_count


def build_directory_diff_preview(path_value):
    diff_lines = [
        "--- /dev/null",
        f"+++ b/{path_value}/",
        "@@ -0,0 +1 @@",
        f"+[directory] {path_value}/",
    ]
    return "\n".join(diff_lines), 1


def clip_diff_preview(diff_text, *, max_diff_preview_lines, max_diff_preview_chars):
    if not diff_text:
        return "No textual changes."

    diff_lines = diff_text.splitlines()
    clipped_lines = diff_lines[:max_diff_preview_lines]
    clipped_text = "\n".join(clipped_lines)
    was_truncated = len(diff_lines) > max_diff_preview_lines
    if len(clipped_text) > max_diff_preview_chars:
        clipped_text = clipped_text[:max_diff_preview_chars].rstrip()
        was_truncated = True
    if was_truncated:
        clipped_text += "\n... [diff preview truncated]"
    return clipped_text


def select_pending_file_edit(preview_id=None, session_id=None, *, load_pending_file_edit_state_fn):
    state = load_pending_file_edit_state_fn()
    edits = state.get("edits", [])
    selected_index = None
    selected_edit = None

    if isinstance(preview_id, str) and preview_id.strip():
        normalized_preview_id = preview_id.strip()
        for index in range(len(edits) - 1, -1, -1):
            edit = edits[index]
            if edit.get("preview_id") == normalized_preview_id:
                selected_index = index
                selected_edit = edit
                break
    elif isinstance(session_id, str) and session_id.strip():
        normalized_session_id = session_id.strip()
        for index in range(len(edits) - 1, -1, -1):
            edit = edits[index]
            if edit.get("session_id") == normalized_session_id:
                selected_index = index
                selected_edit = edit
                break

    return state, selected_index, selected_edit


def build_pending_preview_id(session_id, relative_path, payload_marker):
    preview_seed = f"{session_id}:{relative_path}:{payload_marker}".encode("utf-8")
    return f"edit-{int(time.time() * 1000)}-{hashlib.sha1(preview_seed).hexdigest()[:8]}"


def validate_cmd_command(command, *, max_cmd_command_chars):
    if not isinstance(command, str) or not command.strip():
        raise ValueError("The command argument must be a non-empty string.")

    normalized_command = command.strip()
    if len(normalized_command) > max_cmd_command_chars:
        raise ValueError(f"Command is too long. Limit is {max_cmd_command_chars} characters.")

    if any(marker in normalized_command for marker in ["\n", "\r", "&&", "||", "|", ">", "<", ";", "&"]):
        raise ValueError(
            "Only one high-level CMD command can be approved at a time. Remove chaining, pipes, redirects, and command separators."
        )

    dangerous_patterns = [
        r"(?i)\b(?:del|erase)\b",
        r"(?i)\b(?:rd|rmdir)\b",
        r"(?i)\bformat\b",
        r"(?i)\bshutdown\b",
        r"(?i)\btaskkill\b",
        r"(?i)\breg\s+delete\b",
        r"(?i)\bsc\s+delete\b",
        r"(?i)\b(?:cmd|powershell)(?:\.exe)?\b",
    ]
    if any(re.search(pattern, normalized_command) for pattern in dangerous_patterns):
        raise ValueError("This CMD command is blocked because it is destructive or escapes the approved command runner.")

    return normalized_command


def build_cmd_command_preview(command, relative_path):
    diff_lines = [
        "--- pending/cmd",
        "+++ approved/cmd",
        "@@ -0,0 +1,2 @@",
        f"+[cwd] {relative_path}",
        f"+[command] {command}",
    ]
    return "\n".join(diff_lines), 2


def preview_cmd_command(
    command,
    path=".",
    execution_context=None,
    *,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    max_cmd_command_chars,
    get_execution_session_id_fn,
    load_pending_file_edit_state_fn,
    save_pending_file_edit_state_fn,
    build_pending_preview_id_fn,
    max_pending_file_edits,
    clip_diff_preview_fn,
):
    normalized_command = validate_cmd_command(command, max_cmd_command_chars=max_cmd_command_chars)
    resolved_path = resolve_workspace_path_fn(path or ".")
    if not resolved_path.exists() or not resolved_path.is_dir():
        raise ValueError(f"Path is not a directory: {format_workspace_path_fn(resolved_path)}")

    relative_path = format_workspace_path_fn(resolved_path)
    session_id = get_execution_session_id_fn(execution_context)
    state = load_pending_file_edit_state_fn()
    state["edits"] = [
        edit
        for edit in state.get("edits", [])
        if not (edit.get("session_id") == session_id and edit.get("action_type") == "cmd_command")
    ]

    diff_text, changed_line_count = build_cmd_command_preview(normalized_command, relative_path)
    preview_id = build_pending_preview_id_fn(session_id, relative_path, f"cmd:{normalized_command}")
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    state["edits"].append(
        {
            "preview_id": preview_id,
            "session_id": session_id,
            "path": relative_path,
            "content": normalized_command,
            "created_at": created_at,
            "exists_before": False,
            "changed_line_count": changed_line_count,
            "diff": diff_text,
            "action_type": "cmd_command",
            "validation": [],
        }
    )
    state["edits"] = state["edits"][-max_pending_file_edits:]
    save_pending_file_edit_state_fn(state)

    return "\n".join(
        [
            f"Pending edit preview: {preview_id}",
            f"Session: {session_id}",
            f"Path: {relative_path}",
            "Action: run cmd command",
            f"Changed lines: {changed_line_count}",
            "Approval required: ask to apply this preview before any command is executed.",
            f"Command: {normalized_command}",
            "Diff:",
            clip_diff_preview_fn(diff_text),
        ]
    )


def execute_pending_cmd_command(
    command,
    *,
    cwd,
    max_execution_seconds,
    trim_execution_output_fn,
):
    if os.name != "nt":
        return "CMD command execution is only available on Windows hosts."

    try:
        completed_process = subprocess.run(
            ["cmd.exe", "/d", "/c", command],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=max_execution_seconds,
        )
        combined_output = (completed_process.stdout or "").strip()
        stderr_output = (completed_process.stderr or "").strip()
        if stderr_output:
            combined_output = (combined_output + "\n" + stderr_output).strip() if combined_output else stderr_output
        normalized_output = trim_execution_output_fn(combined_output or "No command output was captured.")
        return "\n".join(
            [
                f"Exit code: {completed_process.returncode}",
                "Output:",
                normalized_output,
            ]
        )
    except subprocess.TimeoutExpired as error:
        partial_output = ((error.stdout or "") + "\n" + (error.stderr or "")).strip()
        normalized_output = trim_execution_output_fn(partial_output or "The approved command timed out before producing output.")
        return "\n".join(
            [
                f"Exit code: timeout after {max_execution_seconds} seconds",
                "Output:",
                normalized_output,
            ]
        )


def preview_file_edit(
    path,
    content,
    execution_context=None,
    *,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    max_write_chars,
    get_execution_session_id_fn,
    load_pending_file_edit_state_fn,
    save_pending_file_edit_state_fn,
    build_file_diff_preview_fn,
    validate_workspace_preview_fn,
    build_pending_preview_id_fn,
    max_pending_file_edits,
    format_validation_results_fn,
    clip_diff_preview_fn,
):
    resolved_path = resolve_workspace_path_fn(path)
    if resolved_path.exists() and not resolved_path.is_file():
        raise ValueError(f"Path is not a file: {format_workspace_path_fn(resolved_path)}")
    if not isinstance(content, str):
        raise ValueError("The content argument must be a string.")
    if len(content) > max_write_chars:
        raise ValueError(f"Content is too large. Limit is {max_write_chars} characters.")

    relative_path = format_workspace_path_fn(resolved_path)
    exists_before = resolved_path.is_file()
    old_text = resolved_path.read_text(encoding="utf-8", errors="replace") if exists_before else ""
    diff_text, changed_line_count = build_file_diff_preview_fn(relative_path, old_text, content, exists_before)
    session_id = get_execution_session_id_fn(execution_context)
    state = load_pending_file_edit_state_fn()
    state["edits"] = [
        edit
        for edit in state.get("edits", [])
        if not (edit.get("session_id") == session_id and edit.get("path") == relative_path)
    ]

    if not diff_text:
        save_pending_file_edit_state_fn(state)
        return (
            f"Pending edit preview for {relative_path}: no changes were detected. "
            "The proposed content already matches the current file."
        )

    validation_results = validate_workspace_preview_fn(relative_path, content)

    preview_id = build_pending_preview_id_fn(session_id, relative_path, content)
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    state["edits"].append(
        {
            "preview_id": preview_id,
            "session_id": session_id,
            "path": relative_path,
            "content": content,
            "created_at": created_at,
            "exists_before": exists_before,
            "changed_line_count": changed_line_count,
            "diff": diff_text,
            "action_type": "file_edit",
            "validation": validation_results,
        }
    )
    state["edits"] = state["edits"][-max_pending_file_edits:]
    save_pending_file_edit_state_fn(state)

    action_name = "update" if exists_before else "create"
    return "\n".join(
        [
            f"Pending edit preview: {preview_id}",
            f"Session: {session_id}",
            f"Path: {relative_path}",
            f"Action: {action_name}",
            f"Changed lines: {changed_line_count}",
            "Approval required: ask to apply this preview before any file is changed.",
            *format_validation_results_fn(validation_results),
            "Diff:",
            clip_diff_preview_fn(diff_text),
        ]
    )


def preview_directory_create(
    path,
    execution_context=None,
    *,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    get_execution_session_id_fn,
    load_pending_file_edit_state_fn,
    save_pending_file_edit_state_fn,
    build_directory_diff_preview_fn,
    build_pending_preview_id_fn,
    max_pending_file_edits,
    format_validation_results_fn,
    clip_diff_preview_fn,
):
    resolved_path = resolve_workspace_path_fn(path)
    if resolved_path.exists() and not resolved_path.is_dir():
        raise ValueError(f"Path is not a directory: {format_workspace_path_fn(resolved_path)}")

    relative_path = format_workspace_path_fn(resolved_path)
    session_id = get_execution_session_id_fn(execution_context)
    state = load_pending_file_edit_state_fn()
    state["edits"] = [
        edit
        for edit in state.get("edits", [])
        if not (edit.get("session_id") == session_id and edit.get("path") == relative_path)
    ]

    if resolved_path.is_dir():
        save_pending_file_edit_state_fn(state)
        return f"Pending edit preview for {relative_path}: no changes were detected. The directory already exists."

    diff_text, changed_line_count = build_directory_diff_preview_fn(relative_path)
    preview_id = build_pending_preview_id_fn(session_id, relative_path, "directory_create")
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    state["edits"].append(
        {
            "preview_id": preview_id,
            "session_id": session_id,
            "path": relative_path,
            "content": "",
            "created_at": created_at,
            "exists_before": False,
            "changed_line_count": changed_line_count,
            "diff": diff_text,
            "action_type": "directory_create",
        }
    )
    state["edits"] = state["edits"][-max_pending_file_edits:]
    save_pending_file_edit_state_fn(state)

    return "\n".join(
        [
            f"Pending edit preview: {preview_id}",
            f"Session: {session_id}",
            f"Path: {relative_path}",
            "Action: create directory",
            f"Changed lines: {changed_line_count}",
            "Approval required: ask to apply this preview before any file system change is made.",
            *format_validation_results_fn([
                ("compile", True, "Skipped: directory creation does not require compilation."),
                ("lint", True, "Skipped: directory creation does not require linting."),
                ("tests", True, "Skipped: directory creation does not run tests by itself."),
            ]),
            "Diff:",
            clip_diff_preview_fn(diff_text),
        ]
    )


def apply_pending_file_edit(
    preview_id=None,
    execution_context=None,
    *,
    get_execution_session_id_fn,
    select_pending_file_edit_fn,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    save_pending_file_edit_state_fn,
    execute_pending_cmd_command_fn,
):
    session_id = get_execution_session_id_fn(execution_context)
    state, selected_index, selected_edit = select_pending_file_edit_fn(preview_id=preview_id, session_id=session_id)
    if selected_edit is None:
        raise ValueError("No pending file edit was found to apply.")

    resolved_path = resolve_workspace_path_fn(selected_edit.get("path"))
    action_type = selected_edit.get("action_type", "file_edit")
    state["edits"].pop(selected_index)
    save_pending_file_edit_state_fn(state)

    if action_type == "directory_create":
        resolved_path.mkdir(parents=True, exist_ok=True)
        result_message = (
            f"Applied pending preview {selected_edit.get('preview_id')} to create directory "
            f"{format_workspace_path_fn(resolved_path)}/."
        )
    elif action_type == "cmd_command":
        command_result = execute_pending_cmd_command_fn(selected_edit.get("content", ""), cwd=resolved_path)
        result_message = "\n".join(
            [
                f"Executed approved command preview {selected_edit.get('preview_id')} in {format_workspace_path_fn(resolved_path)}.",
                f"Command: {selected_edit.get('content', '')}",
                command_result,
            ]
        )
    else:
        resolved_path.parent.mkdir(parents=True, exist_ok=True)
        resolved_path.write_text(selected_edit.get("content", ""), encoding="utf-8")
        result_message = (
            f"Applied pending edit {selected_edit.get('preview_id')} to {format_workspace_path_fn(resolved_path)} "
            f"({selected_edit.get('changed_line_count', 0)} changed lines)."
        )

    return result_message


def discard_pending_file_edit(
    preview_id=None,
    execution_context=None,
    *,
    get_execution_session_id_fn,
    select_pending_file_edit_fn,
    save_pending_file_edit_state_fn,
):
    session_id = get_execution_session_id_fn(execution_context)
    state, selected_index, selected_edit = select_pending_file_edit_fn(preview_id=preview_id, session_id=session_id)
    if selected_edit is None:
        raise ValueError("No pending file edit was found to discard.")

    state["edits"].pop(selected_index)
    save_pending_file_edit_state_fn(state)
    return f"Discarded pending preview {selected_edit.get('preview_id')} for {selected_edit.get('path')}"