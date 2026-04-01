import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


def extract_fenced_code_blocks(response_text):
    code_blocks = []
    for match in re.finditer(r"```([^\n`]*)\n([\s\S]*?)```", response_text):
        language = match.group(1).strip().lower()
        code = match.group(2).strip("\n")
        if not code.strip():
            continue

        code_blocks.append({"language": language, "code": code})

    return code_blocks


def normalize_code_block_language(language, code):
    normalized_language = (language or "").strip().lower()
    language_aliases = {
        "py": "python",
        "python3": "python",
        "js": "javascript",
        "ts": "typescript",
        "c++": "cpp",
        "cc": "cpp",
        "cxx": "cpp",
        "hpp": "cpp",
        "hxx": "cpp",
        "cs": "csharp",
        "c#": "csharp",
        "csharp": "csharp",
        "rb": "ruby",
        "kt": "kotlin",
        "kts": "kotlin",
        "asm": "assembly",
        "s": "assembly",
        "x86asm": "assembly",
        "x64asm": "assembly",
        "yml": "yaml",
    }
    normalized_language = language_aliases.get(normalized_language, normalized_language)
    if normalized_language:
        return normalized_language

    stripped_code = code.lstrip()
    python_markers = ("def ", "class ", "import ", "from ", "if __name__ ==", "async def ")
    if stripped_code.startswith(python_markers):
        return "python"
    if stripped_code.startswith("{") or stripped_code.startswith("["):
        return "json"
    return ""


def trim_validation_output(output_text, max_validation_output_chars):
    normalized_output = str(output_text or "").strip()
    if not normalized_output:
        return "No validator output was captured."
    if len(normalized_output) > max_validation_output_chars:
        return normalized_output[:max_validation_output_chars].rstrip() + "\n... [truncated]"
    return normalized_output


def command_exists(command_name):
    return shutil.which(command_name) is not None


def run_validation_command(command, max_validation_output_chars, cwd=None, timeout_seconds=20):
    completed_process = subprocess.run(
        command,
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
    )
    command_output = (completed_process.stderr or "").strip() or (completed_process.stdout or "").strip()
    return completed_process.returncode == 0, trim_validation_output(command_output, max_validation_output_chars)


def run_first_available_validation_command(command_variants, max_validation_output_chars, cwd=None, timeout_seconds=20):
    for command in command_variants:
        if not command or not command[0]:
            continue
        if not command_exists(command[0]):
            continue
        return run_validation_command(command, max_validation_output_chars, cwd=cwd, timeout_seconds=timeout_seconds)
    return None


def find_unbalanced_delimiter(code, opening_char, closing_char):
    depth = 0
    for character in code:
        if character == opening_char:
            depth += 1
        elif character == closing_char:
            depth -= 1
            if depth < 0:
                return f"Unexpected '{closing_char}' before a matching '{opening_char}'."

    if depth != 0:
        return f"Unbalanced '{opening_char}{closing_char}' delimiters detected."
    return ""


def run_static_language_validation(normalized_language, code):
    static_issues = []
    for opening_char, closing_char in [("(", ")"), ("[", "]"), ("{", "}")]:
        delimiter_issue = find_unbalanced_delimiter(code, opening_char, closing_char)
        if delimiter_issue:
            static_issues.append(delimiter_issue)
            break

    import_lines = []
    for line in code.splitlines():
        stripped_line = line.strip()
        if normalized_language == "python" and stripped_line.startswith(("import ", "from ")):
            import_lines.append(stripped_line)
        elif normalized_language in {"javascript", "typescript"} and stripped_line.startswith(("import ", "export ")):
            import_lines.append(stripped_line)

    duplicate_imports = sorted({line for line in import_lines if import_lines.count(line) > 1})
    if duplicate_imports:
        static_issues.append("Duplicate import lines detected: " + ", ".join(duplicate_imports[:3]))

    return static_issues


def should_run_snippet_tests(normalized_language, code):
    if normalized_language != "python":
        return False
    lowered_code = code.lower()
    return any(marker in lowered_code for marker in ["def test_", "class test", "unittest", "pytest"])


