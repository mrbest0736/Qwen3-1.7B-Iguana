import ast
import os
import re
from difflib import SequenceMatcher


def read_symbol_source_text(file_path):
    try:
        file_text = file_path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if "\x00" in file_text:
        return None
    return file_text


def is_supported_symbol_file(file_path, supported_symbol_file_suffixes, is_ignored_workspace_path):
    return file_path.suffix.lower() in supported_symbol_file_suffixes and not is_ignored_workspace_path(file_path)


def detect_symbol_language(file_path, css_symbol_file_suffixes):
    suffix = file_path.suffix.lower()
    if suffix == ".py":
        return "python"
    if suffix in css_symbol_file_suffixes:
        return "css"
    if suffix in {".ts", ".tsx"}:
        return "typescript"
    if suffix == ".html":
        return "html"
    return "javascript"


def build_symbol_definition(file_path, name, qualname, kind, line_number, end_line, language, format_workspace_path):
    return {
        "path": format_workspace_path(file_path),
        "name": name,
        "qualname": qualname,
        "kind": kind,
        "line": int(line_number),
        "end_line": int(end_line),
        "language": language,
    }


def collect_python_symbol_definitions(file_path, file_text, format_workspace_path):
    try:
        syntax_tree = ast.parse(file_text, filename=os.fspath(file_path))
    except SyntaxError:
        return []

    symbol_definitions = []
    scope_stack = []

    class SymbolVisitor(ast.NodeVisitor):
        def visit_ClassDef(self, node):
            qualname = ".".join(scope_stack + [node.name])
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    node.name,
                    qualname,
                    "class",
                    node.lineno,
                    getattr(node, "end_lineno", node.lineno),
                    "python",
                    format_workspace_path,
                )
            )
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()

        def visit_FunctionDef(self, node):
            qualname = ".".join(scope_stack + [node.name])
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    node.name,
                    qualname,
                    "function",
                    node.lineno,
                    getattr(node, "end_lineno", node.lineno),
                    "python",
                    format_workspace_path,
                )
            )
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()

        def visit_AsyncFunctionDef(self, node):
            qualname = ".".join(scope_stack + [node.name])
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    node.name,
                    qualname,
                    "async function",
                    node.lineno,
                    getattr(node, "end_lineno", node.lineno),
                    "python",
                    format_workspace_path,
                )
            )
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()

    SymbolVisitor().visit(syntax_tree)
    return symbol_definitions


def collect_javascript_symbol_definitions(file_path, file_text, css_symbol_file_suffixes, format_workspace_path):
    symbol_definitions = []
    language_name = detect_symbol_language(file_path, css_symbol_file_suffixes)
    definition_patterns = [
        (re.compile(r"^(?:export\s+default\s+)?class\s+([A-Za-z_$][A-Za-z0-9_$]*)\b"), "class"),
        (re.compile(r"^(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][A-Za-z0-9_$]*)\b"), "function"),
        (
            re.compile(
                r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][A-Za-z0-9_$]*)\s*=>"
            ),
            "function",
        ),
        (
            re.compile(r"^(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*(?:async\s*)?function\b"),
            "function",
        ),
    ]

    for line_number, line in enumerate(file_text.splitlines(), start=1):
        stripped_line = line.strip()
        for pattern, kind in definition_patterns:
            match = pattern.match(stripped_line)
            if not match:
                continue

            symbol_name = match.group(1)
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    symbol_name,
                    symbol_name,
                    kind,
                    line_number,
                    line_number,
                    language_name,
                    format_workspace_path,
                )
            )
            break

    return symbol_definitions


def collect_stylesheet_symbol_definitions(file_path, file_text, format_workspace_path):
    symbol_definitions = []
    for line_number, line in enumerate(file_text.splitlines(), start=1):
        selector_text = line.split("{", 1)[0]
        if not selector_text.strip():
            continue

        for class_match in re.finditer(r"(?<![A-Za-z0-9_-])\.([A-Za-z_-][A-Za-z0-9_-]*)", selector_text):
            class_name = class_match.group(1)
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    class_name,
                    f".{class_name}",
                    "css class",
                    line_number,
                    line_number,
                    "css",
                    format_workspace_path,
                )
            )

        for id_match in re.finditer(r"(?<![A-Za-z0-9_-])#([A-Za-z_-][A-Za-z0-9_-]*)", selector_text):
            id_name = id_match.group(1)
            symbol_definitions.append(
                build_symbol_definition(
                    file_path,
                    id_name,
                    f"#{id_name}",
                    "css id",
                    line_number,
                    line_number,
                    "css",
                    format_workspace_path,
                )
            )

    return symbol_definitions


