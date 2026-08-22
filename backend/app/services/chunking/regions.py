"""Region extraction from tree-sitter ASTs.

A region is one candidate definition: type, dotted symbol path, line span,
and whether it is exported. Extraction is a pure function of source text.
"""

import re
from dataclasses import dataclass

from tree_sitter import Node

from app.services.chunking.grammars import parser_for

FUNCTION_TYPES = {
    "function_definition",
    "function_declaration",
    "method_definition",
    "method_declaration",
    "arrow_function",
    "function",
}
CLASS_TYPES = {"class_definition", "class_declaration", "class_specifier"}
DECORATED_TYPES = {"decorated_definition"}
EXPORT_TYPES = {"export_statement"}
CONST_DECL_TYPES = {
    "lexical_declaration",
    "variable_declaration",
}

IDENT_RE = re.compile(r"^[A-Za-z_$][A-Za-z0-9_$]*$")


@dataclass(slots=True)
class Region:
    kind: str
    name: str
    symbol_path: str
    start_line: int
    end_line: int
    exported: bool
    signature_end_line: int


def _node_name(node: Node, source: bytes) -> str | None:
    name_node = node.child_by_field_name("name")
    if name_node is None:
        return None
    return source[name_node.start_byte : name_node.end_byte].decode("utf-8", "replace")


def _is_exported(node: Node, language: str) -> bool:
    probe = node
    while probe is not None and probe.type in DECORATED_TYPES:
        probe = probe.parent
    parent = probe.parent if probe is not None else None
    if language == "python":
        return parent is not None and parent.type == "module"
    sibling = node.prev_named_sibling
    while sibling is not None and sibling.type == "comment":
        sibling = sibling.prev_named_sibling
    if sibling is not None and sibling.type == "export":
        return True
    if parent is not None and parent.type in EXPORT_TYPES:
        return True
    grandparent = parent.parent if parent else None
    return grandparent is not None and grandparent.type in EXPORT_TYPES


def _go_exported(name: str) -> bool:
    return bool(name) and name[0].isupper()


def _signature_end(node: Node) -> int:
    probe = node.child_by_field_name("parameters")
    if probe is None:
        probe = node.child_by_field_name("declarator")
    if probe is not None:
        return probe.end_point[0]
    return node.start_point[0]


