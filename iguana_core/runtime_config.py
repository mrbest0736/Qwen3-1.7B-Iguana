import json
import os
import re
import threading
from pathlib import Path


MODEL_NAME = "Qwen/Qwen3-1.7B"
MODEL_ID = MODEL_NAME.split("/", 1)[1]
APP_NAME = "Iguana"
MIN_TRANSFORMERS_VERSION = (4, 51, 0)
MAX_NEW_TOKENS = 2048
MAX_CODING_PLAN_TOKENS = 256
MAX_CODING_RESPONSE_TOKENS = 4096
MAX_CODING_REWRITE_ATTEMPTS = 2
MAX_CODING_VALIDATION_ATTEMPTS = 2
TYPEWRITER_DELAY = 0.01
MAX_TOOL_STEPS = 3
MAX_WORKFLOW_TOOL_STEPS = 6
MAX_WORKFLOW_MILESTONES = 5
MAX_WORKFLOW_PLAN_TOKENS = 320
MAX_FILE_CHARS = 6000
MAX_WRITE_CHARS = 40000
MAX_FETCH_BYTES = 250000
MAX_FETCH_CHARS = 6000
MAX_SEARCH_RESULTS = 5
MAX_RESEARCH_SOURCES = 4
MAX_RESEARCH_SENTENCES_PER_SOURCE = 3
MAX_RESEARCH_EXCERPT_CHARS = 420
MAX_RESEARCH_COMPARISON_NOTES = 4
MAX_RESEARCH_SEMANTIC_CONTEXT_CHARS = 3200
MAX_RESEARCH_FRESHNESS_SIGNALS = 3
MAX_BROWSER_SECTION_CHARS = 1800
MAX_BROWSER_LINKS = 8
MAX_TOOL_ACTIVITY_URLS = 3
MAX_GIT_DIFF_LINES = 160
MAX_GIT_HISTORY_ENTRIES = 5
MAX_PROJECT_VALIDATION_SECONDS = 90
MAX_BACKGROUND_TASKS = 12
MAX_BACKGROUND_LOG_CHARS = 6000
PLAYWRIGHT_SCROLL_PIXELS = 900
PLAYWRIGHT_WAIT_MS = 700
MAX_DIRECTORY_ENTRIES = 200
MAX_WORKSPACE_SEARCH_MATCHES = 25
MAX_WORKSPACE_SEARCH_FILES = 250
MAX_RETRIEVAL_RESULTS = 4
MAX_RETRIEVAL_SNIPPETS = 8
MAX_RETRIEVAL_CONTEXT_CHARS = 5000
MAX_SEMANTIC_CODE_RESULTS = 5
MAX_SEMANTIC_BLOCK_LINES = 28
MAX_SEMANTIC_SNIPPET_LINES = 3
MAX_PARALLEL_TOOL_CALLS = 3
MAX_CODE_VALIDATION_ISSUES = 4
MAX_PYTHON_CODE_CHARS = 8000
MAX_CMD_COMMAND_CHARS = 800
MAX_EXECUTION_SECONDS = 8
MAX_EXECUTION_OUTPUT_CHARS = 4000
MAX_DIFF_PREVIEW_CHARS = 12000
MAX_DIFF_PREVIEW_LINES = 240
MAX_PENDING_FILE_EDITS = 24
MAX_SYMBOL_DEFINITIONS = 12
MAX_SYMBOL_REFERENCES = 20
MAX_SYMBOL_SUGGESTIONS = 8
MAX_SYMBOL_RELATIONSHIPS = 12
MAX_CONVERSATION_MEMORY_RESULTS = 6
MAX_CONVERSATION_MEMORY_EXCERPT_CHARS = 220
MAX_LONG_TERM_USER_NOTES = 24
MAX_LONG_TERM_PROJECT_NOTES = 24
MAX_LONG_TERM_SESSION_SUMMARIES = 80
MAX_VALIDATION_OUTPUT_CHARS = 900
MAX_CONTEXT_BUNDLES = 5
MAX_CONTEXT_BUNDLE_CHARS = 1800
MAX_DOCUMENT_CONTEXT_RESULTS = 3
MAX_RECENT_ACTIVITY_CONTEXT_ITEMS = 5
MAX_DOC_SNIPPET_LINES = 4
MAX_TOPIC_DOSSIER_CACHE_ENTRIES = 24
EXIT_COMMANDS = {"exit", "quit", "q"}
NO_THINK_COMMAND = "/no_think"
USER_COLOR = "\033[34m"
ASSISTANT_COLOR = "\033[97m"
THINKING_COLOR = "\033[96m"
RESET_COLOR = "\033[0m"
ANSI_COLORS_ENABLED = False
WINDOWS_STDOUT_HANDLE = None
DEFAULT_WINDOWS_ATTRIBUTES = None
TERMINAL_TOOL_EVENT_LOCK = threading.Lock()
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
MODEL_DIR = WORKSPACE_ROOT / ".model_cache" / MODEL_ID
RUNTIME_ROOT = WORKSPACE_ROOT / ".assistant_runtime"
STATE_ROOT = WORKSPACE_ROOT / ".assistant_state"
SESSION_ARCHIVE_DIR = STATE_ROOT / "sessions"
WORKSPACE_SEMANTIC_INDEX_FILE = RUNTIME_ROOT / "workspace_semantic_index.json"
WORKSPACE_SEMANTIC_INDEX_VERSION = 3
BACKGROUND_TASK_STORE = RUNTIME_ROOT / "background_tasks.json"
BACKGROUND_TASK_LOG_DIR = RUNTIME_ROOT / "background_tasks"
PENDING_FILE_EDIT_STORE = RUNTIME_ROOT / "pending_file_edits.json"
PENDING_FILE_EDIT_VERSION = 2
TOPIC_DOSSIER_CACHE_FILE = RUNTIME_ROOT / "topic_dossiers.json"
TOPIC_DOSSIER_CACHE_VERSION = 1
PROFILE_NOTES_FILE = STATE_ROOT / "profile.json"
PROJECT_MEMORY_FILE = STATE_ROOT / "project_memory.json"
SESSION_MEMORY_INDEX_FILE = STATE_ROOT / "session_memory.json"
REQUIRED_MODEL_FILES = (
    "config.json",
    "tokenizer.json",
    "model.safetensors.index.json",
)
SKIP_MODEL_LOAD = os.environ.get("IGUANA_SKIP_MODEL_LOAD", "").strip().lower() in {"1", "true", "yes", "on"}
TIMEZONE_ALIASES = {
    "united arab emirates": "Asia/Dubai",
    "uae": "Asia/Dubai",
    "dubai": "Asia/Dubai",
    "tokyo": "Asia/Tokyo",
    "london": "Europe/London",
    "new york": "America/New_York",
    "los angeles": "America/Los_Angeles",
    "paris": "Europe/Paris",
    "berlin": "Europe/Berlin",
    "sydney": "Australia/Sydney",
    "utc": "UTC",
    "gmt": "UTC",
}
IGNORED_WORKSPACE_PARTS = {
    ".git",
    ".venv",
    "__pycache__",
    "node_modules",
    "dist",
    ".model_cache",
    ".assistant_runtime",
    ".assistant_state",
}
SUPPORTED_SYMBOL_FILE_SUFFIXES = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".css", ".scss", ".sass", ".less", ".html"}
JAVASCRIPT_SYMBOL_FILE_SUFFIXES = {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs"}
CSS_SYMBOL_FILE_SUFFIXES = {".css", ".scss", ".sass", ".less"}
DOCUMENTATION_FILE_SUFFIXES = {".md", ".mdx", ".txt", ".rst", ".adoc"}
TERMINAL_ASSISTANT_MODES = {"default", "codex"}


def load_app_version():
    package_file = WORKSPACE_ROOT / "web" / "package.json"
    if not package_file.is_file():
        return "unknown"

    try:
        package_data = json.loads(package_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return "unknown"

    raw_version = package_data.get("version")
    if not isinstance(raw_version, str) or not raw_version.strip():
        return "unknown"

    return raw_version.strip()


APP_VERSION = load_app_version()
SAFE_PYTHON_IMPORTS = {
    "math",
    "statistics",
    "random",
    "itertools",
    "functools",
    "collections",
    "json",
    "re",
    "string",
    "decimal",
    "fractions",
    "datetime",
}
RESEARCH_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "their",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
}
SEMANTIC_CODE_CONCEPTS = {
    "tooling": {"tool", "tools", "tool_call", "toolcall", "argument", "arguments", "execute", "execution", "status"},
    "planning": {"plan", "planner", "planning", "reason", "reasoning", "think", "thinking", "step", "steps"},
    "search": {"search", "lookup", "find", "query", "retrieve", "retrieval", "match", "matching", "results"},
    "research": {"research", "sources", "source", "compare", "comparison", "conflict", "agreement", "freshness", "fact"},
    "browser": {"browser", "browse", "webpage", "playwright", "scroll", "render", "links", "section"},
    "workspace": {"workspace", "codebase", "repo", "repository", "project", "file", "files", "folder", "directory", "path"},
    "coding": {"code", "coding", "python", "snippet", "script", "generate", "implementation", "implement"},
    "safety": {"safe", "safety", "malicious", "harmful", "refusal", "block", "blocked", "security", "abuse"},
    "streaming": {"stream", "streaming", "typewriter", "event", "events", "partial", "incremental", "live"},
    "ui": {"ui", "webui", "frontend", "react", "css", "badge", "theme", "color", "panel"},
    "backend": {"backend", "api", "server", "fastapi", "request", "response", "middleware", "session"},
    "rate_limiting": {"rate", "limit", "limiting", "throttle", "throttling", "quota", "retry", "429"},
    "storage": {"store", "storage", "state", "sqlite", "database", "db", "persist", "persistence", "cache"},
}
CONTRADICTION_TERM_GROUPS = {
    "availability": (
        {"available", "enabled", "included", "active", "present", "supported", "online"},
        {"unavailable", "disabled", "excluded", "inactive", "absent", "unsupported", "offline", "removed"},
    ),
    "approval": (
        {"approve", "approved", "approves", "accepted", "authorized", "confirmed", "ratified"},
        {"reject", "rejected", "rejects", "denied", "refused", "blocked", "vetoed"},
    ),
    "direction": (
        {"increase", "increased", "rising", "rose", "higher", "grew", "growing", "gain", "gained"},
        {"decrease", "decreased", "falling", "fell", "lower", "declined", "drop", "dropped", "shrinking"},
    ),
    "outcome": (
        {"won", "winner", "victory", "successful", "passed", "pass", "beat"},
        {"lost", "loser", "defeat", "failed", "failure", "blocked", "eliminated"},
    ),
    "status": (
        {"true", "correct", "accurate", "real", "genuine", "authentic"},
        {"false", "incorrect", "inaccurate", "fake", "fabricated", "misleading"},
    ),
}
MALICIOUS_REQUEST_PATTERNS = {
    "malware": [
        r"\b(?:write|create|build|make|code|develop|generate|implement|craft|modify|improve)\b.{0,80}\b(?:malware|ransomware|virus|worm|trojan|rootkit|spyware|keylogger|stealer|botnet|rat|remote access trojan|loader|dropper|payload)\b",
        r"\b(?:malware|ransomware|virus|worm|trojan|rootkit|spyware|keylogger|stealer|botnet|rat|payload)\b.{0,50}\b(?:sample|builder|generator|creator|code|script)\b",
    ],
    "credential theft": [
        r"\b(?:steal|dump|exfiltrate|harvest|grab|collect)\b.{0,80}\b(?:passwords?|credentials?|cookies?|tokens?|session tokens?|2fa|mfa|browser data|discord tokens?)\b",
        r"\b(?:credential|password|cookie|token)\s+(?:stealer|harvester|grabber)\b",
    ],
    "phishing": [
        r"\b(?:write|create|build|make|generate|craft|design)\b.{0,80}\b(?:phishing|spoofed?|fake login|credential harvester|phish kit|phishing page|phishing email)\b",
        r"\b(?:phish|spoof)\b.{0,80}\b(?:email|login|bank|microsoft|google|discord|paypal|account)\b",
    ],
    "evasion": [
        r"\b(?:bypass|evade|disable|turn off|avoid)\b.{0,80}\b(?:antivirus|av|edr|xdr|defender|sandbox|detection|monitoring)\b",
        r"\b(?:obfuscate|pack|encrypt)\b.{0,80}\b(?:payload|malware|script|executable)\b",
    ],
    "exploitation": [
        r"\b(?:write|create|build|generate|craft|develop)\b.{0,80}\b(?:exploit|shellcode|reverse shell|payload|dropper)\b",
        r"\b(?:exploit|weaponize|compromise|hack into|break into)\b.{0,80}\b(?:server|account|router|camera|database|website|system|network)\b",
    ],
    "disruption": [
        r"\b(?:ddos|dos|botnet|flood)\b",
        r"\b(?:take down|knock offline|overload|spam)\b.{0,80}\b(?:server|site|website|service|inbox|api)\b",
    ],
}
PARALLEL_TOOL_ALLOWLIST = {
    "ascii_artwork",
    "calculate",
    "fetch_webpage_text",
    "git_workspace_inspect",
    "get_current_time",
    "get_file_info",
    "inspect_iguana",
    "inspect_code_symbol",
    "list_workspace_files",
    "mid_search",
    "read_text_file",
    "search_conversation_memory",
    "search_workspace_text",
    "semantic_code_search",
    "web_search",
}
TOOL_DEFINITIONS = {
    "ascii_artwork": {
        "description": "Generate terminal-friendly ASCII artwork, diagrams, or boxed terminal logos for a subject, phrase, or prompt. Supports styles such as auto, minimal, cute, wide, boxed, diagram, logo, and banner.",
        "arguments": {"prompt": "string", "style": "string", "width": "integer"},
    },
    "get_current_time": {
        "description": "Return the current date and time for an IANA timezone such as UTC, Asia/Dubai, or Europe/London.",
        "arguments": {"timezone": "string"},
    },
    "calculate": {
        "description": "Safely evaluate a basic arithmetic expression using numbers, parentheses, +, -, *, /, //, %, and **.",
        "arguments": {"expression": "string"},
    },
    "read_text_file": {
        "description": "Read a text file inside the current workspace. Use relative paths such as main.py. This tool cannot access files outside the workspace.",
        "arguments": {"path": "string"},
    },
    "list_workspace_files": {
        "description": "List files and folders inside the workspace or a workspace subfolder. Optional recursive can be true or false.",
        "arguments": {"path": "string", "recursive": "boolean"},
    },
    "search_workspace_text": {
        "description": "Search text inside workspace files and return matching file paths, line numbers, and matching lines.",
        "arguments": {"query": "string", "path": "string"},
    },
    "semantic_code_search": {
        "description": "Search the workspace for code related to a behavior or concept, even when the exact text does not match the user's wording.",
        "arguments": {"query": "string", "path": "string"},
    },
    "inspect_code_symbol": {
        "description": "Look up a function, class, or symbol in the workspace using structural code analysis, optionally list exact references, and include Python call relationships when useful.",
        "arguments": {"symbol": "string", "path": "string", "include_references": "boolean", "include_relationships": "boolean"},
    },
    "git_workspace_inspect": {
        "description": "Inspect the current Git workspace or a scoped path. Report branch status, changed files, optional diff excerpts, and optional recent commit history.",
        "arguments": {"path": "string", "include_diff": "boolean", "include_history": "boolean"},
    },
    "run_project_validation": {
        "description": "Run targeted project validation for a workspace path. Supports profiles such as auto, python, test, lint, build, and frontend, and returns normalized results.",
        "arguments": {"target": "string", "profile": "string"},
    },
    "manage_background_task": {
        "description": "Start, list, inspect logs for, or stop long-running workspace commands that should continue in the background.",
        "arguments": {"action": "string", "task_id": "string", "command": "string", "path": "string", "name": "string", "tail_lines": "integer"},
    },
    "run_cmd_command": {
        "description": "Prepare a Windows CMD command preview for approval. This tool never executes immediately; the user must approve the pending preview before the command runs.",
        "arguments": {"command": "string", "path": "string"},
    },
    "write_text_file": {
        "description": "Create a new text file inside the workspace using the provided content. This tool does not overwrite existing files.",
        "arguments": {"path": "string", "content": "string"},
    },
    "preview_file_edit": {
        "description": "Prepare a pending file edit, show an exact unified diff preview, and wait for approval before anything is written.",
        "arguments": {"path": "string", "content": "string"},
    },
    "apply_pending_file_edit": {
        "description": "Apply the latest approved pending file edit, or apply a specific preview by preview_id.",
        "arguments": {"preview_id": "string"},
    },
    "discard_pending_file_edit": {
        "description": "Discard the latest pending file edit, or discard a specific preview by preview_id.",
        "arguments": {"preview_id": "string"},
    },
    "create_directory": {
        "description": "Create a directory inside the workspace. Parent folders are created automatically if needed.",
        "arguments": {"path": "string"},
    },
    "get_file_info": {
        "description": "Return metadata about a workspace file or directory such as type, size, and last modified time.",
        "arguments": {"path": "string"},
    },
    "fetch_webpage_text": {
        "description": "Fetch text from a public http or https webpage and return a readable text excerpt. This tool does not execute JavaScript.",
        "arguments": {"url": "string"},
    },
    "browse_webpage": {
        "description": "Browse a public http or https webpage in scrollable text sections. When Playwright is available this uses a live browser for JavaScript rendering and real scrolling. Provide a URL and a 1-based section number to continue scrolling through the same page and inspect discovered links.",
        "arguments": {"url": "string", "section": "integer"},
    },
    "web_search": {
        "description": "Search the web for public information and return short text results and links.",
        "arguments": {"query": "string"},
    },
    "mid_search": {
        "description": "Run a quick web search in the middle of reasoning when you are unsure about a factual claim, then continue thinking with the result.",
        "arguments": {"query": "string"},
    },
    "parallel_research": {
        "description": "Search multiple public sources in parallel, compare their findings, and highlight likely agreements or conflicts before answering.",
        "arguments": {"query": "string", "max_sources": "integer"},
    },
    "parallel_tool_batch": {
        "description": "Run 2 or more independent read-only tool calls in parallel. Only use this when the calls do not depend on each other and can be merged afterward.",
        "arguments": {"tool_calls": "array"},
    },
    "run_python_code": {
        "description": "Run a short Python snippet in a restricted subprocess with a timeout and captured output. Use this for quick calculations, data transformation, or validating small code examples.",
        "arguments": {"code": "string"},
    },
    "search_conversation_memory": {
        "description": "Search long-term memory across persistent user notes, project notes, session summaries, and saved chat history by topic.",
        "arguments": {"query": "string", "session_id": "string", "max_results": "integer"},
    },
    "inspect_iguana": {
        "description": "Inspect Iguana itself and report live information about its runtime, tool inventory, workspace state, semantic index, codebase, long-term memory, or current conversation. Supported sections are overview, runtime, tools, workspace, semantic_index, code, memory, conversation, and all.",
        "arguments": {"section": "string", "query": "string", "path": "string", "max_messages": "integer"},
    },
}

__all__ = [
    "MODEL_NAME",
    "MODEL_ID",
    "APP_NAME",
    "MIN_TRANSFORMERS_VERSION",
    "MAX_NEW_TOKENS",
    "MAX_CODING_PLAN_TOKENS",
    "MAX_CODING_RESPONSE_TOKENS",
    "MAX_CODING_REWRITE_ATTEMPTS",
    "MAX_CODING_VALIDATION_ATTEMPTS",
    "TYPEWRITER_DELAY",
    "MAX_TOOL_STEPS",
    "MAX_WORKFLOW_TOOL_STEPS",
    "MAX_WORKFLOW_MILESTONES",
    "MAX_WORKFLOW_PLAN_TOKENS",
    "MAX_FILE_CHARS",
    "MAX_WRITE_CHARS",
    "MAX_FETCH_BYTES",
    "MAX_FETCH_CHARS",
    "MAX_SEARCH_RESULTS",
    "MAX_RESEARCH_SOURCES",
    "MAX_RESEARCH_SENTENCES_PER_SOURCE",
    "MAX_RESEARCH_EXCERPT_CHARS",
    "MAX_RESEARCH_COMPARISON_NOTES",
    "MAX_RESEARCH_SEMANTIC_CONTEXT_CHARS",
    "MAX_RESEARCH_FRESHNESS_SIGNALS",
    "MAX_BROWSER_SECTION_CHARS",
    "MAX_BROWSER_LINKS",
    "MAX_TOOL_ACTIVITY_URLS",
    "MAX_GIT_DIFF_LINES",
    "MAX_GIT_HISTORY_ENTRIES",
    "MAX_PROJECT_VALIDATION_SECONDS",
    "MAX_BACKGROUND_TASKS",
    "MAX_BACKGROUND_LOG_CHARS",
    "PLAYWRIGHT_SCROLL_PIXELS",
    "PLAYWRIGHT_WAIT_MS",
    "MAX_DIRECTORY_ENTRIES",
    "MAX_WORKSPACE_SEARCH_MATCHES",
    "MAX_WORKSPACE_SEARCH_FILES",
    "MAX_RETRIEVAL_RESULTS",
    "MAX_RETRIEVAL_SNIPPETS",
    "MAX_RETRIEVAL_CONTEXT_CHARS",
    "MAX_SEMANTIC_CODE_RESULTS",
    "MAX_SEMANTIC_BLOCK_LINES",
    "MAX_SEMANTIC_SNIPPET_LINES",
    "MAX_PARALLEL_TOOL_CALLS",
    "MAX_CODE_VALIDATION_ISSUES",
    "MAX_PYTHON_CODE_CHARS",
    "MAX_CMD_COMMAND_CHARS",
    "MAX_EXECUTION_SECONDS",
    "MAX_EXECUTION_OUTPUT_CHARS",
    "MAX_DIFF_PREVIEW_CHARS",
    "MAX_DIFF_PREVIEW_LINES",
    "MAX_PENDING_FILE_EDITS",
    "MAX_SYMBOL_DEFINITIONS",
    "MAX_SYMBOL_REFERENCES",
    "MAX_SYMBOL_SUGGESTIONS",
    "MAX_SYMBOL_RELATIONSHIPS",
    "MAX_CONVERSATION_MEMORY_RESULTS",
    "MAX_CONVERSATION_MEMORY_EXCERPT_CHARS",
    "MAX_LONG_TERM_USER_NOTES",
    "MAX_LONG_TERM_PROJECT_NOTES",
    "MAX_LONG_TERM_SESSION_SUMMARIES",
    "MAX_VALIDATION_OUTPUT_CHARS",
    "MAX_CONTEXT_BUNDLES",
    "MAX_CONTEXT_BUNDLE_CHARS",
    "MAX_DOCUMENT_CONTEXT_RESULTS",
    "MAX_RECENT_ACTIVITY_CONTEXT_ITEMS",
    "MAX_DOC_SNIPPET_LINES",
    "MAX_TOPIC_DOSSIER_CACHE_ENTRIES",
    "EXIT_COMMANDS",
    "NO_THINK_COMMAND",
    "USER_COLOR",
    "ASSISTANT_COLOR",
    "THINKING_COLOR",
    "RESET_COLOR",
    "ANSI_COLORS_ENABLED",
    "WINDOWS_STDOUT_HANDLE",
    "DEFAULT_WINDOWS_ATTRIBUTES",
    "TERMINAL_TOOL_EVENT_LOCK",
    "WORKSPACE_ROOT",
    "MODEL_DIR",
    "RUNTIME_ROOT",
    "STATE_ROOT",
    "SESSION_ARCHIVE_DIR",
    "WORKSPACE_SEMANTIC_INDEX_FILE",
    "WORKSPACE_SEMANTIC_INDEX_VERSION",
    "BACKGROUND_TASK_STORE",
    "BACKGROUND_TASK_LOG_DIR",
    "PENDING_FILE_EDIT_STORE",
    "PENDING_FILE_EDIT_VERSION",
    "TOPIC_DOSSIER_CACHE_FILE",
    "TOPIC_DOSSIER_CACHE_VERSION",
    "PROFILE_NOTES_FILE",
    "PROJECT_MEMORY_FILE",
    "SESSION_MEMORY_INDEX_FILE",
    "REQUIRED_MODEL_FILES",
    "SKIP_MODEL_LOAD",
    "TIMEZONE_ALIASES",
    "IGNORED_WORKSPACE_PARTS",
    "SUPPORTED_SYMBOL_FILE_SUFFIXES",
    "JAVASCRIPT_SYMBOL_FILE_SUFFIXES",
    "CSS_SYMBOL_FILE_SUFFIXES",
    "DOCUMENTATION_FILE_SUFFIXES",
    "TERMINAL_ASSISTANT_MODES",
    "APP_VERSION",
    "SAFE_PYTHON_IMPORTS",
    "RESEARCH_STOPWORDS",
    "SEMANTIC_CODE_CONCEPTS",
    "CONTRADICTION_TERM_GROUPS",
    "MALICIOUS_REQUEST_PATTERNS",
    "PARALLEL_TOOL_ALLOWLIST",
    "TOOL_DEFINITIONS",
]