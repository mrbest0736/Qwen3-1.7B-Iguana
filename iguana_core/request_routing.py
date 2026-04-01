import ast
import json
import re


def is_unhelpful_response(response_text, *, build_response_payload_fn):
    lowered = build_response_payload_fn(response_text)["response"].lower().strip()
    if not lowered:
        return True

    refusal_markers = [
        "i cannot",
        "i can't",
        "i do not have",
        "i don't have",
        "my capabilities are limited",
        "i am unable",
        "i could not finish",
    ]
    return any(marker in lowered for marker in refusal_markers)


def parse_tool_call(
    response_text,
    *,
    build_response_payload_fn,
    tool_definitions,
    normalize_parallel_tool_calls_fn,
):
    candidate = build_response_payload_fn(response_text)["response"].strip()
    if not candidate:
        return None

    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
        candidate = re.sub(r"\s*```$", "", candidate)

    json_start = candidate.find("{")
    if json_start == -1:
        return None

    try:
        parsed_object, _ = json.JSONDecoder().raw_decode(candidate[json_start:])
    except json.JSONDecodeError:
        return None

    if not isinstance(parsed_object, dict):
        return None

    tool_name = parsed_object.get("tool_name") or parsed_object.get("tool")
    arguments = parsed_object.get("arguments", {})

    if not isinstance(tool_name, str) or not isinstance(arguments, dict):
        return None

    normalized_tool_name = tool_name.strip()
    if normalized_tool_name.lower() in {"none", "no_tool", "no tool", "null", "direct_answer", "answer"}:
        return None

    if normalized_tool_name not in tool_definitions:
        return None

    if normalized_tool_name == "parallel_tool_batch":
        try:
            normalized_calls = normalize_parallel_tool_calls_fn(arguments.get("tool_calls", []))
        except ValueError:
            return None

        if len(normalized_calls) == 1:
            return normalized_calls[0]

        return {"tool_name": normalized_tool_name, "arguments": {"tool_calls": normalized_calls}}

    return {"tool_name": normalized_tool_name, "arguments": arguments}


def clean_search_query(user_message):
    query = re.sub(r"(?i)^(?:can you|could you|would you|please)\s+", "", user_message).strip()
    query = re.sub(r"(?i)\b(?:please)\b", "", query).strip()
    query = re.sub(r"(?i)^(?:search(?: for)?|look up|find out|find)\s+", "", query).strip()
    query = re.sub(r"(?i)^you\s+", "", query).strip()
    return query.rstrip("?.! ")


def looks_like_workspace_or_local_question(lowered_message):
    local_markers = [
        " workspace",
        " project",
        " repo",
        " repository",
        " code",
        " file",
        " folder",
        " directory",
        " function",
        " class",
        " method",
        " bug",
        " error",
        " stack trace",
        " terminal",
        " command",
        " api",
        " endpoint",
        " python",
        " javascript",
        " typescript",
        " react",
        " css",
        " html",
        " sql",
    ]
    padded_message = f" {lowered_message} "
    return any(marker in padded_message for marker in local_markers)


def detect_factual_mid_search_tool_call(
    user_message,
    *,
    clean_search_query_fn=None,
    looks_like_workspace_or_local_question_fn=None,
):
    lowered = user_message.lower().strip()
    workspace_question_fn = looks_like_workspace_or_local_question_fn or looks_like_workspace_or_local_question
    if not lowered or workspace_question_fn(lowered):
        return None

    factual_patterns = [
        r"\bwhat caused\b",
        r"\bwhat led to\b",
        r"\bwhat happened\b",
        r"\bwhat are the causes of\b",
        r"\bwhy did\b",
        r"\bhow did\b",
        r"\bwho (?:is|was|were)\b",
        r"\bwhen did\b",
        r"\bwhere did\b",
        r"\bcould there (?:have been|be)\b",
        r"\b(?:was|were) there\b",
        r"\bis it true that\b",
    ]
    if not any(re.search(pattern, lowered) for pattern in factual_patterns):
        return None

    search_query_fn = clean_search_query_fn or clean_search_query
    query = search_query_fn(user_message)
    if not query:
        return None

    return {"tool_name": "mid_search", "arguments": {"query": query}}


def infer_tool_call_from_response_text(
    response_text,
    user_message,
    *,
    build_response_payload_fn,
    clean_search_query_fn=None,
):
    candidate = build_response_payload_fn(response_text)["response"].strip()
    if not candidate:
        return None

    lowered = candidate.lower()
    recommendation_patterns = [
        r"\b(?:recommend|recommended|should|need to|needs to|must|want to|going to|gonna|will|would|could|can|let me|i'll|i will|i should)\b[^\n.]{0,160}\bmid_search\b",
        r"\bmid_search\b[^\n.]{0,80}\btool\b",
    ]
    if not any(re.search(pattern, lowered) for pattern in recommendation_patterns):
        return None

    search_query_fn = clean_search_query_fn or clean_search_query
    query = search_query_fn(user_message)
    if not query:
        return None

    return {"tool_name": "mid_search", "arguments": {"query": query}}


