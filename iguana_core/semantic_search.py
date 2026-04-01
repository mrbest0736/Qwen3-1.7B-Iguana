from collections import Counter
import hashlib
import json
import math
import re


INDEX_TERM_STOPWORDS = {
    "and",
    "the",
    "for",
    "from",
    "with",
    "this",
    "that",
    "return",
    "true",
    "false",
    "none",
    "null",
    "const",
    "class",
    "function",
    "async",
    "await",
    "import",
    "export",
    "default",
    "self",
}
EMBEDDING_VECTOR_DIMENSION = 64


def normalize_code_search_text(text):
    normalized_text = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    normalized_text = re.sub(r"[_./\\-]+", " ", normalized_text)
    return normalized_text.lower()


def build_embedding_source_text(formatted_path, role, searchable_text, summary_text, semantic_terms, symbol_definitions, symbol_relationships):
    return " ".join(
        [
            formatted_path,
            role,
            summary_text,
            " ".join(semantic_terms[:16]),
            " ".join(definition.get("qualname", "") for definition in symbol_definitions[:16]),
            " ".join(called_symbol for relationship in symbol_relationships[:16] for called_symbol in relationship.get("calls", [])[:12]),
            " ".join(imported_symbol for relationship in symbol_relationships[:16] for imported_symbol in relationship.get("imports", [])[:12]),
            " ".join(inherited_symbol for relationship in symbol_relationships[:16] for inherited_symbol in relationship.get("inherits", [])[:8]),
            searchable_text[:4000],
        ]
    )


def build_hashed_embedding_vector(text, *, normalize_code_search_text_fn=normalize_code_search_text, vector_dimension=EMBEDDING_VECTOR_DIMENSION):
    vector = [0.0] * max(8, int(vector_dimension or EMBEDDING_VECTOR_DIMENSION))
    normalized_text = normalize_code_search_text_fn(text)
    tokens = [token for token in re.findall(r"[a-z0-9_]+", normalized_text) if len(token) >= 2]
    if not tokens:
        return vector

    for token in tokens:
        token_digest = hashlib.sha256(token.encode("utf-8", errors="replace")).digest()
        bucket = int.from_bytes(token_digest[:2], "big") % len(vector)
        signed_magnitude = 1.0 + ((token_digest[2] % 5) / 4.0)
        sign = -1.0 if token_digest[3] % 2 else 1.0
        vector[bucket] += sign * signed_magnitude

    magnitude = math.sqrt(sum(component * component for component in vector))
    if magnitude <= 0:
        return vector
    return [round(component / magnitude, 6) for component in vector]


def cosine_similarity(left_vector, right_vector):
    if not isinstance(left_vector, list) or not isinstance(right_vector, list):
        return 0.0
    if not left_vector or not right_vector or len(left_vector) != len(right_vector):
        return 0.0
    return sum(float(left_component) * float(right_component) for left_component, right_component in zip(left_vector, right_vector))


def normalize_symbol_relationships(symbol_relationships):
    normalized_relationships = []
    for relationship in symbol_relationships or []:
        if not isinstance(relationship, dict):
            continue

        raw_calls = relationship.get("calls", [])
        if isinstance(raw_calls, set):
            raw_calls = sorted(raw_calls)
        elif not isinstance(raw_calls, list):
            raw_calls = []

        raw_imports = relationship.get("imports", [])
        if isinstance(raw_imports, set):
            raw_imports = sorted(raw_imports)
        elif not isinstance(raw_imports, list):
            raw_imports = []

        raw_inherits = relationship.get("inherits", [])
        if isinstance(raw_inherits, set):
            raw_inherits = sorted(raw_inherits)
        elif not isinstance(raw_inherits, list):
            raw_inherits = []

        normalized_calls = []
        seen_calls = set()
        for called_symbol in raw_calls:
            normalized_called_symbol = str(called_symbol or "").strip()
            if not normalized_called_symbol:
                continue
            lowered_called_symbol = normalized_called_symbol.lower()
            if lowered_called_symbol in seen_calls:
                continue
            seen_calls.add(lowered_called_symbol)
            normalized_calls.append(normalized_called_symbol)

        normalized_imports = []
        seen_imports = set()
        for imported_symbol in raw_imports:
            normalized_imported_symbol = str(imported_symbol or "").strip()
            if not normalized_imported_symbol:
                continue
            lowered_imported_symbol = normalized_imported_symbol.lower()
            if lowered_imported_symbol in seen_imports:
                continue
            seen_imports.add(lowered_imported_symbol)
            normalized_imports.append(normalized_imported_symbol)

        normalized_inherits = []
        seen_inherits = set()
        for inherited_symbol in raw_inherits:
            normalized_inherited_symbol = str(inherited_symbol or "").strip()
            if not normalized_inherited_symbol:
                continue
            lowered_inherited_symbol = normalized_inherited_symbol.lower()
            if lowered_inherited_symbol in seen_inherits:
                continue
            seen_inherits.add(lowered_inherited_symbol)
            normalized_inherits.append(normalized_inherited_symbol)

        normalized_relationships.append(
            {
                "path": str(relationship.get("path") or "").strip(),
                "line": int(relationship.get("line", 1) or 1),
                "kind": str(relationship.get("kind") or "unknown").strip() or "unknown",
                "qualname": str(relationship.get("qualname") or "").strip(),
                "language": str(relationship.get("language") or "unknown").strip() or "unknown",
                "calls": normalized_calls,
                "imports": normalized_imports,
                "inherits": normalized_inherits,
            }
        )

    return normalized_relationships


