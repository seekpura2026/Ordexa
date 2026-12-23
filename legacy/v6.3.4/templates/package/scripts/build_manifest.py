#!/usr/bin/env python3
"""Compatibility wrapper. Canonical builder: checks/build_manifest.py.

The old scripts/ copy used a different exclusion set and included mutable
EXECUTION files, producing a different manifest from the auditor. Keep one
builder so MANIFEST.sha256 and audit_package.verify_manifest agree.
"""
from __future__ import annotations

import runpy
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.argv = [sys.argv[0], "--root", str(ROOT), *sys.argv[1:]]
runpy.run_path(str(ROOT / "checks/build_manifest.py"), run_name="__main__")