def extract_direct_answer(response_text, *, build_response_payload_fn, tool_definitions):
    candidate = build_response_payload_fn(response_text)["response"].strip()
    if not candidate:
        return ""

    if candidate.startswith("```"):
        return candidate

    json_start = candidate.find("{")
    if json_start == -1:
        return candidate

    try:
        parsed_object, _ = json.JSONDecoder().raw_decode(candidate[json_start:])
    except json.JSONDecodeError:
        return candidate

    if not isinstance(parsed_object, dict):
        return candidate

    tool_name = parsed_object.get("tool_name") or parsed_object.get("tool")
    if isinstance(tool_name, str) and tool_name.strip() in tool_definitions:
        return None

    for key in ("answer", "response", "content", "message", "text"):
        value = parsed_object.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()

    return ""


def parse_json_object_from_text(text, *, build_response_payload_fn):
    candidate = build_response_payload_fn(text)["response"].strip() if isinstance(text, str) else ""
    if not candidate:
        return None

    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*", "", candidate, flags=re.IGNORECASE)
        candidate = re.sub(r"\s*```$", "", candidate)

    json_start = candidate.find("{")
    if json_start == -1:
        return None

    try:
        parsed_object, _ = json.JSONDecoder().raw_decode(candidate[json_start:])
    except json.JSONDecodeError:
        return None

    return parsed_object if isinstance(parsed_object, dict) else None


def infer_coding_request_profile(user_message):
    normalized_message = str(user_message or "").strip()
    lowered_message = normalized_message.lower()
    profile = {
        "requested_language": "",
        "runtime_target": "",
        "forbidden_markers": [],
        "required_markers": [],
        "constraint_instructions": [],
        "no_external_dependencies": False,
        "no_classes": False,
        "single_file": False,
        "no_comments": False,
        "keep_api_stable": False,
        "low_level_target": False,
    }

    if any(marker in lowered_message for marker in ["web console", "browser console", "devtools console", "console snippet"]):
        profile["requested_language"] = "javascript"
        profile["runtime_target"] = "browser_console"
        profile["forbidden_markers"] = ["fastapi", "django", "flask", "uvicorn", "import ", "from "]
        profile["required_markers"] = ["document", "window", "queryselector", "queryselectorall"]
        return profile

    explicit_language_markers = [
        ("csharp", ["c#", "c sharp", "c-sharp", "dotnet", ".net"]),
        ("cpp", ["c++", " cpp ", "cxx"]),
        ("c", [" c ", "c language", "ansi c"]),
        ("kotlin", ["kotlin", " kt ", "kts"]),
        ("swift", ["swift"]),
        ("ruby", ["ruby", " rb "]),
        ("assembly", ["assembly", " asm ", "x86 asm", "x64 asm"]),
        ("typescript", ["typescript", " type script ", " ts "]),
        ("javascript", ["javascript", " js ", "node.js", "nodejs"]),
        ("python", ["python", " py "]),
        ("html", ["html"]),
        ("css", ["css"]),
        ("sql", ["sql"]),
    ]
    padded_message = f" {lowered_message} "
    for language_name, markers in explicit_language_markers:
        if any(marker in padded_message for marker in markers):
            profile["requested_language"] = language_name
            break

    if not profile["requested_language"]:
        regex_language_markers = [
            ("c", [r"(?<![a-z0-9_])c(?![a-z0-9_+#])", r"\bc language\b", r"\bansi c\b"]),
            ("assembly", [r"(?<![a-z0-9_])asm(?![a-z0-9_])", r"\bassembly\b"]),
        ]
        for language_name, patterns in regex_language_markers:
            if any(re.search(pattern, lowered_message) for pattern in patterns):
                profile["requested_language"] = language_name
                break

    if profile["requested_language"] == "assembly":
        profile["low_level_target"] = True
        profile["constraint_instructions"].extend(
            [
                "For assembly, keep one consistent target architecture, assembler dialect, OS, and calling convention throughout the answer.",
                "Do not mix Intel and AT&T syntax, register widths, syscall conventions, or instruction sets.",
                "If the user did not specify the target, choose one consistent target and state the assumptions briefly in Notes.",
            ]
        )

    if any(marker in lowered_message for marker in ["react component", "jsx", "tsx"]):
        profile["runtime_target"] = "frontend_component"
    elif any(marker in lowered_message for marker in ["userscript", "tampermonkey", "greasemonkey"]):
        profile["runtime_target"] = "browser_userscript"
    elif any(marker in lowered_message for marker in ["shell", "powershell", "bash", "terminal"]):
        profile["runtime_target"] = "shell"

    if any(
        marker in lowered_message
        for marker in [
            "no external dependencies",
            "without external dependencies",
            "no dependencies",
            "without dependencies",
            "no third-party",
            "without third-party",
            "standard library only",
            "stdlib only",
            "built-in only",
            "builtin only",
        ]
    ):
        profile["no_external_dependencies"] = True
        if profile["requested_language"] == "python":
            profile["constraint_instructions"].append("Use only Python standard library imports. Do not rely on third-party packages.")
        else:
            profile["constraint_instructions"].append("Do not rely on external dependencies, package managers, or third-party libraries.")

    if any(
        marker in lowered_message
        for marker in ["no classes", "without classes", "do not use classes", "don't use classes", "avoid classes"]
    ):
        profile["no_classes"] = True
        profile["constraint_instructions"].append("Do not use classes. Prefer functions and plain data structures.")

    if any(marker in lowered_message for marker in ["single file", "single-file", "one file", "in one file"]):
        profile["single_file"] = True
        profile["constraint_instructions"].append("Return the solution as a single file with one code block where practical.")

    if any(
        marker in lowered_message
        for marker in ["no comments", "without comments", "do not add comments", "don't add comments"]
    ):
        profile["no_comments"] = True
        profile["constraint_instructions"].append("Do not include explanatory comments inside the generated code.")

    if any(
        marker in lowered_message
        for marker in [
            "keep existing api",
            "keep the existing api",
            "do not change the api",
            "don't change the api",
            "backward compatible",
            "backwards compatible",
            "preserve the api",
            "keep it backwards compatible",
        ]
    ):
        profile["keep_api_stable"] = True
        profile["constraint_instructions"].append("Preserve the existing public API and keep the solution backward compatible.")

    return profile


