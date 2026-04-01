import html
import re
from pathlib import Path


def resolve_workspace_path(path_value, *, workspace_root):
    if not isinstance(path_value, str) or not path_value.strip():
        raise ValueError("The path argument must be a non-empty string.")

    requested_path = Path(path_value.strip())
    candidate_path = requested_path if requested_path.is_absolute() else workspace_root / requested_path
    resolved_path = candidate_path.resolve()

    if not resolved_path.is_relative_to(workspace_root):
        raise ValueError("File access is restricted to the current workspace.")

    return resolved_path


def format_workspace_path(resolved_path, *, workspace_root):
    try:
        return resolved_path.relative_to(workspace_root).as_posix()
    except ValueError:
        return resolved_path.as_posix()


def collect_search_files(base_path, *, is_ignored_workspace_path_fn, max_workspace_search_files):
    if base_path.is_file():
        if is_ignored_workspace_path_fn(base_path):
            return []
        return [base_path]

    collected_files = []
    for candidate_path in sorted(base_path.rglob("*")):
        if is_ignored_workspace_path_fn(candidate_path):
            continue
        if not candidate_path.is_file():
            continue

        collected_files.append(candidate_path)
        if len(collected_files) >= max_workspace_search_files:
            break

    return collected_files


def read_searchable_text(file_path, *, max_file_chars):
    file_text = file_path.read_text(encoding="utf-8", errors="replace")
    if "\x00" in file_text:
        return None
    if len(file_text) > max_file_chars:
        return file_text[:max_file_chars]
    return file_text


def strip_html_to_text(raw_html):
    cleaned_text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", raw_html)
    cleaned_text = re.sub(r"(?i)</?(br|p|div|li|h1|h2|h3|h4|h5|h6|tr|section|article)>", "\n", cleaned_text)
    cleaned_text = re.sub(r"(?s)<[^>]+>", " ", cleaned_text)
    cleaned_text = html.unescape(cleaned_text)
    cleaned_text = re.sub(r"\r", "", cleaned_text)
    cleaned_text = re.sub(r"\n\s*\n+", "\n\n", cleaned_text)
    cleaned_text = re.sub(r"[ \t]+", " ", cleaned_text)
    return cleaned_text.strip()


def is_ignored_workspace_path(candidate_path, *, workspace_root, ignored_workspace_parts):
    try:
        relative_parts = candidate_path.relative_to(workspace_root).parts
    except ValueError:
        return False

    return any(part in ignored_workspace_parts for part in relative_parts)


def extract_query_terms(query):
    unique_terms = []
    seen_terms = set()
    for term in re.findall(r"[A-Za-z0-9_./-]+", query.lower()):
        normalized_term = term.strip("._-/")
        if len(normalized_term) < 3:
            continue
        if normalized_term in seen_terms:
            continue
        seen_terms.add(normalized_term)
        unique_terms.append(normalized_term)
    return unique_terms


def ensure_runtime_root(runtime_root):
    runtime_root.mkdir(parents=True, exist_ok=True)


def ensure_state_root(state_root, session_archive_dir):
    state_root.mkdir(parents=True, exist_ok=True)
    session_archive_dir.mkdir(parents=True, exist_ok=True)


def get_execution_session_id(execution_context):
    if isinstance(execution_context, dict):
        session_id = execution_context.get("session_id")
        if isinstance(session_id, str) and session_id.strip():
            return session_id.strip()
    return "terminal"


def normalize_boolean_argument(value, default=False):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized_value = value.strip().lower()
        if normalized_value in {"1", "true", "yes", "y", "on"}:
            return True
        if normalized_value in {"0", "false", "no", "n", "off"}:
            return False
    return default