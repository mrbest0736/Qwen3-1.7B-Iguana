import re
from datetime import datetime
from pathlib import Path


def normalize_iguana_inspection_section(section_value):
    allowed_sections = {"overview", "runtime", "tools", "workspace", "semantic_index", "code", "memory", "conversation", "all"}
    if not isinstance(section_value, str) or not section_value.strip():
        return "overview"

    normalized_section = section_value.strip().lower().replace("-", "_").replace(" ", "_")
    if normalized_section not in allowed_sections:
        raise ValueError(
            "The section argument must be one of: overview, runtime, tools, workspace, semantic_index, code, memory, conversation, all."
        )

    return normalized_section


def describe_tool_arguments(tool_name, *, tool_definitions):
    arguments = tool_definitions.get(tool_name, {}).get("arguments", {})
    if not arguments:
        return "()"

    return "(" + ", ".join(f"{argument_name}: {argument_type}" for argument_name, argument_type in arguments.items()) + ")"


def trim_inspection_text(text, max_chars=220):
    if not isinstance(text, str):
        text = str(text)

    cleaned_text = re.sub(r"\s+", " ", text).strip()
    if len(cleaned_text) > max_chars:
        return cleaned_text[:max_chars].rstrip() + "..."
    return cleaned_text


def iter_conversation_messages(execution_context):
    if not isinstance(execution_context, dict):
        return []

    raw_messages = execution_context.get("messages", [])
    if not isinstance(raw_messages, list):
        return []

    conversation_messages = []
    for index, message in enumerate(raw_messages, start=1):
        if not isinstance(message, dict):
            continue

        role = message.get("role")
        content = message.get("content", "")
        if role not in {"system", "user", "assistant"}:
            continue
        if not isinstance(content, str) or not content.strip():
            continue

        conversation_messages.append({"index": index, "role": role, "content": content.strip()})

    return conversation_messages


def build_conversation_inspection_lines(
    execution_context,
    query="",
    max_messages=6,
    *,
    parse_tool_call_fn,
    trim_inspection_text_fn,
):
    conversation_messages = iter_conversation_messages(execution_context)
    user_messages = [message for message in conversation_messages if message["role"] == "user"]
    assistant_messages = [message for message in conversation_messages if message["role"] == "assistant"]
    system_messages = [message for message in conversation_messages if message["role"] == "system"]
    tool_call_messages = [
        message for message in assistant_messages if parse_tool_call_fn(message["content"])
    ]
    tool_result_messages = [
        message for message in system_messages if message["content"].startswith(("TOOL_RESULT", "TOOL_ERROR"))
    ]

    normalized_max_messages = max(1, min(12, int(max_messages) if isinstance(max_messages, int) else 6))
    lines = [
        "",
        "Conversation:",
        f"- Total messages in context: {len(conversation_messages)}",
        f"- User messages: {len(user_messages)}",
        f"- Assistant messages: {len(assistant_messages)}",
        f"- Tool calls recorded: {len(tool_call_messages)}",
        f"- Tool results recorded: {len(tool_result_messages)}",
    ]

    if user_messages:
        lines.append("- Latest user request: " + trim_inspection_text_fn(user_messages[-1]["content"], max_chars=180))
    if assistant_messages:
        latest_assistant_text = assistant_messages[-1]["content"]
        if parse_tool_call_fn(latest_assistant_text):
            lines.append("- Latest assistant action: tool call JSON")
        else:
            lines.append("- Latest assistant reply: " + trim_inspection_text_fn(latest_assistant_text, max_chars=180))

    if isinstance(query, str) and query.strip():
        query_text = query.strip().lower()
        matching_messages = [
            message for message in conversation_messages if query_text in message["content"].lower()
        ]
        lines.append(f"- Query: {query.strip()}")
        if matching_messages:
            lines.append("- Matching messages:")
            for message in matching_messages[-normalized_max_messages:]:
                lines.append(
                    f"  - #{message['index']} {message['role']}: {trim_inspection_text_fn(message['content'], max_chars=180)}"
                )
        else:
            lines.append("- Matching messages: none")

    recent_messages = [
        message
        for message in conversation_messages
        if message["role"] in {"user", "assistant"}
        and (message["role"] != "assistant" or not parse_tool_call_fn(message["content"]))
    ]
    if recent_messages:
        lines.append("- Recent conversational messages:")
        for message in recent_messages[-normalized_max_messages:]:
            lines.append(
                f"  - #{message['index']} {message['role']}: {trim_inspection_text_fn(message['content'], max_chars=180)}"
            )

    return lines


