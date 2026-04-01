import asyncio
import math
import json
import os
import re
import secrets
import sqlite3
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

sys.path.insert(0, str(Path(__file__).parent))

from main import (
    APP_NAME,
    build_long_term_memory_context_messages,
    build_response_payload,
    build_system_prompt,
    clear_all_long_term_memory,
    get_long_term_memory_stats,
    run_assistant_turn_detailed,
    update_long_term_memory,
)


app = FastAPI(title=f"{APP_NAME} Chat API")

STATE_ROOT = Path(__file__).resolve().parent / ".assistant_state"
SESSIONS_DIR = STATE_ROOT / "sessions"
PROFILE_FILE = STATE_ROOT / "profile.json"
RATE_LIMIT_DB_FILE = STATE_ROOT / "rate_limits.db"
SECURITY_FILE = STATE_ROOT / "security.json"
SESSION_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
MAX_PROFILE_NOTES = 20
STREAM_CHUNK_CHARS = 12
API_KEY_PREFIX = "iguana_"
DEFAULT_DEV_ORIGINS = [
    f"http://127.0.0.1:{port}" for port in range(5173, 5193)
] + [
    f"http://localhost:{port}" for port in range(5173, 5193)
]
SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-site",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=(), payment=(), usb=()",
    "Cache-Control": "no-store",
}


def ensure_state_dirs() -> None:
    SESSIONS_DIR.mkdir(parents=True, exist_ok=True)


def parse_allowed_origins() -> list[str]:
    configured_origins = os.environ.get("IGUANA_ALLOWED_ORIGINS", "").strip()
    if configured_origins:
        return [origin.strip() for origin in configured_origins.split(",") if origin.strip()]
    return DEFAULT_DEV_ORIGINS


def generate_api_key() -> str:
    return API_KEY_PREFIX + secrets.token_urlsafe(32)


def env_flag_enabled(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in {"1", "true", "yes", "on"}


def load_security_config() -> dict[str, Any]:
    ensure_state_dirs()
    if not SECURITY_FILE.exists():
        return {}

    try:
        security_data = json.loads(SECURITY_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}

    return security_data if isinstance(security_data, dict) else {}


def save_security_config(security_data: dict[str, Any]) -> None:
    ensure_state_dirs()
    SECURITY_FILE.write_text(json.dumps(security_data, ensure_ascii=False, indent=2), encoding="utf-8")


def ensure_security_config() -> dict[str, Any]:
    security_data = load_security_config()
    file_api_key = security_data.get("api_key")
    if isinstance(file_api_key, str) and file_api_key.strip():
        security_data["api_key"] = file_api_key.strip()
    return security_data


def is_api_key_auth_enabled(security_data: Optional[dict[str, Any]] = None) -> bool:
    if env_flag_enabled("IGUANA_REQUIRE_API_KEY") or env_flag_enabled("IGUANA_ENABLE_API_KEY_AUTH"):
        return True

    if os.environ.get("IGUANA_API_KEY", "").strip() or os.environ.get("IGUANA_API_KEYS", "").strip():
        return True

    security_data = security_data or load_security_config()
    auth_flag = security_data.get("auth_required", security_data.get("auth_enabled", False))
    if not auth_flag:
        return False

    file_api_key = security_data.get("api_key")
    return isinstance(file_api_key, str) and bool(file_api_key.strip())


def collect_api_keys(*, include_file_key: bool = False) -> list[str]:
    configured_keys = []
    env_keys = [
        os.environ.get("IGUANA_API_KEY", ""),
        *os.environ.get("IGUANA_API_KEYS", "").split(","),
    ]
    for candidate in env_keys:
        normalized_candidate = candidate.strip()
        if normalized_candidate and normalized_candidate not in configured_keys:
            configured_keys.append(normalized_candidate)

    file_api_key = SECURITY_CONFIG.get("api_key")
    if include_file_key and isinstance(file_api_key, str) and file_api_key.strip() and file_api_key.strip() not in configured_keys:
        configured_keys.append(file_api_key.strip())

    return configured_keys


def extract_api_key(request: Request) -> str:
    header_value = request.headers.get("x-api-key", "").strip()
    if header_value:
        return header_value

    authorization_header = request.headers.get("authorization", "").strip()
    if authorization_header.lower().startswith("bearer "):
        return authorization_header[7:].strip()

    return ""


def is_api_key_valid(candidate_key: str) -> bool:
    if not candidate_key:
        return False

    for configured_key in CONFIGURED_API_KEYS:
        if secrets.compare_digest(candidate_key, configured_key):
            return True

    return False


ALLOWED_ORIGINS = parse_allowed_origins()
SECURITY_CONFIG = ensure_security_config()
API_KEY_AUTH_ENABLED = is_api_key_auth_enabled(SECURITY_CONFIG)
CONFIGURED_API_KEYS = collect_api_keys(include_file_key=API_KEY_AUTH_ENABLED)

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type", "X-API-Key"],
)
RATE_LIMIT_RULES = {
    "/api/chat": (10, 60),
    "/api/chat/stream": (10, 60),
    "/api/clear": (20, 60),
    "/api/session/delete": (20, 60),
    "/api/profile/clear": (10, 60),
    "/api/memory/clear": (10, 60),
}
MAX_RATE_LIMIT_WINDOW_SECONDS = max(window_seconds for _, window_seconds in RATE_LIMIT_RULES.values())


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None