def extract_index_terms(
    formatted_path,
    searchable_text,
    symbol_definitions,
    symbol_relationships,
    role,
    semantic_code_concepts,
    *,
    normalize_code_search_text_fn=normalize_code_search_text,
    max_terms=24,
):
    term_counter = Counter()
    normalized_seed_text = normalize_code_search_text_fn(
        " ".join(
            [
                formatted_path,
                role,
                searchable_text[:4000],
                " ".join(definition.get("qualname", "") for definition in symbol_definitions[:12]),
                " ".join(called_symbol for relationship in symbol_relationships[:12] for called_symbol in relationship.get("calls", [])[:8]),
            ]
        )
    )

    for token in re.findall(r"[a-z0-9_]+", normalized_seed_text):
        if len(token) < 3 or token in INDEX_TERM_STOPWORDS:
            continue
        term_counter[token] += 1

    for definition in symbol_definitions[:16]:
        for token in re.findall(r"[a-z0-9_]+", normalize_code_search_text_fn(definition.get("qualname", ""))):
            if len(token) < 3 or token in INDEX_TERM_STOPWORDS:
                continue
            term_counter[token] += 4

    for relationship in symbol_relationships[:16]:
        for called_symbol in relationship.get("calls", [])[:12]:
            for token in re.findall(r"[a-z0-9_]+", normalize_code_search_text_fn(called_symbol)):
                if len(token) < 3 or token in INDEX_TERM_STOPWORDS:
                    continue
                term_counter[token] += 2

    for concept_name, concept_terms in semantic_code_concepts.items():
        concept_hits = sum(1 for concept_term in concept_terms if concept_term in normalized_seed_text)
        if concept_hits <= 0:
            continue
        readable_concept = concept_name.replace("_", " ")
        term_counter[readable_concept] += concept_hits * 3

    return [term for term, _count in term_counter.most_common(max_terms)]


def build_semantic_file_summary(formatted_path, role, symbol_definitions, symbol_relationships, semantic_terms, *, max_summary_chars=280):
    summary_parts = [f"{role} at {formatted_path}."]

    if symbol_definitions:
        summary_parts.append(
            "Defines " + ", ".join(definition.get("qualname", definition.get("name", "")) for definition in symbol_definitions[:4]) + "."
        )

    called_symbols = []
    seen_called_symbols = set()
    for relationship in symbol_relationships:
        for called_symbol in relationship.get("calls", []):
            lowered_called_symbol = called_symbol.lower()
            if lowered_called_symbol in seen_called_symbols:
                continue
            seen_called_symbols.add(lowered_called_symbol)
            called_symbols.append(called_symbol)
            if len(called_symbols) >= 4:
                break
        if len(called_symbols) >= 4:
            break

    if called_symbols:
        summary_parts.append("Touches " + ", ".join(called_symbols[:4]) + ".")

    if semantic_terms:
        summary_parts.append("Themes: " + ", ".join(semantic_terms[:6]) + ".")

    summary_text = " ".join(summary_parts).strip()
    if len(summary_text) > max_summary_chars:
        return summary_text[:max_summary_chars].rstrip() + "..."
    return summary_text


