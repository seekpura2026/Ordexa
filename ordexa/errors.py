"""Findings and errors: every one carries a code, a location and a one-line message."""


class Finding:
    """One rule result. ``level`` is ``block`` or ``observe``."""

    def __init__(self, code, location, message, level="block", entry=None):
        self.code = code
        self.location = location
        self.message = message
        self.level = level
        self.entry = entry

    def key(self):
        """Stable sort key: code, then file, then numeric line."""
        path, _sep, line = self.location.rpartition(":")
        if not line.isdigit():
            path, line = self.location, "0"
        return (self.code, path, int(line), self.message)


class OrdexaError(Exception):
    """A command failed. Carries one or more findings; the CLI prints them with fix and help.

    ``hint``: commands that work now (D-15), printed as ``$ <command>`` lines in order.
    """

    def __init__(self, code, location, message, findings=None, hint=None):
        super().__init__(message)
        self.findings = findings or [Finding(code, location, message)]
        self.hint = list(hint or [])
