"""Contained, symlink-safe paths for every file Ordexa reads or writes.

Adapted from engineering-delivery v6.3.5 (commit e842420),
``templates/package/checks/path_safety.py``. Changes: Ordexa error codes,
a containment check for reads, project-root discovery, and display paths.

A project can be cloned from a hostile repository. Following a symlink while
writing would overwrite a file outside the project, so every path goes through
``contained``: it must stay under the project root and no existing component
from the root down to the target may be a symlink.
"""
import os
import tempfile
from pathlib import Path

from ordexa.errors import OrdexaError

CONFIG = Path(".ordexa") / "config.json"


def _reject(target, why):
    raise OrdexaError("P01", str(target), "path rejected: " + why)


def _rebase(target, root, raw_root):
    """Spell ``target`` relative to the resolved root, or None if it is outside.

    The root may be reached through a symlinked ancestor (macOS /var -> /private/var).
    A target spelled through either spelling of the root is rebased lexically, so the
    per-component symlink walk below still sees every component inside the project.
    """
    for base in (root, raw_root):
        try:
            return root / target.relative_to(base)
        except ValueError:
            pass
    for ancestor in target.parents:
        try:
            if ancestor.resolve() == root:
                return root / target.relative_to(ancestor)
        except OSError:
            continue
    return None


def contained(root, target):
    """Return the absolute target path, or raise P01 for an escape or a symlink.

    Missing components are allowed (the caller may create them inside the verified parent).
    """
    raw_root = Path(os.path.abspath(str(root)))
    root = raw_root.resolve()
    target = Path(target)
    if not target.is_absolute():
        target = root / target
    target = Path(os.path.normpath(str(target)))
    rebased = _rebase(target, root, raw_root)
    if rebased is None:
        _reject(target, "outside the project")
    try:
        rel = rebased.relative_to(root)
    except ValueError:
        _reject(target, "outside the project")
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            _reject(current, "symlinks are not followed")
    return rebased


def display(root, target):
    """Project-relative path with forward slashes, for messages and records."""
    path = contained(root, target)
    return path.relative_to(Path(os.path.abspath(str(root))).resolve()).as_posix()


def read_text(root, target):
    """Read a UTF-8 file inside the project."""
    path = contained(root, target)
    with open(str(path), "r", encoding="utf-8", newline="") as handle:
        return handle.read()


def read_bytes(root, target):
    """Read a binary file inside the project."""
    path = contained(root, target)
    with open(str(path), "rb") as handle:
        return handle.read()


def write_text(root, target, text):
    """Atomically write a UTF-8 file inside the project (temp file + replace)."""
    path = contained(root, target)
    path.parent.mkdir(parents=True, exist_ok=True)
    contained(root, path)
    fd, temporary = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return path


def remove(root, target):
    """Delete a file inside the project if it exists."""
    path = contained(root, target)
    if path.is_file():
        path.unlink()


def find_root(start):
    """Walk up from ``start`` to the directory that holds ``.ordexa/config.json``."""
    current = Path(os.path.abspath(str(start)))
    for candidate in [current] + list(current.parents):
        if (candidate / CONFIG).is_file():
            return candidate
    return None
