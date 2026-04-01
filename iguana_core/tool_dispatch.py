from datetime import datetime
import subprocess
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def execute_tool(
    tool_name,
    arguments,
    execution_context=None,
    *,
    workspace_root,
    max_file_chars,
    max_directory_entries,
    max_workspace_search_matches,
    max_write_chars,
    max_fetch_chars,
    max_search_results,
    max_research_sources,
    max_conversation_memory_results,
    max_execution_seconds,
    render_ascii_art_fn,
    evaluate_expression_fn,
    inspect_git_workspace_fn,
    run_project_validation_fn,
    manage_background_task_fn,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    collect_search_files_fn,
    read_searchable_text_fn,
    semantic_code_search_fn,
    inspect_code_symbol_fn,
    inspect_iguana_fn,
    preview_file_edit_fn,
    preview_cmd_command_fn,
    apply_pending_file_edit_fn,
    discard_pending_file_edit_fn,
    preview_directory_create_fn,
    fetch_public_web_content_fn,
    strip_html_to_text_fn,
    browse_webpage_fn,
    format_search_entries_fn,
    search_public_web_entries_fn,
    parallel_research_fn,
    execute_python_code_fn,
    search_conversation_memory_fn,
):
    if tool_name == "ascii_artwork":
        return render_ascii_art_fn(
            arguments.get("prompt"),
            style=arguments.get("style", "auto"),
            width=arguments.get("width", 48),
        )

    if tool_name == "get_current_time":
        timezone_name = arguments.get("timezone", "UTC")
        if not isinstance(timezone_name, str) or not timezone_name.strip():
            raise ValueError("The timezone argument must be a non-empty string.")

        timezone_name = timezone_name.strip()
        try:
            current_time = datetime.now(ZoneInfo(timezone_name))
        except ZoneInfoNotFoundError as error:
            raise ValueError(f"Unknown timezone: {timezone_name}") from error

        return (
            f"Current time in {timezone_name}: "
            f"{current_time.strftime('%Y-%m-%d %H:%M:%S %Z (%z)')}"
        )

    if tool_name == "calculate":
        expression = arguments.get("expression")
        if not isinstance(expression, str) or not expression.strip():
            raise ValueError("The expression argument must be a non-empty string.")

        result = evaluate_expression_fn(expression.strip())
        return f"Calculation result: {result}"

    if tool_name == "read_text_file":
        resolved_path = resolve_workspace_path_fn(arguments.get("path"))
        if not resolved_path.is_file():
            raise ValueError(f"File not found: {resolved_path.name}")

        file_text = resolved_path.read_text(encoding="utf-8", errors="replace")
        relative_path = resolved_path.relative_to(workspace_root).as_posix()
        if len(file_text) > max_file_chars:
            file_text = file_text[:max_file_chars] + "\n... [truncated]"

        return f"File: {relative_path}\n{file_text}"

    if tool_name == "list_workspace_files":
        resolved_path = resolve_workspace_path_fn(arguments.get("path") or ".")
        recursive = bool(arguments.get("recursive", False))

        if not resolved_path.exists():
            raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_path)}")

        if resolved_path.is_file():
            return f"Workspace entry: {format_workspace_path_fn(resolved_path)}"

        if recursive:
            candidate_entries = []
            for candidate_path in sorted(resolved_path.rglob("*")):
                relative_path = format_workspace_path_fn(candidate_path)
                candidate_entries.append(relative_path + ("/" if candidate_path.is_dir() else ""))
                if len(candidate_entries) >= max_directory_entries:
                    break
        else:
            candidate_entries = [
                format_workspace_path_fn(candidate_path) + ("/" if candidate_path.is_dir() else "")
                for candidate_path in sorted(resolved_path.iterdir(), key=lambda path: (path.is_file(), path.name.lower()))
            ][:max_directory_entries]

        if not candidate_entries:
            return f"Directory is empty: {format_workspace_path_fn(resolved_path)}/"

        listing_header = f"Workspace entries in {format_workspace_path_fn(resolved_path)}/"
        if recursive:
            listing_header += " (recursive)"
        return listing_header + ":\n" + "\n".join(f"- {entry}" for entry in candidate_entries)

    if tool_name == "search_workspace_text":
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("The query argument must be a non-empty string.")

        resolved_path = resolve_workspace_path_fn(arguments.get("path") or ".")
        if not resolved_path.exists():
            raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_path)}")

        query = query.strip()
        query_lower = query.lower()
        matches = []

        for file_path in collect_search_files_fn(resolved_path):
            searchable_text = read_searchable_text_fn(file_path)
            if not searchable_text:
                continue

            for line_number, line in enumerate(searchable_text.splitlines(), start=1):
                if query_lower not in line.lower():
                    continue

                matches.append(
                    f"{format_workspace_path_fn(file_path)}:{line_number}: {line.strip()}"
                )
                if len(matches) >= max_workspace_search_matches:
                    break

            if len(matches) >= max_workspace_search_matches:
                break

        if not matches:
            return f"No workspace text matches found for '{query}'."

        return f"Workspace text matches for '{query}':\n" + "\n".join(matches)

    if tool_name == "semantic_code_search":
        return semantic_code_search_fn(arguments.get("query"), arguments.get("path", "."))

    if tool_name == "inspect_code_symbol":
        return inspect_code_symbol_fn(
            arguments.get("symbol"),
            path=arguments.get("path", "."),
            include_references=arguments.get("include_references", False),
            include_relationships=arguments.get("include_relationships", False),
        )

    if tool_name == "git_workspace_inspect":
        return inspect_git_workspace_fn(
            path=arguments.get("path", "."),
            include_diff=arguments.get("include_diff", True),
            include_history=arguments.get("include_history", False),
        )

    if tool_name == "run_project_validation":
        return run_project_validation_fn(
            target=arguments.get("target", "."),
            profile=arguments.get("profile", "auto"),
        )

    if tool_name == "manage_background_task":
        return manage_background_task_fn(
            action=arguments.get("action"),
            task_id=arguments.get("task_id", ""),
            command=arguments.get("command", ""),
            path=arguments.get("path", "."),
            name=arguments.get("name", ""),
            tail_lines=arguments.get("tail_lines", 80),
        )

    if tool_name == "inspect_iguana":
        return inspect_iguana_fn(
            arguments.get("section", "overview"),
            query=arguments.get("query", ""),
            path=arguments.get("path", "."),
            max_messages=arguments.get("max_messages", 6),
            execution_context=execution_context,
        )

    if tool_name == "write_text_file":
        resolved_path = resolve_workspace_path_fn(arguments.get("path"))
        if resolved_path.exists():
            raise ValueError(
                "write_text_file only creates new files. Use preview_file_edit and apply_pending_file_edit to modify an existing file."
            )
        content = arguments.get("content")
        if not isinstance(content, str):
            raise ValueError("The content argument must be a string.")
        if len(content) > max_write_chars:
            raise ValueError(f"Content is too large. Limit is {max_write_chars} characters.")
        return preview_file_edit_fn(arguments.get("path"), content, execution_context=execution_context)

    if tool_name == "run_cmd_command":
        return preview_cmd_command_fn(
            arguments.get("command"),
            arguments.get("path", "."),
            execution_context=execution_context,
        )

    if tool_name == "preview_file_edit":
        return preview_file_edit_fn(
            arguments.get("path"),
            arguments.get("content"),
            execution_context=execution_context,
        )

    if tool_name == "apply_pending_file_edit":
        return apply_pending_file_edit_fn(arguments.get("preview_id"), execution_context=execution_context)

    if tool_name == "discard_pending_file_edit":
        return discard_pending_file_edit_fn(arguments.get("preview_id"), execution_context=execution_context)

    if tool_name == "create_directory":
        return preview_directory_create_fn(arguments.get("path"), execution_context=execution_context)

    if tool_name == "get_file_info":
        resolved_path = resolve_workspace_path_fn(arguments.get("path"))
        if not resolved_path.exists():
            raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_path)}")

        stat_result = resolved_path.stat()
        info_lines = [
            f"Path: {format_workspace_path_fn(resolved_path)}",
            f"Type: {'directory' if resolved_path.is_dir() else 'file'}",
            f"Size: {stat_result.st_size} bytes",
            f"Modified: {datetime.fromtimestamp(stat_result.st_mtime).isoformat(sep=' ', timespec='seconds')}",
        ]

        if resolved_path.is_dir():
            child_count = sum(1 for _ in resolved_path.iterdir())
            info_lines.append(f"Entries: {child_count}")

        return "\n".join(info_lines)

    if tool_name == "fetch_webpage_text":
        fetched_page = fetch_public_web_content_fn(arguments.get("url"))
        page_text = fetched_page["raw_text"]
        if fetched_page["content_type"] == "text/html":
            page_text = strip_html_to_text_fn(page_text)

        if len(page_text) > max_fetch_chars:
            page_text = page_text[:max_fetch_chars] + "\n... [truncated]"

        return f"URL: {fetched_page['url']}\nContent-Type: {fetched_page['content_type']}\n{page_text.strip()}"

    if tool_name == "browse_webpage":
        return browse_webpage_fn(arguments.get("url"), arguments.get("section", 1))

    if tool_name in {"web_search", "mid_search"}:
        query = arguments.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("The query argument must be a non-empty string.")

        query = query.strip()

        try:
            results = format_search_entries_fn(search_public_web_entries_fn(query))
        except HTTPError as error:
            raise ValueError(f"HTTP error {error.code} for search query: {query}") from error
        except URLError as error:
            raise ValueError(f"Could not search for {query}: {error.reason}") from error

        if not results:
            return f"Search results for '{query}' were not available from the search service."

        search_prefix = "Mid-search results for '" if tool_name == "mid_search" else "Search results for '"
        return search_prefix + query + "':\n" + "\n".join(results[:max_search_results])

    if tool_name == "parallel_research":
        query = arguments.get("query")
        try:
            return parallel_research_fn(query, arguments.get("max_sources", max_research_sources))
        except HTTPError as error:
            raise ValueError(f"HTTP error {error.code} for research query: {query}") from error
        except URLError as error:
            raise ValueError(f"Could not research {query}: {error.reason}") from error

    if tool_name == "run_python_code":
        code = arguments.get("code")
        try:
            return execute_python_code_fn(code)
        except subprocess.TimeoutExpired as error:
            raise ValueError(
                f"Python execution timed out after {max_execution_seconds} seconds."
            ) from error

    if tool_name == "search_conversation_memory":
        return search_conversation_memory_fn(
            arguments.get("query"),
            session_id=arguments.get("session_id"),
            max_results=arguments.get("max_results", max_conversation_memory_results),
            execution_context=execution_context,
        )

    raise ValueError(f"Unknown tool: {tool_name}")