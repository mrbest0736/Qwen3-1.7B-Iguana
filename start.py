import os
import json
import secrets
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
if sys.platform.startswith("win"):
    import msvcrt
else:
    import select


PROJECT_ROOT = Path(__file__).resolve().parent
WEB_DIR = PROJECT_ROOT / "web"
HOST = "127.0.0.1"
BACKEND_PORT = 8000
DEFAULT_FRONTEND_PORT = 5173
BACKEND_URL = f"http://{HOST}:{BACKEND_PORT}/api/health"
STATE_ROOT = PROJECT_ROOT / ".assistant_state"
SECURITY_FILE = STATE_ROOT / "security.json"
OPEN_DELAY_SECONDS = 10
STARTUP_TIMEOUT_SECONDS = 60
INTERFACE_PROMPT_TIMEOUT_SECONDS = 5
MODEL_NAME = "Qwen/Qwen3-1.7B"
MODEL_ID = MODEL_NAME.split("/", 1)[1]
MODEL_DIR = PROJECT_ROOT / ".model_cache" / MODEL_ID
MIN_TRANSFORMERS_VERSION = (4, 51, 0)
REQUIRED_MODEL_FILES = (
    "config.json",
    "tokenizer.json",
    "model.safetensors.index.json",
)
API_KEY_PREFIX = "iguana_"
RUNTIME_PYTHON = sys.executable
ACTIVE_API_KEY = ""


def npm_command() -> str:
    if sys.platform.startswith("win"):
        return "npm.cmd"
    return "npm"


def build_frontend_url(port: int) -> str:
    return f"http://{HOST}:{port}"


def ensure_command_exists(command: str) -> None:
    if Path(command).exists():
        return
    if shutil.which(command) is None:
        raise RuntimeError(f"Required command not found: {command}")


def generate_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def env_flag_enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def load_security_config() -> dict[str, str]:
    if not SECURITY_FILE.exists():
        return {}

    try:
        security_data = json.loads(SECURITY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}

    return security_data if isinstance(security_data, dict) else {}


def save_security_config(security_data: dict[str, str]) -> None:
    STATE_ROOT.mkdir(parents=True, exist_ok=True)
    SECURITY_FILE.write_text(json.dumps(security_data, ensure_ascii=False, indent=2), encoding="utf-8")


def is_api_key_auth_enabled(security_data: dict[str, str] | None = None) -> bool:
    if env_flag_enabled("IGUANA_REQUIRE_API_KEY") or env_flag_enabled("IGUANA_ENABLE_API_KEY_AUTH"):
        return True

    if os.environ.get("IGUANA_API_KEY", "").strip() or os.environ.get("IGUANA_API_KEYS", "").strip():
        return True

    security_data = security_data or load_security_config()
    auth_flag = security_data.get("auth_required", security_data.get("auth_enabled", False))
    if not auth_flag:
        return False

    return bool(security_data.get("api_key", "").strip())


def ensure_api_key() -> tuple[str, bool, bool]:
    configured_env_key = os.environ.get("IGUANA_API_KEY", "").strip()
    configured_env_keys = os.environ.get("IGUANA_API_KEYS", "").strip()
    security_data = load_security_config()

    if not is_api_key_auth_enabled(security_data):
        return "", False, False

    if configured_env_key:
        return configured_env_key, False, True

    if configured_env_keys:
        first_configured_key = configured_env_keys.split(",", 1)[0].strip()
        if first_configured_key:
            return first_configured_key, False, True

    file_api_key = security_data.get("api_key", "").strip()
    if file_api_key:
        return file_api_key, False, True

    generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    generated_key = generate_api_key()
    save_security_config({"api_key": generated_key, "generated_at": generated_at, "auth_required": True})
    return generated_key, True, True


def build_api_headers(api_key: str) -> dict[str, str]:
    if not api_key:
        return {}
    return {"Authorization": f"Bearer {api_key}"}


def mask_api_key(api_key: str) -> str:
    if len(api_key) <= 12:
        return api_key
    return f"{api_key[:8]}...{api_key[-4:]}"


