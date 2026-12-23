"""OpenAPI 3.x importer for YAML and JSON sources (P3-2, docs/design/P3-importers.md).

A standard-library YAML subset parser covers the OpenAPI block style (mappings, sequences, plain and quoted
scalars, single-line flow collections, |/> block scalars, comments, anchors/aliases, merge keys <<, core tags and
multiple --- documents). Explicit keys (?), - - nested sequences, directives, inline --- {...} and multi-line
plain/quoted/flow scalars stay unsupported (I02). Each operation (path x method) and each named component schema
becomes one block with fields and the rendering helpers of P3-1; operations anchor by operationId (or METHOD path)
and schemas by name (intake._anchor identity matching).
"""
import bisect
import copy
import json
import math
import re

from ordexa import importers, intake, secrets
from ordexa.errors import OrdexaError

OPENAPI = "openapi"
METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
SUPPORTED_METHODS = ", ".join(METHODS)
_BLOCK_HEAD = re.compile(r"^([|>])(?:([+-])([1-9])?|([1-9])([+-])?)?$")
_INT = re.compile(r"^[-+]?[0-9]+$")
_FLOAT = re.compile(r"^[-+]?(?:(?:[0-9]+\.[0-9]*|\.[0-9]+)(?:[eE][-+]?[0-9]+)?|[0-9]+[eE][-+]?[0-9]+)$")
_QUOTE = re.compile(r"[,;{}\[\]|]|^\s|\s$|\n")
_ESCAPES = {"0": "\0", "a": "\a", "b": "\b", "t": "\t", "n": "\n", "v": "\v", "f": "\f", "r": "\r",
            "e": "\x1b", " ": " ", '"': '"', "/": "/", "\\": "\\", "N": "\x85", "_": "\xa0",
            "L": "\u2028", "P": "\u2029"}


class NodeMap(dict):
    """A mapping that remembers its source line, end line and each key's line."""

    def __init__(self, line=1):
        super().__init__()
        self.line = line
        self.end = line
        self.key_lines = {}


class NodeList(list):
    """A sequence that remembers its source line and end line."""

    def __init__(self, line=1):
        super().__init__()
        self.line = line
        self.end = line


class _YamlFail(Exception):
    def __init__(self, line, message, unsupported=False):
        super().__init__(message)
        self.line = line
        self.message = message
        self.unsupported = unsupported


def _fixed_surrogates(value, no, fail):
    """Combine UTF-16 surrogate pairs and reject unpaired surrogates from double-quoted escapes."""
    try:
        value.encode("utf-8")
        return value
    except UnicodeEncodeError:
        try:
            fixed = value.encode("utf-16-le", "surrogatepass").decode("utf-16-le")
        except UnicodeDecodeError:
            fail(no, "unpaired Unicode surrogate in double-quoted string")
        return fixed