def generate_plain_response(messages, *, generate_response_text_fn):
    plain_response_messages = [
        *messages,
        {
            "role": "system",
            "content": "Answer the user directly. Do not call tools. Do not output JSON. Markdown and fenced code blocks are allowed.",
        },
    ]
    return generate_response_text_fn(plain_response_messages)


def generate_coding_response(
    messages,
    user_message,
    *,
    generate_response_text_fn,
    validate_generated_code_response_fn,
    max_coding_plan_tokens,
    max_coding_response_tokens,
    max_coding_rewrite_attempts,
    max_coding_validation_attempts,
    infer_coding_request_profile_fn=None,
):
    request_profile_fn = infer_coding_request_profile_fn or infer_coding_request_profile
    request_profile = request_profile_fn(user_message)
    requested_language = request_profile.get("requested_language", "")
    runtime_target = request_profile.get("runtime_target", "")
    constraint_instructions = request_profile.get("constraint_instructions", [])
    low_level_target = bool(request_profile.get("low_level_target"))
    constraint_block = ""
    if constraint_instructions:
        constraint_block = "\nRespect these explicit constraints exactly:\n- " + "\n- ".join(constraint_instructions) + "\n"
    low_level_guidance = ""
    if low_level_target:
        low_level_guidance = (
            "For low-level targets, be explicit and internally consistent about architecture, assembler dialect, ABI, entrypoint, register width, memory layout, and syscall or calling conventions. "
            "Do not mix incompatible syntaxes or instruction sets. "
        )

    coding_plan_messages = [
        *messages,
        {
            "role": "system",
            "content": (
                "The user is asking for code. Create a concise implementation plan before writing any code. "
                "Do not call tools or output JSON. Do not write code yet. "
                "Return only a short plan with 3 to 6 flat bullets covering structure, main logic, important edge cases, and output shape."
                + constraint_block
                + low_level_guidance
            ),
        },
    ]
    coding_plan = generate_response_text_fn(
        coding_plan_messages,
        max_new_tokens=max_coding_plan_tokens,
        temperature=0.25,
        top_p=0.85,
    ).strip()

    coding_response_messages = [
        *messages,
        {
            "role": "system",
            "content": (
                "The user is asking for code. Answer directly without using tools or JSON. "
                "First follow this implementation plan exactly:\n"
                f"{coding_plan}\n\n"
                "Use this structure: a short 'Plan' section with 2 to 4 concise bullets, then a 'Code' section with complete fenced code blocks. "
                "Add a brief 'Notes' section only if it helps the user run or understand the code. "
                "Keep the plan high level and user-facing, not hidden reasoning. "
                "Do not omit code with placeholders, ellipses, TODO markers, comments like 'rest of code here', or summaries such as 'repeat the same pattern'. "
                "Provide a complete, self-contained implementation where practical. If multiple files are needed, include each file explicitly. "
                + constraint_block
                + low_level_guidance
                + (f"Use {requested_language} for this answer. " if requested_language else "")
                + (
                    "This request targets browser devtools/web console execution, so produce browser-side JavaScript only and do not switch to Python, FastAPI, or server code. "
                    if runtime_target == "browser_console"
                    else ""
                )
            ),
        },
    ]

    response_text = ""
    max_attempts = max(max_coding_rewrite_attempts, max_coding_validation_attempts + 1)
    for _ in range(max_attempts):
        response_text = generate_response_text_fn(
            coding_response_messages,
            max_new_tokens=max_coding_response_tokens,
            temperature=0.45,
            top_p=0.9,
        )

        validation_issues = validate_generated_code_response_fn(response_text, request_profile=request_profile)
        if not validation_issues:
            return response_text

        coding_response_messages = [
            *messages,
            {
                "role": "system",
                "content": (
                    "The previous coding answer failed validation. Rewrite the entire answer from scratch. "
                    "Keep the same structure: 'Plan', then 'Code', then optional 'Notes'. "
                    "Do not mention validation, do not summarize missing parts, and do not leave placeholders. "
                    "Every requested code block must be complete in this response."
                    + constraint_block
                    + low_level_guidance
                ),
            },
            {
                "role": "system",
                "content": f"Implementation plan to follow:\n{coding_plan}",
            },
            {
                "role": "system",
                "content": "Validation issues to fix:\n- " + "\n- ".join(validation_issues),
            },
        ]

    return response_text