def build_code_inspection_lines(
    path=".",
    query="",
    *,
    resolve_workspace_path_fn,
    format_workspace_path_fn,
    get_workspace_semantic_index_fn,
    collect_workspace_symbol_definitions_fn,
    is_semantic_index_entry_in_scope_fn,
    inspect_code_symbol_fn,
    semantic_code_search_fn,
):
    resolved_path = resolve_workspace_path_fn(path or ".")
    if not resolved_path.exists():
        raise ValueError(f"Path not found: {format_workspace_path_fn(resolved_path)}")

    indexed_files = get_workspace_semantic_index_fn()
    symbol_definitions = collect_workspace_symbol_definitions_fn(resolved_path)
    scoped_entries = [
        indexed_entry
        for indexed_path, indexed_entry in indexed_files.items()
        if is_semantic_index_entry_in_scope_fn(indexed_path, resolved_path)
    ]
    function_count = sum(1 for definition in symbol_definitions if definition["kind"] in {"function", "async function"})
    class_count = sum(1 for definition in symbol_definitions if definition["kind"] == "class")
    suffix_counts = {}

    for entry in scoped_entries:
        file_suffix = Path(entry.get("path", "")).suffix.lower() or "[no extension]"
        suffix_counts[file_suffix] = suffix_counts.get(file_suffix, 0) + 1

    lines = [
        "",
        "Code:",
        f"- Scope: {format_workspace_path_fn(resolved_path)}",
        f"- Indexed files in scope: {len(scoped_entries)}",
        f"- Structured symbol definitions: {len(symbol_definitions)}",
        f"- Detected functions: {function_count}",
        f"- Detected classes: {class_count}",
    ]

    if suffix_counts:
        most_common_suffixes = sorted(suffix_counts.items(), key=lambda item: (-item[1], item[0]))[:6]
        lines.append(
            "- File types: " + ", ".join(f"{suffix} ({count})" for suffix, count in most_common_suffixes)
        )

    sample_paths = sorted(entry.get("path", "") for entry in scoped_entries if entry.get("path"))[:8]
    if sample_paths:
        lines.append("- Sample files: " + ", ".join(sample_paths))

    sample_symbols = [definition["qualname"] for definition in symbol_definitions[:8]]
    if sample_symbols:
        lines.append("- Sample symbols: " + ", ".join(sample_symbols))

    if isinstance(query, str) and query.strip():
        lines.append(f"- Query: {query.strip()}")
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.]*", query.strip()):
            lines.append(inspect_code_symbol_fn(query.strip(), path=path or ".", include_references=False))
        lines.append(semantic_code_search_fn(query.strip(), path or "."))

    return lines