def run_standalone_code_validations(
    normalized_language,
    code,
    runtime_root,
    max_validation_output_chars,
    python_executable=None,
):
    validation_results = []
    static_issues = run_static_language_validation(normalized_language, code)
    if static_issues:
        validation_results.append(("compile", False, "\n".join(static_issues)))
        return validation_results

    validation_root = Path(runtime_root) / "validation"
    validation_root.mkdir(parents=True, exist_ok=True)

    if normalized_language == "python":
        executable = os.fspath(Path(python_executable or os.fspath(Path(os.sys.executable))))
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.py"
            temp_file.write_text(code, encoding="utf-8")
            compile_ok, compile_output = run_validation_command(
                [executable, "-m", "py_compile", temp_file.name],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "py_compile passed."))

            if command_exists("ruff"):
                lint_ok, lint_output = run_validation_command(["ruff", "check", temp_file.name], max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "ruff check passed."))

            if should_run_snippet_tests(normalized_language, code) and command_exists("pytest"):
                test_ok, test_output = run_validation_command(["pytest", "-q", temp_file.name], max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("tests", test_ok, test_output if not test_ok else "pytest passed."))

        return validation_results

    if normalized_language == "javascript":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.js"
            temp_file.write_text(code, encoding="utf-8")
            if command_exists("node"):
                compile_ok, compile_output = run_validation_command(["node", "--check", temp_file.name], max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "node --check passed."))
            if command_exists("eslint"):
                lint_ok, lint_output = run_validation_command(["eslint", temp_file.name], max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "eslint passed."))
        return validation_results

    if normalized_language == "typescript":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_suffix = ".tsx" if re.search(r"<[A-Za-z][^>]*>", code) else ".ts"
            temp_file = Path(temp_dir) / f"generated_snippet{temp_suffix}"
            temp_file.write_text(code, encoding="utf-8")
            if command_exists("tsc"):
                compile_command = ["tsc", "--noEmit", "--pretty", "false"]
                if temp_suffix == ".tsx":
                    compile_command.extend(["--jsx", "react-jsx"])
                compile_command.append(temp_file.name)
                compile_ok, compile_output = run_validation_command(compile_command, max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "tsc passed."))
            if command_exists("eslint"):
                lint_ok, lint_output = run_validation_command(["eslint", temp_file.name], max_validation_output_chars, cwd=temp_dir)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "eslint passed."))
        return validation_results

    if normalized_language == "css":
        validation_results.append(("compile", True, "Static CSS delimiter validation passed."))
        return validation_results

    if normalized_language == "c":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.c"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [
                    ["clang", "-fsyntax-only", temp_file.name],
                    ["gcc", "-fsyntax-only", temp_file.name],
                    ["cl", "/nologo", "/Zs", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: no C compiler was detected; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "C syntax check passed."))

            lint_result = run_first_available_validation_command(
                [
                    ["clang-tidy", temp_file.name, "--"],
                    ["cppcheck", "--enable=warning,style", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if lint_result is None:
                validation_results.append(("lint", True, "Skipped: no C linter was detected."))
            else:
                lint_ok, lint_output = lint_result
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "C lint passed."))
        return validation_results

    if normalized_language == "cpp":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.cpp"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [
                    ["clang++", "-fsyntax-only", temp_file.name],
                    ["g++", "-fsyntax-only", temp_file.name],
                    ["cl", "/nologo", "/Zs", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: no C++ compiler was detected; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "C++ syntax check passed."))

            lint_result = run_first_available_validation_command(
                [
                    ["clang-tidy", temp_file.name, "--"],
                    ["cppcheck", "--language=c++", "--enable=warning,style", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if lint_result is None:
                validation_results.append(("lint", True, "Skipped: no C++ linter was detected."))
            else:
                lint_ok, lint_output = lint_result
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "C++ lint passed."))
        return validation_results

    if normalized_language == "csharp":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.cs"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [
                    ["csc", "/nologo", "/target:library", "/out:generated_snippet.dll", temp_file.name],
                    ["mcs", "-target:library", "-out:generated_snippet.dll", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: no C# compiler was detected; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "C# compile passed."))

            lint_result = run_first_available_validation_command(
                [
                    ["dotnet-format", "analyzers", temp_file.name],
                ],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if lint_result is None:
                validation_results.append(("lint", True, "Skipped: no C# linter was detected."))
            else:
                lint_ok, lint_output = lint_result
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "C# lint passed."))
        return validation_results

    if normalized_language == "ruby":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.rb"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [["ruby", "-c", temp_file.name]],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: Ruby is not installed; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "Ruby syntax check passed."))

            lint_result = run_first_available_validation_command(
                [["rubocop", "--format", "simple", temp_file.name]],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if lint_result is not None:
                lint_ok, lint_output = lint_result
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "Ruby lint passed."))
        return validation_results

    if normalized_language == "kotlin":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.kt"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [["kotlinc", temp_file.name, "-d", "generated_snippet.jar"]],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: Kotlin compiler not installed; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "Kotlin compile passed."))
        return validation_results

    if normalized_language == "swift":
        with tempfile.TemporaryDirectory(dir=validation_root) as temp_dir:
            temp_file = Path(temp_dir) / "generated_snippet.swift"
            temp_file.write_text(code, encoding="utf-8")
            compile_result = run_first_available_validation_command(
                [["swiftc", "-typecheck", temp_file.name]],
                max_validation_output_chars,
                cwd=temp_dir,
            )
            if compile_result is None:
                validation_results.append(("compile", True, "Skipped: Swift compiler not installed; static delimiter validation passed."))
            else:
                compile_ok, compile_output = compile_result
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "Swift typecheck passed."))
        return validation_results

    return validation_results


