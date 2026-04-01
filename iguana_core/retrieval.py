import hashlib
import re


def count_query_term_matches(text, query_terms):
    lowered_text = text.lower()
    return sum(lowered_text.count(term) for term in query_terms)


def format_retrieval_preview_line(line_text, *, max_chars=180):
    normalized_line = re.sub(r"\s+", " ", line_text.strip())
    if len(normalized_line) > max_chars:
        return normalized_line[:max_chars].rstrip() + "..."
    return normalized_line


def infer_workspace_file_role(file_path, file_text):
    suffix = file_path.suffix.lower()
    lowered_text = file_text.lower()
    lowered_name = file_path.name.lower()

    if lowered_name == "main.py":
        return "Python application entrypoint"
    if lowered_name == "api.py" or "fastapi(" in lowered_text:
        return "FastAPI API module"
    if suffix == ".py":
        return "Python module"
    if suffix in {".tsx", ".jsx"}:
        return "React component module"
    if suffix in {".ts", ".js", ".mjs", ".cjs"}:
        return "JavaScript or TypeScript module"
    if suffix in {".css", ".scss", ".sass", ".less"}:
        return "Stylesheet"
    if suffix in {".html", ".htm"}:
        return "HTML template"
    if suffix in {".md", ".mdx", ".rst", ".txt", ".adoc"}:
        return "Documentation"
    return "Workspace file"


def extract_symbol_candidates(file_text, query_terms, *, max_symbols=4):
    symbol_patterns = [
        re.compile(r"^\s*(?:async\s+def|def|class)\s+[A-Za-z_][A-Za-z0-9_]*"),
        re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+[A-Za-z_][A-Za-z0-9_]*"),
        re.compile(r"^\s*(?:export\s+)?class\s+[A-Za-z_][A-Za-z0-9_]*"),
        re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+[A-Za-z_][A-Za-z0-9_]*\s*="),
        re.compile(r"^\s*(?:export\s+)?interface\s+[A-Za-z_][A-Za-z0-9_]*"),
        re.compile(r"^\s*(?:export\s+)?type\s+[A-Za-z_][A-Za-z0-9_]*\s*="),
    ]

    ranked_symbols = []
    for line_number, line in enumerate(file_text.splitlines(), start=1):
        stripped_line = line.strip()
        if not stripped_line:
            continue
        if not any(pattern.match(stripped_line) for pattern in symbol_patterns):
            continue

        lowered_line = stripped_line.lower()
        score = 1 + count_query_term_matches(lowered_line, query_terms) * 4
        ranked_symbols.append((score, line_number, format_retrieval_preview_line(stripped_line)))

    ranked_symbols.sort(key=lambda item: (-item[0], item[1]))
    selected_symbols = []
    seen_symbols = set()
    for _score, line_number, symbol_text in ranked_symbols:
        if symbol_text in seen_symbols:
            continue
        seen_symbols.add(symbol_text)
        selected_symbols.append(f"line {line_number}: {symbol_text}")
        if len(selected_symbols) >= max_symbols:
            break

    return selected_symbols


def extract_evidence_windows(file_text, query_terms, *, max_windows=3, context_radius=1):
    lines = file_text.splitlines()
    ranked_windows = []
    seen_ranges = set()

    for line_number, line in enumerate(lines, start=1):
        lowered_line = line.lower()
        score = count_query_term_matches(lowered_line, query_terms)
        if score <= 0:
            continue

        start_line = max(1, line_number - context_radius)
        end_line = min(len(lines), line_number + context_radius)
        range_key = (start_line, end_line)
        if range_key in seen_ranges:
            continue
        seen_ranges.add(range_key)

        excerpt_parts = []
        for excerpt_line in lines[start_line - 1:end_line]:
            stripped_excerpt = excerpt_line.strip()
            if stripped_excerpt:
                excerpt_parts.append(format_retrieval_preview_line(stripped_excerpt, max_chars=120))

        if not excerpt_parts:
            continue

        ranked_windows.append((score, start_line, end_line, " | ".join(excerpt_parts)))

    ranked_windows.sort(key=lambda item: (-item[0], item[1], item[2]))
    return [
        f"line {start_line}-{end_line}: {excerpt_text}"
        for _score, start_line, end_line, excerpt_text in ranked_windows[:max_windows]
    ]


