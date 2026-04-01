import ctypes
import sys
import time


class _ConsoleCoord(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]


class _ConsoleSmallRect(ctypes.Structure):
    _fields_ = [
        ("Left", ctypes.c_short),
        ("Top", ctypes.c_short),
        ("Right", ctypes.c_short),
        ("Bottom", ctypes.c_short),
    ]


class _ConsoleScreenBufferInfo(ctypes.Structure):
    _fields_ = [
        ("dwSize", _ConsoleCoord),
        ("dwCursorPosition", _ConsoleCoord),
        ("wAttributes", ctypes.c_ushort),
        ("srWindow", _ConsoleSmallRect),
        ("dwMaximumWindowSize", _ConsoleCoord),
    ]


def enable_ansi_colors():
    ansi_colors_enabled = False
    windows_stdout_handle = None
    default_windows_attributes = None

    if hasattr(ctypes, "windll"):
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        windows_stdout_handle = handle

        screen_info = _ConsoleScreenBufferInfo()
        if kernel32.GetConsoleScreenBufferInfo(handle, ctypes.byref(screen_info)):
            default_windows_attributes = screen_info.wAttributes

        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
            ansi_colors_enabled = True
            return ansi_colors_enabled, windows_stdout_handle, default_windows_attributes

    ansi_colors_enabled = sys.stdout.isatty()
    return ansi_colors_enabled, windows_stdout_handle, default_windows_attributes


def set_console_color(
    color_name,
    *,
    user_color,
    assistant_color,
    thinking_color,
    ansi_colors_enabled,
    windows_stdout_handle,
):
    ansi_value = {
        "user": user_color,
        "assistant": assistant_color,
        "thinking": thinking_color,
    }.get(color_name)

    if hasattr(ctypes, "windll") and windows_stdout_handle:
        color_attributes = {
            "user": 0x01,
            "assistant": 0x0F,
            "thinking": 0x0B,
        }
        attribute_value = color_attributes.get(color_name)
        if attribute_value is not None:
            ctypes.windll.kernel32.SetConsoleTextAttribute(windows_stdout_handle, attribute_value)

    if ansi_value and ansi_colors_enabled:
        print(ansi_value, end="", flush=True)


def reset_console_color(
    newline=False,
    *,
    reset_color,
    ansi_colors_enabled,
    windows_stdout_handle,
    default_windows_attributes,
):
    if hasattr(ctypes, "windll") and windows_stdout_handle and default_windows_attributes is not None:
        ctypes.windll.kernel32.SetConsoleTextAttribute(windows_stdout_handle, default_windows_attributes)
    if ansi_colors_enabled:
        print(reset_color, end="", flush=True)

    if newline:
        print()


def stream_text(text, color_name=None, *, set_console_color_fn, typewriter_delay):
    if not text:
        return

    for character in text:
        if color_name:
            set_console_color_fn(color_name)
        print(character, end="", flush=True)
        time.sleep(typewriter_delay)


def display_assistant_response(
    text,
    *,
    build_response_payload_fn,
    set_console_color_fn,
    stream_text_fn,
    reset_console_color_fn,
):
    response_payload = build_response_payload_fn(text)

    if response_payload["thinking"]:
        set_console_color_fn("thinking")
        print("Thinking: ", end="", flush=True)
        stream_text_fn(response_payload["thinking"], color_name="thinking")
        reset_console_color_fn(newline=True)

    set_console_color_fn("assistant")
    print("Assistant: ", end="", flush=True)
    stream_text_fn(response_payload["response"], color_name="assistant")
    reset_console_color_fn(newline=True)


def prompt_user_message(*, set_console_color_fn, reset_console_color_fn):
    set_console_color_fn("user")
    user_message = input("You: ")
    reset_console_color_fn()
    return user_message.strip()


