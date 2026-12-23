#!/usr/bin/env python3
"""Contained, symlink-safe writes for compiler outputs.

A package can be cloned from a hostile repository or edited by a task agent.
Following a symlink while writing a ledger would overwrite a file outside the
package (for example ~/.bashrc or ~/.claude/CLAUDE.md). Every writer that
materializes compiler output must reject a symlinked target and a parent that
resolves outside the package root.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path


def contained_target(root: Path, target: Path) -> Path:
    """Return the target path, or raise PATH_ESCAPE/PATH_SYMLINK.

    Existing path components from the package root down to the target are
    checked. A missing component is allowed (the caller may create it), but it
    must be created inside the already-verified parent.
    """
    root = Path(root).resolve()
    target = Path(target)
    if not target.is_absolute():
        target = root / target
    parent = target.parent
    try:
        parent.resolve().relative_to(root)
    except ValueError as exc:
        raise ValueError(f"PATH_ESCAPE: {target}") from exc
    # The root itself may be spelled through a symlink (macOS: /var is a link
    # to /private/var). Start below the outermost ancestor that is the root, so
    # links above it are ignored and every link inside the package is checked.
    current = next((p for p in reversed((parent, *parent.parents))
                    if p.resolve() == root), None)
    if current is None:
        raise ValueError(f"PATH_ESCAPE: {target}")
    for part in parent.relative_to(current).parts:
        current = current / part
        if current.is_symlink():
            raise ValueError(f"PATH_SYMLINK: {current}")
    if target.is_symlink():
        raise ValueError(f"PATH_SYMLINK: {target}")
    return target


def write_text(root: Path, target: Path, text: str, encoding: str = "utf-8") -> Path:
    target = contained_target(root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding=encoding) as handle:
            handle.write(text)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return target


def write_bytes(root: Path, target: Path, data: bytes) -> Path:
    target = contained_target(root, target)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.chmod(temporary, 0o644)
        os.replace(temporary, target)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)
    return target