def extract_external_python_imports(code):
    try:
        parsed = ast.parse(code, mode="exec")
    except SyntaxError:
        return []

    stdlib_modules = getattr(sys, "stdlib_module_names", set())
    external_modules = []
    seen_modules = set()
    for node in ast.walk(parsed):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_level = alias.name.split(".", 1)[0]
                if top_level not in stdlib_modules and top_level not in seen_modules:
                    seen_modules.add(top_level)
                    external_modules.append(top_level)
        elif isinstance(node, ast.ImportFrom):
            if getattr(node, "level", 0):
                continue
            module_name = (node.module or "").split(".", 1)[0]
            if module_name and module_name not in stdlib_modules and module_name not in seen_modules:
                seen_modules.add(module_name)
                external_modules.append(module_name)

    return external_modules


def extract_external_javascript_imports(code):
    external_modules = []
    seen_modules = set()
    patterns = [
        r"(?m)^\s*import(?:[\s\S]*?)from\s+['\"]([^'\"]+)['\"]",
        r"(?m)^\s*import\s+['\"]([^'\"]+)['\"]",
        r"require\(\s*['\"]([^'\"]+)['\"]\s*\)",
    ]

    for pattern in patterns:
        for match in re.findall(pattern, code):
            if match.startswith((".", "/", "http://", "https://")):
                continue
            if match not in seen_modules:
                seen_modules.add(match)
                external_modules.append(match)

    return external_modules


def has_python_tests(workspace_root, is_ignored_workspace_path):
    workspace_root = Path(workspace_root)
    for candidate_path in workspace_root.rglob("test*.py"):
        if is_ignored_workspace_path(candidate_path):
            continue
        return True
    for candidate_path in workspace_root.rglob("*_test.py"):
        if is_ignored_workspace_path(candidate_path):
            continue
        return True
    return False


def build_temp_validation_workspace(relative_path, content, runtime_root, workspace_root, ignored_workspace_parts):
    validation_root = Path(runtime_root) / "validation"
    validation_root.mkdir(parents=True, exist_ok=True)
    temp_dir = tempfile.TemporaryDirectory(dir=validation_root)
    temp_workspace = Path(temp_dir.name) / "workspace"
    ignore_entries = tuple(sorted(set(ignored_workspace_parts) | {".venv"}))
    shutil.copytree(
        workspace_root,
        temp_workspace,
        ignore=shutil.ignore_patterns(*ignore_entries),
        dirs_exist_ok=True,
    )
    target_path = temp_workspace / relative_path
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(content, encoding="utf-8")
    return temp_dir, temp_workspace, target_path