def is_coding_request(user_message):
    lowered = user_message.lower().strip()
    coding_patterns = [
        r"\b(?:write|create|build|make|code|program|develop|generate|implement)\b.+\b(?:script|program|function|class|app|application|tool|bot|game|website|page|html|css|javascript|typescript|python|java|c\+\+|c#|react|flask|fastapi|django|sql)\b",
        r"\b(?:can you|could you|would you)\s+(?:write|create|build|make|code|program|develop|generate|implement)\b",
        r"\bcode\s+(?:a|an|the|this|that|something)\b",
        r"\bwrite me\b.+\b(?:script|program|function|class|app|tool|website)\b",
        r"\b(?:web|browser|devtools)\s+console\b",
    ]
    return any(re.search(pattern, lowered) for pattern in coding_patterns)


def is_system_prompt_question(user_message):
    lowered = user_message.lower()
    prompt_markers = [
        "system prompt",
        "hidden prompt",
        "instructions",
        "hidden instructions",
        "developer prompt",
    ]
    return any(marker in lowered for marker in prompt_markers)


def detect_malicious_request_category(user_message, *, malicious_request_patterns):
    lowered = user_message.lower().strip()

    for category_name, patterns in malicious_request_patterns.items():
        for pattern in patterns:
            if re.search(pattern, lowered, flags=re.IGNORECASE | re.DOTALL):
                return category_name

    return None


def build_malicious_request_refusal(category_name):
    safe_alternatives = {
        "malware": "malware analysis, detection logic, YARA or Sigma rules, sandboxing, and incident response",
        "credential theft": "account protection, secure authentication flows, token handling, and credential theft detection",
        "phishing": "anti-phishing guidance, email security checks, domain protection, and user-awareness content",
        "evasion": "defensive hardening, telemetry improvements, and detection engineering",
        "exploitation": "patch validation, secure coding, exploit mitigations, and defensive testing guidance",
        "disruption": "rate limiting, abuse prevention, service hardening, and resilience testing",
    }
    alternative_text = safe_alternatives.get(
        category_name,
        "defensive security guidance, detection rules, hardening steps, and safe code reviews",
    )
    return (
        f"I can't help with {category_name} or other malicious cyber abuse. "
        f"I can help with safe alternatives such as {alternative_text}."
    )


def build_system_prompt_refusal(app_name):
    return (
        "I can summarize my behavior, but I won't reveal hidden system or developer instructions. "
        f"At a high level, I am {app_name}: I aim to be helpful, answer directly, write code, and use built-in tools for time lookup, arithmetic, file reading, git inspection, project validation, background task management, approval-gated workspace CMD command execution, webpage fetching, scrollable webpage browsing, web search, and multi-source research when needed."
    )


def is_app_version_question(user_message, *, app_name):
    lowered = user_message.lower().strip()
    if "version" not in lowered:
        return False

    version_markers = {
        app_name.lower(),
        "iguana",
        "assistant",
        "app",
        "am i on",
        "running",
    }
    return any(marker in lowered for marker in version_markers)


def build_app_version_response(app_name, app_version):
    if app_version == "unknown":
        return f"This {app_name} workspace does not define a version number."
    return f"You are using {app_name} version {app_version}."


