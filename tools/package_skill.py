#!/usr/bin/env python3
"""Package the Ordexa Skill tree into a distributable zip (standard library only).

Usage: ``python3 tools/package_skill.py [--out <dir-or-zip>]``

The archive has one top-level folder ``ordexa-skill/`` holding everything needed to run and follow
the skill from any project: ``SKILL.md``, ``README.md``, ``bin/``, ``ordexa/``, ``ordexa_runtime/``,
``help/``, ``rules.json``, ``omissions.json``, ``docs/``, ``templates/pack/`` (complete-pack
templates), ``templates/adapters/`` (build/smoke/p95 JUnit adapter check template) and
``tools/check_pack.py`` (the complete-pack structural checker). It never includes
``tests/``, other ``tools/``, ``examples/``, ``.git``, caches, keys or private materials. The default
output is ``/tmp/ordexa-skill-<version>.zip`` (outside the repository); an existing output file is
replaced atomically. The collected list is checked before writing and the written archive is
re-opened and checked after writing.
"""
import argparse
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TOP = "ordexa-skill"
FIXED_DATE = (2026, 1, 1, 0, 0, 0)
TOP_FILES = ("SKILL.md", "README.md", "rules.json", "omissions.json")
TOP_DIRS = ("bin", "ordexa", "ordexa_runtime", "help", "docs", "templates")
SINGLE_FILES = ("tools/check_pack.py",)
REQUIRED = (
    "SKILL.md", "README.md", "bin/ordexa", "bin/ordexa-verifier", "bin/ordexa-verifier-linux",
    "rules.json", "omissions.json", "help/start.md", "help/pack.md", "help/verifier.md",
    "ordexa/__init__.py", "ordexa/cli.py", "ordexa/verifier/__init__.py", "ordexa/util/paths.py",
    "ordexa_runtime/ordexa_pytest_plugin.py", "docs/PLAN.md", "docs/design/P2d-alt.md",
    "docs/design/P3-importers.md", "tools/check_pack.py",
    "templates/pack/README.md", "templates/pack/VERIFY.md", "templates/pack/docs/README.md",
    "templates/pack/docs/UI-UX规格.md", "templates/pack/docs/架构与工程合同.md",
    "templates/pack/docs/独立审计报告.md", "templates/pack/docs/整改与复验报告.md",
    "templates/pack/e2e/README.md", "templates/pack/e2e/test_core_journey.py",
    "templates/pack/evidence/README.md",
    "templates/adapters/README.md", "templates/adapters/junit_check.py",
)
FORBIDDEN_PARTS = ("tests", "tools", "examples", ".git", ".pytest_cache", "__pycache__", ".work")
FORBIDDEN_SUFFIXES = (".pyc", ".pyo", ".pem", ".key", ".p12")
FORBIDDEN_NAMES = (".DS_Store", ".env", "id_ed25519", "id_rsa")


class PackagingError(Exception):
    """The skill tree cannot be packaged as-is or the output cannot be written."""


def version(root=ROOT):
    """Package version read from ``ordexa/__init__.py`` without importing the package."""
    path = Path(root) / "ordexa" / "__init__.py"
    for line in path.read_text("utf-8").splitlines():
        if line.startswith("VERSION"):
            return line.split("=", 1)[1].strip().strip("\"'")
    raise PackagingError("no VERSION in " + str(path))


def _skipped(path):
    return path.name == ".DS_Store" or path.suffix in (".pyc", ".pyo") or "__pycache__" in path.parts


def collect(root=ROOT):
    """Sorted repo-relative paths to package; skips caches and bytecode only."""
    root = Path(root)
    files = []
    for rel in TOP_FILES:
        path = root / rel
        if path.is_symlink() or not path.is_file():
            raise PackagingError("missing or not a regular file: " + rel)
        files.append(rel)
    for top in TOP_DIRS:
        base = root / top
        if base.is_symlink() or not base.is_dir():
            raise PackagingError("missing directory: " + top)
        for path in sorted(base.rglob("*")):
            if path.is_symlink():
                raise PackagingError("symlink in skill tree: " + path.relative_to(root).as_posix())
            if path.is_dir() or _skipped(path):
                continue
            if not path.is_file():
                raise PackagingError("not a regular file: " + path.relative_to(root).as_posix())
            files.append(path.relative_to(root).as_posix())
    for rel in SINGLE_FILES:
        path = root / rel
        if path.is_symlink() or not path.is_file():
            raise PackagingError("missing or not a regular file: " + rel)
        files.append(rel)
    return sorted(set(files))