def collect_workspace_symbol_definitions(
    base_path,
    *,
    collect_search_files,
    is_supported_symbol_file_fn,
    read_symbol_source_text_fn,
    format_workspace_path,
    css_symbol_file_suffixes,
):
    symbol_definitions = []
    for file_path in collect_search_files(base_path):
        if not is_supported_symbol_file_fn(file_path):
            continue

        file_text = read_symbol_source_text_fn(file_path)
        if not file_text:
            continue

        if file_path.suffix.lower() == ".py":
            symbol_definitions.extend(collect_python_symbol_definitions(file_path, file_text, format_workspace_path))
        elif file_path.suffix.lower() in css_symbol_file_suffixes:
            symbol_definitions.extend(collect_stylesheet_symbol_definitions(file_path, file_text, format_workspace_path))
        else:
            symbol_definitions.extend(
                collect_javascript_symbol_definitions(
                    file_path,
                    file_text,
                    css_symbol_file_suffixes,
                    format_workspace_path,
                )
            )

    symbol_definitions.sort(key=lambda item: (item["path"], item["line"], item["name"].lower()))
    return symbol_definitions


def collect_python_symbol_references(file_path, file_text, symbol_name):
    try:
        syntax_tree = ast.parse(file_text, filename=os.fspath(file_path))
    except SyntaxError:
        return []

    matching_lines = []

    class ReferenceVisitor(ast.NodeVisitor):
        def visit_Name(self, node):
            if node.id == symbol_name:
                matching_lines.append(node.lineno)
            self.generic_visit(node)

        def visit_Attribute(self, node):
            if node.attr == symbol_name:
                matching_lines.append(node.lineno)
            self.generic_visit(node)

    ReferenceVisitor().visit(syntax_tree)
    return sorted(set(matching_lines))


def collect_text_symbol_references(file_text, symbol_name):
    reference_pattern = re.compile(rf"\b{re.escape(symbol_name)}\b")
    matching_lines = []
    for line_number, line in enumerate(file_text.splitlines(), start=1):
        if reference_pattern.search(line):
            matching_lines.append(line_number)
    return matching_lines


def extract_called_symbol_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parts = []
        current_node = node
        while isinstance(current_node, ast.Attribute):
            parts.append(current_node.attr)
            current_node = current_node.value
        if isinstance(current_node, ast.Name):
            parts.append(current_node.id)
        if parts:
            return ".".join(reversed(parts))
    return ""


def extract_imported_symbol_name(node):
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return extract_called_symbol_name(node)
    if isinstance(node, ast.Subscript):
        return extract_imported_symbol_name(node.value)
    return ""