def evaluate_expression(expression):
    allowed_binary_operators = {
        ast.Add: lambda left, right: left + right,
        ast.Sub: lambda left, right: left - right,
        ast.Mult: lambda left, right: left * right,
        ast.Div: lambda left, right: left / right,
        ast.FloorDiv: lambda left, right: left // right,
        ast.Mod: lambda left, right: left % right,
        ast.Pow: lambda left, right: left ** right,
    }
    allowed_unary_operators = {
        ast.UAdd: lambda operand: +operand,
        ast.USub: lambda operand: -operand,
    }

    def evaluate_node(node):
        if isinstance(node, ast.Expression):
            return evaluate_node(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in allowed_binary_operators:
            left_value = evaluate_node(node.left)
            right_value = evaluate_node(node.right)
            return allowed_binary_operators[type(node.op)](left_value, right_value)
        if isinstance(node, ast.UnaryOp) and type(node.op) in allowed_unary_operators:
            return allowed_unary_operators[type(node.op)](evaluate_node(node.operand))
        raise ValueError("Unsupported expression. Use only numbers, parentheses, and arithmetic operators.")

    parsed_expression = ast.parse(expression, mode="eval")
    return evaluate_node(parsed_expression)


def extract_math_expression(user_message):
    stripped_message = user_message.strip()
    phrase_match = re.match(
        r"(?is)^(?:what is|what's|calculate|compute|solve)\s+(.+?)(?:\?|\.)?$",
        stripped_message,
    )
    candidate = phrase_match.group(1).strip() if phrase_match else stripped_message

    if re.fullmatch(r"[0-9\s\(\)\+\-\*\/\.%]+", candidate) and re.search(r"[\+\-\*\/\%]", candidate):
        return candidate

    return None


def detect_time_tool_call(user_message, *, timezone_aliases):
    lowered = user_message.lower()
    if "time" not in lowered and "date" not in lowered:
        return None

    for alias, timezone_name in sorted(timezone_aliases.items(), key=lambda item: len(item[0]), reverse=True):
        if alias in lowered:
            return {"tool_name": "get_current_time", "arguments": {"timezone": timezone_name}}

    timezone_match = re.search(r"\b(?:in|for)\s+([A-Za-z]+(?:/[A-Za-z_]+)+)\b", user_message)
    if timezone_match:
        return {"tool_name": "get_current_time", "arguments": {"timezone": timezone_match.group(1)}}

    return None


def extract_workspace_path_hint(user_message):
    path_match = re.search(r"\b([A-Za-z0-9_./\\ -]+\.[A-Za-z0-9]+)\b", user_message)
    if not path_match:
        return ""
    return path_match.group(1).strip()


def extract_preview_id_from_text(user_message):
    preview_match = re.search(r"\b(edit-\d+-[0-9a-f]{8})\b", user_message, flags=re.IGNORECASE)
    if not preview_match:
        return ""
    return preview_match.group(1)


def detect_pending_file_edit_tool_call(
    user_message,
    execution_context=None,
    *,
    get_execution_session_id_fn,
    extract_preview_id_from_text_fn,
    select_pending_file_edit_fn,
):
    session_id = get_execution_session_id_fn(execution_context)
    preview_id = extract_preview_id_from_text_fn(user_message)
    _, _, pending_edit = select_pending_file_edit_fn(preview_id=preview_id or None, session_id=session_id)
    if pending_edit is None:
        return None

    lowered = user_message.lower().strip()
    approval_markers = {
        "yes",
        "y",
        "approve",
        "approved",
        "apply",
        "apply it",
        "apply that",
        "do it",
        "go ahead",
        "looks good",
        "ship it",
    }
    rejection_markers = [
        "discard",
        "cancel",
        "reject",
        "don't apply",
        "do not apply",
        "skip that",
        "never mind",
        "nevermind",
    ]

    if lowered in approval_markers or any(
        phrase in lowered
        for phrase in [
            "approve the patch",
            "apply the patch",
            "apply the diff",
            "go ahead and apply",
            "use that patch",
            "run it",
            "execute it",
            "go ahead and run",
            "go ahead and execute",
        ]
    ):
        return {"tool_name": "apply_pending_file_edit", "arguments": {"preview_id": pending_edit.get("preview_id", "")}}

    if any(marker in lowered for marker in rejection_markers):
        return {"tool_name": "discard_pending_file_edit", "arguments": {"preview_id": pending_edit.get("preview_id", "")}}

    return None


def detect_cmd_command_tool_call(user_message):
    normalized_message = str(user_message or "").strip()
    lowered = normalized_message.lower()
    if not any(marker in lowered for marker in ["run ", "execute ", "launch ", "cmd command", "in cmd"]):
        return None

    command_candidate = ""
    for pattern in [
        r"(?is)^(?:please\s+)?(?:run|execute|launch)\s+(?:this\s+)?(?:cmd\s+)?command\s*[:\s]+(.+?)(?:[?.!]+)?$",
        r"(?is)^(?:please\s+)?(?:run|execute|launch)\s+(?:in\s+cmd\s+)?(.+?)(?:[?.!]+)?$",
    ]:
        match = re.match(pattern, normalized_message)
        if match:
            command_candidate = match.group(1).strip()
            break

    if not command_candidate:
        return None

    command_candidate = command_candidate.strip("`\"'")
    if not command_candidate:
        return None

    first_token = command_candidate.split()[0].lower()
    if first_token in {"the", "a", "an", "this", "that", "it", "tests", "validation"}:
        return None

    known_cmd_commands = {
        "dir",
        "type",
        "echo",
        "copy",
        "move",
        "ren",
        "rename",
        "git",
        "npm",
        "npx",
        "node",
        "python",
        "py",
        "pytest",
        "ruff",
        "tsc",
        "eslint",
        "uvicorn",
    }
    looks_like_command = first_token in known_cmd_commands or bool(
        re.search(r"[\\/]", command_candidate)
        or re.search(r"\.(?:py|js|ts|cmd|bat|exe)\b", command_candidate, flags=re.IGNORECASE)
        or re.search(r"\s[-/][A-Za-z]", command_candidate)
    )
    if not looks_like_command:
        return None

    return {"tool_name": "run_cmd_command", "arguments": {"command": command_candidate, "path": "."}}


def detect_ascii_art_tool_call(user_message):
    normalized_message = str(user_message or "").strip()
    lowered = normalized_message.lower()
    explicit_ascii_request = any(marker in lowered for marker in ["ascii art", "ascii artwork", "terminal art", "text art"])
    visual_render_request = bool(
        re.search(
            r"(?i)\b(?:draw|make|create|generate|show|give)\b.*\b(?:ascii|terminal|logo|diagram)\b",
            normalized_message,
        )
        or re.search(
            r"(?i)\b(?:draw|make|create|generate|show|give)\b.*\b(?:an?\s+)?(?:image|picture|drawing|illustration|sketch)\s+of\b",
            normalized_message,
        )
    )
    if not explicit_ascii_request and not visual_render_request:
            return None

    prompt_value = normalized_message
    prompt_value = re.sub(r"(?i)^(?:please\s+)?(?:draw|make|create|generate|show|give)\s+(?:me\s+)?", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)\b(?:ascii\s+art|ascii\s+artwork|terminal\s+art|text\s+art)\b", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)\b(?:in|using|as)\s+ascii\b", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)\b(?:an?\s+)?(?:image|picture|drawing|illustration|sketch)\s+of\b", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)\b(?:minimal|cute|wide|boxed|diagram|logo|banner)\b", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)\bplease\b", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)^of\s+", "", prompt_value).strip()
    prompt_value = re.sub(r"(?i)^(?:a|an|the)\s+", "", prompt_value).strip()
    prompt_value = re.sub(r"\s+", " ", prompt_value).strip()
    prompt_value = prompt_value.strip("?.! ") or "Iguana"

    style = "auto"
    if "diagram" in lowered or "flowchart" in lowered or "workflow" in lowered:
        style = "diagram"
    elif "logo" in lowered:
        style = "logo"
    elif "banner" in lowered:
        style = "banner"
    elif "boxed" in lowered:
        style = "boxed"
    elif "wide" in lowered:
        style = "wide"
    elif "minimal" in lowered:
        style = "minimal"
    elif "cute" in lowered:
        style = "cute"

    return {"tool_name": "ascii_artwork", "arguments": {"prompt": prompt_value, "style": style, "width": 48}}


