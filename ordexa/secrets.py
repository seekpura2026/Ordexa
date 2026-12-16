"""Secret-shaped text (P2c-2 §2.6): high-confidence patterns only. E20 (the export), the I02 (batches, amendment
lines, review quotes) and run-record redaction all use them. A value containing ``EXAMPLE`` never matches."""
import re

from ordexa.errors import OrdexaError

PATTERNS = (("PEM private key", r"-----BEGIN (?:[A-Z]+ )?PRIVATE KEY-----"),
            ("AWS access key", r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
            ("GitHub token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
            ("Slack token", r"\bxox[baprs]-[A-Za-z0-9-]{10,}"),
            ("Google API key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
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


def check(where, *texts):
    """I02 when a text the tool would record looks like a secret; the match is never printed."""
    for text in texts:
        found = find(text if isinstance(text, str) else repr(text))
        if found:
            raise OrdexaError("I02", where, "this looks like a secret ({}): write the words with it replaced by "
                              "{}".format(found[0][0], REDACTED))