def collect_python_symbol_relationships(file_path, file_text, format_workspace_path):
    try:
        syntax_tree = ast.parse(file_text, filename=os.fspath(file_path))
    except SyntaxError:
        return []

    relationships = []
    scope_stack = []
    file_imports = set()

    class RelationshipVisitor(ast.NodeVisitor):
        def __init__(self):
            self.current_symbol = None

        def visit_Import(self, node):
            for alias in node.names:
                imported_name = str(alias.name or "").strip()
                if imported_name:
                    file_imports.add(imported_name)
            self.generic_visit(node)

        def visit_ImportFrom(self, node):
            module_name = str(node.module or "").strip()
            for alias in node.names:
                imported_name = str(alias.name or "").strip()
                if not imported_name:
                    continue
                if module_name:
                    file_imports.add(f"{module_name}.{imported_name}")
                file_imports.add(imported_name)
            self.generic_visit(node)

        def visit_ClassDef(self, node):
            qualname = ".".join(scope_stack + [node.name])
            inherited_symbols = []
            for base_node in node.bases:
                inherited_symbol = extract_imported_symbol_name(base_node)
                if inherited_symbol:
                    inherited_symbols.append(inherited_symbol)
            relationship_entry = {
                "path": format_workspace_path(file_path),
                "line": int(node.lineno),
                "kind": "class",
                "qualname": qualname,
                "language": "python",
                "calls": set(),
                "imports": set(file_imports),
                "inherits": set(inherited_symbols),
            }
            previous_symbol = self.current_symbol
            self.current_symbol = relationship_entry
            relationships.append(relationship_entry)
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()
            self.current_symbol = previous_symbol

        def visit_FunctionDef(self, node):
            self._visit_callable(node, "function")

        def visit_AsyncFunctionDef(self, node):
            self._visit_callable(node, "async function")

        def _visit_callable(self, node, kind):
            qualname = ".".join(scope_stack + [node.name])
            relationship_entry = {
                "path": format_workspace_path(file_path),
                "line": int(node.lineno),
                "kind": kind,
                "qualname": qualname,
                "language": "python",
                "calls": set(),
                "imports": set(file_imports),
                "inherits": set(),
            }
            previous_symbol = self.current_symbol
            self.current_symbol = relationship_entry
            relationships.append(relationship_entry)
            scope_stack.append(node.name)
            self.generic_visit(node)
            scope_stack.pop()
            self.current_symbol = previous_symbol

        def visit_Call(self, node):
            if self.current_symbol is not None:
                called_symbol = extract_called_symbol_name(node.func)
                if called_symbol:
                    self.current_symbol["calls"].add(called_symbol)
            self.generic_visit(node)

    RelationshipVisitor().visit(syntax_tree)
    return relationships


def extract_javascript_call_names(block_text):
    ignored_names = {
        "if",
        "for",
        "while",
        "switch",
        "catch",
        "function",
        "class",
        "return",
        "import",
        "require",
        "typeof",
        "new",
    }
    call_names = []
    for match in re.finditer(r"\b([A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)?)\s*\(", block_text):
        call_name = match.group(1)
        if call_name in ignored_names:
            continue
        call_names.append(call_name)
    return sorted(set(call_names))


def extract_javascript_import_names(file_text):
    imported_symbols = set()
    for match in re.finditer(r"(?m)^\s*import\s+(?:type\s+)?(.+?)\s+from\s+[\"'][^\"']+[\"']", file_text):
        import_clause = match.group(1).strip()
        import_clause = re.sub(r"[{}]", " ", import_clause)
        for imported_name in re.split(r",|\s+as\s+", import_clause):
            normalized_imported_name = imported_name.strip()
            if re.fullmatch(r"[A-Za-z_$][A-Za-z0-9_$]*", normalized_imported_name):
                imported_symbols.add(normalized_imported_name)
    for match in re.finditer(r"(?m)^\s*(?:const|let|var)\s+([A-Za-z_$][A-Za-z0-9_$]*)\s*=\s*require\(", file_text):
        imported_symbols.add(match.group(1))
    return sorted(imported_symbols)


def extract_javascript_inheritance(block_text):
    inheritance_matches = []
    for match in re.finditer(r"\bclass\s+[A-Za-z_$][A-Za-z0-9_$]*\s+extends\s+([A-Za-z_$][A-Za-z0-9_$.]*)", block_text):
        inheritance_matches.append(match.group(1))
    return sorted(set(inheritance_matches))


def collect_javascript_symbol_relationships(file_path, file_text, css_symbol_file_suffixes, format_workspace_path):
    definitions = collect_javascript_symbol_definitions(
        file_path,
        file_text,
        css_symbol_file_suffixes,
        format_workspace_path,
    )
    if not definitions:
        return []

    relationships = []
    lines = file_text.splitlines()
    file_imports = extract_javascript_import_names(file_text)
    for index, definition in enumerate(definitions):
        start_line = max(1, int(definition["line"]))
        next_line = int(definitions[index + 1]["line"]) if index + 1 < len(definitions) else len(lines) + 1
        block_text = "\n".join(lines[start_line - 1: next_line - 1])
        relationships.append(
            {
                "path": definition["path"],
                "line": start_line,
                "kind": definition["kind"],
                "qualname": definition["qualname"],
                "language": definition["language"],
                "calls": set(extract_javascript_call_names(block_text)),
                "imports": set(file_imports),
                "inherits": set(extract_javascript_inheritance(block_text)),
            }
        )

    return relationships