def _read_quoted(text, pos, no, fail):
    """(value, index after the closing quote) for a single- or double-quoted scalar on one line."""
    quote, i, out = text[pos], pos + 1, []
    if quote == "'":
        while i < len(text):
            if text[i] == "'":
                if i + 1 < len(text) and text[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                return "".join(out), i + 1
            out.append(text[i])
            i += 1
        fail(no, "unclosed single-quoted string; close the quote on the same line")
    while i < len(text):
        char = text[i]
        if char == '"':
            return _fixed_surrogates("".join(out), no, fail), i + 1
        if char == "\\":
            i += 1
            if i >= len(text):
                break
            escape = text[i]
            if escape in _ESCAPES:
                out.append(_ESCAPES[escape])
                i += 1
            elif escape in ("x", "u", "U"):
                width = {"x": 2, "u": 4, "U": 8}[escape]
                digits = text[i + 1:i + 1 + width]
                if len(digits) != width or not all(d in "0123456789abcdefABCDEF" for d in digits):
                    fail(no, "invalid \\{} escape in double-quoted string".format(escape))
                out.append(chr(int(digits, 16)))
                i += 1 + width
            else:
                fail(no, "unknown escape \\{} in double-quoted string".format(escape))
            continue
        out.append(char)
        i += 1
    fail(no, "unclosed double-quoted string; close the quote on the same line")


def _strip_comment(text):
    """The line without a trailing # comment; # inside quoted strings and plain a#b stay."""
    out, i, quote = [], 0, None
    while i < len(text):
        char = text[i]
        if quote:
            out.append(char)
            if quote == '"' and char == "\\" and i + 1 < len(text):
                out.append(text[i + 1])
                i += 2
                continue
            if char == quote:
                if quote == "'" and i + 1 < len(text) and text[i + 1] == "'":
                    out.append(text[i + 1])
                    i += 2
                    continue
                quote = None
            i += 1
            continue
        if char == "#" and (i == 0 or text[i - 1] in " \t"):
            break
        if char in "'\"" and (i == 0 or text[i - 1] in " \t:[{,-"):
            quote = char
        out.append(char)
        i += 1
    return "".join(out).rstrip()


def _plain_scalar(token, no, fail):
    if token in ("", "~", "null", "Null", "NULL"):
        return None
    if token in ("true", "True", "TRUE"):
        return True
    if token in ("false", "False", "FALSE"):
        return False
    if _INT.match(token):
        try:
            return int(token)
        except ValueError:
            pass
    if _FLOAT.match(token):
        value = float(token)
        if not math.isfinite(value):
            fail(no, "number '{}' is not finite".format(token[:20]))
        return value
    return token


class _Flow:
    """A single-line flow collection parser ([...] or {...}, nested), with anchors, aliases, tags and merge."""

    def __init__(self, text, no, owner):
        self.s, self.no, self.owner, self.fail, self.i = text, no, owner, owner.fail, 0

    def ws(self):
        while self.i < len(self.s) and self.s[self.i] in " \t":
            self.i += 1

    def finish(self, value, anchor, tag):
        if tag:
            value = self.owner._apply_tag(tag, value, self.no)
        if anchor is not None:
            value = self.owner._register_anchor(anchor, self.no, value)
        return value

    def prefix(self):
        anchor = tag = None
        while True:
            self.ws()
            if self.i >= len(self.s) or self.s[self.i] not in "&!":
                return anchor, tag
            mark, self.i = self.s[self.i], self.i + 1
            start = self.i
            while self.i < len(self.s) and self.s[self.i] not in " \t,[]{}":
                self.i += 1
            name = self.s[start:self.i]
            if not name:
                self.fail(self.no, "empty anchor or tag name in flow collection")
            if mark == "&":
                if anchor is not None:
                    self.fail(self.no, "repeated anchor on one value in flow collection")
                anchor = name
            else:
                if tag is not None:
                    self.fail(self.no, "repeated tag on one value in flow collection")
                tag = "!" + name
                self.owner._check_tag(tag, self.no)

    def value(self):
        self.ws()
        if self.i >= len(self.s):
            self.fail(self.no, "expected a value in flow collection")
        anchor, tag = self.prefix()
        self.ws()
        if self.i >= len(self.s):
            self.fail(self.no, "expected a value in flow collection")
        char = self.s[self.i]
        if char == "*":
            self.i += 1
            start = self.i
            while self.i < len(self.s) and self.s[self.i] not in " \t,[]{}":
                self.i += 1
            name = self.s[start:self.i]
            if not name:
                self.fail(self.no, "empty alias name in flow collection")
            return self.finish(self.owner._resolve_alias(name, self.no), anchor, tag)
        if char == "[":
            self.i += 1
            node = NodeList(self.no)
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == "]":
                self.i += 1
                return self.finish(node, anchor, tag)
            while True:
                node.append(self.value())
                self.ws()
                if self.i >= len(self.s):
                    self.fail(self.no, "unclosed flow sequence '['; keep flow collections on one line")
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.i < len(self.s) and self.s[self.i] == "]":
                        self.fail(self.no, "trailing comma in flow sequence")
                    if self.i >= len(self.s):
                        self.fail(self.no, "unclosed flow sequence '['; keep flow collections on one line")
                    continue
                if self.s[self.i] == "]":
                    self.i += 1
                    return self.finish(node, anchor, tag)
                self.fail(self.no, "expected ',' or ']' in flow sequence")
        if char == "{":
            self.i += 1
            node, merges = NodeMap(self.no), []
            self.ws()
            if self.i < len(self.s) and self.s[self.i] == "}":
                self.i += 1
                self.owner._apply_merges(node, merges)
                return self.finish(node, anchor, tag)
            while True:
                self.ws()
                key = self.key()
                self.ws()
                if self.i >= len(self.s) or self.s[self.i] != ":":
                    self.fail(self.no, "expected ':' after flow mapping key")
                self.i += 1
                value = self.value()
                if key == "<<":
                    if merges:
                        self.fail(self.no, "duplicate merge key '<<' in flow mapping")
                    merges.append((self.no, value))
                else:
                    if key in node:
                        self.fail(self.no, "duplicate key '{}' in flow mapping".format(secrets.redact(key)))
                    node[key] = value
                    node.key_lines[key] = self.no
                self.ws()
                if self.i >= len(self.s):
                    self.fail(self.no, "unclosed flow mapping '{'; keep flow collections on one line")
                if self.s[self.i] == ",":
                    self.i += 1
                    self.ws()
                    if self.i < len(self.s) and self.s[self.i] == "}":
                        self.fail(self.no, "trailing comma in flow mapping")
                    if self.i >= len(self.s):
                        self.fail(self.no, "unclosed flow mapping '{'; keep flow collections on one line")
                    continue
                if self.s[self.i] == "}":
                    self.i += 1
                    self.owner._apply_merges(node, merges)
                    return self.finish(node, anchor, tag)
                self.fail(self.no, "expected ',' or '}' in flow mapping")
        if char in "'\"":
            value, self.i = _read_quoted(self.s, self.i, self.no, self.fail)
            return self.finish(value, anchor, tag)
        if char in "&*!":
            self.fail(self.no, "malformed anchor, alias or tag in flow collection")
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in ",[]{}":
            self.i += 1
        token = self.s[start:self.i].strip()
        if not token:
            self.fail(self.no, "expected a value in flow collection")
        return self.finish(_plain_scalar(token, self.no, self.fail), anchor, tag)

    def key(self):
        self.ws()
        if self.i >= len(self.s):
            self.fail(self.no, "expected a mapping key in flow mapping")
        char = self.s[self.i]
        if char in "'\"":
            key, self.i = _read_quoted(self.s, self.i, self.no, self.fail)
            return key
        if char in "&*!":
            self.fail(self.no, "anchors, aliases and tags on flow mapping keys are not supported", True)
        start = self.i
        while self.i < len(self.s) and self.s[self.i] not in ":,[]{}":
            self.i += 1
        key = self.s[start:self.i].strip()
        if not key:
            self.fail(self.no, "empty mapping key in flow mapping")
        return key


def _flow(text, no, owner):
    parser = _Flow(text, no, owner)
    value = parser.value()
    parser.ws()
    if parser.i != len(parser.s):
        parser.fail(no, "unexpected text after flow collection: '{}'".format(parser.s[parser.i:parser.i + 20]))
    return value


class _Yaml:
    """Recursive-descent parser for the documented YAML subset; line numbers are physical 1-based."""

    TAGS = ("!!str", "!!int", "!!float", "!!bool", "!!null", "!!map", "!!seq")

    def __init__(self, text):
        self.raws = text.splitlines()
        self.n = len(self.raws)
        self.anchors = {}

    def fail(self, no, message, unsupported=False):
        raise _YamlFail(no, message, unsupported)

    def _lead(self, raw, no):
        i = 0
        while i < len(raw) and raw[i] in " \t":
            if raw[i] == "\t":
                self.fail(no, "tab character in indentation; use spaces")
            i += 1
        return i

    def _marker(self, raw):
        for mark in ("---", "..."):
            if raw.startswith(mark) and (len(raw) == 3 or raw[3] in " \t#"):
                rest = _strip_comment(raw[3:]).strip()
                if mark == "---":
                    return "inline" if rest else "---"
                return "extra" if rest else "..."
        return None

    def _at(self, i):
        """(raw index, line number, indent, comment-free text, marker) of the next content line at/after i."""
        while i < self.n:
            raw = self.raws[i]
            no = i + 1
            if not raw.strip():
                i += 1
                continue
            ind = self._lead(raw, no)
            rest = raw[ind:]
            if rest.startswith("#"):
                i += 1
                continue
            if ind == 0:
                mark = self._marker(raw)
                if mark:
                    return i, no, 0, "", mark
            text = _strip_comment(rest).strip()
            if not text:
                i += 1
                continue
            return i, no, ind, text, None
        return self.n, None, None, None, None

    def _check_tag(self, tag, no):
        if tag not in self.TAGS:
            self.fail(no, "unknown YAML tag '{}'; supported tags: {}".format(tag[:24], ", ".join(self.TAGS)), True)

    def _register_anchor(self, name, no, value):
        if name in self.anchors:
            self.fail(no, "duplicate anchor '&{}' (first at line {})".format(name, self.anchors[name][1]))
        self.anchors[name] = (value, no)
        return value

    def _resolve_alias(self, name, no):
        if name not in self.anchors:
            self.fail(no, "unknown alias '*{}'; define it with '&{}' before use in the same document".format(
                name, name))
        return copy.deepcopy(self.anchors[name][0])

    def _apply_tag(self, tag, value, no):
        if tag == "!!str":
            if isinstance(value, (dict, list)):
                self.fail(no, "tag !!str expects a scalar, found {}".format(_kind(value)))
            if value is None:
                return "null"
            if value is True:
                return "true"
            if value is False:
                return "false"
            return value if isinstance(value, str) else str(value)
        if tag == "!!int":
            if isinstance(value, bool) or isinstance(value, (dict, list)):
                self.fail(no, "tag !!int expects an integer, found {}".format(_kind(value)))
            if isinstance(value, int):
                return value
            if isinstance(value, str) and _INT.match(value):
                try:
                    return int(value)
                except ValueError:
                    pass
            self.fail(no, "tag !!int expects an integer, found {}".format(_kind(value)))
        if tag == "!!float":
            if isinstance(value, bool) or isinstance(value, (dict, list)):
                self.fail(no, "tag !!float expects a number, found {}".format(_kind(value)))
            if isinstance(value, (int, float)):
                out = float(value)
            elif isinstance(value, str) and (_INT.match(value) or _FLOAT.match(value)):
                out = float(value)
            else:
                self.fail(no, "tag !!float expects a number, found {}".format(_kind(value)))
            if not math.isfinite(out):
                self.fail(no, "tag !!float value is not finite")
            return out
        if tag == "!!bool":
            if isinstance(value, bool):
                return value
            if isinstance(value, str) and value in ("true", "True", "TRUE"):
                return True
            if isinstance(value, str) and value in ("false", "False", "FALSE"):
                return False
            self.fail(no, "tag !!bool expects true or false, found {}".format(_kind(value)))
        if tag == "!!null":
            if value is None:
                return None
            if isinstance(value, str) and value in ("", "~", "null", "Null", "NULL"):
                return None
            self.fail(no, "tag !!null expects null or ~, found {}".format(_kind(value)))
        if tag == "!!map":
            if isinstance(value, dict):
                return value
            self.fail(no, "tag !!map expects a mapping, found {}".format(_kind(value)))
        if tag == "!!seq":
            if isinstance(value, list):
                return value
            self.fail(no, "tag !!seq expects a sequence, found {}".format(_kind(value)))
        return value

    def _prefix(self, text, no):
        anchor = tag = None
        text = text.strip()
        while text and text[0] in "&!":
            match = re.match(r"([&!])([^\s,\[\]{}]+)(?:[ \t]+(.*))?$", text)
            if not match:
                self.fail(no, "malformed anchor or tag prefix in '{}'".format(text[:20]))
            mark, name, rest = match.group(1), match.group(2), match.group(3) or ""
            if mark == "&":
                if anchor is not None:
                    self.fail(no, "repeated anchor on one value")
                anchor = name
            else:
                if tag is not None:
                    self.fail(no, "repeated tag on one value")
                tag = "!" + name
                self._check_tag(tag, no)
            text = rest.strip()
        return anchor, tag, text

    def _finish(self, value, anchor, tag, no):
        if tag:
            value = self._apply_tag(tag, value, no)
        if anchor is not None:
            value = self._register_anchor(anchor, no, value)
        return value

    def _apply_merges(self, node, merges):
        if not merges:
            return node
        added = set()
        for line, value in merges:
            if isinstance(value, dict):
                sources = [value]
            elif isinstance(value, list):
                sources = value
            else:
                self.fail(line, "merge key '<<' expects a mapping or a sequence of mappings, found {}".format(
                    _kind(value)))
            for src in sources:
                if not isinstance(src, dict):
                    self.fail(line, "merge key '<<' sequence items must be mappings, found {}".format(_kind(src)))
                key_lines = getattr(src, "key_lines", {})
                for key, item in src.items():
                    if key in node or key in added:
                        continue
                    added.add(key)
                    node[key] = copy.deepcopy(item)
                    node.key_lines[key] = key_lines.get(key, line)
        return node

    def _split_mapping(self, text, no):
        if not text or text[0] in "[{|>":
            return None
        if text[0] in "'\"":
            key, pos = _read_quoted(text, 0, no, self.fail)
            j = pos
            while j < len(text) and text[j] in " \t":
                j += 1
            if j < len(text) and text[j] == ":" and (j + 1 == len(text) or text[j + 1] in " \t"):
                return key, text[j + 1:].strip()
            return None
        for k, char in enumerate(text):
            if char == ":" and (k + 1 == len(text) or text[k + 1] in " \t"):
                key = text[:k].strip()
                if not key:
                    self.fail(no, "empty mapping key")
                return key, text[k + 1:].strip()
        return None

    def _inline_tail(self, rest, no, parent_indent, next_idx):
        if rest.startswith("*"):
            if not re.match(r"^\*[^\s,\[\]{}]+$", rest):
                self.fail(no, "invalid alias; write '*name' with nothing after it")
            return self._resolve_alias(rest[1:], no), no, next_idx
        if rest[0] in "'\"":
            value, pos = _read_quoted(rest, 0, no, self.fail)
            tail = rest[pos:].strip()
            if tail:
                self.fail(no, "unexpected text after quoted string: '{}'".format(tail[:20]))
            return value, no, next_idx
        if rest[0] in "[{":
            return _flow(rest, no, self), no, next_idx
        if rest[0] in "|>":
            return self._block_scalar(rest, no, parent_indent, next_idx)
        if rest.startswith("? "):
            self.fail(no, "explicit mapping keys ('? ...') are not supported", True)
        if ": " in rest:
            self.fail(no, "unquoted value contains ': '; quote the value or use a |/> block scalar")
        return _plain_scalar(rest, no, self.fail), no, next_idx

    def _inline_value(self, rest, no, parent_indent, next_idx):
        anchor, tag, rest = self._prefix(rest, no)
        if rest == "":
            value, end_line, idx = None, no, next_idx
        else:
            value, end_line, idx = self._inline_tail(rest, no, parent_indent, next_idx)
        return self._finish(value, anchor, tag, no), end_line, idx

    def _map_value(self, rest, no, indent, next_idx):
        anchor, tag, rest = self._prefix(rest, no)
        if rest == "":
            j2, _no2, ind2, text2, mark2 = self._at(next_idx)
            if j2 != self.n and not mark2 and ind2 > indent:
                value, end_line, after = self._parse_node(j2, ind2)
            elif j2 != self.n and not mark2 and ind2 == indent and (
                    text2 == "-" or text2.startswith("- ")):
                value, after = self._parse_seq(j2, indent)
                end_line = value.end
            else:
                value, end_line, after = None, no, next_idx
        else:
            value, end_line, after = self._inline_tail(rest, no, indent, next_idx)
        return self._finish(value, anchor, tag, no), end_line, after

    def _entry(self, node, key, rest, no, indent, next_idx, merges):
        if key == "<<":
            if merges:
                self.fail(no, "duplicate merge key '<<' (first at line {})".format(merges[0][0]))
            value, end_line, after = self._map_value(rest, no, indent, next_idx)
            merges.append((no, value))
            return after, end_line
        if key in node:
            self.fail(no, "duplicate key '{}' (first at line {})".format(
                secrets.redact(key), node.key_lines[key]))
        node.key_lines[key] = no
        value, end_line, after = self._map_value(rest, no, indent, next_idx)
        node[key] = value
        return after, end_line

    def _block_scalar(self, header, no, parent_indent, next_idx):
        match = _BLOCK_HEAD.match(header)
        if not match:
            self.fail(no, "invalid block scalar header '{}'; use | or > with optional -/+ or an indent digit"
                      .format(header[:20]))
        style = match.group(1)
        chomp = match.group(2) or match.group(5) or ""
        digit = match.group(3) or match.group(4)
        lines, content_indent, idx, last = [], None, next_idx, no
        while idx < self.n:
            raw = self.raws[idx]
            lno = idx + 1
            if not raw.strip():
                lines.append("")
                idx += 1
                continue
            spaces = 0
            while spaces < len(raw) and raw[spaces] == " ":
                spaces += 1
            if spaces < len(raw) and raw[spaces] == "\t":
                if content_indent is None or spaces < content_indent:
                    self.fail(lno, "tab character in block scalar indentation; use spaces")
            if spaces <= parent_indent:
                break
            if content_indent is None:
                if digit is not None:
                    content_indent = parent_indent + int(digit)
                    if spaces < content_indent:
                        self.fail(lno, "block scalar line is indented less than its explicit indentation")
                else:
                    content_indent = spaces
            elif spaces < content_indent:
                self.fail(lno, "block scalar line is indented less than the preceding lines")
            lines.append(raw[content_indent:] if len(raw) > content_indent else "")
            last = lno
            idx += 1
        trailing = 0
        while lines and not lines[-1].strip():
            lines.pop()
            trailing += 1
        empty = not lines
        body = "\n".join(lines) if style == "|" else self._fold(lines)
        if chomp == "-":
            value = body
        elif chomp == "+":
            value = ("\n" * trailing) if empty else body + "\n" * (trailing + 1)
        else:
            value = "" if empty else body + "\n"
        return value, (no if empty else last), idx

    def _fold(self, lines):
        out, prev_more, i = [], False, 0
        while i < len(lines):
            line = lines[i]
            if not line.strip():
                count = 0
                while i < len(lines) and not lines[i].strip():
                    count += 1
                    i += 1
                out.append("\n" * count)
                prev_more = False
                continue
            more = line.startswith((" ", "\t"))
            if out and not out[-1].endswith("\n"):
                out.append("\n" if more or prev_more else " ")
            out.append(line)
            prev_more = more
            i += 1
        return "".join(out)

    def _parse_map_entries(self, node, indent, i, merges=None):
        if merges is None:
            merges = []
        while True:
            j, no, ind, text, mark = self._at(i)
            if j == self.n or mark:
                break
            if ind < indent:
                break
            if ind > indent:
                self.fail(no, "unexpected indentation (a mapping here continues at column {})".format(indent + 1))
            if text == "-" or text.startswith("- "):
                self.fail(no, "unexpected sequence item in a mapping; check indentation")
            if text.startswith("? "):
                self.fail(no, "explicit mapping keys ('? ...') are not supported", True)
            split = self._split_mapping(text, no)
            if split is None:
                self.fail(no, "expected 'key: value' in mapping, found '{}'".format(text[:30]))
            key, rest = split
            i, end_line = self._entry(node, key, rest, no, indent, j + 1, merges)
            node.end = max(node.end, end_line)
        self._apply_merges(node, merges)
        return node, j

    def _parse_seq(self, i, indent):
        j, no, ind, text, mark = self._at(i)
        if j == self.n or mark or ind != indent or not (text == "-" or text.startswith("- ")):
            self.fail(no or 1, "expected a sequence item '-' at indentation {}".format(indent))
        node = NodeList(no)
        while True:
            j, no, ind, text, mark = self._at(i)
            if j == self.n or mark:
                return node, j
            if ind < indent:
                return node, j
            if ind > indent:
                self.fail(no, "unexpected indentation in sequence; a sequence item '-' starts at column {}"
                          .format(indent + 1))
            if not (text == "-" or text.startswith("- ")):
                return node, j
            raw = self.raws[j]
            after_dash = raw[indent + 1:]
            stripped = _strip_comment(after_dash)
            if not stripped.strip():
                j2, _no2, ind2, _text2, mark2 = self._at(j + 1)
                if j2 != self.n and not mark2 and ind2 > indent:
                    value, end_line, i = self._parse_node(j2, ind2)
                else:
                    value, end_line, i = None, no, j + 1
            else:
                gap = len(after_dash) - len(after_dash.lstrip(" "))
                rest = stripped.strip()
                key_indent = indent + 1 + gap
                if rest == "-" or rest.startswith("- "):
                    self.fail(no, "nested sequence on the same line ('- -') is not supported; indent it on the "
                              "next line", True)
                anchor, tag, rest2 = self._prefix(rest, no)
                if rest2 == "":
                    j2, _no2, ind2, _text2, mark2 = self._at(j + 1)
                    if j2 != self.n and not mark2 and ind2 > indent:
                        value, end_line, i = self._parse_node(j2, ind2)
                    else:
                        value, end_line, i = None, no, j + 1
                    value = self._finish(value, anchor, tag, no)
                elif rest2[0] in "|>":
                    value, end_line, i = self._block_scalar(rest2, no, indent, j + 1)
                    value = self._finish(value, anchor, tag, no)
                else:
                    split = None if rest2[0] in "[{" else self._split_mapping(rest2, no)
                    if split is None:
                        value, end_line, i = self._inline_tail(rest2, no, indent, j + 1)
                        value = self._finish(value, anchor, tag, no)
                    else:
                        key, rest_val = split
                        mnode, merges = NodeMap(no), []
                        after, mend = self._entry(mnode, key, rest_val, no, key_indent, j + 1, merges)
                        mnode.end = max(mnode.end, mend)
                        mnode, i = self._parse_map_entries(mnode, key_indent, after, merges)
                        value, end_line = self._finish(mnode, anchor, tag, no), mnode.end
            node.append(value)
            node.end = max(node.end, end_line)

    def _parse_node(self, i, indent):
        j, no, ind, text, mark = self._at(i)
        if j == self.n or mark:
            return None, 0, j
        if ind != indent:
            self.fail(no, "unexpected indentation (expected {} spaces)".format(indent))
        if text == "-" or text.startswith("- "):
            node, after = self._parse_seq(j, indent)
            return node, node.end, after
        if text[0] in "|>":
            return self._block_scalar(text, no, -1, j + 1)
        if text[0] not in "[{" and self._split_mapping(text, no) is not None:
            node = NodeMap(no)
            node, after = self._parse_map_entries(node, indent, j)
            return node, node.end, after
        return self._inline_value(text, no, indent, j + 1)

    def documents(self):
        docs, i = [], 0
        while True:
            j, no, ind, text, mark = self._at(i)
            if j == self.n:
                return docs
            if mark == "inline":
                self.fail(no, "put content after '---' on the next line; inline documents are not supported", True)
            if mark == "extra":
                self.fail(no, "content after '...' is not supported", True)
            if mark == "...":
                self.fail(no, "unexpected document end marker '...' without a document")
            doc_line = no
            if mark == "---":
                j2, no2, ind2, text2, mark2 = self._at(j + 1)
                if j2 == self.n:
                    self.fail(no, "empty YAML document after '---'")
                if mark2 in ("---", "..."):
                    self.fail(no2, "empty YAML document before line {} marker".format(no2))
                if mark2 == "inline":
                    self.fail(no2, "put content after '---' on the next line; inline documents are not supported",
                              True)
                if mark2 == "extra":
                    self.fail(no2, "content after '...' is not supported", True)
                j, no, ind, text, mark = j2, no2, ind2, text2, mark2
            if text.startswith("%"):
                self.fail(no, "YAML directives ('%...') are not supported", True)
            if ind != 0:
                self.fail(no, "top-level content must start at column 1")
            self.anchors = {}
            if text == "-" or text.startswith("- "):
                root, after = self._parse_seq(j, 0)
            elif text[0] in "[{":
                root, after = _flow(text, no, self), j + 1
            elif self._split_mapping(text, no) is not None:
                root = NodeMap(no)
                root, after = self._parse_map_entries(root, 0, j)
            else:
                root, _end, after = self._inline_value(text, no, 0, j + 1)
            docs.append((root, doc_line))
            j3, no3, _ind3, _text3, mark3 = self._at(after)
            if j3 == self.n:
                return docs
            if mark3 == "inline":
                self.fail(no3, "put content after '---' on the next line; inline documents are not supported", True)
            if mark3 == "extra":
                self.fail(no3, "content after '...' is not supported", True)
            if mark3 == "---":
                i = j3
                continue
            if mark3 == "...":
                j4, no4, _ind4, _text4, mark4 = self._at(j3 + 1)
                if j4 == self.n:
                    return docs
                if mark4 == "---":
                    i = j4
                    continue
                if mark4 == "inline":
                    self.fail(no4, "put content after '---' on the next line; inline documents are not supported",
                              True)
                if mark4 == "extra":
                    self.fail(no4, "content after '...' is not supported", True)
                self.fail(no4, "content after the document end marker '...' is not supported; start a new document "
                          "with '---'")
            self.fail(no3, "unexpected content after the document root")


def _yaml_docs(rel, text):
    body = text[1:] if text.startswith("\ufeff") else text
    try:
        return _Yaml(body).documents()
    except _YamlFail as exc:
        if exc.unsupported:
            raise OrdexaError("I02", rel, "unsupported YAML feature at line {}: {}; supported: mappings, sequences, "
                              "scalars, single-line flow [...]/{{...}}, |/> block scalars, anchors &aliases, merge <<, "
                              "core tags, multiple --- documents, # comments".format(exc.line, exc.message))
        raise OrdexaError("I02", rel, "invalid YAML at line {}: {}; check indentation, quotes, colons, anchors, "
                          "aliases, tags and block scalar headers".format(exc.line, exc.message))


def yaml_load_all(rel, text):
    """Parse every YAML document (anchors reset per document); raises OrdexaError I02 with a physical line."""
    return [value for value, _line in _yaml_docs(rel, text)]


def yaml_load(rel, text):
    """Parse one YAML document; multiple documents raise I02 (use yaml_load_all / openapi.parse)."""
    docs = _yaml_docs(rel, text)
    if len(docs) > 1:
        raise OrdexaError("I02", rel, "multiple YAML documents: use yaml_load_all to read them all")
    return docs[0][0] if docs else None


class _JsonFail(Exception):
    def __init__(self, line, col, message):
        super().__init__(message)
        self.line, self.col, self.message = line, col, message


class _JsonPos:
    """Strict positional JSON reader producing NodeMap/NodeList with line metadata; OpenAPI JSON only."""

    def __init__(self, text):
        self.s, self.n = text, len(text)
        self.starts = [0] + [m.end() for m in re.finditer("\n", text)]
        self.decoder = json.JSONDecoder(parse_constant=self._constant)

    def _constant(self, name):
        raise ValueError("non-standard JSON constant {}".format(name))

    def line_col(self, pos):
        idx = bisect.bisect_right(self.starts, min(pos, self.n)) - 1
        return idx + 1, min(pos, self.n) - self.starts[idx] + 1

    def fail(self, pos, message):
        line, col = self.line_col(pos)
        raise _JsonFail(line, col, message)

    def ws(self, pos):
        while pos < self.n and self.s[pos] in " \t\r\n":
            pos += 1
        return pos

    def string(self, pos):
        try:
            value, end = self.decoder.raw_decode(self.s, pos)
        except json.JSONDecodeError as exc:
            raise _JsonFail(exc.lineno, exc.colno, exc.msg) from None
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            self.fail(pos, "contains an unpaired Unicode surrogate")
        return value, end

    def value(self, pos):
        pos = self.ws(pos)
        if pos >= self.n:
            self.fail(pos, "Expecting value")
        char = self.s[pos]
        if char == "{":
            return self.obj(pos)
        if char == "[":
            return self.arr(pos)
        if char == '"':
            return self.string(pos)
        try:
            value, end = self.decoder.raw_decode(self.s, pos)
        except json.JSONDecodeError as exc:
            raise _JsonFail(exc.lineno, exc.colno, exc.msg) from None
        except ValueError as exc:
            self.fail(pos, str(exc))
        if isinstance(value, float) and not math.isfinite(value):
            self.fail(pos, "number is not finite")
        return value, end

    def obj(self, pos):
        node = NodeMap(self.line_col(pos)[0])
        i = self.ws(pos + 1)
        if i < self.n and self.s[i] == "}":
            node.end = self.line_col(i)[0]
            return node, i + 1
        while True:
            i = self.ws(i)
            if i >= self.n or self.s[i] != '"':
                self.fail(i, "Expecting property name enclosed in double quotes")
            key_line = self.line_col(i)[0]
            key, i = self.string(i)
            if key in node:
                self.fail(i, "duplicate object key '{}'".format(secrets.redact(key)))
            i = self.ws(i)
            if i >= self.n or self.s[i] != ":":
                self.fail(i, "Expecting ':' delimiter")
            value, i = self.value(i + 1)
            node[key] = value
            node.key_lines[key] = key_line
            i = self.ws(i)
            if i < self.n and self.s[i] == ",":
                i += 1
                continue
            if i < self.n and self.s[i] == "}":
                node.end = self.line_col(i)[0]
                return node, i + 1
            self.fail(i, "Expecting ',' or '}'")

    def arr(self, pos):
        node = NodeList(self.line_col(pos)[0])
        i = self.ws(pos + 1)
        if i < self.n and self.s[i] == "]":
            node.end = self.line_col(i)[0]
            return node, i + 1
        while True:
            value, i = self.value(i)
            node.append(value)
            i = self.ws(i)
            if i < self.n and self.s[i] == ",":
                i += 1
                continue
            if i < self.n and self.s[i] == "]":
                node.end = self.line_col(i)[0]
                return node, i + 1
            self.fail(i, "Expecting ',' or ']'")


def json_is_openapi(text):
    """True when a .json source is a top-level object with openapi, or with both paths and info."""
    body = text[1:] if text.startswith("\ufeff") else text
    if not body.strip():
        return False
    try:
        data = json.loads(body, object_pairs_hook=importers._pairs, parse_constant=importers._bad_constant)
    except Exception:
        return False
    return isinstance(data, dict) and ("openapi" in data or ("paths" in data and "info" in data))


def _json_load(rel, text):
    body = text[1:] if text.startswith("\ufeff") else text
    if not body.strip():
        raise OrdexaError("I02", rel, "JSON source is empty")
    parser = _JsonPos(body)
    try:
        value, end = parser.value(0)
        tail = parser.ws(end)
        if tail < parser.n:
            parser.fail(tail, "Extra data")
        return value
    except _JsonFail as exc:
        raise OrdexaError("I02", rel, "invalid JSON at line {}, column {}: {}".format(
            exc.line, exc.col, exc.message))


def _kind(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "a boolean"
    if isinstance(value, str):
        return "a string"
    if isinstance(value, (int, float)):
        return "a number"
    if isinstance(value, list):
        return "a list"
    return "a mapping"


def _key_line(mapping, key, default=1):
    lines = getattr(mapping, "key_lines", None)
    return lines.get(key, default) if lines is not None else default


def _esc(value):
    return importers._escape(secrets.redact(str(value)))


def _show(value):
    if value is None:
        return "null"
    if value is True:
        return "true"
    if value is False:
        return "false"
    if isinstance(value, str):
        text = secrets.redact(value)
        return json.dumps(text, ensure_ascii=False) if not text or _QUOTE.search(text) else text
    if isinstance(value, (int, float)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, list):
        return "[" + ", ".join(_show(item) for item in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join("{}: {}".format(secrets.redact(str(key)), _show(item))
                               for key, item in value.items()) + "}"
    return secrets.redact(str(value))


def _text(value):
    if isinstance(value, str):
        return secrets.redact(value)
    return _show(value)


def _schema_value(value):
    if isinstance(value, dict):
        return "{" + _schema_text(value) + "}"
    return _show(value)


def _schema_text(schema):
    if not isinstance(schema, dict):
        return _show(schema)
    parts = []
    for key, value in schema.items():
        label = secrets.redact(str(key))
        if key == "description" and isinstance(value, str):
            parts.append("{}: {}".format(label, secrets.redact(value)))
        elif isinstance(value, dict):
            parts.append("{}: {}".format(label, _schema_value(value)))
        else:
            parts.append("{}: {}".format(label, _show(value)))
    return "; ".join(parts)


def _schema_fields(name, schema):
    fields = [["name", _esc(name)]]
    for key, value in schema.items():
        label = _esc(key)
        if key == "properties" and isinstance(value, dict):
            for prop, prop_schema in value.items():
                shown = _schema_text(prop_schema) if isinstance(prop_schema, dict) else _show(prop_schema)
                fields.append([_esc("property " + str(prop)), _esc(shown)])
        elif isinstance(value, dict):
            fields.append([label, _esc(_schema_value(value))])
        elif key == "description" and isinstance(value, str):
            fields.append([label, _esc(value)])
        else:
            fields.append([label, _esc(_show(value))])
    return fields


def _param_text(param):
    if not isinstance(param, dict):
        return _show(param)
    parts, done = [], set()
    if "$ref" in param:
        parts.append("$ref: " + _text(param["$ref"]))
        done.add("$ref")
    for key in ("name", "in", "required", "schema", "description"):
        if key not in param:
            continue
        done.add(key)
        value = param[key]
        if key == "schema":
            parts.append("schema: " + _schema_value(value))
        elif key == "description":
            parts.append("description: " + _text(value))
        else:
            parts.append("{}: {}".format(key, _text(value)))
    for key, value in param.items():
        if key in done:
            continue
        parts.append("{}: {}".format(secrets.redact(str(key)), _text(value) if isinstance(value, str) else
                                     _show(value)))
    return "; ".join(parts) or "{}"


def _content_text(content):
    if not isinstance(content, dict):
        return _show(content)
    parts = []
    for media, body in content.items():
        sub = []
        if isinstance(body, dict):
            for key, value in body.items():
                if key == "schema":
                    sub.append("schema: " + _schema_value(value))
                else:
                    sub.append("{}: {}".format(secrets.redact(str(key)), _show(value)))
        elif body is not None:
            sub.append(_show(body))
        parts.append(secrets.redact(str(media)) + (": " + "; ".join(sub) if sub else ""))
    return "; ".join(parts)


def _request_body_text(body):
    if not isinstance(body, dict):
        return _show(body)
    parts = []
    for key in ("required", "description"):
        if key in body:
            parts.append("{}: {}".format(key, _text(body[key])))
    if "content" in body:
        parts.append("content: " + _content_text(body["content"]))
    for key, value in body.items():
        if key in ("required", "description", "content"):
            continue
        parts.append("{}: {}".format(secrets.redact(str(key)),
                                     _text(value) if key == "$ref" else _show(value)))
    return "; ".join(parts) or "{}"


def _response_text(response):
    if not isinstance(response, dict):
        return _show(response)
    parts = []
    for key in ("$ref", "description"):
        if key in response:
            parts.append("{}: {}".format(key, _text(response[key])))
    if "headers" in response:
        parts.append("headers: " + _show(response["headers"]))
    if "content" in response:
        parts.append("content: " + _content_text(response["content"]))
    for key, value in response.items():
        if key in ("$ref", "description", "headers", "content"):
            continue
        parts.append("{}: {}".format(secrets.redact(str(key)), _show(value)))
    return "; ".join(parts) or "{}"


def _merge_params(path_params, op_params):
    merged, seen = [], {}
    for param in list(path_params) + list(op_params):
        if isinstance(param, dict):
            key = (param.get("name"), param.get("in"))
            if key[0] is not None and key[1] is not None:
                if key in seen:
                    merged[seen[key]] = param
                    continue
                seen[key] = len(merged)
        merged.append(param)
    return merged


def _operation_fields(operation, path, method, path_item, root, bad):
    fields = []

    def add(label, value):
        fields.append([_esc(label), _esc(value)])

    add("method", method.upper())
    add("path", path)
    if "operationId" in operation and operation["operationId"] is not None:
        add("operationId", _text(operation["operationId"]))
    for key in ("summary", "description"):
        if key in operation and operation[key] is not None:
            add(key, _text(operation[key]))
    if "tags" in operation and operation["tags"] is not None:
        add("tags", _show(operation["tags"]))
    if "deprecated" in operation and operation["deprecated"] is not None:
        add("deprecated", _text(operation["deprecated"]))
    if "security" in operation:
        add("security", _show(operation["security"]))
    elif isinstance(root, dict) and "security" in root and root["security"] is not None:
        add("security", _show(root["security"]))
    if "servers" in operation and operation["servers"] is not None:
        add("servers", _show(operation["servers"]))
    elif isinstance(path_item, dict) and path_item.get("servers") is not None:
        add("servers", _show(path_item["servers"]))
    elif isinstance(root, dict) and root.get("servers") is not None:
        add("servers", _show(root["servers"]))
    if isinstance(path_item, dict):
        if path_item.get("$ref") is not None:
            add("pathRef", _text(path_item["$ref"]))
        if path_item.get("summary") is not None:
            add("pathSummary", _text(path_item["summary"]))
        if path_item.get("description") is not None:
            add("pathDescription", _text(path_item["description"]))
        path_params = path_item.get("parameters")
    else:
        path_params = None
    if path_params is not None and not isinstance(path_params, list):
        bad("path '{}' parameters must be a list".format(secrets.redact(path)))
    op_params = operation.get("parameters")
    if op_params is not None and not isinstance(op_params, list):
        bad("{} {} parameters must be a list".format(method.upper(), secrets.redact(path)))
    for param in _merge_params(path_params or [], op_params or []):
        add("parameter", _param_text(param))
    if "requestBody" in operation:
        add("requestBody", _request_body_text(operation["requestBody"]))
    if "responses" in operation:
        responses = operation["responses"]
        if responses is None:
            add("responses", "null")
        elif not isinstance(responses, dict):
            bad("{} {} responses must be a mapping".format(method.upper(), secrets.redact(path)))
        elif not responses:
            add("responses", "{}")
        else:
            for code, response in responses.items():
                add("response " + _text(code), _response_text(response))
    if "callbacks" in operation:
        add("callbacks", _show(operation["callbacks"]))
    if "externalDocs" in operation:
        add("externalDocs", _show(operation["externalDocs"]))
    handled = {"operationId", "summary", "description", "tags", "deprecated", "security", "servers", "parameters",
               "requestBody", "responses", "callbacks", "externalDocs"}
    for key, value in operation.items():
        if key not in handled:
            add(key, _show(value))
    return fields


def _make_block(kind, fields, line, end, ident, ident_kind):
    text = " | ".join(intake.cell(name, value) for name, value in fields)
    return {"heading": intake.hash8(OPENAPI), "trail": [OPENAPI], "title": OPENAPI, "line": line,
            "end": max(line, end or line), "kind": kind, "text": text, "fields": fields,
            "ident": secrets.redact(ident), "ident_kind": ident_kind}


def _blocks(rel, root):
    def bad(message):
        raise OrdexaError("I02", rel, "invalid OpenAPI document: " + message)

    if root is None:
        bad("empty document; expected a mapping with 'openapi', 'info' and 'paths'")
    if not isinstance(root, dict):
        bad("top level must be a mapping, found {}".format(_kind(root)))
    if "openapi" not in root:
        bad("missing top-level 'openapi' (expected OpenAPI 3.x, e.g. '3.0.3')")
    version = root["openapi"]
    if not isinstance(version, str) or not re.match(r"^3\.[0-9]+(?:\.[0-9]+)?$", version):
        bad("unsupported 'openapi' version '{}'; expected OpenAPI 3.x such as '3.0.3'".format(
            secrets.redact(str(version))))
    if "info" not in root:
        bad("missing top-level 'info' (title and version)")
    if not isinstance(root["info"], dict):
        bad("'info' must be a mapping")
    if "paths" not in root:
        bad("missing top-level 'paths'")
    if not isinstance(root["paths"], dict):
        bad("'paths' must be a mapping of path items")
    paths = root["paths"]
    operations = []
    for path, item in paths.items():
        if not isinstance(path, str) or not path:
            bad("path keys must be non-empty strings")
        if path.startswith("x-") and not path.startswith("/"):
            continue
        if not path.startswith("/"):
            bad("path '{}' at line {} must start with '/'".format(
                secrets.redact(path), _key_line(paths, path)))
        if not isinstance(item, dict):
            bad("path item for '{}' at line {} must be a mapping, found {}".format(
                secrets.redact(path), _key_line(paths, path), _kind(item)))
        for key, value in item.items():
            if key in METHODS:
                line = _key_line(item, key, getattr(item, "line", 1))
                if value is None:
                    operation = NodeMap(line)
                    operation.end = line
                elif isinstance(value, dict):
                    operation = value
                else:
                    bad("operation {} {} at line {} must be a mapping".format(key.upper(), secrets.redact(path),
                                                                              line))
                operations.append((path, key, operation, line, getattr(operation, "end", line), item))
            elif key in ("$ref", "summary", "description", "servers", "parameters") or str(key).startswith("x-"):
                continue
            else:
                bad("path '{}' has invalid method '{}' at line {}; allowed methods: {}".format(
                    secrets.redact(path), secrets.redact(str(key)), _key_line(item, key), SUPPORTED_METHODS))
    if not operations:
        bad("no operations found under 'paths'; add at least one path with an HTTP method ({})".format(
            SUPPORTED_METHODS))
    id_counts = {}
    for path, method, operation, line, _end, _item in operations:
        if "operationId" in operation and operation["operationId"] is not None:
            ident = operation["operationId"]
            if not isinstance(ident, str):
                bad("operationId of {} {} at line {} must be a string".format(method.upper(), secrets.redact(path),
                                                                              line))
            if ident.strip():
                id_counts[ident.strip()] = id_counts.get(ident.strip(), 0) + 1
    blocks = []
    for path, method, operation, line, end, item in operations:
        ident = operation.get("operationId")
        if isinstance(ident, str) and ident.strip() and id_counts.get(ident.strip()) == 1:
            identity = ident.strip()
        else:
            identity = "{} {}".format(method.upper(), path)
        fields = _operation_fields(operation, path, method, item, root, bad)
        blocks.append(_make_block("operation", fields, line, end, identity, "operation"))
    if "components" in root:
        components = root["components"]
        if not isinstance(components, dict):
            bad("'components' must be a mapping")
        if "schemas" in components:
            schemas = components["schemas"]
            if not isinstance(schemas, dict):
                bad("'components.schemas' must be a mapping")
            for name, schema in schemas.items():
                line = _key_line(schemas, name, getattr(schemas, "line", 1))
                if not isinstance(name, str) or not name:
                    bad("schema names under 'components.schemas' must be non-empty strings")
                if not isinstance(schema, dict):
                    bad("schema '{}' at line {} must be a mapping, found {}".format(
                        secrets.redact(name), line, _kind(schema)))
                blocks.append(_make_block("schema", _schema_fields(name, schema), line,
                                          getattr(schema, "end", line), name, "schema"))
    return blocks


def parse(rel, text, alias, fmt="yaml"):
    """Parse an OpenAPI 3.x YAML or JSON source into (headings, blocks)."""
    if fmt == "json":
        root = _json_load(rel, text)
    else:
        body = text[1:] if text.startswith("\ufeff") else text
        root = None
        if body.lstrip(" \t\r\n").startswith(("{", "[")):
            try:
                root = _json_load(rel, body)
            except OrdexaError:
                root = None
        if root is None:
            docs = _yaml_docs(rel, body)
            if len(docs) <= 1:
                root = docs[0][0] if docs else None
            else:
                root = NodeMap(docs[0][1])
                root.end = docs[0][1]
                for index, (doc, line) in enumerate(docs, 1):
                    if not isinstance(doc, dict):
                        raise OrdexaError("I02", rel, "invalid OpenAPI document: YAML document {} (line {}) must be a "
                                          "mapping, found {}".format(index, line, _kind(doc)))
                    for key, value in doc.items():
                        if key in root:
                            raise OrdexaError("I02", rel, "invalid OpenAPI document: duplicate top-level key '{}' "
                                              "in YAML document {} (line {}); first at line {}".format(
                                                  secrets.redact(str(key)), index, doc.key_lines.get(key, line),
                                                  root.key_lines.get(key, line)))
                        root[key] = value
                        root.key_lines[key] = doc.key_lines.get(key, line)
                        root.end = max(root.end, getattr(doc, "end", line))
    blocks = _blocks(rel, root)
    heading = {"heading": intake.hash8(OPENAPI), "trail": [OPENAPI], "title": OPENAPI, "line": 1, "level": 1}
    return [heading], intake.assign_ids(alias, blocks)