def build_semantic_term_variants(term, *, normalize_code_search_text_fn=normalize_code_search_text):
    variants = {term}
    variants.update(re.findall(r"[a-z0-9]+", normalize_code_search_text_fn(term)))

    expanded_variants = set()
    for variant in variants:
        if len(variant) < 3:
            continue
        expanded_variants.add(variant)
        if variant.endswith("ing") and len(variant) > 5:
            expanded_variants.add(variant[:-3])
        if variant.endswith("ed") and len(variant) > 4:
            expanded_variants.add(variant[:-2])
        if variant.endswith("es") and len(variant) > 4:
            expanded_variants.add(variant[:-2])
        elif variant.endswith("s") and len(variant) > 4:
            expanded_variants.add(variant[:-1])

    return {variant for variant in expanded_variants if len(variant) >= 3}


def build_semantic_query_profile(
    query,
    *,
    extract_query_terms_fn,
    semantic_code_concepts,
    normalize_code_search_text_fn=normalize_code_search_text,
    build_semantic_term_variants_fn=build_semantic_term_variants,
):
    direct_terms = extract_query_terms_fn(query)
    expanded_terms = set(direct_terms)
    normalized_query = normalize_code_search_text_fn(query)
    active_concepts = []

    for term in direct_terms:
        expanded_terms.update(build_semantic_term_variants_fn(term))

    for concept_name, concept_terms in semantic_code_concepts.items():
        concept_label = concept_name.replace("_", " ")
        if concept_label in normalized_query or any(term in concept_terms for term in expanded_terms):
            active_concepts.append(concept_name)
            expanded_terms.update(concept_terms)

    return direct_terms, sorted(expanded_terms), active_concepts


def split_semantic_code_blocks(file_text, max_semantic_block_lines):
    lines = file_text.splitlines()
    if not lines:
        return []

    blocks = []
    start_line = 1
    current_lines = []
    for line_number, line in enumerate(lines, start=1):
        stripped_line = line.lstrip()
        starts_named_block = line_number != 1 and stripped_line.startswith(("def ", "class ", "async def "))
        if current_lines and (starts_named_block or len(current_lines) >= max_semantic_block_lines):
            blocks.append((start_line, "\n".join(current_lines)))
            start_line = line_number
            current_lines = [line]
            continue

        current_lines.append(line)

    if current_lines:
        blocks.append((start_line, "\n".join(current_lines)))

    return blocks


def load_workspace_semantic_index_state(
    *,
    ensure_runtime_root,
    workspace_semantic_index_file,
    workspace_semantic_index_version,
):
    ensure_runtime_root()
    if not workspace_semantic_index_file.is_file():
        return {"version": workspace_semantic_index_version, "files": {}}

    try:
        index_state = json.loads(workspace_semantic_index_file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"version": workspace_semantic_index_version, "files": {}}

    if not isinstance(index_state, dict) or index_state.get("version") != workspace_semantic_index_version:
        return {"version": workspace_semantic_index_version, "files": {}}

    file_entries = index_state.get("files", {})
    if not isinstance(file_entries, dict):
        return {"version": workspace_semantic_index_version, "files": {}}

    return {"version": workspace_semantic_index_version, "files": file_entries}