def validate_workspace_preview(
    relative_path,
    content,
    runtime_root,
    workspace_root,
    ignored_workspace_parts,
    css_symbol_file_suffixes,
    max_validation_output_chars,
    python_executable=None,
    is_ignored_workspace_path=None,
):
    validation_results = []
    temp_dir, temp_workspace, target_path = build_temp_validation_workspace(
        relative_path,
        content,
        runtime_root,
        workspace_root,
        ignored_workspace_parts,
    )
    executable = os.fspath(Path(python_executable or os.fspath(Path(os.sys.executable))))
    is_ignored_workspace_path = is_ignored_workspace_path or (lambda _path: False)
    try:
        suffix = target_path.suffix.lower()
        relative_target_path = os.fspath(target_path.relative_to(temp_workspace))
        if suffix == ".py":
            compile_ok, compile_output = run_validation_command([executable, "-m", "py_compile", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
            validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "py_compile passed."))
            if command_exists("ruff"):
                lint_ok, lint_output = run_validation_command(["ruff", "check", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "ruff check passed."))
            else:
                validation_results.append(("lint", True, "Skipped: ruff is not installed."))
            if command_exists("pytest") and has_python_tests(temp_workspace, is_ignored_workspace_path):
                test_ok, test_output = run_validation_command(["pytest", "-q"], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("tests", test_ok, test_output if not test_ok else "pytest passed."))
            else:
                validation_results.append(("tests", True, "Skipped: no Python tests were detected."))
        elif suffix in {".js", ".mjs", ".cjs"}:
            if command_exists("node"):
                compile_ok, compile_output = run_validation_command(["node", "--check", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "node --check passed."))
            else:
                compile_issues = run_static_language_validation("javascript", content)
                validation_results.append(("compile", not compile_issues, "\n".join(compile_issues) if compile_issues else "Static JavaScript validation passed."))
            if command_exists("eslint"):
                lint_ok, lint_output = run_validation_command(["eslint", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "eslint passed."))
            else:
                validation_results.append(("lint", True, "Skipped: eslint is not installed."))
            validation_results.append(("tests", True, "Skipped: no safe JavaScript test runner is configured for preview validation."))
        elif suffix in {".ts", ".tsx"}:
            if command_exists("tsc"):
                compile_command = ["tsc", "--noEmit", "--pretty", "false"]
                if suffix == ".tsx":
                    compile_command.extend(["--jsx", "react-jsx"])
                compile_command.append(relative_target_path)
                compile_ok, compile_output = run_validation_command(compile_command, max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("compile", compile_ok, compile_output if not compile_ok else "tsc passed."))
            else:
                compile_issues = run_static_language_validation("typescript", content)
                validation_results.append(("compile", not compile_issues, "\n".join(compile_issues) if compile_issues else "Static TypeScript validation passed."))
            if command_exists("eslint"):
                lint_ok, lint_output = run_validation_command(["eslint", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "eslint passed."))
            else:
                validation_results.append(("lint", True, "Skipped: eslint is not installed."))
            validation_results.append(("tests", True, "Skipped: no safe TypeScript test runner is configured for preview validation."))
        elif suffix in css_symbol_file_suffixes:
            css_issues = run_static_language_validation("css", content)
            validation_results.append(("compile", not css_issues, "\n".join(css_issues) if css_issues else "Static CSS validation passed."))
            if command_exists("stylelint"):
                lint_ok, lint_output = run_validation_command(["stylelint", relative_target_path], max_validation_output_chars, cwd=temp_workspace)
                validation_results.append(("lint", lint_ok, lint_output if not lint_ok else "stylelint passed."))
            else:
                validation_results.append(("lint", True, "Skipped: stylelint is not installed."))
            validation_results.append(("tests", True, "Skipped: CSS files do not have an automatic test stage here."))
        else:
            validation_results.append(("compile", True, "Skipped: no compiler is configured for this file type."))
            validation_results.append(("lint", True, "Skipped: no linter is configured for this file type."))
            validation_results.append(("tests", True, "Skipped: no tests are configured for this file type."))
    finally:
        temp_dir.cleanup()

    return validation_results


def format_validation_results(validation_results, max_validation_output_chars):
    if not validation_results:
        return ["Validation:", "- No automatic validation stages were available."]

    lines = ["Validation:"]
    for stage_name, stage_ok, stage_output in validation_results:
        status_text = "passed" if stage_ok else "failed"
        lines.append(f"- {stage_name}: {status_text}")
        if stage_output:
            indented_output = trim_validation_output(stage_output, max_validation_output_chars).replace("\n", "\n  ")
            lines.append(f"  {indented_output}")
    return lines


def is_incomplete_coding_response(response_text):
    if not response_text or not response_text.strip():
        return True

    lowered_response = response_text.lower()
    incomplete_markers = [
        "todo",
        "to be implemented",
        "rest of the code",
        "rest of code",
        "omitted for brevity",
        "left as an exercise",
        "placeholder",
        "same pattern",
        "and so on",
        "continue similarly",
        "snipped",
        "truncated",
    ]
    if any(marker in lowered_response for marker in incomplete_markers):
        return True

    if response_text.count("```") % 2 != 0:
        return True

    stripped_response = response_text.rstrip()
    if stripped_response.endswith("...") or stripped_response.endswith("```"):
        return True

    return False


