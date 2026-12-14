"""``ordexa help <code|topic>``: rule pages from rules.json and topic pages from help/."""
from ordexa.errors import OrdexaError
from ordexa.project import TOOL_ROOT, rules

HELP_DIR = TOOL_ROOT / "help"


def topics():
    """Names of the topic pages."""
    return sorted(path.stem for path in HELP_DIR.glob("*.md"))


GROUPS = (("block", "Blocking rules"), ("observe", "Observations"), ("input", "Input and paths"),
          ("state", "State and runner"))


def index():
    """One screen: topics with their titles, then every code grouped by level."""
    lines = ["Usage: ordexa help <topic|code>", "", "Topics:"]
    for topic in topics():
        title = (HELP_DIR / (topic + ".md")).read_text(encoding="utf-8").splitlines()[0].lstrip("# ")
        lines.append("  {:<11} {}".format(topic, title))
    lines += ["", "Codes:"]
    for level, label in GROUPS:
        codes = sorted(code for code, rule in rules().items() if rule["level"] == level)
        lines.append("  {:<17} {}".format(label + ":", " ".join(codes)))
    lines += ["", "Start with: ordexa next"]
    return "\n".join(lines)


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
        return index()
    if name.upper() in rules():
        return render_rule(rules()[name.upper()])
    if name in topics():
        return (HELP_DIR / (name + ".md")).read_text(encoding="utf-8").rstrip()
    raise OrdexaError("I02", "help " + name, "no such topic or code; topics: " + ", ".join(topics()))