def print_security_summary(api_key: str, generated_new_key: bool, auth_enabled: bool) -> None:
    if not auth_enabled:
        print("API authentication is disabled for local WebUI access.")
        return

    print("API authentication is enabled for Iguana.")
    if generated_new_key:
        print(f"Generated a new API key and saved it to {SECURITY_FILE}.")
        print(f"API key: {api_key}")
        return

    source_label = "IGUANA_API_KEY" if os.environ.get("IGUANA_API_KEY", "").strip() else str(SECURITY_FILE)
    print(f"Using API key from {source_label}: {mask_api_key(api_key)}")


def run_command(command: list[str], cwd: Path, name: str, quiet: bool = False) -> None:
    completed = subprocess.run(
        command,
        cwd=cwd,
        capture_output=quiet,
        text=quiet,
    )
    if completed.returncode != 0:
        if quiet:
            error_output = (completed.stderr or completed.stdout or "").strip()
            if error_output:
                raise RuntimeError(
                    f"{name} failed with exit code {completed.returncode}.\n{error_output}"
                )
        raise RuntimeError(f"{name} failed with exit code {completed.returncode}.")


def parse_version_tuple(raw_version: str) -> tuple[int, int, int]:
    numeric_parts: list[int] = []
    for part in raw_version.split("."):
        digits = ""
        for character in part:
            if character.isdigit():
                digits += character
            else:
                break

        if not digits:
            break

        numeric_parts.append(int(digits))

    while len(numeric_parts) < 3:
        numeric_parts.append(0)

    return tuple(numeric_parts[:3])


def get_python_candidates() -> list[str]:
    raw_candidates = [
        os.environ.get("QWEN_RUNTIME_PYTHON", "").strip(),
        getattr(sys, "_base_executable", "") or "",
        sys.executable,
    ]

    if sys.platform.startswith("win"):
        raw_candidates.append(str(Path(sys.base_prefix) / "python.exe"))
    else:
        raw_candidates.append(str(Path(sys.base_prefix) / "bin" / "python"))

    discovered_python = shutil.which("python")
    if discovered_python:
        raw_candidates.append(discovered_python)

    normalized_candidates: list[str] = []
    seen_candidates: set[str] = set()
    for candidate in raw_candidates:
        if not candidate:
            continue

        resolved_candidate = str(Path(candidate).resolve()) if Path(candidate).exists() else candidate
        if resolved_candidate in seen_candidates:
            continue

        if Path(resolved_candidate).exists() or shutil.which(resolved_candidate):
            seen_candidates.add(resolved_candidate)
            normalized_candidates.append(resolved_candidate)

    return normalized_candidates


