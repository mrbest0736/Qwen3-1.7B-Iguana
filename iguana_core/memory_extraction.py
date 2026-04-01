import re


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