class RegionExtractor:
    def extract(self, language: str, source: bytes) -> list[Region]:
        parser = parser_for(language)
        tree = parser.parse(source)
        regions: list[Region] = []
        self._walk(tree.root_node, source, language, [], regions)
        regions.sort(key=lambda r: (r.start_line, r.end_line))
        return regions

    @staticmethod
    def has_parse_errors(language: str, source: bytes) -> bool:
        parser = parser_for(language)
        tree = parser.parse(source)

        def scan(node: Node) -> bool:
            if node.type == "ERROR" or node.is_missing:
                return True
            return any(scan(child) for child in node.children)

        return scan(tree.root_node)

    def _walk(
        self,
        node: Node,
        source: bytes,
        language: str,
        class_stack: list[str],
        out: list[Region],
    ) -> None:
        for child in node.children:
            self._visit(child, source, language, class_stack, out)

    def _visit(
        self,
        node: Node,
        source: bytes,
        language: str,
        class_stack: list[str],
        out: list[Region],
    ) -> None:
        if language != "python" and node.type in EXPORT_TYPES:
            inner = next((c for c in node.children if c.is_named), None)
            if inner is not None:
                self._visit(inner, source, language, class_stack, out)
                return

        if language == "python" and node.type in DECORATED_TYPES:
            inner = next(
                (
                    c
                    for c in node.named_children
                    if c.type in FUNCTION_TYPES or c.type in CLASS_TYPES
                ),
                None,
            )
            if inner is not None:
                self._emit(inner, source, language, class_stack, out, span_node=node)
            return

        if node.type in CLASS_TYPES:
            name = _node_name(node, source)
            if name:
                self._emit(node, source, language, class_stack, out)
                self._walk(node, source, language, [*class_stack, name], out)
            else:
                self._walk(node, source, language, class_stack, out)
            return

        if node.type in CONST_DECL_TYPES and self._try_const_region(
            node, source, language, class_stack, out
        ):
            return

        if node.type in FUNCTION_TYPES:
            self._emit(node, source, language, class_stack, out)
            return

        self._walk(node, source, language, class_stack, out)

    def _try_const_region(
        self,
        node: Node,
        source: bytes,
        language: str,
        class_stack: list[str],
        out: list[Region],
    ) -> bool:
        declarator = node.child_by_field_name("declarator")
        if declarator is None:
            declarator = next(
                (c for c in node.named_children if c.type.endswith("declarator")), None
            )
        if declarator is None:
            return False
        name = _node_name(declarator, source)
        value = declarator.child_by_field_name("value")
        if name is None or value is None:
            return False

        if value.type in FUNCTION_TYPES:
            self._emit(node, source, language, class_stack, out, const_name=name)
            return True

        if not _is_exported(node, language):
            return False

        start_line = node.start_point[0] + 1
        path_prefix = ".".join(class_stack)
        symbol_path = f"{path_prefix}.{name}" if path_prefix else name
        out.append(
            Region(
                kind="constant",
                name=name,
                symbol_path=symbol_path,
                start_line=start_line,
                end_line=node.end_point[0] + 1,
                exported=True,
                signature_end_line=start_line,
            )
        )
        return True

    def _emit(
        self,
        node: Node,
        source: bytes,
        language: str,
        class_stack: list[str],
        out: list[Region],
        span_node: Node | None = None,
        const_name: str | None = None,
    ) -> None:
        span = span_node or node
        name = const_name or _node_name(node, source)
        if not name or not IDENT_RE.match(name):
            return

        if node.type in CLASS_TYPES:
            kind = "class"
        elif const_name is not None:
            kind = "constant"
        elif class_stack or "method" in node.type:
            kind = "method"
        else:
            kind = "function"

        path_prefix = ".".join(class_stack)
        symbol_path = f"{path_prefix}.{name}" if path_prefix else name
        if language == "go" and node.type == "method_declaration":
            receiver = node.child_by_field_name("receiver")
            if receiver is not None:
                recv_text = source[receiver.start_byte : receiver.end_byte].decode(
                    "utf-8", "replace"
                )
                recv_type = re.sub(r"[^A-Za-z0-9_]", "", recv_text.replace("*", ""))
                symbol_path = f"{recv_type}.{name}"

        exported = _go_exported(name) if language == "go" else _is_exported(span, language)
        out.append(
            Region(
                kind=kind,
                name=name,
                symbol_path=symbol_path,
                start_line=span.start_point[0] + 1,
                end_line=span.end_point[0] + 1,
                exported=exported,
                signature_end_line=_signature_end(span) + 1,
            )
        )


def child_statement_spans(
    language: str,
    source: bytes,
    region_start_line: int,
    region_end_line: int,
) -> list[tuple[int, int]]:
    """Line spans of the direct children of the deepest node covering the region."""
    parser = parser_for(language)
    tree = parser.parse(source)

    best: Node | None = None
    best_size = -1
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        start = node.start_point[0] + 1
        end = node.end_point[0] + 1
        if start < region_start_line or end > region_end_line:
            continue
        size = end - start
        if size > best_size:
            best, best_size = node, size
        stack.extend(node.children)

    if best is None or not best.named_children:
        return []

    spans = [
        (c.start_point[0] + 1, c.end_point[0] + 1)
        for c in best.named_children
        if c.start_point[0] + 1 >= region_start_line and c.end_point[0] + 1 <= region_end_line
    ]
    return sorted(spans)


def module_imports(lines: list[str], language: str) -> list[str]:
    modules: list[str] = []
    pattern_py = re.compile(r"^\s*(?:import|from)\s+([\w.]+)")
    pattern_js = re.compile(r"""\s*(?:import|export)\s+(?:[\w*{},\s]+from\s+)?['"]([^'"]+)['"]""")
    pattern_go = re.compile(r'^\s*(?:"([^"]+)"|import\s+"([^"]+)")')
    for line in lines:
        match = (
            pattern_py.match(line)
            if language == "python"
            else pattern_js.match(line)
            if language in ("typescript", "tsx", "javascript")
            else pattern_go.match(line)
        )
        if match:
            modules.append(next(g for g in match.groups() if g))
    return sorted(dict.fromkeys(modules))
