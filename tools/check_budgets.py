#!/usr/bin/env python3
"""Enforce the P1a budgets (PLAN 9.1). Exit code 1 when any budget is exceeded.

Measures:
- core LOC: non-blank lines of ``ordexa/**/*.py``, ``ordexa_runtime/*.py``, ``bin/ordexa`` and
  ``bin/ordexa-verifier`` (tests and tools excluded); the P3 cap is 18,000 (docs/design/P3-importers.md §8,
  raised for the legacy .xls OLE2/CFB + BIFF8 parser after P3-tables/P3-final3) with the §9.1 tolerance:
  above 18,000 is only reported, above 18,200 fails.
- tokens: no tokenizer exists in the standard library, so tokens are approximated as
  ceil(ASCII characters / 3.5) + (non-ASCII characters x 1.0). English prose averages about
  four characters per token and CJK about one token per character, so this over-counts
  slightly, which is the safe side for a cap. SKILL.md <= 2,500; each help page <= 1,200.
- line length: <= 120 characters in every Python file and the launcher.
- command count: top-level commands registered in ``ordexa.cli.COMMANDS`` <= 15 (PLAN §9.1 final).
- block rules: entries in rules.json with level "block" <= 23 (the planned P2 total, E01-E23).
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMITS = {"core_loc": 18200, "report_loc": 18000, "skill_tokens": 2500, "help_tokens": 1200,
          "line": 120, "commands": 15, "block_rules": 23}


def tokens(text):
    """Approximate token count (see module docstring)."""
    ascii_chars = sum(1 for ch in text if ord(ch) < 128)
    return math.ceil(ascii_chars / 3.5) + (len(text) - ascii_chars)


def loc_status(total):
    """(report note, violation or None) for a core line count: above the cap only reported, above the tolerance
    fails."""
    cap, stop = LIMITS["report_loc"], LIMITS["core_loc"]
    if total > stop:
        return "  ABOVE THE TOLERANCE {}".format(stop), "core LOC {} > {}".format(total, stop)
    return ("  ABOVE THE CAP {} (reported only)".format(cap) if total > cap else ""), None


def code_files():
    """Core code files (counted for LOC)."""
    return (sorted(ROOT.joinpath("ordexa").rglob("*.py")) + sorted(ROOT.joinpath("ordexa_runtime").glob("*.py"))
            + [ROOT / "bin" / "ordexa", ROOT / "bin" / "ordexa-verifier"])


def measure():
    """Return (report lines, list of violations)."""
    lines, bad = [], []
    loc = {}
    for path in code_files():
        loc[path.relative_to(ROOT).as_posix()] = sum(1 for x in path.read_text("utf-8").splitlines() if x.strip())
    total = sum(loc.values())
    for name, count in sorted(loc.items()):
        lines.append("loc     {:5d}  {}".format(count, name))
    note, over = loc_status(total)
    lines.append("loc     {:5d}  total (P3 cap {}, fails above {}){}".format(
        total, LIMITS["report_loc"], LIMITS["core_loc"], note))
    bad += [over] if over else []
    skill = tokens((ROOT / "SKILL.md").read_text("utf-8"))
    lines.append("tokens  {:5d}  SKILL.md (cap {})".format(skill, LIMITS["skill_tokens"]))
    if skill > LIMITS["skill_tokens"]:
        bad.append("SKILL.md {} tokens".format(skill))
    for page in sorted((ROOT / "help").glob("*.md")):
        count = tokens(page.read_text("utf-8"))
        lines.append("tokens  {:5d}  help/{} (cap {})".format(count, page.name, LIMITS["help_tokens"]))
        if count > LIMITS["help_tokens"]:
            bad.append("help/{} {} tokens".format(page.name, count))
    py_files = code_files() + sorted(ROOT.joinpath("tools").glob("*.py")) + sorted(ROOT.joinpath("tests").glob("*.py"))
    for path in py_files:
        for number, text in enumerate(path.read_text("utf-8").splitlines(), 1):
            if len(text) > LIMITS["line"]:
                bad.append("{}:{} is {} characters".format(path.relative_to(ROOT).as_posix(), number, len(text)))
    sys.path.insert(0, str(ROOT))
    from ordexa.cli import COMMANDS

    lines.append("cmds    {:5d}  {} (cap {})".format(len(COMMANDS), " ".join(COMMANDS), LIMITS["commands"]))
    if len(COMMANDS) > LIMITS["commands"]:
        bad.append("{} commands".format(len(COMMANDS)))
    sys.path.insert(0, str(ROOT / "tools"))
    import build_omissions

    listed = json.loads((ROOT / "omissions.json").read_text("utf-8"))
    wrong = build_omissions.problems(listed) + ([] if listed == build_omissions.build() else [
        "omissions.json is stale"])
    lines.append("list    {:5d}  omissions.json {} ({})".format(len(listed["items"]), listed["version"],
                                                                 "; ".join(wrong) or "valid, current"))
    bad += ["omissions.json: " + x for x in wrong]
    rules = json.loads((ROOT / "rules.json").read_text("utf-8"))["rules"]
    blocks = [r["id"] for r in rules if r["level"] == "block"]
    active = [r["id"] for r in rules if r["level"] == "block" and r["status"] == "active"]
    lines.append("rules   {:5d}  block rules (cap {}); active: {}".format(
        len(blocks), LIMITS["block_rules"], " ".join(active)))
    if len(blocks) > LIMITS["block_rules"]:
        bad.append("{} block rules".format(len(blocks)))
    return lines, bad


def main():
    lines, bad = measure()
    print("\n".join(lines))
    for item in bad:
        print("OVER BUDGET: " + item)
    print("budgets: " + ("FAIL" if bad else "ok"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
