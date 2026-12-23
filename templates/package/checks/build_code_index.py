#!/usr/bin/env python3
"""Build a deterministic code cognition index for the package worktree.

The index is a read-only projection: file identity, language, line count,
symbols, imports and test/entrypoint flags. It does not judge code quality and
does not replace tests. `onepack cognition code-brief` scopes the index to a
START's Task write/test paths.

Output: EXECUTION/CODE_COGNITION.json
"""
from __future__ import annotations

import argparse
import ast
import bisect
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

LANGUAGES = {
    ".py": "python", ".ts": "typescript", ".tsx": "typescript", ".js": "javascript",
    ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".go": "go",
    ".rs": "rust", ".java": "java", ".kt": "kotlin", ".rb": "ruby", ".php": "php",
    ".swift": "swift", ".cs": "csharp", ".sql": "sql", ".sh": "shell",
}
EXCLUDED_DIRS = {".git", "node_modules", "dist", "build", "target", "coverage", "__pycache__",
                 ".venv", "venv", ".next", ".nuxt", "state", "evidence", "EXECUTION",
                 "CURRENT_SPEC", "MANIFEST.sha256", "vendor", "third_party", "generated",
                 "scripts", "checks"}
MAX_BYTES = 5_000_000
MAX_SYMBOLS = 500
MAX_IMPORTS = 200
TS_SYMBOL = re.compile(
    r"(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:function|class|interface|type|enum|const|let)\s+"
    r"([A-Za-z_$][\w$]*)", re.M)
TS_IMPORT = re.compile(r"(?:from\s+['\"]([^'\"]+)['\"]|require\(\s*['\"]([^'\"]+)['\"]\s*\))")
GO_SYMBOL = re.compile(r"^(?:func|type)\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)", re.M)
RUST_SYMBOL = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?"
                         r"(?:fn|struct|enum|trait|mod|const|static)\s+([A-Za-z_]\w*)", re.M)
JVM_SYMBOL = re.compile(r"(?:^|\s)(?:class|interface|enum|object|fun)\s+([A-Za-z_]\w*)", re.M)
RUBY_SYMBOL = re.compile(r"^\s*(?:def\s+(?:self\.)?|class\s+|module\s+)([A-Za-z_]\w*[!?=]?)", re.M)
PHP_SYMBOL = re.compile(r"(?:^|\s)(?:function|class|interface|trait)\s+([A-Za-z_]\w*)", re.M)


