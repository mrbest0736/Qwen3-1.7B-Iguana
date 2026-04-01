import ast
import os
from pathlib import Path
import subprocess
import tempfile


def trim_execution_output(output_text, max_execution_output_chars):
    cleaned_output = output_text.strip()
    if len(cleaned_output) > max_execution_output_chars:
        return cleaned_output[:max_execution_output_chars].rstrip() + "\n... [truncated]"
    return cleaned_output


def validate_python_code(code, *, max_python_code_chars, safe_python_imports):
    if not isinstance(code, str) or not code.strip():
        raise ValueError("The code argument must be a non-empty string.")
    if len(code) > max_python_code_chars:
        raise ValueError(f"Code is too large. Limit is {max_python_code_chars} characters.")

    lowered_code = code.lower()
    blocked_fragments = [
        "import os",
        "from os",
        "import sys",
        "from sys",
        "import subprocess",
        "from subprocess",
        "import socket",
        "from socket",
        "import shutil",
        "from shutil",
        "import pathlib",
        "from pathlib",
        "import ctypes",
        "from ctypes",
        "import multiprocessing",
        "from multiprocessing",
        "open(",
        "eval(",
        "exec(",
        "compile(",
        "__import__(",
        "input(",
        "breakpoint(",
    ]
    if any(fragment in lowered_code for fragment in blocked_fragments):
        raise ValueError("This Python tool blocks file access, process control, dynamic execution, and other unsafe operations.")

    try:
        parsed_tree = ast.parse(code, mode="exec")
    except SyntaxError as error:
        raise ValueError(f"Invalid Python syntax: {error.msg}") from error

    for node in ast.walk(parsed_tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root_module = alias.name.split(".", 1)[0]
                if root_module not in safe_python_imports:
                    raise ValueError(f"Import not allowed in run_python_code: {root_module}")
        elif isinstance(node, ast.ImportFrom):
            root_module = (node.module or "").split(".", 1)[0]
            if root_module not in safe_python_imports:
                raise ValueError(f"Import not allowed in run_python_code: {root_module or 'relative import'}")
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.func.id in {"open", "eval", "exec", "compile", "input", "breakpoint", "__import__"}:
                raise ValueError(f"Function not allowed in run_python_code: {node.func.id}")


def execute_python_code(
    code,
    *,
    runtime_root,
    max_execution_seconds,
    max_execution_output_chars,
    max_python_code_chars,
    safe_python_imports,
    python_executable,
):
    validate_python_code(
        code,
        max_python_code_chars=max_python_code_chars,
        safe_python_imports=safe_python_imports,
    )
    sandbox_root = runtime_root / "sandbox"
    sandbox_root.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(dir=sandbox_root) as temp_dir:
        script_path = Path(temp_dir) / "snippet.py"
        script_path.write_text(code, encoding="utf-8")

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        completed = subprocess.run(
            [os.fspath(Path(python_executable)), "-I", os.fspath(script_path)],
            cwd=temp_dir,
            capture_output=True,
            text=True,
            timeout=max_execution_seconds,
            env=env,
        )

    stdout_text = trim_execution_output(completed.stdout, max_execution_output_chars)
    stderr_text = trim_execution_output(completed.stderr, max_execution_output_chars)
    result_lines = [f"Exit code: {completed.returncode}"]
    if stdout_text:
        result_lines.append("Standard output:\n" + stdout_text)
    if stderr_text:
        result_lines.append("Standard error:\n" + stderr_text)
    if not stdout_text and not stderr_text:
        result_lines.append("The code executed without producing output.")
    return "\n\n".join(result_lines)