def build_workspace_knowledge_card(file_path, file_text, query_terms, format_workspace_path):
    formatted_path = format_workspace_path(file_path)
    lowered_path = formatted_path.lower()
    lowered_text = file_text.lower()

    path_score = sum(lowered_path.count(term) * 5 for term in query_terms)
    text_score = sum(lowered_text.count(term) for term in query_terms)
    if path_score + text_score <= 0:
        return None, 0

    matched_terms = [term for term in query_terms if term in lowered_path or term in lowered_text]
    key_symbols = extract_symbol_candidates(file_text, query_terms)
    evidence_windows = extract_evidence_windows(file_text, query_terms)

    if not evidence_windows:
        preview_lines = [line.strip() for line in file_text.splitlines() if line.strip()][:2]
        if preview_lines:
            evidence_windows = [f"line 1: {format_retrieval_preview_line(' | '.join(preview_lines), max_chars=140)}"]

    total_score = path_score + text_score + len(key_symbols) * 3 + len(evidence_windows) * 2
    card_lines = [
        f"File: {formatted_path}",
        f"Role: {infer_workspace_file_role(file_path, file_text)}",
        "Matched terms: " + (", ".join(matched_terms[:5]) if matched_terms else "broad semantic overlap"),
    ]

    if key_symbols:
        card_lines.append("Key symbols:")
        card_lines.extend(f"- {symbol_line}" for symbol_line in key_symbols)

    if evidence_windows:
        card_lines.append("Evidence:")
        card_lines.extend(f"- {window_line}" for window_line in evidence_windows)

    return "\n".join(card_lines), total_score


def extract_documentation_sections(file_text):
    sections = []
    current_heading = "Intro"
    current_start = 1
    current_lines = []

    for line_number, line in enumerate(file_text.splitlines(), start=1):
        stripped_line = line.strip()
        if re.match(r"^(?:#{1,6}\s+.+|[A-Z][A-Za-z0-9 _-]{2,}:)$", stripped_line):
            if current_lines:
                sections.append((current_heading, current_start, current_lines))
            current_heading = stripped_line.lstrip("#").strip().rstrip(":") or "Section"
            current_start = line_number
            current_lines = []
            continue

        current_lines.append((line_number, stripped_line))

    if current_lines:
        sections.append((current_heading, current_start, current_lines))

    return sections


def build_documentation_knowledge_card(file_path, file_text, query_terms, format_workspace_path, max_doc_snippet_lines):
    formatted_path = format_workspace_path(file_path)
    lowered_path = formatted_path.lower()
    lowered_text = file_text.lower()

    path_score = sum(lowered_path.count(term) * 5 for term in query_terms)
    text_score = sum(lowered_text.count(term) * 2 for term in query_terms)
    if path_score + text_score <= 0:
        return None, 0

    ranked_sections = []
    for heading, start_line, section_lines in extract_documentation_sections(file_text):
        flattened_section_text = " ".join(text for _line_number, text in section_lines if text)
        section_score = count_query_term_matches(heading, query_terms) * 4 + count_query_term_matches(flattened_section_text, query_terms) * 2
        if section_score <= 0:
            continue

        supporting_lines = []
        for line_number, line_text in section_lines:
            if not line_text:
                continue
            if count_query_term_matches(line_text, query_terms) <= 0 and supporting_lines:
                continue
            supporting_lines.append(f"line {line_number}: {format_retrieval_preview_line(line_text, max_chars=160)}")
            if len(supporting_lines) >= max_doc_snippet_lines:
                break

        if not supporting_lines and flattened_section_text:
            supporting_lines.append(f"line {start_line}: {format_retrieval_preview_line(flattened_section_text, max_chars=160)}")

        ranked_sections.append((section_score, heading, supporting_lines))

    ranked_sections.sort(key=lambda item: (-item[0], item[1].lower()))
    matched_terms = [term for term in query_terms if term in lowered_path or term in lowered_text]
    card_lines = [
        f"Document: {formatted_path}",
        "Matched terms: " + (", ".join(matched_terms[:5]) if matched_terms else "broad documentation overlap"),
    ]

    if ranked_sections:
        card_lines.append("Relevant sections:")
        for _score, heading, supporting_lines in ranked_sections[:3]:
            card_lines.append(f"- {heading}")
            card_lines.extend(f"  {supporting_line}" for supporting_line in supporting_lines[:max_doc_snippet_lines])
    else:
        preview_lines = [line.strip() for line in file_text.splitlines() if line.strip()][:max_doc_snippet_lines]
        if preview_lines:
            card_lines.append("Relevant sections:")
            card_lines.extend(f"- {preview_line}" for preview_line in preview_lines)

    return "\n".join(card_lines), path_score + text_score + len(ranked_sections) * 3


def rank_symbol_definitions_for_query(symbol_definitions, direct_terms, expanded_terms, *, max_symbols=3):
    ranked_definitions = []
    for definition in symbol_definitions:
        normalized_definition_text = " ".join(
            [
                str(definition.get("name") or ""),
                str(definition.get("qualname") or ""),
                str(definition.get("kind") or ""),
            ]
        ).lower()
        score = count_query_term_matches(normalized_definition_text, direct_terms) * 6
        score += count_query_term_matches(normalized_definition_text, expanded_terms) * 2
        ranked_definitions.append((score, int(definition.get("line", 1) or 1), definition))

    ranked_definitions.sort(key=lambda item: (-item[0], item[1], str(item[2].get("qualname") or "")))
    selected_definitions = [definition for score, _line, definition in ranked_definitions if score > 0][:max_symbols]
    if selected_definitions:
        return selected_definitions
    return list(symbol_definitions[:max_symbols])