def sha(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def strip_comments(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    return re.sub(r"//[^\n]*", "", text)


def strip_comments_strings(text: str) -> str:
    text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
    text = re.sub(r"//[^\n]*", "", text)
    text = re.sub(r"(['\"])(?:\\.|(?!\1).)*\1", "''", text)
    return text


def line_of(starts: list[int], offset: int) -> int:
    return bisect.bisect_right(starts, offset)


def python_symbols(text: str) -> tuple[list[dict], list[str]]:
    symbols, imports = [], []
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return [], [], True

    def walk(nodes, prefix=""):
        for node in nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                symbols.append({"name": prefix + node.name, "kind": "function", "line": node.lineno})
                walk(node.body, prefix + node.name + ".")
            elif isinstance(node, ast.ClassDef):
                symbols.append({"name": prefix + node.name, "kind": "class", "line": node.lineno})
                walk(node.body, prefix + node.name + ".")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(node.module)
                else:
                    imports.extend(a.name for a in node.names)
    walk(tree.body)
    return symbols, imports, False


def generic_symbols(text: str, language: str) -> tuple[list[dict], list[str]]:
    patterns = {"go": GO_SYMBOL, "rust": RUST_SYMBOL, "java": JVM_SYMBOL, "kotlin": JVM_SYMBOL,
                "ruby": RUBY_SYMBOL, "php": PHP_SYMBOL}
    symbols, imports = [], []
    starts = [0] + [m.end() for m in re.finditer("\n", text)]
    stripped = strip_comments_strings(text)
    pattern = patterns.get(language)
    if pattern:
        for match in pattern.finditer(stripped):
            symbols.append({"name": match.group(1), "kind": "symbol", "line": line_of(starts, match.start())})
    if language in {"typescript", "javascript"}:
        for match in TS_SYMBOL.finditer(stripped):
            symbols.append({"name": match.group(1), "kind": "symbol", "line": line_of(starts, match.start())})
        for match in TS_IMPORT.finditer(strip_comments(text)):
            imports.append(match.group(1) or match.group(2))
    return symbols, imports


def parse_file(path: Path, root: Path) -> dict | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if len(data) > MAX_BYTES or b"\x00" in data:
        return None
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None
    language = LANGUAGES[path.suffix]
    parse_error = False
    if language == "python":
        symbols, imports, parse_error = python_symbols(text)
    else:
        symbols, imports = generic_symbols(text, language)
    rel = path.relative_to(root).as_posix()
    symbols = [s for s in symbols if isinstance(s, dict) and s.get("name")]
    symbols.sort(key=lambda s: (s.get("line") or 0, s.get("name")))
    imports = sorted({str(x) for x in imports if x})
    name = path.name.lower()
    parts = set(rel.split("/"))
    is_test = (bool(parts & {"test", "tests", "__tests__", "spec"})
               or name.endswith((".test.ts", ".test.tsx", ".test.js", ".test.jsx",
                                 ".spec.ts", ".spec.tsx", ".spec.js", ".spec.jsx",
                                 "_test.py", "_test.go"))
               or name.startswith("test_") or name.endswith(("_test.py", "_test.go")))
    is_entrypoint = (name in {"main.py", "main.ts", "main.js", "main.go", "index.tsx",
                              "app.ts", "app.js", "server.ts", "server.js", "cli.py",
                              "manage.py"}
                     or (language == "python" and re.search(r"(?m)^if\s+__name__\s*==", text) is not None)
                     or (language == "go" and rel.endswith("/main.go")))
    return {
        "path": rel,
        "language": language,
        "sha256": sha(text),
        "bytes": len(data),
        "lines": len(text.splitlines()),
        "symbols": symbols[:MAX_SYMBOLS],
        "symbols_total": len(symbols),
        "imports": imports[:MAX_IMPORTS],
        "imports_total": len(imports),
        "is_test": is_test,
        "is_entrypoint": is_entrypoint,
        "parse_error": parse_error,
    }


def scan(root: Path, roots: list[str] | None = None) -> dict:
    root = root.resolve()
    files = []
    candidates = []
    if roots:
        for rel in roots:
            base = (root / rel).resolve()
            try:
                base.relative_to(root)
            except ValueError:
                raise ValueError(f"CODE_ROOT_OUTSIDE: {rel}")
            if base.is_file() and base.suffix in LANGUAGES:
                candidates.append(base)
            elif base.is_dir():
                candidates.extend(base.rglob("*"))
    else:
        candidates = root.rglob("*")
    seen = set()
    for path in sorted(set(candidates)):
        if path.is_symlink() or not path.is_file() or path.suffix not in LANGUAGES:
            continue
        try:
            rel = path.resolve().relative_to(root)
        except ValueError:
            continue
        if any(part in EXCLUDED_DIRS for part in rel.parts):
            continue
        key = rel.as_posix()
        if key in seen:
            continue
        seen.add(key)
        row = parse_file(path, root)
        if row:
            files.append(row)
    files.sort(key=lambda f: f["path"])
    payload = {"schema_version": "1.0", "kind": "CODE_COGNITION", "files": files}
    payload["counts"] = {
        "files": len(files),
        "symbols": sum(int(f.get("symbols_total", len(f["symbols"]))) for f in files),
        "tests": sum(1 for f in files if f["is_test"]),
        "entrypoints": sum(1 for f in files if f["is_entrypoint"]),
        "parse_errors": sum(1 for f in files if f.get("parse_error")),
    }
    payload["digest"] = sha(json.dumps(files, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")))
    return payload


def atomic_write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--roots", help="comma-separated source roots (default: whole package)")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT"}, indent=2))
        return 1
    root = Path(args.root).resolve()
    roots = [x.strip() for x in (args.roots or "").split(",") if x.strip()] or None
    try:
        index = scan(root, roots)
    except ValueError as exc:
        print(json.dumps({"result": "FAIL", "error": "CODE_INDEX_INPUT_INVALID",
                          "detail": str(exc)}, ensure_ascii=False, indent=2))
        return 1
    out = root / "EXECUTION/CODE_COGNITION.json"
    if args.check:
        old = None
        if out.is_file():
            try:
                old = json.loads(out.read_text(encoding="utf-8"))
            except Exception:
                old = None
        same = old == index
        print(json.dumps({"result": "ALIGNED" if same else "STALE",
                          "counts": index["counts"]}, ensure_ascii=False, indent=2))
        return 0 if same else 1
    text = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    if args.write:
        try:
            atomic_write(out, text)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"result": "FAIL", "error": "CODE_INDEX_WRITE_FAILED",
                              "detail": str(exc)}, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW",
                      "path": "EXECUTION/CODE_COGNITION.json", "counts": index["counts"]},
                     ensure_ascii=False, indent=2))
    return 0


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        (root / "src").mkdir()
        (root / "src/order.py").write_text(
            "import os\n\nclass Order:\n    pass\n\ndef capture(order):\n    return order\n", encoding="utf-8")
        (root / "src/app.ts").write_text(
            "import { x } from './x';\nexport function run() { return x; }\n", encoding="utf-8")
        (root / "tests").mkdir()
        (root / "tests/order.spec.ts").write_text("export const t = 1;\n", encoding="utf-8")
        (root / "node_modules").mkdir()
        (root / "node_modules/ignored.js").write_text("export const bad = 1;\n", encoding="utf-8")
        index = scan(root)
        paths = {f["path"] for f in index["files"]}
        assert "src/order.py" in paths and "src/app.ts" in paths and "tests/order.spec.ts" in paths
        assert not any("node_modules" in p for p in paths)
        py = next(f for f in index["files"] if f["path"] == "src/order.py")
        assert {s["name"] for s in py["symbols"]} == {"Order", "capture"}
        assert "os" in py["imports"]
        assert next(f for f in index["files"] if f["path"] == "tests/order.spec.ts")["is_test"]
        assert index["counts"]["files"] == 3
        assert scan(root)["digest"] == index["digest"]
    print("CODE_INDEX SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
