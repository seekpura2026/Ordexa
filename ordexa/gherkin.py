"""Gherkin .feature importer (P3-final1, docs/design/P3-importers.md §13): one block per Scenario/Outline."""
import re

from ordexa import importers, intake, secrets
from ordexa.errors import OrdexaError

KEYWORDS = (
    ("outline", r"^Scenario Outline:\s*(.*)$"), ("outline", r"^Scenario Template:\s*(.*)$"),
    ("scenario", r"^Scenario:\s*(.*)$"), ("scenario", r"^Example:\s*(.*)$"),
    ("feature", r"^Feature:\s*(.*)$"), ("rule", r"^Rule:\s*(.*)$"),
    ("background", r"^Background:\s*(.*)$"), ("examples", r"^(?:Examples|Scenarios):\s*(.*)$"),
)
STEP = re.compile(r"^(Given|When|Then|And|But|\*)\s+(.+?)\s*$")


def _bad(rel, line, message):
    raise OrdexaError("I02", rel, "invalid Gherkin at line {}: {}".format(line, message))


def _tags(rel, line, text):
    tags = []
    for token in text.split():
        if not token.startswith("@") or len(token) < 2:
            _bad(rel, line, "malformed tag line; tags start with '@' and are space-separated")
        tags.append(token)
    return tags


def _ident(title, tags):
    for text in [title] + [tag[1:] for tag in tags]:
        found, _col = importers._leading_ident(text)
        if not found:
            match = re.match(r"^([A-Z]{1,5}-?\d+(?:\.\d+)*)(?=\s|$)", secrets.redact(text))
            found = match.group(1) if match and not intake.LOOKALIKE.match(match.group(1)) else None
        if found:
            return secrets.redact(found)
    return None


def _heading(feature, used):
    name = " ".join(secrets.redact(feature["title"]).split()) or "feature"
    used[name] = used.get(name, 0) + 1
    title = name if used[name] == 1 else "{} ({})".format(name, used[name])
    return {"heading": intake.hash8("testspec\n" + title), "trail": [title], "title": title,
            "line": feature["line"], "level": 1}


def _block(head, scenario, lines):
    start, end = scenario["line"], scenario["end"]
    raw = secrets.redact("\n".join(lines[start - 1:end]))
    fields = [["title", importers._escape(secrets.redact(scenario["title"]))]]
    if scenario["tags"]:
        fields.append(["tags", importers._escape(secrets.redact(" ".join(scenario["tags"])))])
    if scenario["rule"]:
        fields.append(["rule", importers._escape(secrets.redact(scenario["rule"]))])
    if scenario["steps"]:
        fields.append(["steps", importers._escape(secrets.redact(" | ".join(scenario["steps"])))])
    block = {"heading": head["heading"], "trail": head["trail"], "title": head["title"], "line": start,
             "end": end, "kind": "paragraph", "text": raw, "fields": fields}
    if scenario["ident"]:
        block["ident"], block["ident_kind"] = secrets.redact(scenario["ident"]), "scenario"
    return block