def build_symbol_graph_index(indexed_entries):
    definition_by_qualname = {}
    definitions_by_leaf = {}
    caller_index = {}
    importer_index = {}
    inheritance_index = {}

    for indexed_entry in indexed_entries.values():
        for definition in indexed_entry.get("symbol_definitions", []):
            qualname = str(definition.get("qualname") or "").strip()
            if not qualname:
                continue
            lowered_qualname = qualname.lower()
            definition_by_qualname[lowered_qualname] = definition
            leaf_name = str(definition.get("name") or qualname.rsplit(".", 1)[-1]).strip().lower()
            if leaf_name:
                definitions_by_leaf.setdefault(leaf_name, []).append(definition)

    for indexed_entry in indexed_entries.values():
        for relationship in indexed_entry.get("symbol_relationships", []):
            for called_symbol in relationship.get("calls", []):
                lowered_called_symbol = str(called_symbol or "").strip().lower()
                if not lowered_called_symbol:
                    continue
                caller_index.setdefault(lowered_called_symbol, []).append(relationship)
            for imported_symbol in relationship.get("imports", []):
                lowered_imported_symbol = str(imported_symbol or "").strip().lower()
                if not lowered_imported_symbol:
                    continue
                importer_index.setdefault(lowered_imported_symbol, []).append(relationship)
            for inherited_symbol in relationship.get("inherits", []):
                lowered_inherited_symbol = str(inherited_symbol or "").strip().lower()
                if not lowered_inherited_symbol:
                    continue
                inheritance_index.setdefault(lowered_inherited_symbol, []).append(relationship)

    return {
        "definition_by_qualname": definition_by_qualname,
        "definitions_by_leaf": definitions_by_leaf,
        "caller_index": caller_index,
        "importer_index": importer_index,
        "inheritance_index": inheritance_index,
    }