class ClearRequest(BaseModel):
    session_id: Optional[str] = None


class ChatResponse(BaseModel):
    session_id: str
    response: str
    thinking: Optional[str] = None
    tool_used: Optional[str] = None
    tool_trace: list[dict[str, Any]] = Field(default_factory=list)
    messages_count: int


rate_limit_lock = asyncio.Lock()


def ensure_rate_limit_db() -> None:
    ensure_state_dirs()
    with sqlite3.connect(RATE_LIMIT_DB_FILE) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS rate_limit_events (
                path TEXT NOT NULL,
                client TEXT NOT NULL,
                request_time REAL NOT NULL
            )
            """
        )
        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_rate_limit_lookup ON rate_limit_events(path, client, request_time)"
        )


def prune_rate_limit_db_unlocked(connection: sqlite3.Connection, now_epoch: float) -> None:
    connection.execute(
        "DELETE FROM rate_limit_events WHERE request_time <= ?",
        (now_epoch - MAX_RATE_LIMIT_WINDOW_SECONDS,),
    )


def load_rate_limit_state() -> None:
    ensure_rate_limit_db()


def build_initial_messages() -> list[dict[str, str]]:
    return [{"role": "system", "content": build_system_prompt()}]


def normalize_session_id(session_id: Optional[str]) -> str:
    if isinstance(session_id, str) and SESSION_ID_PATTERN.fullmatch(session_id.strip()):
        return session_id.strip()
    return uuid.uuid4().hex[:12]


def get_session_file(session_id: str) -> Path:
    ensure_state_dirs()
    return SESSIONS_DIR / f"{session_id}.json"


def load_session_messages(session_id: str) -> list[dict[str, Any]]:
    session_file = get_session_file(session_id)
    if not session_file.exists():
        return build_initial_messages()

    try:
        session_data = json.loads(session_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return build_initial_messages()

    messages = session_data.get("messages")
    if not isinstance(messages, list) or not messages:
        return build_initial_messages()

    validated_messages = []
    for message in messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        if isinstance(role, str) and isinstance(content, str):
            validated_message = {"role": role, "content": content}
            tool_used = message.get("tool_used")
            tool_trace = message.get("tool_trace")
            if isinstance(tool_used, str):
                validated_message["tool_used"] = tool_used
            if isinstance(tool_trace, list):
                validated_message["tool_trace"] = tool_trace
            validated_messages.append(validated_message)

    if not validated_messages or validated_messages[0].get("role") != "system":
        return build_initial_messages()

    return validated_messages


def save_session_messages(session_id: str, messages: list[dict[str, str]]) -> None:
    session_file = get_session_file(session_id)
    payload = {
        "session_id": session_id,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "messages": messages,
    }
    session_file.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def clear_session_messages(session_id: str) -> None:
    session_file = get_session_file(session_id)
    if session_file.exists():
        session_file.unlink()


def delete_session_messages(session_id: str) -> bool:
    session_file = get_session_file(session_id)
    if not session_file.exists():
        return False

    session_file.unlink()
    return True


def normalize_preview_text(text: str, max_chars: int) -> str:
    normalized_text = re.sub(r"\s+", " ", text).strip()
    if len(normalized_text) <= max_chars:
        return normalized_text
    return normalized_text[: max_chars - 1].rstrip() + "..."


def build_session_summary(session_file: Path) -> Optional[dict[str, Any]]:
    try:
        session_data = json.loads(session_file.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None

    raw_messages = session_data.get("messages")
    if not isinstance(raw_messages, list):
        return None

    messages = []
    for message in raw_messages:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = message.get("content")
        if isinstance(role, str) and isinstance(content, str):
            messages.append({"role": role, "content": content})

    user_messages = [message["content"] for message in messages if message["role"] == "user" and message["content"].strip()]
    visible_messages = [message for message in messages[1:] if message["content"].strip()]
    if not visible_messages:
        return None

    last_message = visible_messages[-1]
    last_payload = build_response_payload(last_message["content"]) if last_message["role"] == "assistant" else {"response": last_message["content"]}
    title_source = user_messages[0] if user_messages else "New chat"
    updated_at = session_data.get("updated_at") or datetime.utcfromtimestamp(session_file.stat().st_mtime).isoformat(timespec="seconds") + "Z"

    return {
        "session_id": session_data.get("session_id") or session_file.stem,
        "title": normalize_preview_text(title_source, 44),
        "preview": normalize_preview_text(last_payload.get("response", ""), 84),
        "updated_at": updated_at,
        "message_count": len(visible_messages),
    }


def list_session_summaries() -> list[dict[str, Any]]:
    ensure_state_dirs()
    session_summaries = []
    for session_file in SESSIONS_DIR.glob("*.json"):
        summary = build_session_summary(session_file)
        if summary:
            session_summaries.append(summary)

    session_summaries.sort(key=lambda summary: summary["updated_at"], reverse=True)
    return session_summaries


def load_profile_notes() -> list[str]:
    ensure_state_dirs()
    if not PROFILE_FILE.exists():
        return []

    try:
        profile_data = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []

    notes = profile_data.get("notes", [])
    if not isinstance(notes, list):
        return []
    return [note for note in notes if isinstance(note, str) and note.strip()]


def save_profile_notes(notes: list[str]) -> None:
    ensure_state_dirs()
    PROFILE_FILE.write_text(
        json.dumps({"notes": notes[-MAX_PROFILE_NOTES:]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def clear_profile_notes() -> None:
    save_profile_notes([])


def extract_profile_notes(user_message: str) -> list[str]:
    normalized_message = re.sub(r"\s+", " ", user_message).strip()
    extracted_notes = []
    note_patterns = [
        (r"\bmy name is\s+([A-Za-z][A-Za-z0-9_-]{0,40})", lambda match: f"User name: {match.group(1)}"),
        (r"\bcall me\s+([A-Za-z][A-Za-z0-9_-]{0,40})", lambda match: f"Preferred name: {match.group(1)}"),
        (r"\bi prefer\s+([^.!?]{3,100})", lambda match: f"Preference: {match.group(1).strip()}"),
        (r"\bi am working on\s+([^.!?]{3,100})", lambda match: f"Current project: {match.group(1).strip()}"),
        (r"\bi work on\s+([^.!?]{3,100})", lambda match: f"Current project: {match.group(1).strip()}"),
    ]

    for pattern, formatter in note_patterns:
        match = re.search(pattern, normalized_message, flags=re.IGNORECASE)
        if match:
            extracted_notes.append(formatter(match))

    return extracted_notes


def update_profile_notes(user_message: str) -> None:
    existing_notes = load_profile_notes()
    for note in extract_profile_notes(user_message):
        if note not in existing_notes:
            existing_notes.append(note)
    save_profile_notes(existing_notes)


def build_profile_context_messages() -> list[str]:
    notes = load_profile_notes()
    if not notes:
        return []
    return ["Known persistent user notes:\n" + "\n".join(f"- {note}" for note in notes)]


def chunk_text(text: str, target_chars: int = STREAM_CHUNK_CHARS):
    if not text:
        return

    tokens = re.findall(r"\S+\s*|\n", text)
    current_chunk = ""
    for token in tokens:
        if current_chunk and len(current_chunk) + len(token) > target_chars:
            yield current_chunk
            current_chunk = token
        else:
            current_chunk += token

    if current_chunk:
        yield current_chunk


def encode_stream_event(event: dict[str, Any]) -> str:
    return json.dumps(event, ensure_ascii=False) + "\n"


def get_rate_limit_key(request: Request) -> tuple[str, str]:
    forwarded_for = request.headers.get("x-forwarded-for", "").split(",", 1)[0].strip()
    client_host = forwarded_for or (request.client.host if request.client else "unknown")
    return request.url.path, client_host


async def check_rate_limit(request: Request) -> Optional[JSONResponse]:
    rate_rule = RATE_LIMIT_RULES.get(request.url.path)
    if rate_rule is None:
        return None

    max_requests, window_seconds = rate_rule
    current_time = time.time()
    path, client_host = get_rate_limit_key(request)

    async with rate_limit_lock:
        with sqlite3.connect(RATE_LIMIT_DB_FILE, timeout=5) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=NORMAL")
            connection.execute("BEGIN IMMEDIATE")
            prune_rate_limit_db_unlocked(connection, current_time)

            cutoff_time = current_time - window_seconds
            request_count, oldest_request_time = connection.execute(
                """
                SELECT COUNT(*), MIN(request_time)
                FROM rate_limit_events
                WHERE path = ? AND client = ? AND request_time > ?
                """,
                (path, client_host, cutoff_time),
            ).fetchone()

            if request_count >= max_requests and oldest_request_time is not None:
                retry_after_seconds = max(1, math.ceil(window_seconds - (current_time - oldest_request_time)))
                return JSONResponse(
                    status_code=429,
                    content={
                        "detail": "Rate limit exceeded. Please wait before sending more requests.",
                        "retry_after": retry_after_seconds,
                    },
                    headers={
                        "Retry-After": str(retry_after_seconds),
                        "X-RateLimit-Limit": str(max_requests),
                        "X-RateLimit-Window": str(window_seconds),
                    },
                )

            connection.execute(
                "INSERT INTO rate_limit_events(path, client, request_time) VALUES (?, ?, ?)",
                (path, client_host, current_time),
            )

    return None


@app.middleware("http")
async def rate_limit_middleware(request: Request, call_next):
    limited_response = await check_rate_limit(request)
    if limited_response is not None:
        return limited_response

    response = await call_next(request)
    rate_rule = RATE_LIMIT_RULES.get(request.url.path)
    if rate_rule is not None:
        max_requests, window_seconds = rate_rule
        response.headers.setdefault("X-RateLimit-Limit", str(max_requests))
        response.headers.setdefault("X-RateLimit-Window", str(window_seconds))
    return response


@app.middleware("http")
async def authentication_middleware(request: Request, call_next):
    if request.method == "OPTIONS":
        return await call_next(request)

    if API_KEY_AUTH_ENABLED and request.url.path.startswith("/api/") and not is_api_key_valid(extract_api_key(request)):
        return JSONResponse(
            status_code=401,
            content={
                "detail": "A valid API key is required. Send it with Authorization: Bearer <key> or X-API-Key.",
            },
            headers={"WWW-Authenticate": "Bearer"},
        )

    return await call_next(request)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    for header_name, header_value in SECURITY_HEADERS.items():
        response.headers.setdefault(header_name, header_value)
    return response


load_rate_limit_state()


def run_chat_turn(
    session_id: str,
    user_message: str,
    tool_event_callback: Optional[callable] = None,
) -> dict[str, Any]:
    cleaned_message = user_message.strip()
    if not cleaned_message:
        raise ValueError("Message cannot be empty")

    messages = load_session_messages(session_id)
    messages.append({"role": "user", "content": cleaned_message})
    update_long_term_memory(session_id, cleaned_message)
    extra_system_messages = build_long_term_memory_context_messages()

    turn_result = run_assistant_turn_detailed(
        messages,
        extra_system_messages=extra_system_messages,
        tool_event_callback=tool_event_callback,
        turn_context={"session_id": session_id},
    )
    assistant_response = turn_result["response_text"]
    update_long_term_memory(session_id, cleaned_message, assistant_response)
    messages.append(
        {
            "role": "assistant",
            "content": assistant_response,
            "tool_used": turn_result["tool_used"],
            "tool_trace": turn_result["tool_trace"],
        }
    )
    save_session_messages(session_id, messages)

    response_payload = build_response_payload(assistant_response)
    return {
        "session_id": session_id,
        "response": response_payload["response"],
        "thinking": response_payload["thinking"] or None,
        "tool_used": turn_result["tool_used"],
        "tool_trace": turn_result["tool_trace"],
        "messages_count": len(messages),
    }


def serialize_session_messages(messages: list[dict[str, str]]) -> list[dict[str, Any]]:
    serialized_messages = []
    for message in messages[1:]:
        if message["role"] == "assistant":
            response_payload = build_response_payload(message["content"])
            serialized_messages.append(
                {
                    "role": "assistant",
                    "content": response_payload["response"],
                    "thinking": response_payload["thinking"] or "",
                    "tool_used": message.get("tool_used"),
                    "tool_trace": message.get("tool_trace", []),
                }
            )
        else:
            serialized_messages.append(
                {
                    "role": message["role"],
                    "content": message["content"],
                    "thinking": "",
                    "tool_used": None,
                    "tool_trace": [],
                }
            )

    return serialized_messages


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest):
    try:
        session_id = normalize_session_id(request.session_id)
        result = await asyncio.to_thread(run_chat_turn, session_id, request.message)
        return ChatResponse(**result)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=500, detail=str(error)) from error


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest):
    session_id = normalize_session_id(request.session_id)
    cleaned_message = request.message.strip()
    if not cleaned_message:
        raise HTTPException(status_code=400, detail="Message cannot be empty")

    async def stream_events():
        yield encode_stream_event({"type": "session", "session_id": session_id})
        yield encode_stream_event({"type": "status", "message": "Planning response..."})

        event_queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        event_loop = asyncio.get_running_loop()

        def emit_tool_event(event_payload: dict[str, Any]) -> None:
            stream_event = {"type": "tool"}
            for key, value in event_payload.items():
                if key != "type":
                    stream_event[key] = value

            event_loop.call_soon_threadsafe(
                event_queue.put_nowait,
                stream_event,
            )

        result_task = asyncio.create_task(
            asyncio.to_thread(run_chat_turn, session_id, cleaned_message, emit_tool_event)
        )

        result = None
        while True:
            if result_task.done() and event_queue.empty():
                break

            try:
                event = await asyncio.wait_for(event_queue.get(), timeout=0.05)
                yield encode_stream_event(event)
            except TimeoutError:
                continue

        try:
            result = await result_task
        except Exception as error:
            yield encode_stream_event({"type": "error", "error": str(error)})
            return

        current_thinking = ""
        current_response = ""
        final_thinking = result["thinking"] or ""
        final_response = result["response"] or ""

        if final_thinking:
            yield encode_stream_event({"type": "status", "message": "Streaming reasoning..."})
            for chunk in chunk_text(final_thinking):
                current_thinking += chunk
                yield encode_stream_event(
                    {
                        "type": "delta",
                        "thinking": current_thinking,
                        "response": current_response,
                        "tool_used": result["tool_used"],
                    }
                )

        if final_response:
            yield encode_stream_event({"type": "status", "message": "Streaming answer..."})
            for chunk in chunk_text(final_response):
                current_response += chunk
                yield encode_stream_event(
                    {
                        "type": "delta",
                        "thinking": current_thinking,
                        "response": current_response,
                        "tool_used": result["tool_used"],
                    }
                )

        yield encode_stream_event({"type": "final", **result})

    return StreamingResponse(stream_events(), media_type="application/x-ndjson")


@app.get("/api/history/{session_id}")
async def get_history(session_id: str):
    normalized_session_id = normalize_session_id(session_id)
    messages = load_session_messages(normalized_session_id)
    return {
        "session_id": normalized_session_id,
        "messages": serialize_session_messages(messages),
    }


@app.get("/api/sessions")
async def get_sessions():
    return {"sessions": list_session_summaries()}


@app.post("/api/clear")
async def clear_history(request: ClearRequest):
    session_id = normalize_session_id(request.session_id)
    clear_session_messages(session_id)
    return {"status": "cleared", "session_id": session_id}


@app.post("/api/session/delete")
async def delete_session(request: ClearRequest):
    if not isinstance(request.session_id, str) or not SESSION_ID_PATTERN.fullmatch(request.session_id.strip()):
        raise HTTPException(status_code=400, detail="A valid session_id is required.")

    session_id = request.session_id.strip()
    if not delete_session_messages(session_id):
        raise HTTPException(status_code=404, detail="Session not found.")

    return {"status": "deleted", "session_id": session_id}


@app.post("/api/profile/clear")
async def clear_profile_memory():
    clear_profile_notes()
    return {"status": "cleared"}


@app.post("/api/memory/clear")
async def clear_all_memory():
    clear_all_long_term_memory()
    return {"status": "cleared"}


@app.get("/api/health")
async def health():
    ensure_state_dirs()
    memory_stats = get_long_term_memory_stats()
    return {
        "status": "ok",
        "session_count": len(list(SESSIONS_DIR.glob("*.json"))),
        "profile_notes": memory_stats["profile_notes"],
        "project_notes": memory_stats["project_notes"],
        "session_memory": memory_stats["session_summaries"],
        "auth_required": API_KEY_AUTH_ENABLED,
        "auth_scheme": "api_key" if API_KEY_AUTH_ENABLED else "none",
        "allowed_origins": ALLOWED_ORIGINS,
        "security_file": str(SECURITY_FILE) if SECURITY_FILE.exists() else "",
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)