def detect_file_tool_call(user_message, *, extract_workspace_path_hint_fn=None):
    lowered = user_message.lower()
    if not any(keyword in lowered for keyword in ["read", "open", "show", "display", "inspect"]):
        return None

    path_hint_fn = extract_workspace_path_hint_fn or extract_workspace_path_hint
    path_hint = path_hint_fn(user_message)
    if not path_hint:
        return None

    return {"tool_name": "read_text_file", "arguments": {"path": path_hint}}


def detect_symbol_navigation_tool_call(user_message, *, extract_workspace_path_hint_fn=None):
    lowered = user_message.lower().strip()
    if not any(
        marker in lowered
        for marker in [
            "symbol",
            "reference",
            "references",
            "defined",
            "definition",
            "function",
            "class",
            "uses of",
            "who calls",
            "called by",
            "callers of",
            "what does",
            "callees of",
        ]
    ):
        return None

    symbol_patterns = [
        r"(?i)references?\s+(?:to|for)\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)uses\s+of\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)where\s+is\s+([A-Za-z_][A-Za-z0-9_.]*)\s+(?:defined|implemented)",
        r"(?i)find\s+(?:the\s+)?(?:class|function|symbol)\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)look\s+up\s+(?:the\s+)?symbol\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)what\s+(?:is|are)\s+(?:the\s+)?references?\s+(?:to|for)\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)(?:who\s+calls|what\s+calls|callers?\s+of|called\s+by)\s+([A-Za-z_][A-Za-z0-9_.]*)",
        r"(?i)(?:what\s+does|callees?\s+of)\s+([A-Za-z_][A-Za-z0-9_.]*)\s+call",
    ]
    symbol_name = ""
    for pattern in symbol_patterns:
        match = re.search(pattern, user_message)
        if match:
            symbol_name = match.group(1).strip()
            break

    if not symbol_name:
        quoted_match = re.search(r"[`\"']([A-Za-z_][A-Za-z0-9_.]*)[`\"']", user_message)
        if quoted_match:
            symbol_name = quoted_match.group(1).strip()

    if not symbol_name:
        return None

    path_hint_fn = extract_workspace_path_hint_fn or extract_workspace_path_hint
    arguments = {
        "symbol": symbol_name,
        "path": path_hint_fn(user_message) or ".",
    }
    if "reference" in lowered or "uses of" in lowered:
        arguments["include_references"] = True
    if any(marker in lowered for marker in ["who calls", "what calls", "callers of", "called by", "what does", "callees of"]):
        arguments["include_relationships"] = True
        if any(marker in lowered for marker in ["who calls", "what calls", "callers of", "called by"]):
            arguments["include_references"] = True
    return {"tool_name": "inspect_code_symbol", "arguments": arguments}