def build_symbol_graph_section(index_entry, target_definitions, symbol_graph_index, *, max_items=4):
    if not target_definitions:
        return []

    current_path = str(index_entry.get("path") or "")
    definition_by_qualname = symbol_graph_index.get("definition_by_qualname", {})
    definitions_by_leaf = symbol_graph_index.get("definitions_by_leaf", {})
    caller_index = symbol_graph_index.get("caller_index", {})
    importer_index = symbol_graph_index.get("importer_index", {})
    inheritance_index = symbol_graph_index.get("inheritance_index", {})

    def resolve_definition(symbol_name):
        lowered_symbol_name = str(symbol_name or "").strip().lower()
        if not lowered_symbol_name:
            return None
        resolved_definition = definition_by_qualname.get(lowered_symbol_name)
        if resolved_definition is not None:
            return resolved_definition
        leaf_name = lowered_symbol_name.rsplit(".", 1)[-1]
        candidates = definitions_by_leaf.get(leaf_name, [])
        return candidates[0] if candidates else None

    def extend_relationship_groups(index_map, lowered_qualname, leaf_name):
        relationship_groups = []
        if lowered_qualname in index_map:
            relationship_groups.append(index_map[lowered_qualname])
        if leaf_name in index_map:
            relationship_groups.append(index_map[leaf_name])
        for indexed_key, relationships in index_map.items():
            if indexed_key.endswith(f".{leaf_name}") and relationships not in relationship_groups:
                relationship_groups.append(relationships)
        return relationship_groups

    local_relationships = {
        str(relationship.get("qualname") or "").lower(): relationship
        for relationship in index_entry.get("symbol_relationships", [])
        if str(relationship.get("qualname") or "").strip()
    }

    callee_entries = []
    callee_seen = set()
    caller_entries = []
    caller_seen = set()
    import_entries = []
    import_seen = set()
    imported_by_entries = []
    imported_by_seen = set()
    inherits_entries = []
    inherits_seen = set()
    inherited_by_entries = []
    inherited_by_seen = set()
    related_files = []
    related_file_seen = set()

    for definition in target_definitions:
        qualname = str(definition.get("qualname") or "").strip()
        if not qualname:
            continue

        lowered_qualname = qualname.lower()
        leaf_name = str(definition.get("name") or qualname.rsplit(".", 1)[-1]).strip().lower()
        matching_relationship = local_relationships.get(lowered_qualname)
        if matching_relationship is not None:
            for called_symbol in matching_relationship.get("calls", []):
                normalized_called_symbol = str(called_symbol or "").strip()
                lowered_called_symbol = normalized_called_symbol.lower()
                if not normalized_called_symbol or lowered_called_symbol in callee_seen:
                    continue
                callee_seen.add(lowered_called_symbol)
                callee_entries.append(normalized_called_symbol)

                resolved_definition = resolve_definition(normalized_called_symbol)
                if resolved_definition is not None:
                    resolved_path = str(resolved_definition.get("path") or "")
                    if resolved_path and resolved_path != current_path and resolved_path not in related_file_seen:
                        related_file_seen.add(resolved_path)
                        related_files.append(resolved_path)

            for imported_symbol in matching_relationship.get("imports", []):
                normalized_imported_symbol = str(imported_symbol or "").strip()
                lowered_imported_symbol = normalized_imported_symbol.lower()
                if not normalized_imported_symbol or lowered_imported_symbol in import_seen:
                    continue
                import_seen.add(lowered_imported_symbol)
                import_entries.append(normalized_imported_symbol)

                resolved_definition = resolve_definition(normalized_imported_symbol)
                if resolved_definition is not None:
                    resolved_path = str(resolved_definition.get("path") or "")
                    if resolved_path and resolved_path != current_path and resolved_path not in related_file_seen:
                        related_file_seen.add(resolved_path)
                        related_files.append(resolved_path)

            for inherited_symbol in matching_relationship.get("inherits", []):
                normalized_inherited_symbol = str(inherited_symbol or "").strip()
                lowered_inherited_symbol = normalized_inherited_symbol.lower()
                if not normalized_inherited_symbol or lowered_inherited_symbol in inherits_seen:
                    continue
                inherits_seen.add(lowered_inherited_symbol)
                inherits_entries.append(normalized_inherited_symbol)

                resolved_definition = resolve_definition(normalized_inherited_symbol)
                if resolved_definition is not None:
                    resolved_path = str(resolved_definition.get("path") or "")
                    if resolved_path and resolved_path != current_path and resolved_path not in related_file_seen:
                        related_file_seen.add(resolved_path)
                        related_files.append(resolved_path)

        for relationships in extend_relationship_groups(caller_index, lowered_qualname, leaf_name):
            for relationship in relationships:
                caller_key = (
                    str(relationship.get("path") or ""),
                    int(relationship.get("line", 1) or 1),
                    str(relationship.get("qualname") or ""),
                )
                if not caller_key[0] or caller_key in caller_seen:
                    continue
                caller_seen.add(caller_key)
                caller_entries.append(relationship)
                if caller_key[0] != current_path and caller_key[0] not in related_file_seen:
                    related_file_seen.add(caller_key[0])
                    related_files.append(caller_key[0])

        for relationships in extend_relationship_groups(importer_index, lowered_qualname, leaf_name):
            for relationship in relationships:
                importer_key = (
                    str(relationship.get("path") or ""),
                    int(relationship.get("line", 1) or 1),
                    str(relationship.get("qualname") or ""),
                )
                if not importer_key[0] or importer_key in imported_by_seen:
                    continue
                imported_by_seen.add(importer_key)
                imported_by_entries.append(relationship)
                if importer_key[0] != current_path and importer_key[0] not in related_file_seen:
                    related_file_seen.add(importer_key[0])
                    related_files.append(importer_key[0])

        for relationships in extend_relationship_groups(inheritance_index, lowered_qualname, leaf_name):
            for relationship in relationships:
                inheritance_key = (
                    str(relationship.get("path") or ""),
                    int(relationship.get("line", 1) or 1),
                    str(relationship.get("qualname") or ""),
                )
                if not inheritance_key[0] or inheritance_key in inherited_by_seen:
                    continue
                inherited_by_seen.add(inheritance_key)
                inherited_by_entries.append(relationship)
                if inheritance_key[0] != current_path and inheritance_key[0] not in related_file_seen:
                    related_file_seen.add(inheritance_key[0])
                    related_files.append(inheritance_key[0])

    symbol_graph_lines = []
    if callee_entries:
        symbol_graph_lines.append("Callees:")
        symbol_graph_lines.extend(f"- {callee_symbol}" for callee_symbol in callee_entries[:max_items])

    if caller_entries:
        symbol_graph_lines.append("Callers:")
        for caller_entry in caller_entries[:max_items]:
            symbol_graph_lines.append(
                "- "
                + f"{caller_entry.get('qualname', 'unknown')} | {caller_entry.get('path', 'unknown')}:{caller_entry.get('line', 1)}"
            )

    if import_entries:
        symbol_graph_lines.append("Imports:")
        symbol_graph_lines.extend(f"- {imported_symbol}" for imported_symbol in import_entries[:max_items])

    if imported_by_entries:
        symbol_graph_lines.append("Imported by:")
        for importing_entry in imported_by_entries[:max_items]:
            symbol_graph_lines.append(
                "- "
                + f"{importing_entry.get('qualname', 'unknown')} | {importing_entry.get('path', 'unknown')}:{importing_entry.get('line', 1)}"
            )

    if inherits_entries:
        symbol_graph_lines.append("Inherits:")
        symbol_graph_lines.extend(f"- {inherited_symbol}" for inherited_symbol in inherits_entries[:max_items])

    if inherited_by_entries:
        symbol_graph_lines.append("Inherited by:")
        for inheriting_entry in inherited_by_entries[:max_items]:
            symbol_graph_lines.append(
                "- "
                + f"{inheriting_entry.get('qualname', 'unknown')} | {inheriting_entry.get('path', 'unknown')}:{inheriting_entry.get('line', 1)}"
            )

    if related_files:
        symbol_graph_lines.append("Related files:")
        symbol_graph_lines.extend(f"- {related_path}" for related_path in related_files[:max_items])

    return symbol_graph_lines


