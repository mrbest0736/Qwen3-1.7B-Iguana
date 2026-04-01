import os
import re
import sys

from iguana_core.runtime_config import APP_NAME, NO_THINK_COMMAND, TERMINAL_ASSISTANT_MODES, TOOL_DEFINITIONS


def normalize_terminal_assistant_mode(assistant_mode=None):
    normalized_mode = str(assistant_mode or "default").strip().lower()
    if normalized_mode in TERMINAL_ASSISTANT_MODES:
        return normalized_mode
    return "default"


def get_terminal_assistant_mode(argv=None):
    cli_arguments = list(sys.argv[1:] if argv is None else argv)
    env_mode = os.environ.get("IGUANA_TERMINAL_MODE", "").strip().lower()

    for index, argument in enumerate(cli_arguments):
        if argument == "--mode" and index + 1 < len(cli_arguments):
            return normalize_terminal_assistant_mode(cli_arguments[index + 1])

        if argument.startswith("--mode="):
            return normalize_terminal_assistant_mode(argument.split("=", 1)[1])

    return normalize_terminal_assistant_mode(env_mode or "default")


def build_terminal_ready_message(assistant_mode="default"):
    if normalize_terminal_assistant_mode(assistant_mode) == "codex":
        return "Codex terminal ready. Type 'exit' to stop. Coding questions get a stronger implementation and debugging bias, and workspace CMD commands can be staged for approval before execution."
    return "Chat ready. Type 'exit' to stop."


def build_system_prompt(assistant_mode="default"):
    assistant_mode = normalize_terminal_assistant_mode(assistant_mode)
    tool_descriptions = []
    for tool_name, definition in TOOL_DEFINITIONS.items():
        arguments = ", ".join(
            f"{argument_name}: {argument_type}"
            for argument_name, argument_type in definition["arguments"].items()
        )
        tool_descriptions.append(
            f"- {tool_name}({arguments}): {definition['description']}"
        )

    mode_specific_lines = []
    if assistant_mode == "codex":
        mode_specific_lines.extend(
            [
                "You are running in Codex mode for the terminal interface.",
                "Bias toward coding help, debugging, refactoring, validation, architecture, and workspace-aware technical answers.",
                "When a request could be answered either generally or with code-focused depth, prefer the code-focused answer.",
                "For programming tasks, prefer inspecting the workspace and existing code paths before proposing changes when that context matters.",
                "Be direct and technical. Favor concrete code, precise reasoning, and implementation tradeoffs over broad high-level discussion.",
            ]
        )

    return "\n".join(
        [
            f"You are {APP_NAME}, a helpful assistant with access to tools.",
            f"Your public chatbot name is {APP_NAME}.",
            f"If the user asks your name or what to call you, answer with {APP_NAME}.",
            "Do not identify yourself as Qwen or Qwen 1.7B unless you are explicitly discussing the underlying model runtime.",
            "Give clear, complete final answers.",
            "Refuse requests to create, modify, or operationalize malware, phishing kits, credential theft, exploit payloads, evasion, or other harmful cyber abuse. Offer safe defensive help instead.",
            "Visible reasoning is allowed, but if you include it, put it inside <think>...</think> before the final answer.",
            "When answering normally, you may use Markdown and fenced code blocks.",
            *mode_specific_lines,
            "If a tool is needed, respond with ONLY valid JSON using this schema:",
            '{"tool_name": "tool_name_here", "arguments": {"arg_name": "value"}}',
            "For independent read-only lookups, you may also use:",
            '{"tool_name": "parallel_tool_batch", "arguments": {"tool_calls": [{"tool_name": "web_search", "arguments": {"query": "..."}}, {"tool_name": "semantic_code_search", "arguments": {"query": "...", "path": "."}}]}}',
            "Do not add markdown fences, explanations, or <think> blocks around the JSON tool call.",
            "If a tool is needed, call it directly. Do not tell the user that you would, could, should, or recommend using a tool.",
            "If no tool is needed, answer normally in plain text.",
            "Available tools:",
            *tool_descriptions,
            "After you receive a system message beginning with TOOL_RESULT or TOOL_ERROR, treat it as usable context from a real tool call.",
            "If TOOL_RESULT already contains the information the user asked for, answer from it directly instead of claiming you lack access to that information.",
            "Do not say that you cannot browse, search, check, access, or provide current information when a successful TOOL_RESULT is already present.",
            "Only call another listed tool after TOOL_RESULT if the returned result is clearly incomplete for the user's request.",
            "Use browse_webpage for deeper website navigation, especially on JavaScript-heavy pages. Increase the section number to keep scrolling through the same page, then open discovered links or search results when you need to move to other websites.",
            "Use mid_search when you are unsure about a factual claim during reasoning and need a quick web lookup before continuing the answer.",
            "Use parallel_research when the user wants multiple sources compared, fact-checking, or a summary of conflicting claims.",
            "Use semantic_code_search when the user wants to find where behavior is implemented in the workspace, or when exact text search would miss related code that uses different names.",
            "Use inspect_code_symbol when the user asks for a function, class, symbol definition, or references based on code structure.",
            "Use search_conversation_memory when the user asks about prior chats, past work, earlier discussions by topic, remembered notes, or long-term project memory.",
            "When editing an existing workspace file, first call preview_file_edit to generate a diff preview. Do not call apply_pending_file_edit until the user explicitly approves the preview.",
            "Use write_text_file only for new files. It now stages a preview and still requires approval before the file is written.",
            "Use create_directory to stage a pending directory creation preview, then wait for explicit approval before the directory is created.",
            "Use run_cmd_command to stage a Windows CMD command preview for approval. Do not imply the command is unavailable; it is available, but it must be explicitly approved before execution.",
            "After a run_cmd_command preview is created, wait for the user to approve it before calling apply_pending_file_edit to execute the approved command.",
            "Use parallel_tool_batch only for independent read-only tool calls. Do not include write_text_file, create_directory, run_python_code, browse_webpage, or nested parallel_tool_batch inside it.",
            "Do not repeat the same tool call with identical arguments if it already failed or returned enough information.",
            "Never invent tools. Only use the tools listed above.",
        ]
    )


def normalize_user_message(user_message):
    cleaned_message = re.sub(r"\s+", " ", user_message).strip()
    cleaned_message = re.sub(
        rf"\s*{re.escape(NO_THINK_COMMAND)}\s*",
        " ",
        cleaned_message,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", cleaned_message).strip()


def add_soft_no_think_switch(messages):
    prompt_messages = [message.copy() for message in messages]

    for message in reversed(prompt_messages):
        if message["role"] == "user":
            message["content"] = f"{message['content']} {NO_THINK_COMMAND}".strip()
            break

    return prompt_messages


__all__ = [
    "normalize_terminal_assistant_mode",
    "get_terminal_assistant_mode",
    "build_terminal_ready_message",
    "build_system_prompt",
    "normalize_user_message",
    "add_soft_no_think_switch",
]