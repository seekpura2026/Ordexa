"""``ordexa help <code|topic>``: rule pages from rules.json and topic pages from help/."""
from ordexa.errors import OrdexaError
from ordexa.project import TOOL_ROOT, rules

HELP_DIR = TOOL_ROOT / "help"


def topics():
    """Names of the topic pages."""
    return sorted(path.stem for path in HELP_DIR.glob("*.md"))


def render_rule(rule):
    """A rule page."""
    lines = ["{} ({}, {}, {}): {}".format(rule["id"], rule["level"], rule["phase"], rule.get("status", "active"),
                                         rule["title"]),
             "Checks: " + rule["check"], "Fix:    " + rule["fix"]]
    if rule.get("help"):
        lines += ["", rule["help"]]
    if rule.get("negative_example"):
        lines += ["", "Fails:  " + rule["negative_example"], "Passes: " + rule["positive_example"]]
    if rule.get("tests"):
        lines += ["Tests:  " + ", ".join(rule["tests"])]
    return "\n".join(lines)


def show(name):
    """Text for a code or topic; with no name, the index."""
    if not name:
        codes = sorted(rules())
        return "Topics: {}\nCodes:  {}\nUse: ordexa help <topic|code>".format(", ".join(topics()), ", ".join(codes))
    if name.upper() in rules():
        return render_rule(rules()[name.upper()])
    if name in topics():
        return (HELP_DIR / (name + ".md")).read_text(encoding="utf-8").rstrip()
    raise OrdexaError("I02", "help " + name, "no such topic or code; topics: " + ", ".join(topics()))