def collect_workspace_symbol_relationships(
    base_path,
    *,
    collect_search_files,
    is_supported_symbol_file_fn,
    read_symbol_source_text_fn,
    format_workspace_path,
    javascript_symbol_file_suffixes,
    css_symbol_file_suffixes,
):
    relationships = []
    for file_path in collect_search_files(base_path):
        if not is_supported_symbol_file_fn(file_path):
            continue

        file_text = read_symbol_source_text_fn(file_path)
        if not file_text:
            continue

        suffix = file_path.suffix.lower()
        if suffix == ".py":
            relationships.extend(collect_python_symbol_relationships(file_path, file_text, format_workspace_path))
        elif suffix in javascript_symbol_file_suffixes:
            relationships.extend(
                collect_javascript_symbol_relationships(
                    file_path,
                    file_text,
                    css_symbol_file_suffixes,
                    format_workspace_path,
                )
            )

    relationships.sort(key=lambda item: (item["path"], item["line"], item["qualname"].lower()))
    return relationships


def collect_style_symbol_usages(
    base_path,
    normalized_symbol,
    *,
    collect_search_files,
    read_symbol_source_text_fn,
    format_workspace_path,
    trim_inspection_text,
    supported_symbol_file_suffixes,
    max_symbol_references,
):
    symbol_prefix = normalized_symbol[:1] if normalized_symbol[:1] in {".", "#"} else ""
    symbol_name = normalized_symbol[1:] if symbol_prefix else normalized_symbol
    if not symbol_name:
        return []

    usage_patterns = []
    if symbol_prefix in {"", "."}:
        usage_patterns.extend(
            [
                re.compile(rf"\bclass(?:Name)?\s*=\s*[\"'{{][^\n]*\b{re.escape(symbol_name)}\b", re.IGNORECASE),
                re.compile(rf"\bstyles\.{re.escape(symbol_name)}\b"),
                re.compile(rf"\b{re.escape(symbol_name)}\b"),
            ]
        )
    if symbol_prefix in {"", "#"}:
        usage_patterns.append(re.compile(rf"\bid\s*=\s*[\"'{{]{re.escape(symbol_name)}\b", re.IGNORECASE))
        usage_patterns.append(re.compile(rf"#{re.escape(symbol_name)}\b"))

    usages = []
    for file_path in collect_search_files(base_path):
        if file_path.suffix.lower() not in supported_symbol_file_suffixes:
            continue

        file_text = read_symbol_source_text_fn(file_path)
        if not file_text:
            continue

        for line_number, line in enumerate(file_text.splitlines(), start=1):
            if not any(pattern.search(line) for pattern in usage_patterns):
                continue
            usages.append(
                {
                    "path": format_workspace_path(file_path),
                    "line": line_number,
                    "snippet": trim_inspection_text(line.strip(), max_chars=180),
                }
            )
            if len(usages) >= max_symbol_references:
                return usages

    return usages


def rank_symbol_matches(symbol_definitions, normalized_symbol, max_symbol_suggestions):
    normalized_symbol_lower = normalized_symbol.lower()
    exact_matches = []
    close_matches = []
    fuzzy_matches = []

    for definition in symbol_definitions:
        name_lower = definition["name"].lower()
        qualname_lower = definition["qualname"].lower()
        if (
            name_lower == normalized_symbol_lower
            or qualname_lower == normalized_symbol_lower
            or qualname_lower.endswith(f".{normalized_symbol_lower}")
        ):
            exact_matches.append(definition)
            continue

        if normalized_symbol_lower in name_lower or normalized_symbol_lower in qualname_lower:
            close_matches.append(definition)
            continue

        similarity_score = max(
            SequenceMatcher(None, normalized_symbol_lower, name_lower).ratio(),
            SequenceMatcher(None, normalized_symbol_lower, qualname_lower).ratio(),
        )
        if similarity_score >= 0.7:
            fuzzy_matches.append((similarity_score, definition))

    close_matches.sort(key=lambda item: (item["path"], item["line"], item["qualname"].lower()))
    fuzzy_matches.sort(key=lambda item: (-item[0], item[1]["path"], item[1]["line"]))
    return exact_matches, close_matches[:max_symbol_suggestions], [item[1] for item in fuzzy_matches[:max_symbol_suggestions]]


