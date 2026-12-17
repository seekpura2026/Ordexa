"""Secret-shaped text (P2c-2 §2.6): high-confidence patterns only. E20 (the export), the I02 (batches, amendment
lines, review quotes) and run-record redaction all use them. A value containing ``EXAMPLE`` never matches."""
import re

from ordexa.errors import OrdexaError

PATTERNS = (("PEM private key", r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
            ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
            ("PGP private key", r"-----BEGIN PGP PRIVATE KEY BLOCK-----"),
            ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
            ("GitHub fine-grained token", r"\bgithub_pat_[A-Za-z0-9_]{22,}"),
            ("Slack token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
            ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}(?![0-9A-Za-z_-])"),  # may end in '-' (P2c-2b item 8)
            ("Stripe live key", r"\b[sr]k_live_[0-9A-Za-z]{24,}\b"))
REDACTED = "<redacted>"


def find(text):
    """[(pattern name, match)] in a text."""
    return [(name, m.group(0)) for name, pattern in PATTERNS for m in re.finditer(pattern, text or "")
            if "EXAMPLE" not in m.group(0)]


def redact(text):
    for _name, match in find(text):
        text = text.replace(match, REDACTED)
    return text


def redact_all(value):
    """Every decoded string of a JSON-like value, keys included, redacted (P2c-2b item 2: not the JSON text, where
    an escape such as a tab hides a match)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {redact_all(k): redact_all(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact_all(v) for v in value]
    return value


def strings(value):
    """Every decoded string of a JSON-like value, keys included."""
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for k, v in value.items() for s in strings(k) + strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in strings(v)]
    return []


def check(where, *texts):
    """I02 when a text the tool would record looks like a secret; the match is never printed. A JSON-like value is
    checked through its decoded strings."""
    for text in [s for t in texts for s in strings(t)]:
        found = find(text)
        if found:
            raise OrdexaError("I02", where, "this looks like a secret ({}): write the words with it replaced by "
                              "{}".format(found[0][0], REDACTED))
