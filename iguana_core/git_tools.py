import shutil
import subprocess
from pathlib import Path


def _run_git_command(arguments, *, cwd, allow_failure=False):
    completed = subprocess.run(
        ["git", *arguments],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output_text = completed.stdout.strip()
    error_text = completed.stderr.strip()
    if completed.returncode != 0 and not allow_failure:
        raise ValueError(error_text or output_text or "Git command failed.")
    return completed.returncode, output_text, error_text


def _resolve_repo_root(scope_path):
    probe_directory = scope_path if scope_path.is_dir() else scope_path.parent
    _, output_text, _ = _run_git_command(["rev-parse", "--show-toplevel"], cwd=probe_directory)
    return Path(output_text).resolve()


def _clip_diff_text(diff_text, *, max_git_diff_lines):
    diff_lines = diff_text.splitlines()
    if len(diff_lines) <= max_git_diff_lines:
        return diff_text
    clipped = "\n".join(diff_lines[:max_git_diff_lines])
    return clipped + "\n... [truncated]"


def _read_branch_name(repo_root):
    _, branch_name, _ = _run_git_command(["symbolic-ref", "--short", "HEAD"], cwd=repo_root, allow_failure=True)
    if branch_name:
        return branch_name

    _, branch_name, _ = _run_git_command(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root, allow_failure=True)
    if branch_name and branch_name != "HEAD":
        return branch_name
    return "unborn"


def inspect_git_workspace(
    path=".",
    include_diff=True,
    include_history=False,
    *,
    workspace_root,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    max_git_diff_lines,
    max_git_history_entries,
):
    if shutil.which("git") is None:
        raise ValueError("Git is not available on this system.")

    resolved_scope = resolve_workspace_path_fn(path or ".")
    if not resolved_scope.exists():
        raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_scope)}")

    repo_root = _resolve_repo_root(resolved_scope)
    try:
        scope_relative_to_repo = resolved_scope.relative_to(repo_root)
    except ValueError as error:
        raise ValueError("The selected path is not inside the active Git repository.") from error

    repo_display = format_workspace_path_fn(repo_root) if repo_root != workspace_root else "."
    scope_spec = ""
    scope_display = "."
    if scope_relative_to_repo.parts:
        scope_spec = scope_relative_to_repo.as_posix()
        scope_display = format_workspace_path_fn(resolved_scope)

    branch_name = _read_branch_name(repo_root)
    _, head_commit, _ = _run_git_command(["rev-parse", "--short", "HEAD"], cwd=repo_root, allow_failure=True)

    status_arguments = ["status", "--short", "--branch", "--untracked-files=all"]
    if scope_spec:
        status_arguments.extend(["--", scope_spec])
    _, status_output, _ = _run_git_command(status_arguments, cwd=repo_root)
    status_lines = [line for line in status_output.splitlines() if line.strip()]

    output_lines = [
        f"Repository: {repo_display}",
        f"Branch: {branch_name or 'unknown'}",
        f"HEAD: {head_commit or 'unborn'}",
        f"Scope: {scope_display}",
    ]

    if status_lines:
        output_lines.append("Status:")
        output_lines.extend(f"- {line}" for line in status_lines)
    else:
        output_lines.append("Status: working tree clean for the selected scope.")

    if include_diff:
        diff_sections = []
        for diff_label, diff_arguments in (
            ("Staged diff", ["diff", "--cached", "--stat"]),
            ("Unstaged diff", ["diff", "--stat"]),
        ):
            scoped_arguments = [*diff_arguments]
            if scope_spec:
                scoped_arguments.extend(["--", scope_spec])
            _, diff_stat_output, _ = _run_git_command(scoped_arguments, cwd=repo_root, allow_failure=True)
            if diff_stat_output:
                diff_sections.append(f"{diff_label}:\n{diff_stat_output}")

        patch_arguments = ["diff", "--cached", "--unified=3"]
        if scope_spec:
            patch_arguments.extend(["--", scope_spec])
        _, staged_patch_output, _ = _run_git_command(patch_arguments, cwd=repo_root, allow_failure=True)

        patch_arguments = ["diff", "--unified=3"]
        if scope_spec:
            patch_arguments.extend(["--", scope_spec])
        _, unstaged_patch_output, _ = _run_git_command(patch_arguments, cwd=repo_root, allow_failure=True)

        patch_chunks = []
        if staged_patch_output:
            patch_chunks.append("Staged patch:\n" + _clip_diff_text(staged_patch_output, max_git_diff_lines=max_git_diff_lines))
        if unstaged_patch_output:
            patch_chunks.append("Unstaged patch:\n" + _clip_diff_text(unstaged_patch_output, max_git_diff_lines=max_git_diff_lines))

        if diff_sections or patch_chunks:
            output_lines.append("Diff summary:")
            output_lines.extend(diff_sections)
            output_lines.extend(patch_chunks)

    if include_history:
        log_arguments = ["log", "--oneline", f"-{max_git_history_entries}"]
        if scope_spec:
            log_arguments.extend(["--", scope_spec])
        _, history_output, _ = _run_git_command(log_arguments, cwd=repo_root, allow_failure=True)
        if history_output:
            output_lines.append("Recent history:")
            output_lines.extend(f"- {line}" for line in history_output.splitlines() if line.strip())

    return "\n".join(output_lines)