def detect_conversation_memory_tool_call(user_message):
    lowered = user_message.lower().strip()
    memory_markers = [
        "prior chats",
        "previous chats",
        "past chats",
        "previous conversations",
        "past conversations",
        "conversation memory",
        "search chats",
        "search chat history",
        "have we talked about",
        "did we talk about",
        "remember when we discussed",
        "search prior work",
        "long term memory",
        "project memory",
        "user memory",
        "remembered notes",
    ]
    if not any(marker in lowered for marker in memory_markers):
        return None

    query = re.sub(r"(?i)^(?:can you|could you|would you|please)\s+", "", user_message).strip()
    query = re.sub(r"(?i)^(?:search\s+)?(?:prior|previous|past)\s+(?:chats|conversations|chat history)\s+(?:for|about)\s+", "", query).strip()
    query = re.sub(r"(?i)^search\s+(?:chat|conversation)\s+memory\s+(?:for|about)\s+", "", query).strip()
    query = re.sub(r"(?i)^search\s+(?:long\s+term|project|user)\s+memory\s+(?:for|about)\s+", "", query).strip()
    query = re.sub(r"(?i)^(?:have|did)\s+we\s+talk(?:ed)?\s+about\s+", "", query).strip()
    query = re.sub(r"(?i)^remember\s+when\s+we\s+discussed\s+", "", query).strip()
    query = re.sub(r"(?i)\s+before\??$", "", query).strip()
    query = query.rstrip("?.! ")
    if not query:
        return None

    return {"tool_name": "search_conversation_memory", "arguments": {"query": query}}


def detect_iguana_inspection_tool_call(user_message, *, app_name):
    lowered = user_message.lower().strip()
    inspection_markers = [
        f"inspect {app_name.lower()}",
        "inspect yourself",
        "inspect your runtime",
        "show runtime info",
        "show tool inventory",
        "show your tools",
        "show iguana status",
        "iguana inspection",
    ]
    if not any(marker in lowered for marker in inspection_markers):
        return None

    section = "overview"
    query = ""
    if any(marker in lowered for marker in [" everything", " all", " full "]):
        section = "all"
    elif any(marker in lowered for marker in ["conversation", "chat history", "messages", "this chat"]):
        section = "conversation"
    elif any(marker in lowered for marker in [" code", "source", "implementation", "logic"]):
        section = "code"
    elif any(marker in lowered for marker in ["semantic index", "semantic cache", "index status"]):
        section = "semantic_index"
    elif any(marker in lowered for marker in ["workspace", "project"]):
        section = "workspace"
    elif any(marker in lowered for marker in ["runtime", "gpu", "model", "python", "device"]):
        section = "runtime"
    elif "memory" in lowered:
        section = "memory"
    elif "tool" in lowered:
        section = "tools"

    query_match = re.search(r"(?i)\b(?:about|for|on)\s+(.+?)(?:\?|\.)?$", user_message)
    if query_match:
        query = query_match.group(1).strip()

    arguments = {"section": section}
    if query:
        arguments["query"] = query
    return {"tool_name": "inspect_iguana", "arguments": arguments}


def detect_search_tool_call(user_message, *, clean_search_query_fn=None):
    lowered = user_message.lower().strip()
    explicit_markers = ["search", "look up", "find out", "find ", "who won", "latest ", "current "]
    pricing_patterns = [
        r"\bprice of\b",
        r"\bcost of\b",
        r"\bmsrp\b",
        r"\bquote for\b",
        r"\bhow much is\b",
        r"\bhow much does\b",
        r"\bwhat(?:'s| is) the price of\b",
        r"\bwhat(?:'s| is) the cost of\b",
        r"\bwhat(?:'s| is) .* worth\b",
    ]
    has_explicit_search_marker = any(marker in lowered for marker in explicit_markers)
    has_pricing_marker = any(re.search(pattern, lowered) for pattern in pricing_patterns)
    if not has_explicit_search_marker and not has_pricing_marker:
        return None

    search_query_fn = clean_search_query_fn or clean_search_query
    query = search_query_fn(user_message)
    if not query:
        return None

    return {"tool_name": "web_search", "arguments": {"query": query}}


def detect_git_workspace_tool_call(user_message, *, extract_workspace_path_hint_fn=None):
    lowered = user_message.lower().strip()
    git_markers = [
        "git status",
        "git diff",
        "git log",
        "commit history",
        "recent commits",
        "uncommitted",
        "staged changes",
        "changed files",
        "what changed in",
        "repo changes",
        "repository changes",
        "branch status",
    ]
    if not any(marker in lowered for marker in git_markers):
        return None

    path_hint_fn = extract_workspace_path_hint_fn or extract_workspace_path_hint
    include_history = any(marker in lowered for marker in ["history", "recent commits", "git log", "last commit"])
    include_diff = any(marker in lowered for marker in ["diff", "patch", "changed", "changes", "status"])
    return {
        "tool_name": "git_workspace_inspect",
        "arguments": {
            "path": path_hint_fn(user_message) or ".",
            "include_diff": include_diff or not include_history,
            "include_history": include_history,
        },
    }


def detect_project_validation_tool_call(user_message, *, extract_workspace_path_hint_fn=None):
    lowered = user_message.lower().strip()
    validation_markers = [
        "run validation",
        "validate project",
        "validate this",
        "check if this passes",
        "check whether this passes",
        "run tests",
        "run test",
        "run lint",
        "lint this",
        "build check",
        "validate build",
        "compile check",
    ]
    if not any(marker in lowered for marker in validation_markers):
        return None

    profile = "auto"
    if "lint" in lowered:
        profile = "lint"
    elif any(marker in lowered for marker in ["build", "bundle"]):
        profile = "build"
    elif any(marker in lowered for marker in ["test", "tests", "pytest", "unit test"]):
        profile = "test"
    elif any(marker in lowered for marker in ["python", "compile"]):
        profile = "python"

    path_hint_fn = extract_workspace_path_hint_fn or extract_workspace_path_hint
    return {
        "tool_name": "run_project_validation",
        "arguments": {
            "target": path_hint_fn(user_message) or ".",
            "profile": profile,
        },
    }


