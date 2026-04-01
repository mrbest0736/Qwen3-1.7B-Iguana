import re


def summarize_tool_activity(
    tool_name,
    arguments,
    tool_result,
    *,
    app_name,
    max_browser_links,
    max_tool_activity_urls,
    normalize_boolean_argument_fn,
    extract_text_urls_fn,
    extract_workspace_result_paths_fn,
    normalize_section_value_fn,
):
    if tool_name == "ascii_artwork":
        prompt_value = arguments.get("prompt", "")
        return f"Generated ASCII artwork | {prompt_value}"

    if tool_name == "write_text_file":
        path_value = arguments.get("path", "")
        preview_match = re.search(r"Pending edit preview:\s*([^\n]+)", tool_result)
        preview_id = preview_match.group(1).strip() if preview_match else "pending"
        return f"Prepared new file preview for {path_value} | {preview_id}"

    if tool_name == "create_directory":
        path_value = arguments.get("path", "")
        preview_match = re.search(r"Pending edit preview:\s*([^\n]+)", tool_result)
        preview_id = preview_match.group(1).strip() if preview_match else "pending"
        return f"Prepared directory preview for {path_value} | {preview_id}"

    if tool_name == "preview_file_edit":
        path_value = arguments.get("path", "")
        preview_match = re.search(r"Pending edit preview:\s*([^\n]+)", tool_result)
        preview_id = preview_match.group(1).strip() if preview_match else "pending"
        return f"Prepared diff preview for {path_value} | {preview_id}"

    if tool_name == "run_cmd_command":
        command_value = arguments.get("command", "")
        preview_match = re.search(r"Pending edit preview:\s*([^\n]+)", tool_result)
        preview_id = preview_match.group(1).strip() if preview_match else "pending"
        return f"Prepared CMD command preview | {command_value} | {preview_id}"

    if tool_name == "apply_pending_file_edit":
        preview_id = arguments.get("preview_id", "latest")
        if "Executed approved command preview" in tool_result:
            return f"Executed approved command preview {preview_id}"
        return f"Applied pending preview {preview_id}"

    if tool_name == "discard_pending_file_edit":
        preview_id = arguments.get("preview_id", "latest")
        return f"Discarded pending file edit {preview_id}"

    if tool_name == "inspect_iguana":
        section = arguments.get("section", "overview")
        query = arguments.get("query", "")
        activity = f"Inspected {app_name}: {section}"
        if isinstance(query, str) and query.strip():
            activity += f" | Query: {query.strip()}"
        return activity

    if tool_name == "inspect_code_symbol":
        symbol = arguments.get("symbol", "")
        activity = f"Inspected code symbol: {symbol}"
        if normalize_boolean_argument_fn(arguments.get("include_relationships", False)):
            activity += " | relationships included"
        return activity

    if tool_name == "git_workspace_inspect":
        path_value = arguments.get("path", ".")
        activity = f"Inspected Git workspace: {path_value}"
        if normalize_boolean_argument_fn(arguments.get("include_history", False)):
            activity += " | history included"
        return activity

    if tool_name == "run_project_validation":
        target = arguments.get("target", ".")
        profile = arguments.get("profile", "auto")
        status_match = re.search(r"Overall status:\s*([^\n]+)", tool_result)
        status_text = status_match.group(1).strip() if status_match else "unknown"
        return f"Ran validation: {profile} on {target} | {status_text}"

    if tool_name == "manage_background_task":
        action = arguments.get("action", "")
        task_id_match = re.search(r"\b(task-\d+-[0-9a-f]{8})\b", tool_result)
        resolved_task_id = task_id_match.group(1) if task_id_match else arguments.get("task_id", "latest")
        if action == "start":
            return f"Started background task {resolved_task_id}"
        if action == "stop":
            return f"Stopped background task {resolved_task_id}"
        if action == "logs":
            return f"Read logs for background task {resolved_task_id}"
        return "Listed background tasks"

    if tool_name == "search_conversation_memory":
        query = arguments.get("query", "")
        return f"Searched prior chats: {query}"

    if tool_name == "semantic_code_search":
        query = arguments.get("query", "")
        paths = extract_workspace_result_paths_fn(tool_result)
        activity = f"Semantic code search: {query}"
        if paths:
            activity += " | Matches: " + ", ".join(paths)
        return activity

    if tool_name == "web_search":
        query = arguments.get("query", "")
        urls = extract_text_urls_fn(tool_result)
        activity = f"Searched the web for: {query}"
        if urls:
            activity += " | Results: " + ", ".join(urls)
        return activity

    if tool_name == "mid_search":
        query = arguments.get("query", "")
        urls = extract_text_urls_fn(tool_result)
        activity = f"Mid-search: {query}"
        if urls:
            activity += " | Results: " + ", ".join(urls)
        return activity

    if tool_name == "parallel_research":
        query = arguments.get("query", "")
        urls = extract_text_urls_fn(tool_result, max_items=max_tool_activity_urls)
        success_match = re.search(r"Successful fetches:\s*(\d+)", tool_result)
        success_count = success_match.group(1) if success_match else None
        activity = f"Parallel research: {query}"
        if success_count is not None:
            activity += f" | Compared {success_count} source(s)"
        if "Potential conflicts:\n- No obvious conflicts" not in tool_result and "Potential conflicts:" in tool_result:
            activity += " | Conflicts noted"
        if urls:
            activity += " | Sources: " + ", ".join(urls)
        return activity

    if tool_name == "fetch_webpage_text":
        url = arguments.get("url", "")
        urls = extract_text_urls_fn(tool_result, max_items=1)
        resolved_url = urls[0] if urls else url
        return f"Opened webpage: {resolved_url}"

    if tool_name == "browse_webpage":
        section = normalize_section_value_fn(arguments.get("section", 1))
        urls = extract_text_urls_fn(tool_result, max_items=max_browser_links + 1)
        current_url = urls[0] if urls else arguments.get("url", "")
        page_links = urls[1:1 + max_tool_activity_urls]
        render_mode_match = re.search(r"Render-Mode:\s*([^\n]+)", tool_result)
        render_mode = render_mode_match.group(1).strip() if render_mode_match else "unknown"
        section_match = re.search(r"Section:\s*(\d+)/(\d+)", tool_result)
        if section_match:
            current_section = int(section_match.group(1))
            total_sections = int(section_match.group(2))
        else:
            current_section = section
            total_sections = section

        action_text = (
            f"Scrolled webpage: {current_url} (section {current_section}/{total_sections})"
            if current_section > 1
            else f"Opened webpage: {current_url} (section {current_section}/{total_sections})"
        )
        if render_mode == "live-browser":
            action_text += " | live browser"
        if page_links:
            action_text += " | Links seen: " + ", ".join(page_links)
        return action_text

    return ""