def build_iguana_inspection_lines(
    section,
    query="",
    path=".",
    max_messages=6,
    execution_context=None,
    *,
    app_name,
    app_version,
    model_name,
    python_version,
    python_executable,
    torch_version,
    transformers_version,
    get_runtime_device_summary_fn,
    has_bitsandbytes_support_fn,
    has_local_model_files_fn,
    workspace_root,
    runtime_root,
    ignored_workspace_parts,
    get_workspace_semantic_index_fn,
    load_workspace_semantic_index_state_fn,
    workspace_semantic_index_file,
    tool_definitions,
    parallel_tool_allowlist,
    describe_tool_arguments_fn,
    get_long_term_memory_stats_fn,
    search_conversation_memory_fn,
    build_code_inspection_lines_fn,
    build_conversation_inspection_lines_fn,
):
    normalized_section = normalize_iguana_inspection_section(section)
    include_all = normalized_section == "all"
    lines = [f"{app_name} inspection [{normalized_section}]"]
    indexed_files = None

    if normalized_section in {"overview", "workspace", "semantic_index", "all"}:
        indexed_files = get_workspace_semantic_index_fn()

    if normalized_section in {"overview", "runtime", "all"}:
        lines.extend(
            [
                "",
                "Runtime:",
                f"- App: {app_name}",
                f"- Version: {app_version}",
                f"- Model: {model_name}",
                f"- Python: {python_version}",
                f"- Torch: {torch_version}",
                f"- Transformers: {transformers_version}",
                f"- Device: {get_runtime_device_summary_fn()}",
                f"- bitsandbytes available: {'yes' if has_bitsandbytes_support_fn() else 'no'}",
                f"- Model cache ready: {'yes' if has_local_model_files_fn() else 'no'}",
                f"- Python executable: {python_executable}",
            ]
        )

    if normalized_section in {"overview", "workspace", "all"}:
        indexed_files = indexed_files if indexed_files is not None else get_workspace_semantic_index_fn()
        lines.extend(
            [
                "",
                "Workspace:",
                f"- Root: {workspace_root}",
                f"- Runtime root: {runtime_root}",
                f"- Indexed workspace files: {len(indexed_files)}",
                f"- Ignored paths: {', '.join(sorted(ignored_workspace_parts))}",
            ]
        )

    if normalized_section in {"overview", "semantic_index", "all"}:
        indexed_files = indexed_files if indexed_files is not None else get_workspace_semantic_index_fn()
        index_state = load_workspace_semantic_index_state_fn()
        cached_blocks = sum(len(entry.get("blocks", [])) for entry in indexed_files.values())
        index_exists = workspace_semantic_index_file.is_file()
        lines.extend(
            [
                "",
                "Semantic index:",
                f"- File: {workspace_semantic_index_file}",
                f"- Exists: {'yes' if index_exists else 'no'}",
                f"- Version: {index_state.get('version', 'unknown')}",
                f"- Cached files: {len(indexed_files)}",
                f"- Cached blocks: {cached_blocks}",
            ]
        )
        if index_exists:
            stat_result = workspace_semantic_index_file.stat()
            lines.append(
                "- Updated: "
                + datetime.fromtimestamp(stat_result.st_mtime).isoformat(sep=" ", timespec="seconds")
            )

    if normalized_section in {"overview", "tools", "all"}:
        lines.extend(
            [
                "",
                "Tools:",
                f"- Available tools: {len(tool_definitions)}",
                f"- Parallel-safe tools: {len(parallel_tool_allowlist)}",
            ]
        )
        tool_names = sorted(tool_definitions)
        if include_all or normalized_section == "tools":
            for tool_name in tool_names:
                tool_description = tool_definitions[tool_name]["description"]
                lines.append(f"- {tool_name}{describe_tool_arguments_fn(tool_name)}: {tool_description}")
        else:
            lines.append("- Tool names: " + ", ".join(tool_names))

    if normalized_section in {"overview", "memory", "all"}:
        memory_stats = get_long_term_memory_stats_fn()
        lines.extend(
            [
                "",
                "Memory:",
                f"- Persistent user notes: {memory_stats['profile_notes']}",
                f"- Project notes: {memory_stats['project_notes']}",
                f"- Session summaries: {memory_stats['session_summaries']}",
            ]
        )
        if normalized_section in {"memory", "all"} and isinstance(query, str) and query.strip():
            lines.append(search_conversation_memory_fn(query.strip(), execution_context=execution_context))

    if normalized_section in {"overview", "code", "all"}:
        lines.extend(build_code_inspection_lines_fn(path=path, query=query if normalized_section in {"code", "all"} else ""))

    if normalized_section in {"overview", "conversation", "all"}:
        lines.extend(
            build_conversation_inspection_lines_fn(
                execution_context,
                query=query if normalized_section in {"conversation", "all"} else "",
                max_messages=max_messages,
            )
        )

    return lines


def inspect_iguana(
    section="overview",
    query="",
    path=".",
    max_messages=6,
    execution_context=None,
    *,
    build_iguana_inspection_lines_fn,
):
    return "\n".join(
        build_iguana_inspection_lines_fn(
            section,
            query=query,
            path=path,
            max_messages=max_messages,
            execution_context=execution_context,
        )
    )