def build_symbol_relationship_report(
    matching_definitions,
    symbol_relationships,
    normalized_symbol,
    max_symbol_relationships,
):
    if not matching_definitions:
        return []

    target_leaf = normalized_symbol.rsplit(".", 1)[-1].lower()
    target_qualnames = {definition["qualname"].lower() for definition in matching_definitions}
    caller_entries = []
    caller_seen = set()
    callee_entries = []
    callee_seen = set()
    imported_by_entries = []
    imported_by_seen = set()
    import_entries = []
    import_seen = set()
    inherits_entries = []
    inherits_seen = set()
    inherited_by_entries = []
    inherited_by_seen = set()

    for relationship in symbol_relationships:
        called_symbols = relationship.get("calls", set())
        for called_symbol in called_symbols:
            called_lower = called_symbol.lower()
            if (
                called_lower in target_qualnames
                or called_lower.endswith(f".{target_leaf}")
                or called_lower == target_leaf
            ):
                caller_key = (relationship["path"], relationship["line"], relationship["qualname"])
                if caller_key not in caller_seen:
                    caller_seen.add(caller_key)
                    caller_entries.append(relationship)

        imported_symbols = relationship.get("imports", set())
        for imported_symbol in imported_symbols:
            imported_lower = imported_symbol.lower()
            if (
                imported_lower in target_qualnames
                or imported_lower.endswith(f".{target_leaf}")
                or imported_lower == target_leaf
            ):
                imported_by_key = (relationship["path"], relationship["line"], relationship["qualname"])
                if imported_by_key not in imported_by_seen:
                    imported_by_seen.add(imported_by_key)
                    imported_by_entries.append(relationship)

        inherited_symbols = relationship.get("inherits", set())
        for inherited_symbol in inherited_symbols:
            inherited_lower = inherited_symbol.lower()
            if (
                inherited_lower in target_qualnames
                or inherited_lower.endswith(f".{target_leaf}")
                or inherited_lower == target_leaf
            ):
                inherited_by_key = (relationship["path"], relationship["line"], relationship["qualname"])
                if inherited_by_key not in inherited_by_seen:
                    inherited_by_seen.add(inherited_by_key)
                    inherited_by_entries.append(relationship)

    for definition in matching_definitions:
        definition_qualname = definition["qualname"]
        matching_relationship = next(
            (relationship for relationship in symbol_relationships if relationship["qualname"] == definition_qualname),
            None,
        )
        if matching_relationship is None:
            continue

        for called_symbol in sorted(matching_relationship.get("calls", set())):
            normalized_called_symbol = called_symbol.strip()
            if not normalized_called_symbol:
                continue
            lowered_called = normalized_called_symbol.lower()
            if lowered_called in callee_seen:
                continue
            callee_seen.add(lowered_called)
            callee_entries.append(normalized_called_symbol)

        for imported_symbol in sorted(matching_relationship.get("imports", set())):
            normalized_imported_symbol = imported_symbol.strip()
            if not normalized_imported_symbol:
                continue
            lowered_imported_symbol = normalized_imported_symbol.lower()
            if lowered_imported_symbol in import_seen:
                continue
            import_seen.add(lowered_imported_symbol)
            import_entries.append(normalized_imported_symbol)

        for inherited_symbol in sorted(matching_relationship.get("inherits", set())):
            normalized_inherited_symbol = inherited_symbol.strip()
            if not normalized_inherited_symbol:
                continue
            lowered_inherited_symbol = normalized_inherited_symbol.lower()
            if lowered_inherited_symbol in inherits_seen:
                continue
            inherits_seen.add(lowered_inherited_symbol)
            inherits_entries.append(normalized_inherited_symbol)

    relationship_lines = []
    if callee_entries:
        relationship_lines.append("Callees:")
        for index, callee_symbol in enumerate(callee_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(f"{index}. {callee_symbol}")

    if caller_entries:
        relationship_lines.append("Callers:")
        for index, caller_entry in enumerate(caller_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(
                f"{index}. {caller_entry['qualname']} | {caller_entry['path']}:{caller_entry['line']} | {caller_entry['kind']} | {caller_entry.get('language', 'unknown')}"
            )

    if import_entries:
        relationship_lines.append("Imports:")
        for index, imported_symbol in enumerate(import_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(f"{index}. {imported_symbol}")

    if imported_by_entries:
        relationship_lines.append("Imported by:")
        for index, importing_entry in enumerate(imported_by_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(
                f"{index}. {importing_entry['qualname']} | {importing_entry['path']}:{importing_entry['line']} | {importing_entry['kind']} | {importing_entry.get('language', 'unknown')}"
            )

    if inherits_entries:
        relationship_lines.append("Inherits:")
        for index, inherited_symbol in enumerate(inherits_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(f"{index}. {inherited_symbol}")

    if inherited_by_entries:
        relationship_lines.append("Inherited by:")
        for index, inheriting_entry in enumerate(inherited_by_entries[:max_symbol_relationships], start=1):
            relationship_lines.append(
                f"{index}. {inheriting_entry['qualname']} | {inheriting_entry['path']}:{inheriting_entry['line']} | {inheriting_entry['kind']} | {inheriting_entry.get('language', 'unknown')}"
            )

    return relationship_lines


def inspect_code_symbol(
    symbol,
    path=".",
    include_references=False,
    include_relationships=False,
    *,
    resolve_workspace_path,
    format_workspace_path,
    normalize_boolean_argument,
    collect_search_files,
    is_ignored_workspace_path,
    trim_inspection_text,
    supported_symbol_file_suffixes,
    css_symbol_file_suffixes,
    javascript_symbol_file_suffixes,
    max_symbol_definitions,
    max_symbol_suggestions,
    max_symbol_references,
    max_symbol_relationships,
):
    if not isinstance(symbol, str) or not symbol.strip():
        raise ValueError("The symbol argument must be a non-empty string.")

    resolved_path = resolve_workspace_path(path or ".")
    if not resolved_path.exists():
        raise ValueError(f"Path not found: {format_workspace_path(resolved_path)}")

    normalized_symbol = symbol.strip()
    include_references = normalize_boolean_argument(include_references)
    include_relationships = normalize_boolean_argument(include_relationships)

    is_supported_symbol_file_fn = lambda file_path: is_supported_symbol_file(
        file_path,
        supported_symbol_file_suffixes,
        is_ignored_workspace_path,
    )
    read_symbol_source_text_fn = read_symbol_source_text

    symbol_definitions = collect_workspace_symbol_definitions(
        resolved_path,
        collect_search_files=collect_search_files,
        is_supported_symbol_file_fn=is_supported_symbol_file_fn,
        read_symbol_source_text_fn=read_symbol_source_text_fn,
        format_workspace_path=format_workspace_path,
        css_symbol_file_suffixes=css_symbol_file_suffixes,
    )
    matching_definitions, close_matches, fuzzy_matches = rank_symbol_matches(
        symbol_definitions,
        normalized_symbol,
        max_symbol_suggestions,
    )

    result_lines = [
        f"Symbol lookup: {normalized_symbol}",
        f"Scope: {format_workspace_path(resolved_path)}",
    ]

    if matching_definitions:
        result_lines.append("Definitions:")
        for index, definition in enumerate(matching_definitions[:max_symbol_definitions], start=1):
            result_lines.append(
                f"{index}. {definition['kind']} {definition['qualname']} | {definition['path']}:{definition['line']}-{definition['end_line']} | {definition['language']}"
            )
    else:
        result_lines.append("Definitions:\n- No structured symbol definitions were found.")
        suggested_matches = close_matches or fuzzy_matches
        if suggested_matches:
            result_lines.append("Closest matches:")
            for index, definition in enumerate(suggested_matches[:max_symbol_suggestions], start=1):
                result_lines.append(
                    f"{index}. {definition['kind']} {definition['qualname']} | {definition['path']}:{definition['line']}-{definition['end_line']} | {definition['language']}"
                )

    if include_references:
        reference_name = normalized_symbol.rsplit(".", 1)[-1]
        definition_locations = {(definition["path"], definition["line"]) for definition in matching_definitions}
        references = []
        for file_path in collect_search_files(resolved_path):
            if not is_supported_symbol_file_fn(file_path):
                continue

            file_text = read_symbol_source_text_fn(file_path)
            if not file_text:
                continue

            if file_path.suffix.lower() == ".py":
                line_numbers = collect_python_symbol_references(file_path, file_text, reference_name)
            else:
                line_numbers = collect_text_symbol_references(file_text, reference_name)

            lines = file_text.splitlines()
            for line_number in line_numbers:
                location = (format_workspace_path(file_path), line_number)
                if location in definition_locations:
                    continue

                snippet = lines[line_number - 1].strip() if 0 < line_number <= len(lines) else ""
                references.append(
                    {
                        "path": location[0],
                        "line": line_number,
                        "snippet": trim_inspection_text(snippet, max_chars=180),
                    }
                )
                if len(references) >= max_symbol_references:
                    break

            if len(references) >= max_symbol_references:
                break

        if references:
            result_lines.append("References:")
            for index, reference in enumerate(references[:max_symbol_references], start=1):
                result_lines.append(f"{index}. {reference['path']}:{reference['line']}: {reference['snippet']}")
        else:
            result_lines.append("References:\n- No exact references were found.")

    if include_relationships:
        relationship_lines = build_symbol_relationship_report(
            matching_definitions,
            collect_workspace_symbol_relationships(
                resolved_path,
                collect_search_files=collect_search_files,
                is_supported_symbol_file_fn=is_supported_symbol_file_fn,
                read_symbol_source_text_fn=read_symbol_source_text_fn,
                format_workspace_path=format_workspace_path,
                javascript_symbol_file_suffixes=javascript_symbol_file_suffixes,
                css_symbol_file_suffixes=css_symbol_file_suffixes,
            ),
            normalized_symbol,
            max_symbol_relationships,
        )
        if relationship_lines:
            result_lines.append("Call relationships:")
            result_lines.extend(relationship_lines)
        else:
            result_lines.append("Call relationships:\n- No language-aware call relationships were found for this symbol.")

        if matching_definitions and any(definition["language"] == "css" for definition in matching_definitions):
            style_usages = collect_style_symbol_usages(
                resolved_path,
                normalized_symbol,
                collect_search_files=collect_search_files,
                read_symbol_source_text_fn=read_symbol_source_text_fn,
                format_workspace_path=format_workspace_path,
                trim_inspection_text=trim_inspection_text,
                supported_symbol_file_suffixes=supported_symbol_file_suffixes,
                max_symbol_references=max_symbol_references,
            )
            if style_usages:
                result_lines.append("Style usages:")
                for index, usage in enumerate(style_usages[:max_symbol_references], start=1):
                    result_lines.append(f"{index}. {usage['path']}:{usage['line']}: {usage['snippet']}")
            else:
                result_lines.append("Style usages:\n- No matching CSS or frontend usages were found.")

    return "\n".join(result_lines)


__all__ = [
    "read_symbol_source_text",
    "is_supported_symbol_file",
    "detect_symbol_language",
    "build_symbol_definition",
    "collect_python_symbol_definitions",
    "collect_javascript_symbol_definitions",
    "collect_stylesheet_symbol_definitions",
    "collect_workspace_symbol_definitions",
    "collect_python_symbol_references",
    "collect_text_symbol_references",
    "extract_called_symbol_name",
    "extract_imported_symbol_name",
    "collect_python_symbol_relationships",
    "extract_javascript_call_names",
    "extract_javascript_import_names",
    "extract_javascript_inheritance",
    "collect_javascript_symbol_relationships",
    "collect_workspace_symbol_relationships",
    "collect_style_symbol_usages",
    "rank_symbol_matches",
    "build_symbol_relationship_report",
    "inspect_code_symbol",
]