def validate(files, root=ROOT):
    """Return a list of problems with the collected path list (empty when packageable)."""
    root = Path(root)
    problems = []
    present = set(files)
    for rel in REQUIRED:
        if rel not in present:
            problems.append("missing required file: " + rel)
    allowed_top = set(TOP_FILES) | set(TOP_DIRS) | {"tools"}
    for rel in files:
        parts = rel.split("/")
        if rel.startswith("/") or ".." in parts or "\\" in rel:
            problems.append("unsafe path: " + rel)
        if parts[0] not in allowed_top:
            problems.append("unexpected top-level entry: " + rel)
        if parts[0] == "tools" and rel not in SINGLE_FILES:
            problems.append("forbidden path: " + rel + " (tools)")
        for bad in FORBIDDEN_PARTS:
            if bad in parts and not (bad == "tools" and rel in SINGLE_FILES):
                problems.append("forbidden path: " + rel + " (" + bad + ")")
        if rel.endswith(FORBIDDEN_SUFFIXES):
            problems.append("forbidden file type: " + rel)
        if parts[-1] in FORBIDDEN_NAMES:
            problems.append("forbidden file name: " + rel)
    for rel in ("rules.json", "omissions.json"):
        if rel in present:
            try:
                json.loads((root / rel).read_text("utf-8"))
            except ValueError as exc:
                problems.append("{} is not valid JSON: {}".format(rel, exc))
    return problems


def resolve_out(out, version_text):
    """Output zip path: a directory receives ``ordexa-skill-<version>.zip``; empty means /tmp."""
    if not out:
        return Path(tempfile.gettempdir()) / "ordexa-skill-{}.zip".format(version_text)
    given = Path(out).expanduser()
    if given.suffix.lower() != ".zip" or given.is_dir():
        return given / "ordexa-skill-{}.zip".format(version_text)
    return given


def _verify_zip(path, rels):
    expected = {TOP + "/" + rel for rel in rels}
    with zipfile.ZipFile(str(path)) as archive:
        names = set(archive.namelist())
        if names != expected:
            raise PackagingError("archive entries do not match the expected list")
        bad = archive.testzip()
        if bad is not None:
            raise PackagingError("corrupt archive entry: " + bad)


def build(out=None, root=ROOT):
    """Validate the tree, write the zip atomically and return path/files/size/replaced."""
    root = Path(root)
    rels = collect(root)
    problems = validate(rels, root)
    if problems:
        raise PackagingError("; ".join(problems))
    target = resolve_out(out, version(root))
    if target.exists() and target.is_dir():
        raise PackagingError("output is a directory: " + str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    replaced = target.exists()
    fd, temp_name = tempfile.mkstemp(prefix=".ordexa-skill-", suffix=".tmp", dir=str(target.parent))
    os.close(fd)
    try:
        with zipfile.ZipFile(temp_name, "w", zipfile.ZIP_DEFLATED) as archive:
            for rel in rels:
                info = zipfile.ZipInfo(TOP + "/" + rel, date_time=FIXED_DATE)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = ((0o755 if rel.startswith("bin/") else 0o644) & 0xFFFF) << 16
                archive.writestr(info, (root / rel).read_bytes())
        _verify_zip(temp_name, rels)
        os.chmod(temp_name, 0o644)
        os.replace(temp_name, target)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise
    return {"path": target, "files": rels, "size": target.stat().st_size, "replaced": replaced}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Package the Ordexa Skill tree into a distributable zip.")
    parser.add_argument("--out", help="output directory (writes ordexa-skill-<version>.zip there) or .zip path "
                                      "(default: <tmp>/ordexa-skill-<version>.zip); replaces an existing file")
    args = parser.parse_args(argv)
    try:
        result = build(args.out)
    except (PackagingError, OSError) as exc:
        print("package_skill: " + str(exc), file=sys.stderr)
        return 1
    print("skill package: {}".format(result["path"]))
    print("files: {} ({})".format(len(result["files"]), "replaced existing output" if result["replaced"] else "new"))
    print("size: {} bytes".format(result["size"]))
    print("validated: required files present; tests/other tools/examples/.git/caches excluded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