def build_workspace_knowledge_card_from_index(
    indexed_entry,
    direct_terms,
    expanded_terms,
    active_concepts,
    symbol_graph_index,
    *,
    query_embedding_vector,
    cosine_similarity_fn,
    score_semantic_text_fn,
    normalize_code_search_text_fn,
    build_semantic_excerpt_lines_fn,
):
    formatted_path = str(indexed_entry.get("path") or "")
    role = str(indexed_entry.get("role") or "Workspace file")
    summary_text = str(indexed_entry.get("summary") or "")
    semantic_terms = indexed_entry.get("semantic_terms", [])
    symbol_definitions = indexed_entry.get("symbol_definitions", [])
    embedding_vector = indexed_entry.get("embedding_vector", [])

    path_score, path_terms, path_concepts = score_semantic_text_fn(
        str(indexed_entry.get("raw_path") or formatted_path.lower()),
        str(indexed_entry.get("normalized_path") or normalize_code_search_text_fn(formatted_path)),
        direct_terms,
        expanded_terms,
        active_concepts,
    )
    summary_score, summary_terms, summary_concepts = score_semantic_text_fn(
        summary_text.lower(),
        str(indexed_entry.get("normalized_summary") or normalize_code_search_text_fn(summary_text)),
        direct_terms,
        expanded_terms,
        active_concepts,
    )
    term_score, term_matches, term_concepts = score_semantic_text_fn(
        " ".join(semantic_terms).lower(),
        normalize_code_search_text_fn(" ".join(semantic_terms)),
        direct_terms,
        expanded_terms,
        active_concepts,
    )

    matched_terms = sorted(set(path_terms) | set(summary_terms) | set(term_matches))
    matched_concepts = sorted(set(path_concepts) | set(summary_concepts) | set(term_concepts))
    embedding_similarity = max(0.0, float(cosine_similarity_fn(query_embedding_vector, embedding_vector)))
    embedding_score = int(round(embedding_similarity * 40))

    ranked_blocks = []
    for block in indexed_entry.get("blocks", []):
        block_text = str(block.get("text") or "")
        block_score, block_terms, block_concepts = score_semantic_text_fn(
            str(block.get("raw_text") or block_text.lower()),
            str(block.get("normalized_text") or normalize_code_search_text_fn(block_text)),
            direct_terms,
            expanded_terms,
            active_concepts,
        )
        if block_score <= 0:
            continue
        matched_terms = sorted(set(matched_terms) | set(block_terms))
        matched_concepts = sorted(set(matched_concepts) | set(block_concepts))
        ranked_blocks.append((block_score, int(block.get("start_line", 1) or 1), block_text))

    total_score = embedding_score * 3 + path_score * 2 + summary_score * 3 + term_score * 2 + sum(
        block_score for block_score, _line, _text in ranked_blocks[:2]
    )
    if total_score <= 0:
        return None, 0

    target_definitions = rank_symbol_definitions_for_query(symbol_definitions, direct_terms, expanded_terms)
    evidence_lines = []
    for _block_score, start_line, block_text in sorted(ranked_blocks, key=lambda item: (-item[0], item[1]))[:2]:
        evidence_lines.extend(build_semantic_excerpt_lines_fn(start_line, block_text, direct_terms, expanded_terms, active_concepts))

    symbol_graph_lines = build_symbol_graph_section(indexed_entry, target_definitions, symbol_graph_index)
    card_lines = [
        f"File: {formatted_path}",
        f"Role: {role}",
    ]

    if summary_text:
        card_lines.append(f"Summary: {summary_text}")

    if embedding_similarity > 0:
        card_lines.append(f"Vector similarity: {embedding_similarity:.3f}")

    if matched_terms or matched_concepts:
        signal_parts = []
        if matched_terms:
            signal_parts.append("terms: " + ", ".join(matched_terms[:6]))
        if matched_concepts:
            signal_parts.append("concepts: " + ", ".join(matched_concepts[:4]))
        card_lines.append("Matched signals: " + " | ".join(signal_parts))

    if semantic_terms:
        card_lines.append("Semantic terms: " + ", ".join(semantic_terms[:8]))

    if target_definitions:
        card_lines.append("Key symbols:")
        card_lines.extend(
            f"- line {int(definition.get('line', 1) or 1)}: {definition.get('qualname', definition.get('name', 'unknown'))} | {definition.get('kind', 'unknown')}"
            for definition in target_definitions
        )

    if symbol_graph_lines:
        card_lines.append("Symbol graph:")
        card_lines.extend(symbol_graph_lines)

    if evidence_lines:
        card_lines.append("Evidence:")
        card_lines.extend(f"- {evidence_line}" for evidence_line in evidence_lines[:4])

    return "\n".join(card_lines), total_score