def save_workspace_semantic_index_state(index_state, *, ensure_runtime_root, workspace_semantic_index_file):
    ensure_runtime_root()
    workspace_semantic_index_file.write_text(
        json.dumps(index_state, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )


def build_workspace_semantic_index_entry(
    file_path,
    searchable_text,
    *,
    format_workspace_path,
    split_semantic_code_blocks_fn,
    normalize_code_search_text_fn,
    infer_workspace_file_role_fn,
    collect_symbol_definitions_fn,
    collect_symbol_relationships_fn,
    semantic_code_concepts,
):
    formatted_path = format_workspace_path(file_path)
    stat_result = file_path.stat()
    blocks = []
    for start_line, block_text in split_semantic_code_blocks_fn(searchable_text):
        blocks.append(
            {
                "start_line": start_line,
                "text": block_text,
                "raw_text": block_text.lower(),
                "normalized_text": normalize_code_search_text_fn(block_text),
            }
        )

    symbol_definitions = collect_symbol_definitions_fn(file_path, searchable_text)
    symbol_relationships = normalize_symbol_relationships(collect_symbol_relationships_fn(file_path, searchable_text))
    role = infer_workspace_file_role_fn(file_path, searchable_text)
    semantic_terms = extract_index_terms(
        formatted_path,
        searchable_text,
        symbol_definitions,
        symbol_relationships,
        role,
        semantic_code_concepts,
        normalize_code_search_text_fn=normalize_code_search_text_fn,
    )
    summary_text = build_semantic_file_summary(
        formatted_path,
        role,
        symbol_definitions,
        symbol_relationships,
        semantic_terms,
    )
    embedding_source_text = build_embedding_source_text(
        formatted_path,
        role,
        searchable_text,
        summary_text,
        semantic_terms,
        symbol_definitions,
        symbol_relationships,
    )
    embedding_vector = build_hashed_embedding_vector(
        embedding_source_text,
        normalize_code_search_text_fn=normalize_code_search_text_fn,
    )

    return {
        "mtime_ns": stat_result.st_mtime_ns,
        "size": stat_result.st_size,
        "path": formatted_path,
        "raw_path": formatted_path.lower(),
        "normalized_path": normalize_code_search_text_fn(formatted_path),
        "role": role,
        "summary": summary_text,
        "normalized_summary": normalize_code_search_text_fn(summary_text),
        "semantic_terms": semantic_terms,
        "embedding_model": "hash64-v1",
        "embedding_vector": embedding_vector,
        "symbol_definitions": symbol_definitions,
        "symbol_relationships": symbol_relationships,
        "blocks": blocks,
    }


def get_workspace_semantic_index(
    *,
    load_workspace_semantic_index_state_fn,
    save_workspace_semantic_index_state_fn,
    build_workspace_semantic_index_entry_fn,
    collect_search_files,
    workspace_root,
    format_workspace_path,
    read_searchable_text,
):
    index_state = load_workspace_semantic_index_state_fn()
    indexed_files = index_state["files"]
    changed = False
    current_keys = set()

    for file_path in collect_search_files(workspace_root):
        formatted_path = format_workspace_path(file_path)
        current_keys.add(formatted_path)
        try:
            stat_result = file_path.stat()
        except OSError:
            continue

        cached_entry = indexed_files.get(formatted_path)
        if (
            isinstance(cached_entry, dict)
            and cached_entry.get("mtime_ns") == stat_result.st_mtime_ns
            and cached_entry.get("size") == stat_result.st_size
        ):
            continue

        searchable_text = read_searchable_text(file_path)
        if not searchable_text:
            if formatted_path in indexed_files:
                indexed_files.pop(formatted_path, None)
                changed = True
            continue

        indexed_files[formatted_path] = build_workspace_semantic_index_entry_fn(file_path, searchable_text)
        changed = True

    stale_keys = [file_key for file_key in indexed_files.keys() if file_key not in current_keys]
    for stale_key in stale_keys:
        indexed_files.pop(stale_key, None)
        changed = True

    if changed:
        save_workspace_semantic_index_state_fn(index_state)

    return indexed_files


def is_semantic_index_entry_in_scope(indexed_path, resolved_path, workspace_root):
    indexed_file_path = (workspace_root / indexed_path).resolve()
    if resolved_path.is_file():
        return indexed_file_path == resolved_path
    return indexed_file_path.is_relative_to(resolved_path)


def score_semantic_text(raw_text, normalized_text, direct_terms, expanded_terms, active_concepts, semantic_code_concepts):
    score = 0
    matched_terms = set()
    matched_concepts = []

    for term in direct_terms:
        match_count = raw_text.count(term) + normalized_text.count(term)
        if match_count <= 0:
            continue
        score += match_count * 6
        matched_terms.add(term)

    for term in expanded_terms:
        if term in matched_terms:
            continue
        match_count = normalized_text.count(term)
        if match_count <= 0:
            continue
        score += min(match_count, 3) * 2
        matched_terms.add(term)

    for concept_name in active_concepts:
        concept_hits = sum(1 for term in semantic_code_concepts[concept_name] if term in normalized_text)
        if concept_hits <= 0:
            continue
        score += min(concept_hits, 3) * 3
        matched_concepts.append(concept_name)

    return score, sorted(matched_terms), matched_concepts


def build_semantic_excerpt_lines(
    start_line,
    block_text,
    direct_terms,
    expanded_terms,
    active_concepts,
    *,
    score_semantic_text_fn,
    normalize_code_search_text_fn,
    max_semantic_snippet_lines,
):
    selected_lines = []
    scored_lines = []

    for offset, line in enumerate(block_text.splitlines()):
        stripped_line = line.strip()
        if not stripped_line:
            continue

        line_score, _, _ = score_semantic_text_fn(
            line.lower(),
            normalize_code_search_text_fn(line),
            direct_terms,
            expanded_terms,
            active_concepts,
        )
        if offset == 0 and line.lstrip().startswith(("def ", "class ", "async def ")):
            line_score += 3
        if line_score <= 0:
            continue

        scored_lines.append((line_score, start_line + offset, stripped_line))

    scored_lines.sort(key=lambda item: (-item[0], item[1]))
    for _, line_number, stripped_line in scored_lines[:max_semantic_snippet_lines]:
        clipped_line = stripped_line[:180] + ("..." if len(stripped_line) > 180 else "")
        selected_lines.append(f"line {line_number}: {clipped_line}")

    if selected_lines:
        return selected_lines

    preview_line = next((line.strip() for line in block_text.splitlines() if line.strip()), "")
    if not preview_line:
        return []

    clipped_preview = preview_line[:180] + ("..." if len(preview_line) > 180 else "")
    return [f"line {start_line}: {clipped_preview}"]


def semantic_code_search(
    query,
    path=".",
    *,
    resolve_workspace_path,
    format_workspace_path,
    build_semantic_query_profile_fn,
    get_workspace_semantic_index_fn,
    is_semantic_index_entry_in_scope_fn,
    normalize_code_search_text_fn,
    score_semantic_text_fn,
    build_semantic_excerpt_lines_fn,
    max_semantic_code_results,
):
    if not isinstance(query, str) or not query.strip():
        raise ValueError("The query argument must be a non-empty string.")

    resolved_path = resolve_workspace_path(path or ".")
    if not resolved_path.exists():
        raise ValueError(f"Path not found: {format_workspace_path(resolved_path)}")

    query = query.strip()
    direct_terms, expanded_terms, active_concepts = build_semantic_query_profile_fn(query)
    if not direct_terms and not expanded_terms:
        return f"Semantic code search could not build a useful query from '{query}'."

    ranked_results = []
    for formatted_path, indexed_entry in get_workspace_semantic_index_fn().items():
        if not is_semantic_index_entry_in_scope_fn(formatted_path, resolved_path):
            continue

        raw_path = indexed_entry.get("raw_path", formatted_path.lower())
        normalized_path = indexed_entry.get("normalized_path", normalize_code_search_text_fn(formatted_path))

        for block in indexed_entry.get("blocks", []):
            start_line = int(block.get("start_line", 1))
            block_text = str(block.get("text", ""))
            raw_block_text = str(block.get("raw_text", block_text.lower()))
            normalized_block_text = str(block.get("normalized_text", normalize_code_search_text_fn(block_text)))
            block_score, matched_terms, matched_concepts = score_semantic_text_fn(
                raw_block_text,
                normalized_block_text,
                direct_terms,
                expanded_terms,
                active_concepts,
            )
            path_score, path_terms, path_concepts = score_semantic_text_fn(
                raw_path,
                normalized_path,
                direct_terms,
                expanded_terms,
                active_concepts,
            )
            if path_score > 0:
                block_score += path_score * 2
                matched_terms = sorted(set(matched_terms) | set(path_terms))
                matched_concepts = sorted(set(matched_concepts) | set(path_concepts))

            if block_score <= 0:
                continue

            excerpt_lines = build_semantic_excerpt_lines_fn(
                start_line,
                block_text,
                direct_terms,
                expanded_terms,
                active_concepts,
            )
            ranked_results.append(
                {
                    "path": formatted_path,
                    "line": start_line,
                    "score": block_score,
                    "matched_terms": matched_terms,
                    "matched_concepts": matched_concepts,
                    "excerpt_lines": excerpt_lines,
                }
            )

    if not ranked_results:
        return f"No semantic code search matches found for '{query}'."

    ranked_results.sort(key=lambda item: (-item["score"], item["path"], item["line"]))
    result_lines = [f"Semantic code search results for '{query}':"]
    for index, result in enumerate(ranked_results[:max_semantic_code_results], start=1):
        summary_parts = [f"score {result['score']}"]
        if result["matched_terms"]:
            summary_parts.append("terms: " + ", ".join(result["matched_terms"][:4]))
        if result["matched_concepts"]:
            readable_concepts = [concept.replace("_", " ") for concept in result["matched_concepts"][:2]]
            summary_parts.append("concepts: " + ", ".join(readable_concepts))

        result_lines.append(f"{index}. {result['path']}:{result['line']} | " + " | ".join(summary_parts))
        for excerpt_line in result["excerpt_lines"]:
            result_lines.append(f"   {excerpt_line}")

    return "\n".join(result_lines)