def validate_generated_code_response(
    response_text,
    request_profile=None,
    runtime_root=None,
    max_code_validation_issues=4,
    max_validation_output_chars=900,
    python_executable=None,
):
    validation_issues = []
    incomplete_response = is_incomplete_coding_response(response_text)

    code_blocks = extract_fenced_code_blocks(response_text)
    if not code_blocks:
        validation_issues.append("The response did not include any fenced code blocks.")
        return validation_issues[:max_code_validation_issues]

    request_profile = request_profile or {}
    requested_language = request_profile.get("requested_language", "")
    runtime_target = request_profile.get("runtime_target", "")
    normalized_languages = [
        normalize_code_block_language(block["language"], block["code"])
        for block in code_blocks
    ]
    normalized_code = "\n\n".join(block["code"] for block in code_blocks).lower()

    if requested_language and requested_language not in normalized_languages:
        validation_issues.append(
            f"The response did not include a {requested_language} code block even though the user requested that environment."
        )

    for forbidden_marker in request_profile.get("forbidden_markers", []):
        if forbidden_marker and forbidden_marker in normalized_code:
            validation_issues.append(
                f"The response included '{forbidden_marker}', which does not fit the requested coding environment."
            )
            break

    if runtime_target == "browser_console":
        if any(language_name == "python" for language_name in normalized_languages):
            validation_issues.append("Browser console requests must not be answered with Python code blocks.")
        if not any(marker in normalized_code for marker in request_profile.get("required_markers", [])):
            validation_issues.append(
                "Browser console code should interact with the DOM or browser globals such as document or window."
            )

    if request_profile.get("single_file") and len(code_blocks) > 1:
        validation_issues.append("The response used multiple code blocks even though the user requested a single-file solution.")

    if request_profile.get("no_classes") and re.search(r"(?m)^\s*class\s+[a-z_]", normalized_code):
        validation_issues.append("The response used classes even though the user explicitly asked for no classes.")

    if request_profile.get("no_comments") and re.search(r"(?m)^\s*(#|//|/\*)|\s(#|//)", normalized_code):
        validation_issues.append("The response included code comments even though the user requested no comments.")

    for index, block in enumerate(code_blocks, start=1):
        normalized_language = normalize_code_block_language(block["language"], block["code"])
        if normalized_language == "python":
            try:
                ast.parse(block["code"], mode="exec")
            except SyntaxError as error:
                validation_issues.append(
                    f"Python code block {index} has invalid syntax: {error.msg} at line {error.lineno}."
                )
        elif normalized_language == "json":
            try:
                json.loads(block["code"])
            except json.JSONDecodeError as error:
                validation_issues.append(
                    f"JSON code block {index} is invalid: {error.msg} at line {error.lineno}, column {error.colno}."
                )

        if request_profile.get("no_external_dependencies"):
            if normalized_language == "python":
                external_imports = extract_external_python_imports(block["code"])
                if external_imports:
                    validation_issues.append(
                        "The response used non-standard Python imports even though the user requested no external dependencies: "
                        + ", ".join(external_imports[:4])
                        + "."
                    )
            elif normalized_language in {"javascript", "typescript"}:
                external_imports = extract_external_javascript_imports(block["code"])
                if external_imports:
                    validation_issues.append(
                        "The response used external JavaScript/TypeScript imports even though the user requested no external dependencies: "
                        + ", ".join(external_imports[:4])
                        + "."
                    )

        for stage_name, stage_ok, stage_output in run_standalone_code_validations(
            normalized_language,
            block["code"],
            runtime_root,
            max_validation_output_chars,
            python_executable=python_executable,
        ):
            if stage_ok:
                continue
            validation_issues.append(
                f"{stage_name.title()} validation failed for {normalized_language or 'unknown'} code block {index}:\n{stage_output}"
            )

        if len(validation_issues) >= max_code_validation_issues:
            break

    if incomplete_response and len(validation_issues) < max_code_validation_issues:
        validation_issues.append(
            "The response still looks incomplete, truncated, or contains placeholders instead of finished code."
        )

    return validation_issues[:max_code_validation_issues]


__all__ = [
    "extract_fenced_code_blocks",
    "normalize_code_block_language",
    "trim_validation_output",
    "command_exists",
    "run_validation_command",
    "run_first_available_validation_command",
    "find_unbalanced_delimiter",
    "run_static_language_validation",
    "should_run_snippet_tests",
    "run_standalone_code_validations",
    "has_python_tests",
    "build_temp_validation_workspace",
    "validate_workspace_preview",
    "format_validation_results",
    "is_incomplete_coding_response",
    "validate_generated_code_response",
]