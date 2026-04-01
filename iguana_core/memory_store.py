import json
import re
from datetime import datetime, timezone


def load_note_list(file_path, max_items, *, ensure_state_root):
    ensure_state_root()
    if not file_path.is_file():
        return []

    try:
        stored_data = json.loads(file_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []

    notes = stored_data.get("notes", [])
    if not isinstance(notes, list):
        return []

    normalized_notes = []
    seen_notes = set()
    for note in notes:
        if not isinstance(note, str):
            continue
        cleaned_note = re.sub(r"\s+", " ", note).strip()
        if not cleaned_note:
            continue
        lowered_note = cleaned_note.lower()
        if lowered_note in seen_notes:
            continue
        seen_notes.add(lowered_note)
        normalized_notes.append(cleaned_note)

    return normalized_notes[-max_items:]


def save_note_list(file_path, notes, max_items, *, ensure_state_root):
    ensure_state_root()
    normalized_notes = []
    seen_notes = set()
    for note in notes:
        if not isinstance(note, str):
            continue
        cleaned_note = re.sub(r"\s+", " ", note).strip()
        if not cleaned_note:
            continue
        lowered_note = cleaned_note.lower()
        if lowered_note in seen_notes:
            continue
        seen_notes.add(lowered_note)
        normalized_notes.append(cleaned_note)

    file_path.write_text(
        json.dumps({"notes": normalized_notes[-max_items:]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def load_profile_notes(profile_notes_file, max_long_term_user_notes, *, ensure_state_root):
    return load_note_list(profile_notes_file, max_long_term_user_notes, ensure_state_root=ensure_state_root)


def save_profile_notes(profile_notes_file, notes, max_long_term_user_notes, *, ensure_state_root):
    save_note_list(profile_notes_file, notes, max_long_term_user_notes, ensure_state_root=ensure_state_root)


def clear_profile_notes(profile_notes_file, max_long_term_user_notes, *, ensure_state_root):
    save_profile_notes(profile_notes_file, [], max_long_term_user_notes, ensure_state_root=ensure_state_root)


def load_project_memory_notes(project_memory_file, max_long_term_project_notes, *, ensure_state_root):
    return load_note_list(project_memory_file, max_long_term_project_notes, ensure_state_root=ensure_state_root)


def save_project_memory_notes(project_memory_file, notes, max_long_term_project_notes, *, ensure_state_root):
    save_note_list(project_memory_file, notes, max_long_term_project_notes, ensure_state_root=ensure_state_root)


def clear_project_memory_notes(project_memory_file, max_long_term_project_notes, *, ensure_state_root):
    save_project_memory_notes(project_memory_file, [], max_long_term_project_notes, ensure_state_root=ensure_state_root)


def load_session_memory_index(
    session_memory_index_file,
    max_long_term_session_summaries,
    *,
    ensure_state_root,
    trim_inspection_text,
):
    ensure_state_root()
    if not session_memory_index_file.is_file():
        return {"version": 1, "sessions": []}

    try:
        stored_state = json.loads(session_memory_index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "sessions": []}

    sessions = stored_state.get("sessions", [])
    if not isinstance(sessions, list):
        sessions = []

    normalized_sessions = []
    for session_entry in sessions:
        if not isinstance(session_entry, dict):
            continue
        session_id = str(session_entry.get("session_id") or "").strip()
        if not session_id:
            continue
        normalized_sessions.append(
            {
                "session_id": session_id,
                "title": trim_inspection_text(str(session_entry.get("title") or ""), max_chars=80),
                "summary": trim_inspection_text(str(session_entry.get("summary") or ""), max_chars=280),
                "topics": [
                    topic
                    for topic in session_entry.get("topics", [])
                    if isinstance(topic, str) and topic.strip()
                ][:8],
                "updated_at": str(session_entry.get("updated_at") or "").strip(),
            }
        )

    normalized_sessions.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
    return {"version": 1, "sessions": normalized_sessions[:max_long_term_session_summaries]}


def save_session_memory_index(
    state,
    session_memory_index_file,
    max_long_term_session_summaries,
    *,
    ensure_state_root,
):
    ensure_state_root()
    sessions = state.get("sessions", []) if isinstance(state, dict) else []
    session_memory_index_file.write_text(
        json.dumps({"version": 1, "sessions": sessions[:max_long_term_session_summaries]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def clear_session_memory_index(
    session_memory_index_file,
    max_long_term_session_summaries,
    *,
    ensure_state_root,
):
    save_session_memory_index(
        {"version": 1, "sessions": []},
        session_memory_index_file,
        max_long_term_session_summaries,
        ensure_state_root=ensure_state_root,
    )


def clear_all_long_term_memory(
    profile_notes_file,
    project_memory_file,
    session_memory_index_file,
    max_long_term_user_notes,
    max_long_term_project_notes,
    max_long_term_session_summaries,
    *,
    ensure_state_root,
):
    clear_profile_notes(profile_notes_file, max_long_term_user_notes, ensure_state_root=ensure_state_root)
    clear_project_memory_notes(project_memory_file, max_long_term_project_notes, ensure_state_root=ensure_state_root)
    clear_session_memory_index(
        session_memory_index_file,
        max_long_term_session_summaries,
        ensure_state_root=ensure_state_root,
    )


def extract_profile_notes_from_text(user_message):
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


def extract_project_memory_notes_from_text(user_message):
    normalized_message = re.sub(r"\s+", " ", user_message).strip()
    project_patterns = [
        r"\bthis project uses\s+([^.!?]{3,140})",
        r"\bthe project uses\s+([^.!?]{3,140})",
        r"\bthe app uses\s+([^.!?]{3,140})",
        r"\bthe backend uses\s+([^.!?]{3,140})",
        r"\bthe frontend uses\s+([^.!?]{3,140})",
        r"\bwe are building\s+([^.!?]{3,140})",
        r"\bthis app is\s+([^.!?]{3,140})",
    ]
    extracted_notes = []
    for pattern in project_patterns:
        match = re.search(pattern, normalized_message, flags=re.IGNORECASE)
        if match:
            extracted_notes.append(f"Project note: {match.group(1).strip()}")
    return extracted_notes


def extract_memory_topics(*texts, extract_query_terms_fn, research_stopwords):
    topic_counts = {}
    for text in texts:
        if not isinstance(text, str) or not text.strip():
            continue
        direct_terms = extract_query_terms_fn(text)
        for term in direct_terms:
            if term in research_stopwords:
                continue
            topic_counts[term] = topic_counts.get(term, 0) + 1

    ranked_topics = sorted(topic_counts.items(), key=lambda item: (-item[1], item[0]))
    return [topic for topic, _ in ranked_topics[:8]]


def update_long_term_memory(
    session_id,
    user_message,
    assistant_response=None,
    *,
    load_profile_notes_fn,
    save_profile_notes_fn,
    load_project_memory_notes_fn,
    save_project_memory_notes_fn,
    load_session_memory_index_fn,
    save_session_memory_index_fn,
    build_response_payload_fn,
    trim_inspection_text,
    extract_query_terms_fn,
    research_stopwords,
    max_long_term_session_summaries,
):
    normalized_user_message = re.sub(r"\s+", " ", str(user_message or "")).strip()
    if not normalized_user_message:
        return

    profile_notes = load_profile_notes_fn()
    for note in extract_profile_notes_from_text(normalized_user_message):
        if note not in profile_notes:
            profile_notes.append(note)
    save_profile_notes_fn(profile_notes)

    project_notes = load_project_memory_notes_fn()
    for note in extract_project_memory_notes_from_text(normalized_user_message):
        if note not in project_notes:
            project_notes.append(note)
    save_project_memory_notes_fn(project_notes)

    if not isinstance(session_id, str) or not session_id.strip():
        return

    response_text = build_response_payload_fn(assistant_response)["response"] if isinstance(assistant_response, str) else ""
    session_state = load_session_memory_index_fn()
    session_entries = [
        entry for entry in session_state.get("sessions", []) if entry.get("session_id") != session_id.strip()
    ]
    updated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    session_entries.append(
        {
            "session_id": session_id.strip(),
            "title": trim_inspection_text(normalized_user_message, max_chars=80),
            "summary": trim_inspection_text(
                f"User: {normalized_user_message}" + (f" | Assistant: {response_text}" if response_text else ""),
                max_chars=280,
            ),
            "topics": extract_memory_topics(
                normalized_user_message,
                response_text,
                extract_query_terms_fn=extract_query_terms_fn,
                research_stopwords=research_stopwords,
            ),
            "updated_at": updated_at,
        }
    )
    session_entries.sort(key=lambda item: item.get("updated_at", ""), reverse=True)
    save_session_memory_index_fn({"version": 1, "sessions": session_entries[:max_long_term_session_summaries]})


def build_long_term_memory_context_messages(
    *,
    load_profile_notes_fn,
    load_project_memory_notes_fn,
    load_session_memory_index_fn,
):
    context_messages = []
    profile_notes = load_profile_notes_fn()
    project_notes = load_project_memory_notes_fn()
    session_summaries = load_session_memory_index_fn().get("sessions", [])[:3]

    if profile_notes:
        context_messages.append("Known persistent user notes:\n" + "\n".join(f"- {note}" for note in profile_notes))
    if project_notes:
        context_messages.append("Known project notes:\n" + "\n".join(f"- {note}" for note in project_notes))
    if session_summaries:
        context_messages.append(
            "Recent session memory:\n"
            + "\n".join(
                f"- {entry['session_id']}: {entry['summary']}"
                for entry in session_summaries
                if entry.get("summary")
            )
        )

    return context_messages


def get_long_term_memory_stats(*, load_profile_notes_fn, load_project_memory_notes_fn, load_session_memory_index_fn):
    return {
        "profile_notes": len(load_profile_notes_fn()),
        "project_notes": len(load_project_memory_notes_fn()),
        "session_summaries": len(load_session_memory_index_fn().get("sessions", [])),
    }


def load_session_archive_records(*, ensure_state_root, session_archive_dir, trim_inspection_text):
    ensure_state_root()
    session_records = []
    for session_file in session_archive_dir.glob("*.json"):
        try:
            session_data = json.loads(session_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue

        raw_messages = session_data.get("messages", [])
        if not isinstance(raw_messages, list):
            continue

        visible_messages = []
        first_user_message = ""
        for raw_message in raw_messages[1:]:
            if not isinstance(raw_message, dict):
                continue
            role = raw_message.get("role")
            content = raw_message.get("content")
            if role not in {"user", "assistant"} or not isinstance(content, str) or not content.strip():
                continue

            visible_messages.append({"role": role, "content": content.strip()})
            if not first_user_message and role == "user":
                first_user_message = content.strip()

        if not visible_messages:
            continue

        updated_at = session_data.get("updated_at")
        if not isinstance(updated_at, str) or not updated_at.strip():
            updated_at = datetime.fromtimestamp(session_file.stat().st_mtime).isoformat(timespec="seconds") + "Z"

        session_records.append(
            {
                "session_id": str(session_data.get("session_id") or session_file.stem),
                "title": trim_inspection_text(first_user_message or session_file.stem, max_chars=60),
                "updated_at": updated_at,
                "messages": visible_messages,
            }
        )

    session_records.sort(key=lambda record: record["updated_at"], reverse=True)
    return session_records


def normalize_conversation_memory_limit(max_results, max_conversation_memory_results):
    if max_results is None:
        return max_conversation_memory_results
    if isinstance(max_results, bool):
        raise ValueError("The max_results argument must be a positive integer.")
    if isinstance(max_results, str) and max_results.strip().isdigit():
        max_results = int(max_results.strip())
    if not isinstance(max_results, int) or max_results < 1:
        raise ValueError("The max_results argument must be a positive integer.")
    return min(max_results, max_conversation_memory_results)


def search_conversation_memory(
    query,
    session_id=None,
    max_results=None,
    execution_context=None,
    *,
    max_conversation_memory_results,
    max_conversation_memory_excerpt_chars,
    get_execution_session_id_fn,
    build_semantic_query_profile_fn,
    score_semantic_text_fn,
    normalize_code_search_text_fn,
    load_profile_notes_fn,
    load_project_memory_notes_fn,
    load_session_memory_index_fn,
    load_session_archive_records_fn,
    trim_inspection_text,
    build_response_payload_fn,
):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("The query argument must be a non-empty string.")

    query_text = query.strip()
    result_limit = normalize_conversation_memory_limit(max_results, max_conversation_memory_results)
    target_session_id = session_id.strip() if isinstance(session_id, str) and session_id.strip() else ""
    current_session_id = get_execution_session_id_fn(execution_context)
    direct_terms, expanded_terms, active_concepts = build_semantic_query_profile_fn(query_text)
    if not direct_terms and not expanded_terms:
        raise ValueError("Conversation memory search could not build a useful query.")

    memory_matches = []
    for note_kind, notes in [
        ("user_note", load_profile_notes_fn()),
        ("project_note", load_project_memory_notes_fn()),
    ]:
        for note in notes:
            score, matched_terms, _ = score_semantic_text_fn(
                note.lower(),
                normalize_code_search_text_fn(note),
                direct_terms,
                expanded_terms,
                active_concepts,
            )
            if score <= 0:
                continue

            memory_matches.append(
                {
                    "kind": note_kind,
                    "session_id": "",
                    "title": "Persistent memory",
                    "updated_at": "",
                    "role": "memory",
                    "excerpt": trim_inspection_text(note, max_chars=max_conversation_memory_excerpt_chars),
                    "score": score,
                    "matched_terms": matched_terms,
                }
            )

    for session_summary in load_session_memory_index_fn().get("sessions", []):
        searchable_text = " ".join(
            [
                session_summary.get("title", ""),
                session_summary.get("summary", ""),
                " ".join(session_summary.get("topics", [])),
            ]
        ).strip()
        if not searchable_text:
            continue

        score, matched_terms, _ = score_semantic_text_fn(
            searchable_text.lower(),
            normalize_code_search_text_fn(searchable_text),
            direct_terms,
            expanded_terms,
            active_concepts,
        )
        if score <= 0:
            continue

        memory_matches.append(
            {
                "kind": "session_summary",
                "session_id": session_summary.get("session_id", ""),
                "title": session_summary.get("title", session_summary.get("session_id", "session")),
                "updated_at": session_summary.get("updated_at", ""),
                "role": "summary",
                "excerpt": trim_inspection_text(
                    session_summary.get("summary", ""),
                    max_chars=max_conversation_memory_excerpt_chars,
                ),
                "score": score,
                "matched_terms": matched_terms,
            }
        )

    matching_entries = []
    for session_record in load_session_archive_records_fn():
        if target_session_id and session_record["session_id"] != target_session_id:
            continue
        if not target_session_id and current_session_id != "terminal" and session_record["session_id"] == current_session_id:
            continue

        title_score, _, _ = score_semantic_text_fn(
            session_record["title"].lower(),
            normalize_code_search_text_fn(session_record["title"]),
            direct_terms,
            expanded_terms,
            active_concepts,
        )
        for message in session_record["messages"]:
            response_text = build_response_payload_fn(message["content"])["response"] if message["role"] == "assistant" else message["content"]
            score, matched_terms, _ = score_semantic_text_fn(
                response_text.lower(),
                normalize_code_search_text_fn(response_text),
                direct_terms,
                expanded_terms,
                active_concepts,
            )
            total_score = score + (title_score * 2)
            if total_score <= 0:
                continue

            matching_entries.append(
                {
                    "session_id": session_record["session_id"],
                    "title": session_record["title"],
                    "updated_at": session_record["updated_at"],
                    "role": message["role"],
                    "excerpt": trim_inspection_text(response_text, max_chars=max_conversation_memory_excerpt_chars),
                    "score": total_score,
                    "matched_terms": matched_terms,
                }
            )

    if not matching_entries and not memory_matches:
        return f"No prior conversation matches were found for '{query_text}'."

    memory_matches.sort(key=lambda item: (-item["score"], item["updated_at"], item["title"]))
    matching_entries.sort(key=lambda item: (-item["score"], item["updated_at"], item["session_id"]))
    result_lines = [f"Conversation memory results for '{query_text}':"]

    for index, entry in enumerate(memory_matches[:result_limit], start=1):
        match_summary = ", ".join(entry["matched_terms"][:4]) if entry["matched_terms"] else "semantic match"
        if entry["kind"] == "session_summary":
            result_lines.append(
                f"M{index}. Session summary {entry['session_id']} | {entry['updated_at']} | title: {entry['title']} | terms: {match_summary}"
            )
        elif entry["kind"] == "project_note":
            result_lines.append(f"M{index}. Project note | terms: {match_summary}")
        else:
            result_lines.append(f"M{index}. User note | terms: {match_summary}")
        result_lines.append(f"   {entry['role']}: {entry['excerpt']}")

    for index, entry in enumerate(matching_entries[:result_limit], start=1):
        match_summary = ", ".join(entry["matched_terms"][:4]) if entry["matched_terms"] else "semantic match"
        result_lines.append(
            f"{index}. Session {entry['session_id']} | {entry['updated_at']} | title: {entry['title']} | terms: {match_summary}"
        )
        result_lines.append(f"   {entry['role']}: {entry['excerpt']}")

    return "\n".join(result_lines)