"""Bounded structural facts. Names alone never establish cross-file identity."""

import ast
import importlib
import re
import symtable
from pathlib import Path

LANG = {
    ".py": "python",
    ".rs": "rust",
    ".h": "cpp",
    ".c": "c",
    ".hpp": "cpp",
    ".cc": "cpp",
    ".cxx": "cpp",
    ".cpp": "cpp",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".ts": "typescript",
    ".tsx": "tsx",
}


def language(path):
    return LANG.get(Path(path).suffix.lower(), "document")


def parse(path, text):
    lang = language(path)
    symbols = []
    refs = []
    issues = []

    def sym(name, kind, line, end, signature=""):
        if not name:
            return
        symbols.append(
            dict(
                name=name[:160],
                kind=kind,
                line=line,
                end=end,
                signature=signature[:240],
                test=bool(
                    re.search(r"(^test|[._/]test[s_./]|spec\.)", path.lower())
                    or name.startswith("test")
                ),
            )
        )

    def ref(name, kind, line, col):
        if name and len(name) < 180:
            refs.append(dict(name=name, kind=kind, line=line, column=col))

    if lang == "document":
        for i, line in enumerate(text.splitlines(), 1):
            if line.startswith("#"):
                sym(line.lstrip("# ").strip(), "heading", i, i)
    elif lang == "python":
        tree = ast.parse(text)
        table = symtable.symtable(text, path, "exec")
        for node in ast.walk(tree):
            line = getattr(node, "lineno", 1)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                kind = "class" if isinstance(node, ast.ClassDef) else "function"
                sig = (
                    node.name
                    if kind == "class"
                    else node.name + "(" + ast.unparse(node.args) + ")"
                )
                if getattr(node, "returns", None):
                    sig += " -> " + ast.unparse(node.returns)
                sym(node.name, kind, line, node.end_lineno, sig)
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                for n in node.names:
                    name = n.asname or n.name.split(".")[0]
                    if (
                        name in table.get_identifiers()
                        and table.lookup(name).is_imported()
                    ):
                        sym(name, "import", line, line, ast.unparse(node))
                    ref(
                        getattr(node, "module", None) or n.name,
                        "imports",
                        line,
                        node.col_offset,
                    )
            if isinstance(node, ast.Call):
                f = node.func
                if isinstance(f, (ast.Attribute, ast.Name)):
                    name = f.attr if isinstance(f, ast.Attribute) else f.id
                    ref(
                        name,
                        "calls",
                        f.end_lineno,
                        f.end_col_offset - len(name.encode()),
                    )
            if isinstance(node, ast.Name):
                if isinstance(node.ctx, ast.Load):
                    ref(node.id, "references", line, node.col_offset)
                elif node.col_offset == 0:
                    sym(node.id, "variable", line, line)
            if isinstance(node, ast.arg) and node.annotation:
                ref(
                    ast.unparse(node.annotation),
                    "type",
                    line,
                    node.annotation.col_offset,
                )
    else:
        from tree_sitter import Language, Parser

        pkg = importlib.import_module(
            "tree_sitter_" + ("typescript" if lang == "tsx" else lang)
        )
        attr = "language_" + lang if lang in ("tsx", "typescript") else "language"
        root = Parser(Language(getattr(pkg, attr)())).parse(text.encode()).root_node
        if root.has_error:
            issues.append("Syntax contains unresolved nodes")
        defs = {
            "function_item": "function",
            "function_definition": "function",
            "function_declaration": "function",
            "method_definition": "method",
            "struct_item": "struct",
            "struct_specifier": "struct",
            "enum_item": "enum",
            "type_alias_declaration": "type",
            "interface_declaration": "interface",
            "class_declaration": "class",
            "class_specifier": "class",
            "trait_item": "trait",
            "type_item": "type",
            "mod_item": "module",
            "variable_declarator": "variable",
            "generator_function_declaration": "function",
            "impl_item": "implementation",
        }

        def label(n):
            if n is None:
                return ""
            return n.text.decode(errors="replace")

        def ident(n):
            while n and n.type not in (
                "identifier",
                "field_identifier",
                "type_identifier",
                "namespace_identifier",
                "property_identifier",
                "private_property_identifier",
            ):
                n = (
                    n.child_by_field_name("declarator")
                    or n.child_by_field_name("field")
                    or n.child_by_field_name("property")
                    or n.child_by_field_name("name")
                    or n.child_by_field_name("type")
                )
            return n

        stack = [root]
        while stack:
            n = stack.pop()
            stack.extend(reversed(n.named_children))
            k = n.type
            line = n.start_point.row + 1
            if k in defs:
                name = ident(n)
                if name:
                    kind = defs[k]
                    if k == "variable_declarator" and any(
                        x.type in ("arrow_function", "function_expression")
                        for x in n.named_children
                    ):
                        kind = "function"
                    sym(
                        label(name),
                        kind,
                        line,
                        n.end_point.row + 1,
                        label(n).split("{", 1)[0].strip(),
                    )
            if k in ("call_expression", "new_expression", "macro_invocation"):
                f = ident(
                    n.child_by_field_name("function")
                    or n.child_by_field_name("constructor")
                    or n.child_by_field_name("macro")
                )
                if f:
                    ref(label(f), "calls", f.start_point.row + 1, f.start_point.column)
            if k in (
                "use_declaration",
                "import_statement",
                "preproc_include",
                "export_statement",
            ):
                s = (
                    n.child_by_field_name("source")
                    or n.child_by_field_name("path")
                    or n.child_by_field_name("argument")
                )
                if s:
                    ref(
                        label(s).strip('"<>' + "'"),
                        "imports",
                        line,
                        s.start_point.column,
                    )
            if k in (
                "identifier",
                "field_identifier",
                "property_identifier",
                "type_identifier",
            ):
                ref(
                    label(n),
                    "type" if k == "type_identifier" else "references",
                    line,
                    n.start_point.column,
                )
    if len(refs) > 20000 or len(symbols) > 5000:
        raise ValueError("Syntax bound exceeded")
    return dict(language=lang, symbols=symbols, refs=refs, issues=issues)