def summarize_bundle_for_dossier(bundle_text, *, max_lines=6):
    selected_lines = []
    for line in str(bundle_text or "").splitlines():
        stripped_line = line.strip()
        if not stripped_line:
            continue
        if stripped_line.endswith(":") and stripped_line.lower() not in {
            "key symbols:",
            "evidence:",
            "relevant sections:",
            "callers:",
            "callees:",
            "imports:",
            "imported by:",
            "inherits:",
            "inherited by:",
            "related files:",
        }:
            continue
        if stripped_line.startswith(("Relevant workspace knowledge:", "Relevant documentation knowledge:", "Recent relevant tool activity:")):
            continue
        selected_lines.append(stripped_line)
        if len(selected_lines) >= max_lines:
            break

    return selected_lines


def normalize_topic_dossier_cache_key(user_message):
    normalized_message = re.sub(r"\s+", " ", str(user_message or "").strip().lower())
    return normalized_message


def build_topic_dossier_cache_fingerprint(sections):
    fingerprint_source = "\n".join(
        f"{title}\n{int(score)}\n{section_text}" for title, score, section_text in sections
    )
    return hashlib.sha256(fingerprint_source.encode("utf-8", errors="replace")).hexdigest()


def build_topic_dossier(user_message, sections):
    dossier_lines = [f"Topic dossier for: {str(user_message or '').strip()}"]
    dossier_lines.append("Coverage: " + ", ".join(title for title, _score, _text in sections))

    for title, _score, section_text in sections:
        dossier_lines.append("")
        dossier_lines.append(f"{title}:")
        summary_lines = summarize_bundle_for_dossier(section_text)
        if not summary_lines:
            dossier_lines.append("- No additional detail captured.")
            continue
        dossier_lines.extend(f"- {summary_line}" for summary_line in summary_lines)

    return "\n".join(dossier_lines)


def should_attach_workspace_context(user_message):
    lowered = user_message.lower()
    workspace_markers = [
        "workspace",
        "project",
        "repo",
        "repository",
        "codebase",
        "code",
        "file",
        "folder",
        "directory",
        "function",
        "class",
        "component",
        "api",
        "react",
        "python",
        "fastapi",
        "main.py",
        "api.py",
        "app.jsx",
    ]
    return any(marker in lowered for marker in workspace_markers) or bool(
        re.search(r"\b[A-Za-z0-9_./\\-]+\.[A-Za-z0-9]+\b", user_message)
    )


def build_workspace_snippet(file_path, file_text, query_terms, format_workspace_path):
    matching_lines = []
    for line_number, line in enumerate(file_text.splitlines(), start=1):
        lowered_line = line.lower()
        if any(term in lowered_line for term in query_terms):
            matching_lines.append(f"{format_workspace_path(file_path)}:{line_number}: {line.strip()}")
        if len(matching_lines) >= 2:
            break

    if not matching_lines:
        preview = file_text[:220].strip()
        if not preview:
            return None
        return f"{format_workspace_path(file_path)}\n{preview}"

    return "\n".join(matching_lines)


def is_documentation_file(file_path, documentation_file_suffixes):
    lowered_name = file_path.name.lower()
    return file_path.suffix.lower() in documentation_file_suffixes or lowered_name.startswith("readme")


def build_documentation_snippet(
    file_path,
    file_text,
    query_terms,
    format_workspace_path,
    max_doc_snippet_lines,
):
    snippet_lines = []
    for line_number, line in enumerate(file_text.splitlines(), start=1):
        stripped_line = line.strip()
        if not stripped_line:
            continue
        lowered_line = stripped_line.lower()
        if any(term in lowered_line for term in query_terms):
            snippet_lines.append(f"{format_workspace_path(file_path)}:{line_number}: {stripped_line[:180]}")
        if len(snippet_lines) >= max_doc_snippet_lines:
            break

    if snippet_lines:
        return "\n".join(snippet_lines)

    preview_lines = [line.strip() for line in file_text.splitlines() if line.strip()][:max_doc_snippet_lines]
    if not preview_lines:
        return ""
    return f"{format_workspace_path(file_path)}\n" + "\n".join(preview_lines)