def inspect_python_runtime(python_executable: str) -> dict[str, object]:
    python_code = (
        "import json\n"
        "import sys\n"
        "from importlib.metadata import PackageNotFoundError, version\n"
        "result = {'executable': sys.executable, 'python_version': sys.version.split()[0]}\n"
        "try:\n"
        "    import torch\n"
        "    result['torch_version'] = getattr(torch, '__version__', 'unknown')\n"
        "    result['cuda_built'] = torch.version.cuda or 'None'\n"
        "    result['cuda_available'] = bool(torch.cuda.is_available())\n"
        "except Exception as error:\n"
        "    result['torch_error'] = str(error)\n"
        "try:\n"
        "    result['transformers_version'] = version('transformers')\n"
        "except PackageNotFoundError:\n"
        "    result['transformers_version'] = ''\n"
        "except Exception as error:\n"
        "    result['transformers_error'] = str(error)\n"
        "print(json.dumps(result))\n"
    )

    completed = subprocess.run(
        [python_executable, "-c", python_code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    if completed.returncode != 0:
        return {
            "candidate": python_executable,
            "available": False,
            "error": (completed.stderr or completed.stdout or "Runtime probe failed.").strip(),
        }

    try:
        runtime_info = json.loads(completed.stdout.strip())
    except json.JSONDecodeError:
        return {
            "candidate": python_executable,
            "available": False,
            "error": "Runtime probe returned invalid JSON.",
        }

    runtime_info["candidate"] = python_executable
    runtime_info["available"] = True
    runtime_info["transformers_ok"] = bool(runtime_info.get("transformers_version")) and (
        parse_version_tuple(str(runtime_info.get("transformers_version", "0"))) >= MIN_TRANSFORMERS_VERSION
    )
    return runtime_info


def format_runtime_summary(runtime_info: dict[str, object]) -> str:
    if not runtime_info.get("available"):
        return f"{runtime_info.get('candidate')}: unavailable ({runtime_info.get('error', 'unknown error')})"

    torch_version = runtime_info.get("torch_version", "missing")
    cuda_built = runtime_info.get("cuda_built", "None")
    cuda_available = runtime_info.get("cuda_available", False)
    transformers_version = runtime_info.get("transformers_version") or "missing"
    return (
        f"{runtime_info.get('candidate')}: torch={torch_version}, cuda_built={cuda_built}, "
        f"cuda_available={cuda_available}, transformers={transformers_version}"
    )


def select_runtime_python() -> str:
    probed_runtimes = [inspect_python_runtime(candidate) for candidate in get_python_candidates()]

    for runtime_info in probed_runtimes:
        if runtime_info.get("available") and runtime_info.get("cuda_available") and runtime_info.get("transformers_ok"):
            return str(runtime_info["candidate"])

    for runtime_info in probed_runtimes:
        if runtime_info.get("available") and runtime_info.get("cuda_available"):
            return str(runtime_info["candidate"])

    if probed_runtimes:
        runtime_details = "\n".join(f"- {format_runtime_summary(runtime_info)}" for runtime_info in probed_runtimes)
        raise RuntimeError(
            "GPU execution is required for this project, but no CUDA-capable Python runtime was found. "
            "Probed runtimes:\n" + runtime_details
        )

    raise RuntimeError("No usable Python runtime was found for the launcher.")


def ensure_transformers_supports_qwen3() -> None:
    required_version = ".".join(str(part) for part in MIN_TRANSFORMERS_VERSION)

    runtime_info = inspect_python_runtime(RUNTIME_PYTHON)
    installed_version = str(runtime_info.get("transformers_version", ""))
    if not installed_version:
        raise RuntimeError(
            f"The transformers package is not installed in {RUNTIME_PYTHON}. Install transformers>={required_version} there to use {MODEL_NAME}."
        )

    if parse_version_tuple(installed_version) < MIN_TRANSFORMERS_VERSION:
        raise RuntimeError(
            f"transformers>={required_version} is required for {MODEL_NAME}, but {installed_version} is installed in {RUNTIME_PYTHON}."
        )


def get_torch_cuda_status() -> tuple[str, str, bool]:
    runtime_info = inspect_python_runtime(RUNTIME_PYTHON)
    if not runtime_info.get("available"):
        raise RuntimeError(
            f"Unable to inspect the installed torch runtime in {RUNTIME_PYTHON}. Make sure torch is installed correctly."
        )

    torch_version = str(runtime_info.get("torch_version", "missing"))
    cuda_version = str(runtime_info.get("cuda_built", "None"))
    cuda_available = bool(runtime_info.get("cuda_available", False))
    return torch_version, cuda_version, cuda_available


def ensure_torch_has_cuda_support() -> None:
    torch_version, cuda_version, cuda_available = get_torch_cuda_status()
    if cuda_available:
        return

    raise RuntimeError(
        "GPU execution is required for this project, but the current torch install cannot use CUDA. "
        f"Detected torch={torch_version}, cuda_built={cuda_version}. Install a CUDA-enabled torch build, then run start.py again."
    )


def has_bitsandbytes_support() -> bool:
    python_code = (
        "import importlib.util\n"
        "print('1' if importlib.util.find_spec('bitsandbytes') else '0')\n"
    )
    completed = subprocess.run(
        [RUNTIME_PYTHON, "-c", python_code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    if completed.returncode != 0:
        return False

    return completed.stdout.strip() == "1"


def has_python_module(module_name: str) -> bool:
    python_code = (
        "import importlib.util\n"
        f"print('1' if importlib.util.find_spec({module_name!r}) else '0')\n"
    )
    completed = subprocess.run(
        [RUNTIME_PYTHON, "-c", python_code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    return completed.returncode == 0 and completed.stdout.strip() == "1"


def is_playwright_browser_ready() -> bool:
    python_code = (
        "from playwright.sync_api import sync_playwright\n"
        "with sync_playwright() as playwright:\n"
        "    browser = playwright.chromium.launch(headless=True)\n"
        "    page = browser.new_page()\n"
        "    page.set_content('<html><body>ok</body></html>')\n"
        "    browser.close()\n"
        "print('1')\n"
    )
    completed = subprocess.run(
        [RUNTIME_PYTHON, "-c", python_code],
        cwd=PROJECT_ROOT,
        capture_output=True,
        text=True,
    )

    return completed.returncode == 0 and completed.stdout.strip().endswith("1")


def ensure_playwright_browser_ready() -> None:
    if is_playwright_browser_ready():
        return

    if not has_python_module("playwright"):
        run_command(
            [RUNTIME_PYTHON, "-m", "pip", "install", "playwright"],
            cwd=PROJECT_ROOT,
            name="Playwright install",
            quiet=True,
        )

    run_command(
        [RUNTIME_PYTHON, "-m", "playwright", "install", "chromium"],
        cwd=PROJECT_ROOT,
        name="Playwright Chromium install",
        quiet=True,
    )

    if not is_playwright_browser_ready():
        raise RuntimeError("Playwright was installed, but Chromium could not be launched successfully.")


def has_local_model_files() -> bool:
    return all((MODEL_DIR / filename).exists() for filename in REQUIRED_MODEL_FILES)


def ensure_model_downloaded() -> None:
    ensure_transformers_supports_qwen3()
    ensure_torch_has_cuda_support()

    if has_local_model_files():
        return

    print(f"Ensuring {MODEL_NAME} is downloaded...")
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    python_code = (
        "import warnings\n"
        "warnings.filterwarnings('ignore', message=r'.*local_dir_use_symlinks.*deprecated.*')\n"
        "warnings.filterwarnings('ignore', message=r'.*cache-system uses symlinks by default.*')\n"
        "try:\n"
        "    from huggingface_hub import snapshot_download\n"
        f"    snapshot_download(repo_id={MODEL_NAME!r}, local_dir={str(MODEL_DIR)!r})\n"
        "except Exception:\n"
        "    from transformers import AutoModelForCausalLM, AutoTokenizer\n"
        f"    AutoTokenizer.from_pretrained({str(MODEL_DIR)!r})\n"
        f"    AutoModelForCausalLM.from_pretrained({str(MODEL_DIR)!r}, torch_dtype='auto')\n"
    )
    run_command(
        [RUNTIME_PYTHON, "-c", python_code],
        cwd=PROJECT_ROOT,
        name="Qwen 1.7B download",
        quiet=True,
    )


def popen_kwargs() -> dict:
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return kwargs


def start_backend() -> subprocess.Popen:
    return subprocess.Popen(
        [RUNTIME_PYTHON, "api.py"],
        cwd=PROJECT_ROOT,
        **popen_kwargs(),
    )


def start_frontend(port: int) -> subprocess.Popen:
    npm = npm_command()
    ensure_command_exists(npm)
    return subprocess.Popen(
        [npm, "run", "dev", "--", "--host", HOST, "--port", str(port), "--strictPort"],
        cwd=WEB_DIR,
        **popen_kwargs(),
    )


def ensure_frontend_dependencies() -> None:
    node_modules_dir = WEB_DIR / "node_modules"
    if node_modules_dir.exists():
        return

    npm = npm_command()
    ensure_command_exists(npm)
    print("Installing WebUI dependencies with npm install...")
    run_command([npm, "install"], cwd=WEB_DIR, name="npm install")


def stop_process(process: subprocess.Popen, name: str) -> None:
    if process.poll() is not None:
        return

    print(f"Stopping {name}...")
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()


def is_url_ready(url: str) -> bool:
    try:
        request = urllib.request.Request(url, headers=build_api_headers(ACTIVE_API_KEY))
        with urllib.request.urlopen(request, timeout=2):
            return True
    except (urllib.error.URLError, TimeoutError):
        return False


def is_port_available(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe_socket:
        probe_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            probe_socket.bind((HOST, port))
        except OSError:
            return False

    return True


def find_available_frontend_port() -> int:
    for port in range(DEFAULT_FRONTEND_PORT, DEFAULT_FRONTEND_PORT + 20):
        if is_port_available(port):
            return port

    raise RuntimeError("Unable to find an open port for the WebUI dev server.")


def wait_for_url(url: str, timeout_seconds: int, name: str) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if is_url_ready(url):
            return
        time.sleep(0.5)

    raise RuntimeError(f"Timed out waiting for {name} at {url}.")


def open_webui(url: str) -> None:
    if sys.platform.startswith("win"):
        os.startfile(url)
        return

    if not webbrowser.open(url, new=2):
        raise RuntimeError(f"Failed to open the browser automatically for {url}.")


def timed_input(prompt: str, timeout_seconds: int) -> str | None:
    if timeout_seconds <= 0 or not sys.stdin.isatty():
        return input(prompt)

    print(prompt, end="", flush=True)
    deadline = time.monotonic() + timeout_seconds

    if sys.platform.startswith("win"):
        typed_characters: list[str] = []

        while time.monotonic() < deadline:
            if not msvcrt.kbhit():
                time.sleep(0.05)
                continue

            character = msvcrt.getwche()
            if character in {"\r", "\n"}:
                print()
                return "".join(typed_characters)
            if character == "\003":
                print()
                raise KeyboardInterrupt
            if character == "\b":
                if typed_characters:
                    typed_characters.pop()
                    print(" \b", end="", flush=True)
                continue

            typed_characters.append(character)

        print()
        return None

    remaining_seconds = max(0.0, deadline - time.monotonic())
    ready_streams, _, _ = select.select([sys.stdin], [], [], remaining_seconds)
    if ready_streams:
        return sys.stdin.readline().rstrip("\n")

    print()
    return None


def normalize_interface_choice(choice: str) -> str | None:
    normalized_choice = choice.strip().lower()

    if normalized_choice in {"", "2", "w", "web", "webui"}:
        return "webui"

    if normalized_choice in {"1", "t", "terminal", "cli"}:
        return "terminal"

    if normalized_choice in {"3", "c", "codex", "code", "coding"}:
        return "codex"

    if normalized_choice in {"q", "quit", "exit"}:
        return None

    return ""


def prompt_interface_choice() -> str | None:
    print("Choose an interface:")
    print("1. Terminal interface")
    print("2. WebUI")
    print("3. Codex terminal (coding-focused Iguana)")

    while True:
        try:
            choice = timed_input(
                f"Enter 1, 2, or 3 [2, auto in {INTERFACE_PROMPT_TIMEOUT_SECONDS}s]: ",
                INTERFACE_PROMPT_TIMEOUT_SECONDS,
            )
        except KeyboardInterrupt:
            print("Input interrupted. Starting WebUI by default.")
            return "webui"

        if choice is None:
            print("No selection received. Starting WebUI by default.")
            return "webui"

        normalized_choice = normalize_interface_choice(choice)
        if normalized_choice != "":
            return normalized_choice

        print("Invalid choice. Enter 1 for Terminal, 2 for WebUI, or 3 for Codex terminal.")


def ensure_backend_ready() -> subprocess.Popen | None:
    if is_url_ready(BACKEND_URL):
        print(f"Reusing existing backend at {BACKEND_URL}...")
        return None

    print("Starting backend with api.py...")
    backend_process = start_backend()
    time.sleep(1)
    if backend_process.poll() is not None and not is_url_ready(BACKEND_URL):
        raise RuntimeError("The backend process failed to start.")

    return backend_process


def ensure_frontend_ready() -> tuple[subprocess.Popen | None, str]:
    frontend_port = DEFAULT_FRONTEND_PORT
    if not is_port_available(frontend_port):
        frontend_port = find_available_frontend_port()
        print(
            f"Port {DEFAULT_FRONTEND_PORT} is already in use. Starting WebUI on port {frontend_port} instead..."
        )
    else:
        print("Starting WebUI dev server...")

    frontend_process = start_frontend(frontend_port)
    time.sleep(2)
    frontend_url = build_frontend_url(frontend_port)
    if frontend_process.poll() is not None and not is_url_ready(frontend_url):
        raise RuntimeError(
            f"The WebUI process failed to start on port {frontend_port}. Check the frontend console for details."
        )

    return frontend_process, frontend_url


def run_terminal_interface(assistant_mode: str = "default") -> None:
    main_path = PROJECT_ROOT / "main.py"
    if not main_path.exists():
        raise FileNotFoundError("main.py was not found in the project root.")

    command = [RUNTIME_PYTHON, "main.py"]
    if assistant_mode and assistant_mode != "default":
        command.extend(["--mode", assistant_mode])

    completed = subprocess.run(command, cwd=PROJECT_ROOT)
    if completed.returncode != 0:
        raise RuntimeError(f"The terminal interface exited with code {completed.returncode}.")


def run_webui_interface() -> None:
    if not (PROJECT_ROOT / "api.py").exists():
        raise FileNotFoundError("api.py was not found in the project root.")

    if not WEB_DIR.exists():
        raise FileNotFoundError("The web directory was not found.")

    backend_process = None
    frontend_process = None
    frontend_url = build_frontend_url(DEFAULT_FRONTEND_PORT)

    try:
        startup_started = time.monotonic()

        backend_process = ensure_backend_ready()

        ensure_frontend_dependencies()
        frontend_process, frontend_url = ensure_frontend_ready()

        print("Waiting for the backend to become ready...")
        wait_for_url(BACKEND_URL, STARTUP_TIMEOUT_SECONDS, "backend")

        print("Waiting for the WebUI to become ready...")
        wait_for_url(frontend_url, STARTUP_TIMEOUT_SECONDS, "WebUI")

        elapsed = time.monotonic() - startup_started
        remaining_delay = max(0.0, OPEN_DELAY_SECONDS - elapsed)
        if remaining_delay > 0:
            print(f"Waiting {remaining_delay:.1f} more seconds before opening the WebUI...")
            time.sleep(remaining_delay)

        print(f"Opening {frontend_url}")
        open_webui(frontend_url)

        print("Launcher is running. Press Ctrl+C to stop the backend and WebUI.")
        while True:
            time.sleep(1)
            if backend_process is not None and backend_process.poll() is not None:
                raise RuntimeError("The backend process exited unexpectedly.")
            if frontend_process is not None and frontend_process.poll() is not None:
                raise RuntimeError("The WebUI process exited unexpectedly.")
    except KeyboardInterrupt:
        print("Shutdown requested.")
    finally:
        if frontend_process is not None:
            stop_process(frontend_process, "WebUI")
        if backend_process is not None:
            stop_process(backend_process, "backend")


def main() -> None:
    global RUNTIME_PYTHON
    global ACTIVE_API_KEY

    RUNTIME_PYTHON = select_runtime_python()
    ensure_command_exists(RUNTIME_PYTHON)
    ACTIVE_API_KEY, generated_new_key, auth_enabled = ensure_api_key()
    print_security_summary(ACTIVE_API_KEY, generated_new_key, auth_enabled)

    interface_choice = prompt_interface_choice()
    if interface_choice is None:
        print("Goodbye.")
        return

    ensure_model_downloaded()

    if interface_choice == "terminal":
        run_terminal_interface("default")
        return

    if interface_choice == "codex":
        run_terminal_interface("codex")
        return

    run_webui_interface()


if __name__ == "__main__":
    main()