def parse(rel, text, alias):
    """Parse Gherkin into (headings, blocks); malformed input raises I02 with the physical line."""
    body = text[1:] if text.startswith("\ufeff") else text
    lines = body.splitlines()
    if not body.strip():
        raise OrdexaError("I02", rel, "Gherkin source is empty; add a Feature with at least one Scenario")
    features, feature, scenario, rule = [], None, None, None
    in_bg, in_examples, step_seen = False, False, False
    pending, tag_line = [], 0

    def take_tags():
        nonlocal pending, tag_line
        got, start = pending, tag_line
        pending, tag_line = [], 0
        return got, start

    def finish():
        nonlocal scenario, in_examples
        if scenario is None:
            return
        if scenario["outline"] and not scenario["examples"]:
            _bad(rel, scenario["scenario_line"], "Scenario Outline '{}' has no Examples block; add Examples with "
                 "a table".format(secrets.redact(scenario["title"])[:40]))
        if scenario["outline"] and scenario["rows"] < 2:
            _bad(rel, scenario["examples_line"] or scenario["scenario_line"],
                 "Examples block needs a header row and at least one data row")
        scenario, in_examples = None, False

    i = 0
    while i < len(lines):
        raw, no = lines[i], i + 1
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue
        if stripped.startswith("@"):
            if not pending:
                tag_line = no
            pending += _tags(rel, no, stripped)
            i += 1
            continue
        kind, title = None, ""
        for name, pattern in KEYWORDS:
            match = re.match(pattern, stripped)
            if match:
                kind, title = name, match.group(1).strip()
                break
        if kind == "feature":
            finish()
            if not title:
                _bad(rel, no, "Feature needs a name")
            tags, _start = take_tags()
            feature = {"title": title, "line": no, "tags": tags, "scenarios": []}
            features.append(feature)
            rule, in_bg, step_seen = None, False, False
            i += 1
            continue
        if kind == "rule":
            if feature is None:
                _bad(rel, no, "Rule before Feature; put it after Feature:")
            finish()
            take_tags()
            if not title:
                _bad(rel, no, "Rule needs a name")
            rule, in_bg, step_seen = title, False, False
            i += 1
            continue
        if kind == "background":
            if feature is None:
                _bad(rel, no, "Background before Feature; put it after Feature:")
            finish()
            take_tags()
            in_bg, step_seen = True, False
            i += 1
            continue
        if kind in ("scenario", "outline"):
            if feature is None:
                _bad(rel, no, "Scenario before Feature; put it after Feature:")
            finish()
            tags, start = take_tags()
            if not title:
                _bad(rel, no, "Scenario needs a name")
            scenario = {"title": title, "line": start if tags else no, "scenario_line": no, "tags": tags,
                        "outline": kind == "outline", "rule": rule, "steps": [], "end": no, "examples": 0,
                        "examples_line": 0, "rows": 0, "width": None, "ident": _ident(title, tags)}
            feature["scenarios"].append(scenario)
            in_bg, in_examples, step_seen = False, False, False
            i += 1
            continue
        if kind == "examples":
            if scenario is None or in_bg:
                _bad(rel, no, "Examples outside a Scenario Outline")
            if not scenario["outline"]:
                _bad(rel, no, "Examples is only valid inside a Scenario Outline")
            if scenario["examples"]:
                _bad(rel, no, "duplicate Examples block for Scenario Outline '{}'".format(
                    secrets.redact(scenario["title"])[:40]))
            take_tags()
            scenario["examples"], scenario["examples_line"] = 1, no
            scenario["rows"], scenario["width"], scenario["end"] = 0, None, no
            in_examples = True
            i += 1
            continue
        if pending:
            _bad(rel, tag_line, "tag line must precede Feature, Rule, Scenario or Examples")
        step = STEP.match(stripped)
        if step:
            if feature is None:
                _bad(rel, no, "step before Feature; steps belong inside Scenario or Background")
            if in_examples:
                _bad(rel, no, "step after Examples; put all steps before Examples")
            if in_bg:
                step_seen = True
            elif scenario is None:
                _bad(rel, no, "step before Scenario; steps belong inside Scenario or Background")
            else:
                scenario["steps"].append(stripped)
                scenario["end"], step_seen = no, True
            i += 1
            continue
        if stripped.startswith('"""') or stripped.startswith("```"):
            if in_examples:
                _bad(rel, no, "docstring inside Examples is not allowed")
            if scenario is None and not in_bg:
                _bad(rel, no, "docstring before Scenario; put it after a step")
            if not step_seen:
                _bad(rel, no, "docstring must follow a step")
            delim = '"""' if stripped.startswith('"""') else "```"
            j = i + 1
            while j < len(lines) and lines[j].strip() != delim:
                j += 1
            if j >= len(lines):
                _bad(rel, no, "unclosed docstring; close it with {}".format(delim))
            if scenario is not None:
                scenario["end"] = j + 1
            i = j + 1
            continue
        if stripped.startswith("|"):
            if not stripped.endswith("|") or len(stripped) < 2:
                _bad(rel, no, "malformed table row; wrap cells in | ... |")
            cells = [cell.strip() for cell in stripped[1:-1].split("|")]
            if in_examples:
                if scenario["width"] is None:
                    scenario["width"], scenario["rows"] = len(cells), 1
                else:
                    if len(cells) != scenario["width"]:
                        _bad(rel, no, "Examples table row has {} cells; expected {}".format(
                            len(cells), scenario["width"]))
                    scenario["rows"] += 1
                scenario["end"] = no
                i += 1
                continue
            if scenario is None and not in_bg:
                _bad(rel, no, "table before Scenario; put it after a step")
            if not step_seen:
                _bad(rel, no, "table must follow a step")
            if scenario is not None:
                scenario["end"] = no
            i += 1
            continue
        if in_examples:
            _bad(rel, no, "expected an Examples table row '| ... |'")
        if scenario is not None:
            _bad(rel, no, "unexpected line in Scenario: '{}'".format(secrets.redact(stripped)[:40]))
        if in_bg:
            _bad(rel, no, "unexpected line in Background: '{}'".format(secrets.redact(stripped)[:40]))
        if feature is not None:
            i += 1
            continue  # free-form Feature/Rule description line
        _bad(rel, no, "expected Feature: before '{}'".format(secrets.redact(stripped)[:40]))
    finish()
    if pending:
        _bad(rel, tag_line, "tag line is not followed by Feature, Rule, Scenario or Examples")
    if not features:
        _bad(rel, 1, "no Feature found; add a Feature with at least one Scenario")
    if not any(item["scenarios"] for item in features):
        _bad(rel, 1, "no Scenario found; add at least one Scenario under a Feature")
    used, headings, blocks = {}, [], []
    for item in features:
        if not item["scenarios"]:
            continue
        head = _heading(item, used)
        headings.append(head)
        for sc in item["scenarios"]:
            blocks.append(_block(head, sc, lines))
    return headings, intake.assign_ids(alias, blocks)