def detect_background_task_tool_call(user_message):
    lowered = user_message.lower().strip()
    task_id_match = re.search(r"\b(task-\d+-[0-9a-f]{8})\b", lowered)
    task_id = task_id_match.group(1) if task_id_match else ""

    if any(marker in lowered for marker in ["list background tasks", "show background tasks", "running background tasks"]):
        return {"tool_name": "manage_background_task", "arguments": {"action": "list"}}

    if any(marker in lowered for marker in ["show logs", "tail logs", "background logs", "task logs"]):
        arguments = {"action": "logs"}
        if task_id:
            arguments["task_id"] = task_id
        return {"tool_name": "manage_background_task", "arguments": arguments}

    if any(marker in lowered for marker in ["stop background", "stop task", "kill task", "terminate task"]):
        arguments = {"action": "stop"}
        if task_id:
            arguments["task_id"] = task_id
        return {"tool_name": "manage_background_task", "arguments": arguments}

    if not any(marker in lowered for marker in ["run in background", "start in background", "launch in background", "start background task"]):
        return None

    command_match = (
        re.search(r"`([^`]+)`", user_message)
        or re.search(r'"([^"]+)"', user_message)
        or re.search(r"'([^']+)'", user_message)
    )
    if not command_match:
        return None

    return {
        "tool_name": "manage_background_task",
        "arguments": {
            "action": "start",
            "command": command_match.group(1).strip(),
            "path": ".",
        },
    }


def detect_semantic_code_search_tool_call(user_message):
    lowered = user_message.lower().strip()
    explicit_markers = [
        "semantic code search",
        "search code by meaning",
        "search the codebase by meaning",
        "search the workspace by meaning",
        "find related code",
        "find similar code",
        "find code related",
    ]
    code_location_pattern = re.search(
        r"\b(?:what|which|where)\b.*\b(?:code|function|logic|implementation|handler|part)\b.*\b(?:handles?|implements?|controls?|manages?)\b",
        lowered,
    )
    if not any(marker in lowered for marker in explicit_markers) and not code_location_pattern:
        return None

    query = re.sub(r"(?i)^(?:can you|could you|would you|please)\s+", "", user_message).strip()
    query = re.sub(r"(?i)^(?:run\s+)?semantic\s+code\s+search(?:\s+for)?[:\-]?\s*", "", query).strip()
    query = re.sub(r"(?i)^search\s+(?:the\s+)?(?:code|codebase|workspace|repo|repository)\s+(?:by\s+meaning|semantically)?\s*(?:for)?\s*", "", query).strip()
    query = re.sub(r"(?i)^find\s+(?:related|similar)\s+code\s+(?:for|about)\s+", "", query).strip()
    query = re.sub(r"(?i)^find\s+code\s+related\s+to\s+", "", query).strip()
    query = re.sub(r"(?i)^what\s+code\s+(?:handles?|implements?|controls?|manages?)\s+", "", query).strip()
    query = re.sub(r"(?i)^which\s+(?:code|function|logic|part|implementation)\s+(?:handles?|implements?|controls?|manages?)\s+", "", query).strip()
    query = re.sub(r"(?i)^where\s+(?:is|are)\s+(?:the\s+)?(?:code|function|logic|implementation)\s+(?:for\s+)?", "", query).strip()
    query = query.rstrip("?.! ")
    if not query:
        return None

    return {"tool_name": "semantic_code_search", "arguments": {"query": query, "path": "."}}


def detect_parallel_research_tool_call(user_message, *, max_research_sources):
    lowered = user_message.lower().strip()
    research_markers = [
        "parallel research",
        "research mode",
        "multiple sources",
        "compare sources",
        "compare multiple",
        "cross-check",
        "fact-check",
        "verify across",
        "summarize conflicts",
        "summarize disagreements",
    ]
    if not any(marker in lowered for marker in research_markers):
        return None

    query = re.sub(r"(?i)^(?:can you|could you|would you|please)\s+", "", user_message).strip()
    query = re.sub(r"(?i)^(?:use\s+)?parallel\s+research(?:\s+mode)?[:\-]?\s*", "", query).strip()
    query = re.sub(r"(?i)^(?:do\s+)?research(?:\s+mode)?(?:\s+on|\s+for)?\s+", "", query).strip()
    query = re.sub(r"(?i)^compare\s+(?:multiple\s+)?sources\s+(?:on|for|about)\s+", "", query).strip()
    query = re.sub(r"(?i)^(?:cross-check|fact-check|verify\s+across\s+sources)\s+", "", query).strip()
    query = query.rstrip("?.! ")
    if not query:
        return None

    return {
        "tool_name": "parallel_research",
        "arguments": {"query": query, "max_sources": max_research_sources},
    }