def get_tool_status_message(tool_name, arguments, *, app_name, max_research_sources, max_parallel_tool_calls):
    if tool_name == "ascii_artwork":
        prompt_value = arguments.get("prompt", "")
        return f"[Tool] Generating ASCII artwork for {prompt_value}..."

    if tool_name == "get_current_time":
        timezone_name = arguments.get("timezone", "UTC")
        return f"[Tool] Checking time in {timezone_name}..."

    if tool_name == "calculate":
        expression = arguments.get("expression", "")
        return f"[Tool] Calculating {expression}..."

    if tool_name == "read_text_file":
        path_value = arguments.get("path", "")
        return f"[Tool] Reading {path_value}..."

    if tool_name == "list_workspace_files":
        path_value = arguments.get("path", ".")
        return f"[Tool] Listing files in {path_value}..."

    if tool_name == "search_workspace_text":
        query = arguments.get("query", "")
        return f"[Tool] Searching workspace for {query}..."

    if tool_name == "semantic_code_search":
        query = arguments.get("query", "")
        return f"[Tool] Semantic code search for {query}..."

    if tool_name == "inspect_code_symbol":
        symbol = arguments.get("symbol", "")
        return f"[Tool] Looking up symbol {symbol}..."

    if tool_name == "git_workspace_inspect":
        path_value = arguments.get("path", ".")
        return f"[Tool] Inspecting Git state for {path_value}..."

    if tool_name == "run_project_validation":
        target = arguments.get("target", ".")
        profile = arguments.get("profile", "auto")
        return f"[Tool] Running {profile} validation for {target}..."

    if tool_name == "manage_background_task":
        action = arguments.get("action", "list")
        if action == "start":
            return "[Tool] Starting a background task..."
        if action == "stop":
            return "[Tool] Stopping a background task..."
        if action == "logs":
            return "[Tool] Reading background task logs..."
        return "[Tool] Listing background tasks..."

    if tool_name == "write_text_file":
        path_value = arguments.get("path", "")
        return f"[Tool] Preparing file creation preview for {path_value}..."

    if tool_name == "preview_file_edit":
        path_value = arguments.get("path", "")
        return f"[Tool] Previewing file edit for {path_value}..."

    if tool_name == "run_cmd_command":
        command_value = arguments.get("command", "")
        return f"[Tool] Preparing CMD command preview for {command_value}..."

    if tool_name == "apply_pending_file_edit":
        preview_id = arguments.get("preview_id", "latest")
        return f"[Tool] Applying pending edit {preview_id}..."

    if tool_name == "discard_pending_file_edit":
        preview_id = arguments.get("preview_id", "latest")
        return f"[Tool] Discarding pending edit {preview_id}..."

    if tool_name == "create_directory":
        path_value = arguments.get("path", "")
        return f"[Tool] Preparing directory creation preview for {path_value}..."

    if tool_name == "get_file_info":
        path_value = arguments.get("path", "")
        return f"[Tool] Inspecting {path_value}..."

    if tool_name == "inspect_iguana":
        section = arguments.get("section", "overview")
        query = arguments.get("query", "")
        status_text = f"[Tool] Inspecting {app_name} ({section})..."
        if isinstance(query, str) and query.strip():
            status_text += f" Query: {query.strip()}"
        return status_text

    if tool_name == "search_conversation_memory":
        query = arguments.get("query", "")
        return f"[Tool] Searching prior chats for {query}..."

    if tool_name == "fetch_webpage_text":
        url = arguments.get("url", "")
        return f"[Tool] Fetching {url}..."

    if tool_name == "browse_webpage":
        url = arguments.get("url", "")
        section = arguments.get("section", 1)
        return f"[Tool] Browsing {url} (section {section})..."

    if tool_name == "web_search":
        query = arguments.get("query", "")
        return f"[Tool] Searching for {query}..."

    if tool_name == "mid_search":
        query = arguments.get("query", "")
        return f"[Mid-Search] Searching for {query}..."

    if tool_name == "parallel_research":
        query = arguments.get("query", "")
        max_sources = arguments.get("max_sources", max_research_sources)
        return f"[Tool] Researching {query} across {max_sources} sources..."

    if tool_name == "parallel_tool_batch":
        tool_calls = arguments.get("tool_calls", [])
        tool_labels = ", ".join(tool_call.get("tool_name", "tool") for tool_call in tool_calls[:max_parallel_tool_calls])
        return f"[Tool] Running parallel tools: {tool_labels}..."

    return f"[Tool] Using {tool_name}..."


def show_tool_status(tool_name, arguments, *, get_tool_status_message_fn):
    print(get_tool_status_message_fn(tool_name, arguments), flush=True)


def format_terminal_tool_event_message(event_payload, *, get_tool_status_message_fn):
    tool_name = event_payload.get("tool_name")
    status = event_payload.get("status")
    arguments = event_payload.get("arguments") or {}
    batch_id = event_payload.get("batch_id")
    batch_index = event_payload.get("batch_index")
    batch_size = event_payload.get("batch_size")

    if not isinstance(tool_name, str) or not isinstance(status, str):
        return None

    label = tool_name.replace("_", " ")
    if tool_name == "mid_search":
        label = "mid-search"
    elif tool_name == "parallel_tool_batch":
        label = "parallel tools"

    batch_prefix = "[Tool]"
    if batch_id:
        display_index = (batch_index or 0) + 1
        batch_total = batch_size or "?"
        batch_prefix = f"[Parallel {display_index}/{batch_total}]"

    if status == "running":
        if not batch_id:
            return None
        return get_tool_status_message_fn(tool_name, arguments).replace("[Tool]", batch_prefix, 1)

    if status == "ok":
        return f"{batch_prefix} {label} complete."

    if status == "error":
        error_text = str(event_payload.get("result") or "Unknown error")
        return f"{batch_prefix} {label} failed: {error_text}"

    if status == "background-update":
        activity_text = str(event_payload.get("activity") or "").strip()
        return activity_text or "[Background] Task status updated."

    return None


def show_terminal_tool_event(
    event_payload,
    *,
    format_terminal_tool_event_message_fn,
    terminal_tool_event_lock,
    set_console_color_fn,
    reset_console_color_fn,
):
    event_message = format_terminal_tool_event_message_fn(event_payload)
    if not event_message:
        return

    with terminal_tool_event_lock:
        set_console_color_fn("thinking")
        print(event_message, flush=True)
        reset_console_color_fn()