def retrieve_workspace_context(
    query,
    *,
    workspace_root,
    get_workspace_semantic_index_fn,
    is_semantic_index_entry_in_scope_fn,
    build_semantic_query_profile_fn,
    build_hashed_embedding_vector_fn,
    cosine_similarity_fn,
    score_semantic_text_fn,
    normalize_code_search_text_fn,
    build_semantic_excerpt_lines_fn,
    max_retrieval_results,
    max_retrieval_snippets,
    max_retrieval_context_chars,
    base_path=None,
):
    direct_terms, expanded_terms, active_concepts = build_semantic_query_profile_fn(query)
    if not direct_terms and not expanded_terms:
        return ""

    if base_path is None:
        base_path = workspace_root

    indexed_entries = {
        indexed_path: indexed_entry
        for indexed_path, indexed_entry in get_workspace_semantic_index_fn().items()
        if is_semantic_index_entry_in_scope_fn(indexed_path, base_path)
    }
    if not indexed_entries:
        return ""

    symbol_graph_index = build_symbol_graph_index(indexed_entries)
    query_embedding_source = " ".join(
        [query] + expanded_terms[:16] + [concept.replace("_", " ") for concept in active_concepts[:8]]
    )
    query_embedding_vector = build_hashed_embedding_vector_fn(
        query_embedding_source,
        normalize_code_search_text_fn=normalize_code_search_text_fn,
    )
    ranked_results = []
    for indexed_entry in indexed_entries.values():
        knowledge_card, score = build_workspace_knowledge_card_from_index(
            indexed_entry,
            direct_terms,
            expanded_terms,
            active_concepts,
            symbol_graph_index,
            query_embedding_vector=query_embedding_vector,
            cosine_similarity_fn=cosine_similarity_fn,
            score_semantic_text_fn=score_semantic_text_fn,
            normalize_code_search_text_fn=normalize_code_search_text_fn,
            build_semantic_excerpt_lines_fn=build_semantic_excerpt_lines_fn,
        )
        if not knowledge_card or score <= 0:
            continue

        ranked_results.append((score, knowledge_card))

    ranked_results.sort(key=lambda item: item[0], reverse=True)
    cards = [card for _, card in ranked_results[:max_retrieval_results]]
    if not cards:
        return ""

    context_text = "Relevant workspace knowledge:\n" + "\n\n".join(cards[:max_retrieval_snippets])
    if len(context_text) > max_retrieval_context_chars:
        context_text = context_text[:max_retrieval_context_chars].rstrip() + "\n... [truncated]"

    return context_text


def retrieve_documentation_context(
    query,
    *,
    extract_query_terms,
    collect_search_files,
    read_searchable_text,
    format_workspace_path,
    documentation_file_suffixes,
    max_doc_snippet_lines,
    max_document_context_results,
    max_context_bundle_chars,
    workspace_root,
    base_path=None,
):
    query_terms = extract_query_terms(query)
    if not query_terms:
        return ""

    if base_path is None:
        base_path = workspace_root

    ranked_results = []
    for file_path in collect_search_files(base_path):
        if not is_documentation_file(file_path, documentation_file_suffixes):
            continue

        searchable_text = read_searchable_text(file_path)
        if not searchable_text:
            continue

        knowledge_card, score = build_documentation_knowledge_card(
            file_path,
            searchable_text,
            query_terms,
            format_workspace_path,
            max_doc_snippet_lines,
        )
        if not knowledge_card or score <= 0:
            continue
        ranked_results.append((score, knowledge_card))

    ranked_results.sort(key=lambda item: item[0], reverse=True)
    cards = [card for _, card in ranked_results[:max_document_context_results]]
    if not cards:
        return ""

    context_text = "Relevant documentation knowledge:\n" + "\n\n".join(cards)
    if len(context_text) > max_context_bundle_chars:
        context_text = context_text[:max_context_bundle_chars].rstrip() + "\n... [truncated]"
    return context_text


def collect_recent_tool_activities(messages, max_recent_activity_context_items):
    recent_activities = []
    seen_activities = set()
    for message in reversed(messages):
        if not isinstance(message, dict):
            continue
        tool_trace = message.get("tool_trace")
        if not isinstance(tool_trace, list):
            continue
        for tool_event in reversed(tool_trace):
            activity_text = str(tool_event.get("activity") or "").strip()
            if not activity_text or activity_text in seen_activities:
                continue
            seen_activities.add(activity_text)
            recent_activities.append(activity_text)
            if len(recent_activities) >= max_recent_activity_context_items:
                return recent_activities
    return recent_activities


def build_recent_activity_context(
    messages,
    query,
    *,
    extract_query_terms,
    max_recent_activity_context_items,
):
    query_terms = extract_query_terms(query)
    recent_activities = collect_recent_tool_activities(messages, max_recent_activity_context_items)
    if not recent_activities:
        return ""

    ranked_activities = []
    for activity_text in recent_activities:
        lowered_activity = activity_text.lower()
        score = sum(lowered_activity.count(term) * 3 for term in query_terms)
        if score <= 0:
            score = 1
        ranked_activities.append((score, activity_text))

    ranked_activities.sort(key=lambda item: item[0], reverse=True)
    selected_activities = [activity for _, activity in ranked_activities[:max_recent_activity_context_items]]
    return "Recent relevant tool activity:\n" + "\n".join(f"- {activity}" for activity in selected_activities)


def clip_context_bundle(bundle_text, max_context_bundle_chars):
    clipped_bundle = bundle_text.strip()
    if len(clipped_bundle) > max_context_bundle_chars:
        return clipped_bundle[:max_context_bundle_chars].rstrip() + "\n... [truncated]"
    return clipped_bundle


def build_retrieval_context_message(
    messages,
    user_message,
    *,
    should_attach_workspace_context_fn,
    semantic_code_search_fn,
    retrieve_workspace_context_fn,
    retrieve_documentation_context_fn,
    search_conversation_memory_fn,
    build_recent_activity_context_fn,
    clip_context_bundle_fn,
    max_context_bundles,
    load_topic_dossier_cache_fn=None,
    save_topic_dossier_cache_fn=None,
    execution_context=None,
):
    bundles = []
    dossier_sections = []
    lowered_message = user_message.lower()

    if should_attach_workspace_context_fn(user_message):
        semantic_context = semantic_code_search_fn(user_message, ".")
        if semantic_context and not semantic_context.startswith("No semantic code search matches"):
            clipped_semantic_context = clip_context_bundle_fn(semantic_context)
            bundles.append((92, "Code Search", clipped_semantic_context))
            dossier_sections.append(("Code Search", 92, clipped_semantic_context))

        workspace_context = retrieve_workspace_context_fn(user_message)
        if workspace_context:
            clipped_workspace_context = clip_context_bundle_fn(workspace_context)
            bundles.append((80, "Workspace", clipped_workspace_context))
            dossier_sections.append(("Workspace Knowledge", 80, clipped_workspace_context))

        documentation_context = retrieve_documentation_context_fn(user_message)
        if documentation_context:
            clipped_documentation_context = clip_context_bundle_fn(documentation_context)
            bundles.append((68, "Docs", clipped_documentation_context))
            dossier_sections.append(("Documentation", 68, clipped_documentation_context))

    if any(marker in lowered_message for marker in ["previous", "prior", "before", "remember", "memory", "discussed"]):
        memory_context = search_conversation_memory_fn(user_message, execution_context=execution_context)
        if memory_context and not memory_context.startswith("No prior conversation matches"):
            clipped_memory_context = clip_context_bundle_fn(memory_context)
            bundles.append((74, "Memory", clipped_memory_context))
            dossier_sections.append(("Memory", 74, clipped_memory_context))

    recent_activity_context = build_recent_activity_context_fn(messages, user_message)
    if recent_activity_context:
        clipped_recent_activity_context = clip_context_bundle_fn(recent_activity_context)
        bundles.append((56, "Recent Actions", clipped_recent_activity_context))
        dossier_sections.append(("Recent Actions", 56, clipped_recent_activity_context))

    if not bundles:
        return ""

    if len(dossier_sections) >= 2:
        dossier_score = max(score for _title, score, _text in dossier_sections)
        cache_key = normalize_topic_dossier_cache_key(user_message)
        dossier_fingerprint = build_topic_dossier_cache_fingerprint(dossier_sections)
        cached_topics = load_topic_dossier_cache_fn() if callable(load_topic_dossier_cache_fn) else {}
        cached_entry = cached_topics.get(cache_key, {}) if isinstance(cached_topics, dict) else {}
        if isinstance(cached_entry, dict):
            cached_fingerprint = str(cached_entry.get("fingerprint") or "")
            cached_text = str(cached_entry.get("dossier_text") or "")
            if cache_key and cached_fingerprint == dossier_fingerprint and cached_text:
                return "Retrieved context bundles:\n" + f"[Topic Dossier | score {dossier_score} | cached]\n" + cached_text

        dossier_text = clip_context_bundle_fn(build_topic_dossier(user_message, dossier_sections))
        if cache_key and callable(save_topic_dossier_cache_fn):
            save_topic_dossier_cache_fn(
                cache_key,
                {
                    "fingerprint": dossier_fingerprint,
                    "dossier_text": dossier_text,
                },
            )
        return "Retrieved context bundles:\n" + f"[Topic Dossier | score {dossier_score}]\n" + dossier_text

    deduped_bundles = []
    seen_bundle_texts = set()
    for score, title, bundle_text in sorted(bundles, key=lambda item: item[0], reverse=True):
        if bundle_text in seen_bundle_texts:
            continue
        seen_bundle_texts.add(bundle_text)
        deduped_bundles.append((score, title, bundle_text))
        if len(deduped_bundles) >= max_context_bundles:
            break

    return "Retrieved context bundles:\n" + "\n\n".join(
        f"[{title} | score {score}]\n{bundle_text}" for score, title, bundle_text in deduped_bundles
    )


def build_workspace_context_message(
    user_message,
    *,
    should_attach_workspace_context_fn,
    retrieve_workspace_context_fn,
):
    if not should_attach_workspace_context_fn(user_message):
        return ""

    return retrieve_workspace_context_fn(user_message)


__all__ = [
    "should_attach_workspace_context",
    "build_workspace_snippet",
    "is_documentation_file",
    "build_documentation_snippet",
    "count_query_term_matches",
    "infer_workspace_file_role",
    "extract_symbol_candidates",
    "extract_evidence_windows",
    "build_workspace_knowledge_card",
    "extract_documentation_sections",
    "build_documentation_knowledge_card",
    "rank_symbol_definitions_for_query",
    "build_symbol_graph_index",
    "build_symbol_graph_section",
    "build_workspace_knowledge_card_from_index",
    "summarize_bundle_for_dossier",
    "build_topic_dossier",
    "retrieve_workspace_context",
    "retrieve_documentation_context",
    "collect_recent_tool_activities",
    "build_recent_activity_context",
    "clip_context_bundle",
    "build_retrieval_context_message",
    "build_workspace_context_message",
]