#!/usr/bin/env python3
"""Freeze a PRD into a deterministic section/statement ledger.

This is the first compiler stage, not a summarizer. It reads every line of the
PRD, records the section map and processed ranges, and extracts candidate
normative statements. Classification is deliberately conservative: only
unambiguous modals are auto-classified; ambiguous Chinese words such as 建议,
可以, 不能, 不可, 需要 become UNCLASSIFIED and must be reviewed through an
assignment file. It never assigns a Task or a case.

Output: EXECUTION/PRD_INDEX.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import path_safety  # noqa: E402

SCHEMA_VERSION = "1.2"
BLOCK_PARSER = "1.3"
MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_STATEMENTS = 200_000
CLASSES = {"MUST", "SHOULD", "COULD", "NON_GOAL", "OPEN", "UNCLASSIFIED",
           "ASSUMPTION", "DECISION", "REFERENCE"}
HEADING = re.compile(r"^\s{0,3}(#{1,6})\s+(.+?)\s*$")
SETEXT = re.compile(r"^\s*(=+|-+)\s*$")
RULE_LINE = re.compile(r"^(?:[=\-_*]\s*){3,}$")
BULLET = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
SEPARATOR = re.compile(r"^\|?[\s:|-]+\|?$")
METADATA = re.compile(
    r"^(?P<key>作者|撰写|版本|修订|日期|状态|文档|密级|owner|author|version|rev|date|status|doc(?:ument)?)"
    r"\s*[:：]\s*(?P<value>.+?)\s*$",
    re.I)
METADATA_DATE = re.compile(r"^\d{4}\s*[-/.年]\s*\d{1,2}(?:\s*[-/.月]\s*\d{1,2}\s*日?)?$")
METADATA_VERSION = re.compile(r"^[vV]?\d+(?:\.\d+){0,3}(?:[-+][0-9A-Za-z.\-]+)?$")
METADATA_STATUS = {"草稿", "评审中", "已批准", "已发布", "作废", "冻结",
                   "draft", "review", "in review", "approved", "published",
                   "deprecated", "final", "active"}
METADATA_NAME = re.compile(
    r"^(?:[A-Za-z][A-Za-z0-9·._\- ]{0,23}|[一-鿿][一-鿿0-9A-Za-z·._\-]{0,5})$")
TOC_LINK = re.compile(r"^\[[^\]]+\]\(#[^)]+\)$")
TOC_DOTS = re.compile(r"\.{3,}\s*\d+\s*$")
REFERENCE = re.compile(
    r"^(?:参见|详见|参考|见|see|ref(?:erence)?)\s*[:：]?\s*"
    r"(?:附录\s*[A-Za-z0-9一二三四五六七八九十._-]*"
    r"|第\s*\d+\s*[章节条款]"
    r"|§\s*\d+(?:\.\d+)*"
    r"|(?:Appendix|Section|Chapter|Ch\.)\s+[A-Za-z0-9._-]+"
    r"|\[[^\]]+\]\([^)]*\)"
    r"|https?://\S+)"
    r"\s*[。.]?\s*$",
    re.I)

STRONG_MUST_ZH = ("必须", "不得", "禁止", "严禁", "应当", "不允许", "不应", "不可以")
STRONG_SHOULD_ZH = ("应该",)
NON_GOAL_WORDS = ("非目标", "不在范围", "non-goal", "out of scope", "暂缓")
OPEN_WORDS = ("待定", "未决", "开放问题", "tbd", "open question")
CANDIDATE_ZH = ("不能", "不可", "无需", "需要", "建议", "可以", "允许", "须", "不必", "应", "需")
NON_MODAL_PHRASES = ("不得而知", "禁止性")
MUST_EN = re.compile(r"\b(must|shall|prohibited|forbidden)\b|\bnot\s+allowed\b", re.I)
SHOULD_EN = re.compile(r"\bshould\b", re.I)
COULD_EN = re.compile(r"\b(may|could|optional)\b", re.I)
REQUIRED_EN = re.compile(r"\brequired\b", re.I)
CANDIDATE_EN = re.compile(r"\b(cannot|can't|need|needs|recommend|recommended|recommendation)\b", re.I)
NEGATED = re.compile(r"(?:not|non|no)\s*[- ]?$", re.I)


def sha_text(text: str) -> str:
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def slug(text: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z一-鿿]+", "-", text).strip("-").lower()
    return (cleaned[:40] or "section")


def classify(text: str) -> str | None:
    """Return a confident class, UNCLASSIFIED for an ambiguous candidate, or None.

    Substring English matching is intentionally avoided: identifiers such as
    PermissionRequired or words such as mustard are not modals. Chinese terms
    such as 不得而知/禁止性 are not modals either.
    """
    low = text.lower()
    must_text = text
    for phrase in NON_MODAL_PHRASES:
        must_text = must_text.replace(phrase, "")
    if any(word in low for word in NON_GOAL_WORDS):
        return "NON_GOAL"
    if any(word in low for word in OPEN_WORDS):
        return "OPEN"
    question = text.rstrip().endswith(("?", "？"))
    if re.search(r"\bmay\s+not\b|\bmay\s+only\b|\bonly\b[^.]{0,40}\bmay\b", text, re.I):
        return "MUST"
    if re.search(r"\bcould\s+not\b|\bcouldn't\b", text, re.I):
        return "UNCLASSIFIED"
    if re.search(r"不(?:重复|再|另行|额外)(?:收费|扣款|生成|创建|计费|发放|入账)", text):
        return "MUST"
    if not question and (any(word in must_text for word in STRONG_MUST_ZH) or MUST_EN.search(must_text)):
        return "MUST"
    if not question and (any(word in text for word in STRONG_SHOULD_ZH) or SHOULD_EN.search(text)):
        return "SHOULD"
    if (not question and COULD_EN.search(text)
            and not re.search(r"\bmay\s+\d{4}\b", text, re.I)
            and not re.search(r"\bnon-optional\b", text, re.I)):
        return "COULD"
    required_hit = False
    for match in REQUIRED_EN.finditer(text):
        before = text[max(0, match.start() - 12):match.start()]
        if not NEGATED.search(before):
            required_hit = True
            break
    if (question or required_hit or REQUIRED_EN.search(text)
            or CANDIDATE_EN.search(text) or any(word in text for word in CANDIDATE_ZH)):
        return "UNCLASSIFIED"
    return None


OPEN_QUOTES = {"“": "”", "‘": "’", "\"": "\"", "「": "」", "『": "』",
               "（": "）", "(": ")", "【": "】", "[": "]", "《": "》"}
PREDICATE_HINT = re.compile(
    r"必须|不得|禁止|应当|应该|不应|需要|需|保留|生成|建立|采用|选择|购买|通知|"
    r"返回|写入|记录|检查|产生|重试|修复|收费|创建|删除|更新|校验|展示|显示|"
    r"计算|分配|恢复|执行|允许|拒绝|发送|读取|查询|调用|提交|确认|标记|置为|"
    r"进入|完成|开始|提供|支持|使用|包含|属于|等于|作为|不|可|能|有|是|为")
SUBORDINATE = re.compile(r"^(?:若|如果|当|一旦|只要|只有|即使|尽管|由于|因为|为了)")
SUBORDINATE_BACK = re.compile(r"^(?:除非|否则|但|除)")


def _split_prose(text: str) -> list[tuple[int, int, str]]:
    """Split prose, never a Markdown table row, into obligation clauses."""
    spans: list[tuple[int, int]] = []
    start = 0
    depth: list[str] = []
    for index, char in enumerate(text):
        if depth:
            if char == depth[-1]:
                depth.pop()
            continue
        if char in OPEN_QUOTES:
            depth.append(OPEN_QUOTES[char])
            continue
        if char in "。！？!?；;":
            spans.append((start, index + 1))
            start = index + 1
    if start < len(text):
        spans.append((start, len(text)))
    refined: list[tuple[int, int]] = []
    for a, b in spans:
        piece = text[a:b]
        parts: list[tuple[int, int]] = []
        cursor = a
        depth = []
        for offset, char in enumerate(piece):
            if depth:
                if char == depth[-1]:
                    depth.pop()
                continue
            if char in OPEN_QUOTES:
                depth.append(OPEN_QUOTES[char])
                continue
            if char in "，,":
                parts.append((cursor, a + offset + 1))
                cursor = a + offset + 1
        if cursor < b:
            parts.append((cursor, b))
        merged: list[tuple[int, int]] = []
        pending: int | None = None
        for part in parts:
            value = text[part[0]:part[1]].strip()
            if merged and SUBORDINATE_BACK.match(value):
                merged[-1] = (merged[-1][0], part[1])
                pending = None
                continue
            keep = (bool(PREDICATE_HINT.search(value))
                    and not value.endswith(("：", ":"))
                    and not (SUBORDINATE.match(value) and value.endswith(("，", ",")))
                    and len(value) >= 6)
            if pending is not None:
                if keep:
                    merged.append((pending, part[1]))
                    pending = None
                continue
            if keep:
                merged.append(part)
            else:
                pending = part[0]
        if pending is not None:
            merged.append((pending, b))
        refined.extend(merged)
    clauses: list[tuple[int, int, str]] = []
    for a, b in refined:
        value = text[a:b].strip()
        if not value:
            continue
        left = a + len(text[a:b]) - len(text[a:b].lstrip())
        right = left + len(value)
        clauses.append((left, right, value))
    return clauses or [(0, len(text), text)]


TABLE_CLASSES = {"must", "should", "could", "may", "shall", "must not", "shall not",
                 "必须", "应当", "应该", "可以", "不得", "禁止", "非目标"}
TABLE_REF_CELL = re.compile(r"^[A-Z][A-Z0-9_.-]*(?:[/、][A-Z0-9_.-]+)*$")
TABLE_NEGATIVE = re.compile(r"^(?:N|Negative|反例|异常)\b|不得|禁止|拒绝|部分|空包|重复|仍",
                            re.I)
TABLE_BEHAVIOR_HEADER = re.compile(
    r"需求|要求|行为|场景|触发|预期|描述|功能|说明|requirement|behavior|scenario|trigger|must",
    re.I)
TABLE_BEHAVIOR_SUBJECT = re.compile(
    r"^(?:(?:需求|要求|行为|场景|触发|预期|描述|功能|说明)"
    r"(?:描述|说明|内容|详情|文本|要求)?|"
    r"requirement|behavior|scenario|trigger|expected|description|must)$", re.I)
TABLE_NEGATIVE_SUBJECT = re.compile(
    r"^(?:(?:负向|异常|反例|拒绝)(?:用例|场景|描述|说明)?|negative|failure)$", re.I)
TABLE_NOTE_HEADER = re.compile(
    r"^(?:说明|备注|注释|note|notes|comment|comments)$", re.I)
TABLE_ROLE_HEADER = re.compile(
    r"角色|职责|权限|约束|说明|owner|role|responsib", re.I)
TABLE_SUBJECT_HEADER = re.compile(
    r"^(?:角色|成员|主体|对象|用户|参与者|模块|页面|功能|场景|名称|姓名|账号|"
    r"role|subject|actor|member|user|module|page|feature|scenario|name|account)$",
    re.I)
TABLE_REF_HEADER = re.compile(
    r"^(?:id|编号|标识|代码|引用|字段|类型|键|ref|reference|code|key|type|field)$",
    re.I)
TABLE_NEGATIVE_HEADER = re.compile(
    r"负向|异常|反例|拒绝|negative|failure", re.I)
TABLE_ACTION_HEADER = re.compile(
    r"^(?:操作|动作|能力|权限|功能|场景|action|operation|permission|capability)s?$", re.I)
SENTENCE_PUNCT = re.compile(r"[。；;！!？?]")


def _table_cells(text: str, keep_empty: bool = False) -> list[tuple[int, int, str]]:
    cells: list[tuple[int, int, str]] = []
    start = 0
    depth: list[str] = []
    escaped = False
    in_code = False
    for index, char in enumerate(text):
        if escaped:
            escaped = False
            continue
        if char == "\\":
            escaped = True
            continue
        if char == "`":
            in_code = not in_code
            continue
        if in_code:
            continue
        if depth:
            if char == depth[-1]:
                depth.pop()
            continue
        if char in OPEN_QUOTES:
            depth.append(OPEN_QUOTES[char])
            continue
        if char == "|":
            cells.append((start, index))
            start = index + 1
    if start <= len(text):
        cells.append((start, len(text)))
    out = []
    for a, b in cells:
        value = text[a:b]
        leading = len(value) - len(value.lstrip())
        clean = value.strip()
        if clean or keep_empty:
            out.append((a + leading, a + leading + len(clean), clean))
    if keep_empty and out and not out[0][2]:
        out = out[1:]
    if keep_empty and out and not out[-1][2]:
        out = out[:-1]
    return out


def _table_reference_only(text: str, header: list[str] | None = None) -> bool:
    if not text.lstrip().startswith("|"):
        return False
    cells = _table_cells(text)
    if not cells or not all(
            TABLE_REF_CELL.match(cell[2]) or cell[2].isdigit() for cell in cells):
        return False
    if header:
        titles = [str(title).strip() for title in header]
        # A numeric business table (tier/price, capacity/room) is not a
        # reference table. Only a table whose header names an ID/reference
        # column may be excluded as provenance.
        if not any(TABLE_REF_HEADER.match(title) or TABLE_REF_CELL.match(title)
                   for title in titles):
            return False
        if any(TABLE_BEHAVIOR_HEADER.search(title) for title in titles):
            return False
    return True


def _table_header_for(lines: list[str], a: int, b: int) -> list[str] | None:
    """Return the header cells for a data row, when a header+separator exists.

    Every data row of a contiguous table shares the header above that table.
    Looking only at a row's immediately preceding lines would apply the header
    to the first data row and silently fall back for the rest.
    """
    if a != b or a < 3 or not lines[a - 1].strip().startswith("|"):
        return None
    index = a - 2  # 0-based index of the line above this row
    while (index >= 0 and lines[index].strip().startswith("|")
           and not SEPARATOR.match(lines[index].strip())):
        index -= 1
    if index < 1:
        return None
    separator = lines[index].strip()
    header = lines[index - 1].strip()
    if not header.startswith("|") or not SEPARATOR.match(separator) or "-" not in separator:
        return None
    return [cell[2] for cell in _table_cells(header)]


def _matrix_table(header: list[str] | None, cells: list[tuple[int, int, str]]) -> bool:
    """A role × permission matrix: action, then one grant per subject.

    Selecting a single grant cell (or a single action cell) would drop the
    subject-action-result relation. Such a row is kept whole instead, so the
    statement text still names the action and every subject's grant.
    """
    if not header or len(header) < 2 or len(header) != len(cells):
        return False
    if not TABLE_ACTION_HEADER.match(header[0].strip()):
        return False
    # The first column names the action itself. A subject column is a role
    # unless its whole title is a behavior/negative column; "功能管理员" and
    # "场景负责人" are roles, not behavior headers. A note column may follow
    # the roles without turning the row back into prose.
    for title in header[1:]:
        clean = title.strip()
        if TABLE_NOTE_HEADER.match(clean):
            continue
        if TABLE_BEHAVIOR_SUBJECT.match(clean) or TABLE_NEGATIVE_SUBJECT.match(clean):
            return False
    for title in header[1:]:
        clean = title.strip()
        if not clean or len(clean) > 24 or SENTENCE_PUNCT.search(clean):
            return False
    for cell in cells:
        clean = cell[2].strip()
        if len(clean) > 32 or SENTENCE_PUNCT.search(clean):
            return False
    return True


def _select_table_cells(cells: list[tuple[int, int, str]],
                        header: list[str] | None = None) -> list[tuple[int, int, str]]:
    if header and len(header) == len(cells):
        indices = [i for i, title in enumerate(header)
                   if TABLE_BEHAVIOR_HEADER.search(title) or TABLE_NEGATIVE_HEADER.search(title)]
        selected = [cells[i] for i in indices]
        if selected:
            return selected
    if len(cells) >= 4 and re.match(r"^[A-Za-z][A-Za-z0-9_.-]+$", cells[0][2]) \
            and cells[1][2].lower() in TABLE_CLASSES:
        candidates = cells[2:]
        scored = sorted(
            candidates,
            key=lambda cell: (len(PREDICATE_HINT.findall(cell[2])) * 4
                              + min(len(cell[2]), 80)), reverse=True)
        selected = [scored[0]] if scored else []
        for cell in candidates:
            if selected and cell == selected[0]:
                continue
            if TABLE_NEGATIVE.search(cell[2]):
                selected.append(cell)
        return selected
    if len(cells) == 2:
        return [cells[1]]
    predicates = [cell for cell in cells if PREDICATE_HINT.search(cell[2])]
    if predicates:
        return predicates
    if len(cells[0][2]) <= 12:
        return [cells[1]]
    return []


def split_clauses(text: str, header: list[str] | None = None) -> list[tuple[int, int, str]]:
    """Split one source block into independently classifiable obligations.

    Markdown table rows are parsed by cell: the requirement/trigger cell and
    the negative cell are obligations; ID, class, readback and reference
    columns are provenance, not independent duties. Prose uses sentence,
    semicolon and qualifying-comma boundaries. Quoted and bracketed spans are
    never split, and every returned offset indexes the original block text.
    """
    stripped = text.lstrip()
    if stripped.startswith("|"):
        cells = _table_cells(text)
        if _matrix_table(header, _table_cells(text, keep_empty=True)):
            # Keep the whole row, including a trailing empty grant cell; a
            # trimmed slice would silently drop the last subject's value.
            return [(cells[0][0], len(text), text[cells[0][0]:].strip())]
        if (header and len(cells) >= 2
                and (any(TABLE_ROLE_HEADER.search(str(title)) for title in header)
                     or TABLE_SUBJECT_HEADER.match(str(header[0]).strip()))):
            # A role/responsibility/constraint table is not a matrix: the
            # subject column is part of the obligation. Selecting only the
            # predicate cell drops "Member/Coach/Admin" from the statement
            # ledger even though the block keeps the full row.
            return [(cells[0][0], len(text), text[cells[0][0]:].strip())]
        if header and len(cells) == 2:
            # Two-column tables carry a key/value or subject/obligation pair.
            # Picking only the second cell silently drops the first value
            # (tier, room capacity, "必须支持"); keep the whole row.
            return [(cells[0][0], len(text), text[cells[0][0]:].strip())]
        selected = _select_table_cells(cells, header)
        clauses: list[tuple[int, int, str]] = []
        for cell_start, _, cell_text in selected:
            for a, b, value in _split_prose(cell_text):
                clauses.append((cell_start + a, cell_start + b, value))
        if clauses:
            return clauses
    return _split_prose(text)


def metadata_value_ok(key: str, value: str) -> bool:
    """Only a front-matter value may license metadata exclusion.

    The value must be a single date, version, status word or name-like token.
    A line such as ``作者：业务组，系统记录支付流水。`` keeps its business
    prose and becomes a reviewable statement instead of being swallowed by a
    key prefix.
    """
    key_low = key.lower()
    value = value.strip()
    if key_low in {"状态", "status"}:
        return value.lower() in METADATA_STATUS
    if key_low in {"日期", "date"}:
        return bool(METADATA_DATE.match(value))
    if key_low in {"版本", "修订", "version", "rev"}:
        return bool(METADATA_VERSION.match(value))
    if " " in value and re.search(r"[A-Za-z]", value):
        words = [word for word in value.split() if word]
        if not any(word[:1].isupper() for word in words):
            return False  # "system records payments" is prose, not a name
    return bool(METADATA_NAME.match(value))


def exclusion_reason(text: str, section: dict, line_start: int, line_end: int) -> str | None:
    """Deterministic non-business exclusions, always with a reason.

    A prefix never licenses discarding later prose: metadata/reference-only
    exclusions require a single-line block whose whole content is a metadata
    value or a pure pointer; multi-line blocks and prose stay UNCLASSIFIED for
    review. Everything else is a business block and must be classified or
    explicitly excluded by a reviewer; there is no silent drop.
    """
    stripped = text.strip()
    if not stripped:
        return "EMPTY"
    if TOC_LINK.match(stripped) or TOC_DOTS.search(stripped):
        return "TOC_ENTRY"
    if line_start != line_end:
        return None
    meta = METADATA.match(stripped)
    if meta and metadata_value_ok(meta.group("key"), meta.group("value")):
        return "METADATA"
    if REFERENCE.match(stripped) and classify(stripped) is None:
        return "REFERENCE_ONLY"
    return None


def split_blocks(lines: list[str], start: int, end: int) -> list[tuple[int, int, str, str | None]]:
    """Split a section into blocks with an optional non-business reason.

    Every non-empty block returns a row: business blocks have reason None;
    code fences, HTML comments, indented code, table headers and separators
    return an explicit reason so the ledger has no silent holes.
    """
    blocks: list[tuple[int, int, str, str | None]] = []
    buf: list[str] = []
    buf_start = 0
    in_fence = False
    fence_mark = ""
    fence_start = 0
    fence_lines = 0
    in_comment = False
    comment_start = 0
    comment_lines = 0
    indent_start = 0

    def flush(at: int):
        nonlocal buf, buf_start
        if buf:
            text = " ".join(x.strip() for x in buf).strip()
            if text:
                blocks.append((buf_start, at, text, None))
            buf = []

    def flush_indent(at: int):
        nonlocal indent_start
        if indent_start:
            blocks.append((indent_start, at, "[indented code]", "INDENTED_CODE"))
            indent_start = 0

    for no in range(start, end + 1):
        line = lines[no - 1]
        stripped = line.strip()
        if indent_start and not ((line.startswith("    ") or line.startswith("\t"))):
            flush_indent(no - 1)
        if in_comment:
            comment_lines += 1
            if "-->" in stripped:
                in_comment = False
                blocks.append((comment_start, no, f"[html comment {comment_lines} lines]", "HTML_COMMENT"))
            continue
        if "<!--" in stripped:
            comment_start = no
            comment_lines = 1
            before, after = stripped.split("<!--", 1)
            if "-->" in after:
                blocks.append((no, no, f"[html comment 1 line]", "HTML_COMMENT"))
                after = after.split("-->", 1)[1]
                stripped = (before + " " + after).strip()
                line = stripped
                if not stripped:
                    flush(no - 1)
                    continue
            else:
                in_comment = True
                stripped = before.strip()
                line = stripped
                if not stripped:
                    flush(no - 1)
                    continue
        if in_fence:
            fence_lines += 1
            if stripped.startswith(fence_mark):
                in_fence = False
                blocks.append((fence_start, no, f"[code block {fence_lines} lines]", "CODE_BLOCK"))
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            flush(no - 1)
            fence_mark = stripped[:3]
            fence_start = no
            fence_lines = 1
            in_fence = True
            continue
        if (line.startswith("    ") or line.startswith("\t")) and not buf:
            flush(no - 1)
            if not indent_start:
                indent_start = no
            continue
        if not stripped:
            flush(no - 1)
            continue
        if RULE_LINE.match(stripped):
            flush(no - 1)
            blocks.append((no, no, stripped, "STRUCTURAL_MARKDOWN"))
            continue
        if stripped.startswith("|"):
            flush(no - 1)
            if SEPARATOR.match(stripped) and "-" in stripped:
                blocks.append((no, no, "[table separator]", "TABLE_SEPARATOR"))
                continue
            nxt = lines[no].strip() if no < end else ""
            if SEPARATOR.match(nxt) and "-" in nxt:
                blocks.append((no, no, stripped, "TABLE_HEADER"))
            else:
                blocks.append((no, no, stripped, None))
            continue
        if BULLET.match(line):
            flush(no - 1)
            buf_start = no
            buf = [BULLET.sub("", line)]
            continue
        if not buf:
            buf_start = no
        buf.append(line)
    flush(end)
    flush_indent(end)
    if in_fence:
        blocks.append((fence_start, end, f"[unclosed code block {fence_lines} lines]", "CODE_BLOCK"))
    if in_comment:
        blocks.append((comment_start, end, f"[unclosed html comment {comment_lines} lines]", "HTML_COMMENT"))
    return blocks


def headings_of(lines: list[str]) -> list[tuple[int, int, str]]:
    out: list[tuple[int, int, str]] = []
    in_fence = False
    fence_mark = ""
    in_comment = False
    no = 1
    while no <= len(lines):
        line = lines[no - 1]
        stripped = line.strip()
        if in_comment:
            if "-->" in stripped:
                in_comment = False
            no += 1
            continue
        if "<!--" in stripped:
            if "-->" not in stripped.split("<!--", 1)[1]:
                in_comment = True
            no += 1
            continue
        if in_fence:
            if stripped.startswith(fence_mark):
                in_fence = False
            no += 1
            continue
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence_mark = stripped[:3]
            in_fence = True
            no += 1
            continue
        match = HEADING.match(line)
        if match:
            title = re.sub(r"\s+#+\s*$", "", match.group(2)).strip()
            out.append((no, len(match.group(1)), title))
            no += 1
            continue
        if (stripped and no < len(lines)
                and SETEXT.match(lines[no]) and not BULLET.match(line)
                and not stripped.startswith("|")):
            level = 1 if lines[no].strip().startswith("=") else 2
            out.append((no, level, re.sub(r"\s+#+\s*$", "", stripped).strip()))
            no += 2
            continue
        no += 1
    return out


def parse(prd_path: Path, display: str | None = None, text: str | None = None) -> tuple[list[dict], list[dict], list[dict], int]:
    raw = text if text is not None else prd_path.read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    total = len(lines)
    headings = headings_of(lines)

    def section_digest(start: int, end: int) -> str:
        return sha_text("\n".join(lines[start - 1:end]))

    sections: list[dict] = []
    if not headings or headings[0][0] > 1:
        first = headings[0][0] - 1 if headings else total
        if first >= 1:
            sections.append({"section_id": "SEC-preamble", "title": "Preamble", "level": 0,
                             "start_line": 1, "end_line": first,
                             "sha256": section_digest(1, first),
                             "status": "EXTRACTED", "statement_ids": []})
    used: dict[str, int] = {}
    for idx, (no, level, title) in enumerate(headings):
        base = f"SEC-{slug(title)[:28]}-{hashlib.sha256(title.encode('utf-8')).hexdigest()[:6]}"
        count = used.get(base, 0) + 1
        used[base] = count
        section_id = base if count == 1 else f"{base}-{count}"
        end = headings[idx + 1][0] - 1 if idx + 1 < len(headings) else total
        sections.append({"section_id": section_id, "title": title, "level": level,
                         "start_line": no, "end_line": end,
                         "sha256": section_digest(no, end),
                         "status": "EXTRACTED", "statement_ids": []})

    statements: list[dict] = []
    blocks: list[dict] = []
    seen_ids: set[str] = set()
    seen_blocks: set[str] = set()
    for section in sections:
        body_start = section["start_line"] + (1 if section["level"] else 0)
        if (body_start <= section["end_line"]
                and SETEXT.match(lines[body_start - 1] or "")):
            body_start += 1
        section["block_ids"] = []
        block_occurrence: dict[str, int] = {}
        for a, b, text, block_reason in split_blocks(lines, body_start, section["end_line"]):
            normalized = re.sub(r"\s+", " ", text).strip()
            # Position is provenance, not identity: moving the same text by a
            # blank line must not renumber its block or its statements.
            occurrence = block_occurrence.get(normalized, 0) + 1
            block_occurrence[normalized] = occurrence
            block_base = "BLOCK-" + hashlib.sha256(
                f"{section['section_id']}\n{occurrence}\n{normalized}".encode("utf-8")).hexdigest()[:12]
            block_id = block_base
            n = 2
            while block_id in seen_blocks:
                block_id = f"{block_base}-{n}"
                n += 1
            seen_blocks.add(block_id)
            header = _table_header_for(lines, a, b)
            table_ref = _table_reference_only(text, header) if not block_reason else False
            cls = None if (block_reason or table_ref) else classify(text)
            reason = block_reason or ("TABLE_REFERENCE" if table_ref else
                                      (None if cls else exclusion_reason(text, section, a, b)))
            if reason:
                blocks.append({
                    "block_id": block_id,
                    "section_id": section["section_id"],
                    "line_start": a, "line_end": b,
                    "text": normalized,
                    "text_truncated": False,
                    "text_sha256": sha_text(normalized),
                    "source_locator": f"{(display or prd_path.as_posix())}#L{a}-L{b}",
                    "disposition": "EXCLUDED",
                    "exclude_reason": reason,
                    "statement_id": None,
                    "class": None,
                    "classification": "EXCLUDED",
                })
                section["block_ids"].append(block_id)
                continue
            if not cls:
                cls = "UNCLASSIFIED"
            row_cells = (_table_cells(normalized, keep_empty=True)
                         if normalized.lstrip().startswith("|") else [])
            matrix_row = ({header[i]: row_cells[i][2] for i in range(len(header))}
                          if _matrix_table(header, row_cells) else None)
            clauses = split_clauses(normalized, header)
            inherited = cls if cls in {"MUST", "SHOULD", "COULD", "DECISION", "ASSUMPTION"} else None
            locator = f"{(display or prd_path.as_posix())}#L{a}-L{b}"
            statement_ids: list[str] = []
            clause_classes: list[str] = []
            for index, (clause_start, clause_end, clause_text) in enumerate(clauses):
                clause_cls = classify(clause_text)
                if clause_cls is None:
                    clause_cls = inherited or "UNCLASSIFIED"
                clause_classes.append(clause_cls)
                if len(clauses) == 1:
                    base = "REQ-" + hashlib.sha256(
                        f"{section['section_id']}\n{normalized}".encode("utf-8")).hexdigest()[:12]
                else:
                    # The obligation's identity is its section, position in the
                    # block and text; the block's line range is provenance and
                    # must not renumber existing assignments when text moves.
                    base = "REQ-" + hashlib.sha256(
                        f"{section['section_id']}\n{index}\n{clause_text}"
                        .encode("utf-8")).hexdigest()[:12]
                sid = base
                n = 2
                while sid in seen_ids:
                    sid = f"{base}-{n}"
                    n += 1
                seen_ids.add(sid)
                statement = {
                    "statement_id": sid,
                    "block_id": block_id,
                    "section_id": section["section_id"],
                    "class": clause_cls,
                    "classification": "AUTO_CONFIDENT" if clause_cls != "UNCLASSIFIED" else "REVIEW_REQUIRED",
                    "text": clause_text,
                    "text_truncated": False,
                    "text_sha256": sha_text(clause_text),
                    "source_locator": locator if len(clauses) == 1 else f"{locator}#clause-{index + 1}",
                    "line_start": a, "line_end": b,
                    "obligation_index": index,
                    "obligation_count": len(clauses),
                    "text_span": [clause_start, clause_end],
                    "task_id": "UNASSIGNED",
                    "case_ids": [],
                }
                if matrix_row:
                    # Keep the subject→grant relation that a flat text slice
                    # alone cannot show (role names live in the header).
                    statement["table_columns"] = list(header or [])
                    statement["table_row"] = matrix_row
                statements.append(statement)
                statement_ids.append(sid)
            unique = sorted(set(clause_classes))
            block_cls = unique[0] if len(unique) == 1 else "MIXED"
            block_classification = (
                "AUTO_CONFIDENT" if block_cls not in {"UNCLASSIFIED", "MIXED"}
                else "MIXED" if block_cls == "MIXED" else "REVIEW_REQUIRED")
            blocks.append({
                "block_id": block_id,
                "section_id": section["section_id"],
                "line_start": a, "line_end": b,
                "text": normalized,
                "text_truncated": False,
                "text_sha256": sha_text(normalized),
                "source_locator": locator,
                "disposition": "STATEMENT",
                "exclude_reason": None,
                "statement_id": statement_ids[0],
                "statement_ids": statement_ids,
                "obligation_count": len(statement_ids),
                "class": block_cls,
                "classes": clause_classes,
                "classification": block_classification,
            })
            section["block_ids"].append(block_id)
    return sections, statements, blocks, total


def ledger_problems(source_text: str, display: str, blocks: list,
                    statements: list | None = None,
                    schema_version: str | None = None) -> list[str]:
    """Prove that a block ledger is the deterministic parse of its source.

    A ledger may add reviewer decisions (a statement changed to EXCLUDED with
    ``excluded_by=REVIEW``), but it can never omit, add, retarget or rewrite a
    source block. Both ``build_plan`` and ``onepack`` call this, so a ledger
    pruned *before* compilation cannot pass either gate. The source digest alone
    proves the file is unchanged, not that the ledger covers it.
    """
    problems: list[str] = []
    _, _, expected, _ = parse(Path(display or "PRD.md"), display, source_text)
    actual: dict[str, dict] = {}
    for block in blocks:
        if not isinstance(block, dict):
            problems.append("non-object block in ledger")
            continue
        bid = str(block.get("block_id") or "")
        if not bid:
            problems.append("block without block_id")
            continue
        if bid in actual:
            problems.append(f"duplicate block {bid}")
            continue
        actual[bid] = block
    expected_ids = {b["block_id"] for b in expected}
    for want in expected:
        bid = want["block_id"]
        got = actual.get(bid)
        if got is None:
            problems.append(
                f"source block {bid} (lines {want['line_start']}-{want['line_end']}) is missing from the ledger")
            continue
        disposition = str(got.get("disposition") or "").upper()
        review_excluded = (disposition == "EXCLUDED"
                           and str(got.get("excluded_by") or "") == "REVIEW")
        keys = ["section_id", "line_start", "line_end", "text_sha256",
                "text", "text_truncated", "source_locator"]
        if not review_excluded:
            keys += ["obligation_count"]
        for key in keys:
            if got.get(key) != want.get(key):
                problems.append(f"block {bid}: {key} differs from the source")
        if want["disposition"] == "STATEMENT":
            if disposition == "STATEMENT":
                continue
            if disposition == "EXCLUDED" and str(got.get("excluded_by") or "") == "REVIEW":
                problems.extend(f"block {bid}: {item}"
                                for item in exclusion_fields_problems(got))
                original = got.get("original_statement_ids")
                source_ids = want.get("statement_ids")
                if not isinstance(source_ids, list) or not source_ids:
                    source_ids = [want.get("statement_id")] if want.get("statement_id") else []
                if isinstance(original, list):
                    if len(original) != int(want.get("obligation_count") or 0):
                        problems.append(
                            f"block {bid}: review exclusion did not record all source obligations")
                    if [str(x) for x in original] != [str(x) for x in source_ids]:
                        problems.append(
                            f"block {bid}: review exclusion original_statement_ids do not match the source")
                expected_normative = bool(set(want.get("classes") or [])
                                          & {"MUST", "SHOULD", "COULD"})
                if got.get("was_normative") is not expected_normative:
                    problems.append(
                        f"block {bid}: review exclusion was_normative differs from source")
                continue
            problems.append(
                f"block {bid}: the source statement is neither live nor covered by a review exclusion")
        else:
            if disposition != "EXCLUDED":
                problems.append(f"block {bid}: the source non-business block is not EXCLUDED")
    for bid in sorted(set(actual) - expected_ids):
        problems.append(f"block {bid} does not exist in the source")
    if statements is not None:
        source_lines = source_text.splitlines()
        by_id = {str(s.get("statement_id")): s for s in statements if isinstance(s, dict)}
        claimed: set[str] = set()
        for block in actual.values():
            if str(block.get("disposition") or "").upper() != "STATEMENT":
                continue
            sids = block.get("statement_ids")
            if not isinstance(sids, list) or not sids:
                sids = [block.get("statement_id")] if block.get("statement_id") else []
            header = _table_header_for(source_lines, int(block.get("line_start") or 0),
                                       int(block.get("line_end") or 0))
            expected_clauses = [row[2] for row in split_clauses(
                str(block.get("text") or ""), header)]
            rows = [by_id.get(str(sid)) for sid in sids]
            actual_clauses = [str((row or {}).get("text") or "") for row in rows]
            if actual_clauses != expected_clauses:
                problems.append(
                    f"block {block.get('block_id')}: statement clauses differ from the source parse")
            classes = [str((row or {}).get("class") or "").upper() for row in rows]
            unique = sorted(set(classes))
            aggregate = unique[0] if len(unique) == 1 else "MIXED"
            if str(block.get("class") or "").upper() != aggregate:
                problems.append(
                    f"block {block.get('block_id')}: aggregate class differs from its statements")
            if block.get("classes") not in (None, classes):
                problems.append(
                    f"block {block.get('block_id')}: classes list differs from its statements")
            for sid_raw in sids:
                sid = str(sid_raw)
                claimed.add(sid)
                statement = by_id.get(sid)
                if statement is None:
                    problems.append(f"block {block.get('block_id')} names missing statement {sid}")
                    continue
                if str(statement.get("block_id") or "") != str(block.get("block_id") or ""):
                    problems.append(f"statement {sid} points at a different block than {block.get('block_id')}")
                for key in ("text_truncated", "section_id", "line_start", "line_end"):
                    if statement.get(key) != block.get(key):
                        problems.append(f"statement {sid}: {key} differs from its source block")
                clause = str(statement.get("text") or "")
                if clause and clause not in str(block.get("text") or ""):
                    problems.append(f"statement {sid}: text is not a clause of its source block")
                if str(statement.get("text_sha256") or "") != sha_text(clause):
                    problems.append(f"statement {sid}: text_sha256 does not match its clause")
                span = statement.get("text_span")
                if span is None and (statement.get("obligation_count") is not None
                                     or schema_version == "1.2"):
                    problems.append(f"statement {sid}: text_span is missing")
                elif span is not None:
                    block_text = str(block.get("text") or "")
                    if (not isinstance(span, list) or len(span) != 2
                            or not all(isinstance(x, int) for x in span)
                            or not (0 <= span[0] <= span[1] <= len(block_text))
                            or block_text[span[0]:span[1]].strip() != clause):
                        problems.append(f"statement {sid}: text_span does not match its clause")
                if str(statement.get("source_locator") or "") not in {
                        str(block.get("source_locator") or ""), ""} and not str(
                        statement.get("source_locator") or "").startswith(
                        str(block.get("source_locator") or "") + "#clause-"):
                    problems.append(f"statement {sid}: source_locator is not within its source block")
        for sid in sorted(set(by_id) - claimed):
            problems.append(f"statement {sid} is not owned by any statement block")
    return problems


def range_problems(source_text: str, sections: list, ranges: list) -> list[str]:
    """Verify the chunk ledger against the source and section map.

    Each range must hash to the source lines it claims, name exactly the
    sections it overlaps, and the ranges together must cover every line. The
    builder emits one range per section; a reviewer may chunk a large section,
    but the digest and section ids still have to be true.
    """
    problems: list[str] = []
    lines = source_text.splitlines()
    total = len(lines)
    section_rows = [s for s in sections if isinstance(s, dict)
                    and isinstance(s.get("start_line"), int) and isinstance(s.get("end_line"), int)]
    intervals: list[tuple[int, int]] = []
    for index, row in enumerate(ranges):
        if not isinstance(row, dict):
            problems.append(f"range {index}: not an object")
            continue
        a, b = row.get("start_line"), row.get("end_line")
        if (not isinstance(a, int) or isinstance(a, bool)
                or not isinstance(b, int) or isinstance(b, bool)
                or a < 1 or a > b or b > total):
            problems.append(f"range {index}: invalid {a!r}..{b!r} for {total} lines")
            continue
        expected = sha_text("\n".join(lines[a - 1:b]))
        if str(row.get("digest") or "") != expected:
            problems.append(f"range {index}: digest does not match source lines {a}-{b}")
        ids = row.get("section_ids")
        if not isinstance(ids, list) or not ids or any(not str(x) for x in ids):
            problems.append(f"range {index}: section_ids must be a non-empty list")
        else:
            known = {str(s.get("section_id")) for s in section_rows}
            unknown = sorted({str(x) for x in ids} - known)
            if unknown:
                problems.append(f"range {index}: unknown section_ids {unknown[:4]}")
            overlapping = sorted(str(s.get("section_id")) for s in section_rows
                                 if s["start_line"] <= b and s["end_line"] >= a)
            if sorted({str(x) for x in ids}) != overlapping:
                problems.append(
                    f"range {index}: section_ids do not match the sections in {a}-{b}")
        intervals.append((a, b))
    if total:
        intervals.sort()
        cursor = 1
        hole = False
        for a, b in intervals:
            if b < cursor:
                continue
            if a > cursor:
                problems.append(f"processed_ranges leave lines {cursor}-{a - 1} uncovered")
                hole = True
                break
            cursor = max(cursor, b + 1)
        if not hole and cursor <= total:
            problems.append(f"processed_ranges leave lines {cursor}-{total} uncovered")
    return problems


EXCLUSION_DECISIONS = {"DEFERRED", "REJECTED", "NOT_REQUIREMENT", "DUPLICATE", "MERGED"}


def exclusion_fields_problems(block: dict) -> list[str]:
    """A review exclusion must retain who decided it and what it covered."""
    problems: list[str] = []
    if str(block.get("excluded_by") or "") != "REVIEW":
        return ["review-excluded block is missing excluded_by=REVIEW"]
    if not str(block.get("exclude_reason") or "").strip():
        problems.append("review exclusion has no reason")
    if not str(block.get("exclusion_owner") or "").strip():
        problems.append("review exclusion has no owner")
    decision = str(block.get("exclusion_decision") or "").upper()
    if decision not in EXCLUSION_DECISIONS:
        problems.append(f"review exclusion decision={decision or 'MISSING'} is not one of {sorted(EXCLUSION_DECISIONS)}")
    original = block.get("original_statement_ids")
    if not isinstance(original, list) or not original:
        problems.append("review exclusion has no original_statement_ids")
    if not isinstance(block.get("was_normative"), bool):
        problems.append("review exclusion has no boolean was_normative")
    original_class = str(block.get("original_class") or "").upper()
    if original_class and original_class not in CLASSES | {"MIXED"}:
        problems.append(f"review exclusion original_class={original_class!r} is invalid")
    return problems


def _no_duplicate_keys(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise ValueError(f"duplicate key {key!r}")
        out[key] = value
    return out


def apply_assignments(statements: list[dict], doc: dict) -> list[str]:
    errors: list[str] = []
    if not isinstance(doc, dict):
        return ["assignments must be an object"]
    rows = doc.get("statements", {})
    if rows is None:
        rows = {}
    if not isinstance(rows, dict):
        return ["assignments.statements must be an object"]
    if not rows and not doc.get("exclusions") and not doc.get("empty_review"):
        return ["assignments must contain statements, exclusions, or an explicit empty_review"]
    by_id = {s["statement_id"]: s for s in statements}
    for sid, patch in rows.items():
        target = by_id.get(str(sid))
        if not target:
            errors.append(f"unknown statement {sid}")
            continue
        if not isinstance(patch, dict):
            errors.append(f"{sid}: assignment is not an object")
            continue
        cls = patch.get("class")
        if cls is not None and str(cls).upper() not in CLASSES:
            errors.append(f"{sid}: invalid class {cls!r}")
        elif cls is not None:
            new_class = str(cls).upper()
            original = str(target.get("class") or "").upper()
            blocked = False
            if original == "MUST" and new_class != "MUST":
                reason = str(patch.get("reason") or patch.get("decision") or "").strip()
                owner = str(patch.get("owner") or patch.get("reviewer") or "").strip()
                if not reason or not owner:
                    errors.append(
                        f"{sid}: MUST downgrade to {new_class} requires reason/decision and owner/reviewer")
                    blocked = True
                else:
                    target["original_class"] = original
                    target["class_decision"] = {"class": new_class, "reason": reason,
                                                "owner": owner}
            elif original and original != new_class:
                target["original_class"] = original
            if not blocked:
                target["class"] = new_class
                target["classification"] = "REVIEWED"
        if "task_id" in patch:
            target["task_id"] = str(patch.get("task_id") or "UNASSIGNED")
        if "case_ids" in patch:
            cids = patch.get("case_ids")
            if not isinstance(cids, list):
                errors.append(f"{sid}: case_ids must be a list")
            else:
                clean = [str(c) for c in cids if str(c)]
                if len(clean) != len(set(clean)):
                    errors.append(f"{sid}: duplicate case_ids within one statement")
                target["case_ids"] = clean
    return errors


def apply_exclusions(blocks: list[dict], statements: list[dict], sections: list[dict],
                     doc: dict) -> list[str]:
    """Reviewer exclusions: every excluded block must carry an explicit reason.

    Normative or optional commitments (MUST/SHOULD/COULD) require an owner and a
    decision, and an already-assigned statement cannot be silently discarded by
    an exclusion.
    """
    errors: list[str] = []
    rows = doc.get("exclusions") if isinstance(doc, dict) else None
    if rows is None:
        return errors
    if not isinstance(rows, dict):
        return ["exclusions must be a block_id -> reason object"]
    by_block = {b["block_id"]: b for b in blocks}
    by_section = {s["section_id"]: s for s in sections}
    statement_by_id = {str(s.get("statement_id")): s for s in statements}
    decisions = {"DEFERRED", "REJECTED", "NOT_REQUIREMENT", "DUPLICATE", "MERGED"}
    for block_id, value in rows.items():
        block = by_block.get(str(block_id))
        if not block:
            errors.append(f"unknown block {block_id}")
            continue
        reason = ""
        owner = ""
        decision = ""
        if isinstance(value, dict):
            reason = str(value.get("reason") or "").strip()
            owner = str(value.get("owner") or "").strip()
            decision = str(value.get("decision") or "").strip().upper()
        elif isinstance(value, str):
            reason = value.strip()
        else:
            errors.append(f"{block_id}: exclusion must be a string or object")
            continue
        if not reason or len(reason) > 500:
            errors.append(f"{block_id}: exclusion reason must be a non-empty string <=500 chars")
            continue
        sids = block.get("statement_ids")
        if not isinstance(sids, list) or not sids:
            sids = [block.get("statement_id")] if block.get("statement_id") else []
        sids = [str(x) for x in sids if str(x)]
        rows_for_block = [statement_by_id[sid] for sid in sids if sid in statement_by_id]
        original_classes = {str(s.get("class") or "").upper() for s in rows_for_block}
        if not original_classes:
            original_classes = {str(block.get("class") or "").upper()}
        if any(
                str(statement.get("task_id") or "UNASSIGNED") != "UNASSIGNED"
                or statement.get("case_ids")
                or str(statement.get("classification") or "") == "REVIEWED"
                for statement in rows_for_block):
            errors.append(f"{block_id}: statement is assigned and cannot be excluded; resolve the conflict first")
            continue
        if original_classes & {"MUST", "SHOULD", "COULD"}:
            if not owner or decision not in decisions:
                errors.append(f"{block_id}: MUST/SHOULD/COULD exclusion requires owner and decision {sorted(decisions)}")
                continue
        if rows_for_block:
            statements[:] = [s for s in statements
                             if str(s.get("statement_id")) not in set(sids)]
            section = by_section.get(str(block.get("section_id")))
            if section:
                section["statement_ids"] = [x for x in section.get("statement_ids") or []
                                            if str(x) not in set(sids)]
        existing = str(block.get("exclude_reason") or "").strip()
        block["original_class"] = block.get("class")
        block["original_statement_id"] = block.get("statement_id")
        block["original_statement_ids"] = list(sids)
        block["was_normative"] = bool(original_classes & {"MUST", "SHOULD"})
        block["disposition"] = "EXCLUDED"
        block["exclude_reason"] = (existing + "; reviewer: " + reason) if existing else reason
        block["excluded_by"] = "REVIEW"
        block["exclusion_owner"] = owner or None
        block["exclusion_decision"] = decision or None
        block["classification"] = "REVIEW_EXCLUDED"
        block["statement_id"] = None
        block["statement_ids"] = []
        block["obligation_count"] = 0
        block["class"] = None
    return errors


def coverage(statements: list[dict], section_ids: set[str],
             blocks: list[dict] | None = None) -> dict:
    out = {"must_total": 0, "must_assigned": 0, "must_with_case": 0,
           "should_total": 0, "could_total": 0, "non_goal_total": 0,
           "open_total": 0, "unclassified": 0, "orphan": 0}
    keys = {"MUST": "must_total", "SHOULD": "should_total", "COULD": "could_total",
            "NON_GOAL": "non_goal_total", "OPEN": "open_total"}
    for st in statements:
        cls = str(st.get("class") or "").upper()
        if cls not in CLASSES:
            out["unclassified"] += 1
        elif cls == "UNCLASSIFIED":
            out["unclassified"] += 1
        elif cls in keys:
            out[keys[cls]] += 1
        if str(st.get("section_id")) not in section_ids:
            out["orphan"] += 1
        if cls == "MUST":
            task = str(st.get("task_id") or "").upper()
            if task and task != "UNASSIGNED":
                out["must_assigned"] += 1
            if any(str(c).upper() != "UNASSIGNED" for c in (st.get("case_ids") or [])):
                out["must_with_case"] += 1
    if blocks is not None:
        statement_class = {str(s.get("statement_id")): str(s.get("classification") or "")
                           for s in statements if isinstance(s, dict)}
        by_statement = {str(s.get("statement_id")): s for s in statements if isinstance(s, dict)}
        out["blocks_total"] = len(blocks)
        out["blocks_statements"] = sum(1 for b in blocks if b.get("disposition") == "STATEMENT")
        out["blocks_excluded"] = sum(1 for b in blocks if b.get("disposition") == "EXCLUDED")
        def block_statements(block: dict) -> list[dict]:
            sids = block.get("statement_ids")
            if not isinstance(sids, list) or not sids:
                sids = [block.get("statement_id")] if block.get("statement_id") else []
            return [by_statement[str(sid)] for sid in sids if str(sid) in by_statement]
        out["blocks_unclassified"] = sum(
            1 for b in blocks if b.get("disposition") == "STATEMENT"
            and any(str(s.get("class") or "").upper() == "UNCLASSIFIED"
                    for s in block_statements(b)))
        out["blocks_unaccounted"] = sum(
            1 for b in blocks if b.get("disposition") not in {"STATEMENT", "EXCLUDED"})
        out["excluded_without_reason"] = sum(
            1 for b in blocks if b.get("disposition") == "EXCLUDED"
            and not str(b.get("exclude_reason") or "").strip())
        adjudicated = out["blocks_excluded"]
        for block in blocks:
            if block.get("disposition") != "STATEMENT":
                continue
            rows = block_statements(block)
            if rows and all(
                    str(s.get("classification") or "") == "REVIEWED"
                    and str(s.get("class") or "").upper() != "UNCLASSIFIED"
                    for s in rows):
                adjudicated += 1
        out["adjudicated_total"] = adjudicated
        out["blocks_unreviewed"] = max(0, out["blocks_total"] - adjudicated)
        out["coverage_percent"] = (round(100.0 * adjudicated / out["blocks_total"], 2)
                                   if out["blocks_total"] else 0.0)
    return out


def build(root: Path, prd: Path, assignments: Path | None = None,
          allow_outside: bool = False, *, kind: str = "PRD_INDEX",
          meta_key: str = "prd", source_label: str = "PRD") -> dict:
    root = root.resolve()
    errors: list[str] = []
    source_original = ""
    if prd.is_symlink():
        errors.append(f"{source_label} is a symlink: {prd}")
        return {"schema_version": SCHEMA_VERSION, "kind": kind, "input_errors": errors}
    try:
        prd.resolve().relative_to(root)
        rel = prd.resolve().relative_to(root)
    except ValueError:
        if not allow_outside:
            errors.append(f"{source_label} is outside --root: {prd}")
            # Fail before parsing or snapshotting: a rejected outside source
            # must not copy a host file into the package.
            return {"schema_version": SCHEMA_VERSION, "kind": kind,
                    "input_errors": errors}
        rel = prd.resolve()
        source_original = str(prd.resolve())
        # A package that cites an outside source must carry a snapshot; a
        # locator into a machine the reader cannot see is not traceability.
        if prd.is_file():
            dest = root / "CURRENT_SPEC/source" / str(meta_key) / prd.name
            try:
                path_safety.contained_target(root, dest)
                if not dest.is_file() or dest.read_bytes() != prd.read_bytes():
                    path_safety.write_bytes(root, dest, prd.read_bytes())
                prd = dest
                rel = dest.relative_to(root)
            except (OSError, ValueError) as exc:  # noqa: BLE001
                errors.append(f"{source_label} snapshot could not be written: {exc}")
    if not prd.is_file():
        errors.append(f"{source_label} not found: {prd}")
        return {"schema_version": SCHEMA_VERSION, "kind": kind, "input_errors": errors}
    if assignments:
        if not assignments.is_file():
            errors.append(f"assignments not found: {assignments}")
        elif not allow_outside:
            try:
                assignments.resolve().relative_to(root)
            except ValueError:
                errors.append(f"assignments are outside --root: {assignments}")
    try:
        source_text = prd.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{source_label} unreadable: {exc}")
        return {"schema_version": SCHEMA_VERSION, "kind": kind,
                "input_errors": errors}
    if len(source_text.encode("utf-8")) > MAX_SOURCE_BYTES:
        errors.append(f"{source_label} exceeds the {MAX_SOURCE_BYTES} byte source limit")
        return {"schema_version": SCHEMA_VERSION, "kind": kind, "input_errors": errors}
    sections, statements, blocks, total = parse(prd, str(rel), source_text)
    if len(statements) > MAX_STATEMENTS:
        errors.append(f"{source_label} yields {len(statements)} statements; "
                      f"the {MAX_STATEMENTS} statement limit is exceeded")
        return {"schema_version": SCHEMA_VERSION, "kind": kind, "input_errors": errors}
    empty_review = None
    if assignments and assignments.is_file() and not any("assignments" in e for e in errors):
        try:
            doc = json.loads(assignments.read_text(encoding="utf-8-sig"),
                             object_pairs_hook=_no_duplicate_keys)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"assignments unreadable: {exc}")
        else:
            if isinstance(doc, dict) and doc.get("empty_review") is not None:
                row = doc.get("empty_review")
                owner = str(row.get("owner") or "").strip() if isinstance(row, dict) else ""
                reason = str(row.get("reason") or "").strip() if isinstance(row, dict) else ""
                if not owner or not reason:
                    errors.append("empty_review requires owner and reason")
                else:
                    empty_review = {"owner": owner, "reason": reason}
            errors.extend(apply_assignments(statements, doc))
            errors.extend(apply_exclusions(blocks, statements, sections, doc))
            statement_class = {str(s.get("statement_id")): s for s in statements}
            for block in blocks:
                if block.get("disposition") != "STATEMENT":
                    continue
                sids = block.get("statement_ids")
                if not isinstance(sids, list) or not sids:
                    sids = [block.get("statement_id")] if block.get("statement_id") else []
                rows = [statement_class[str(sid)] for sid in sids
                        if str(sid) in statement_class]
                if not rows:
                    continue
                classes = [str(s.get("class") or "").upper() for s in rows]
                block["classes"] = classes
                unique = sorted(set(classes))
                block["class"] = unique[0] if len(unique) == 1 else "MIXED"
                block["classification"] = (
                    "AUTO_CONFIDENT" if block["class"] not in {"UNCLASSIFIED", "MIXED"}
                    else "MIXED" if block["class"] == "MIXED" else "REVIEW_REQUIRED")
                if all(str(s.get("classification") or "") == "REVIEWED" for s in rows):
                    block["classification"] = "REVIEWED"
    if not any(block.get("disposition") == "STATEMENT" for block in blocks) and not empty_review:
        label = "business statements" if source_label == "PRD" else "statements"
        errors.append(f"{source_label} has no {label}; declare an explicit empty_review with owner and reason")
    source_lines = source_text.splitlines()
    processed = []
    for section in sections:
        a, b = section.get("start_line"), section.get("end_line")
        if isinstance(a, int) and isinstance(b, int) and 1 <= a <= b <= total:
            processed.append({
                "start_line": a, "end_line": b,
                "section_ids": [section["section_id"]],
                "digest": section.get("sha256") or sha_text("\n".join(source_lines[a - 1:b])),
            })
    cov = coverage(statements, {s["section_id"] for s in sections}, blocks)
    index = {
        "schema_version": SCHEMA_VERSION,
        "block_parser": BLOCK_PARSER,
        "kind": kind,
        meta_key: {"path": str(rel), "sha256": sha_text(source_text),
                   "digest": sha_text(source_text), "lines": total,
                   **({"source_snapshot": True, "original_path": source_original}
                      if source_original else {})},
        "sections": sections,
        "statements": statements,
        "blocks": blocks,
        "processed_ranges": processed,
        "coverage": cov,
        "summary": dict(cov),
    }
    if empty_review:
        index["empty_review"] = empty_review
    if errors:
        index["input_errors"] = errors
    return index


def atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, tmp = tempfile.mkstemp(prefix=path.name + ".", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=".")
    ap.add_argument("--prd", default="docs/prd/PRD.md")
    ap.add_argument("--assignments")
    ap.add_argument("--allow-outside-root", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--derived-view", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if args.check and args.write:
        print(json.dumps({"result": "FAIL", "error": "CHECK_WRITE_CONFLICT",
                          "fix": "Run --check or --write, not both."}, ensure_ascii=False, indent=2))
        return 1
    root = Path(args.root).resolve()
    if args.write and (root / "EXECUTION/SOURCE_INDEX").is_dir() and not args.derived_view:
        print(json.dumps({"result": "FAIL", "error": "LEGACY_BUILDER_READ_ONLY",
                          "fix": "Use build_source_index.py; legacy index writes are read-compatible only."},
                         ensure_ascii=False, indent=2))
        return 1
    prd = Path(args.prd) if Path(args.prd).is_absolute() else root / args.prd
    assignments = None
    if args.assignments:
        assignments = Path(args.assignments)
        if not assignments.is_absolute():
            assignments = root / assignments
    index = build(root, prd, assignments, args.allow_outside_root)
    if index.get("input_errors"):
        print(json.dumps({"result": "FAIL", "error": "PRD_INDEX_INPUT_INVALID",
                          "errors": index["input_errors"]}, ensure_ascii=False, indent=2))
        return 1
    out = root / "EXECUTION/PRD_INDEX.json"
    if args.check:
        old = None
        if out.is_file():
            try:
                old = json.loads(out.read_text(encoding="utf-8"))
            except Exception:
                old = None
        same = old == index
        print(json.dumps({"result": "ALIGNED" if same else "STALE", "path": "EXECUTION/PRD_INDEX.json",
                          "sections": len(index["sections"]), "statements": len(index["statements"]),
                          "coverage": index["coverage"]}, ensure_ascii=False, indent=2))
        return 0 if same else 1
    text = json.dumps(index, ensure_ascii=False, indent=2) + "\n"
    if args.write:
        try:
            path_safety.contained_target(root, out)
            atomic_write(out, text)
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"result": "FAIL", "error": "PRD_INDEX_WRITE_FAILED",
                              "detail": str(exc)}, ensure_ascii=False, indent=2))
            return 1
    print(json.dumps({"result": "WRITTEN" if args.write else "PREVIEW",
                      "path": "EXECUTION/PRD_INDEX.json",
                      "sections": len(index["sections"]), "statements": len(index["statements"]),
                      "coverage": index["coverage"]}, ensure_ascii=False, indent=2))
    return 0


def self_test() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        prd = root / "docs/prd/PRD.md"
        prd.parent.mkdir(parents=True)
        prd.write_text(
            "﻿# Demo PRD\n\n"
            "Intro without a normative word.\n\n"
            "## Scope\n\n"
            "- The system must keep one owner per order.\n"
            "- Users should see a receipt.\n"
            "- Users may export a CSV.\n"
            "- Mustard and PermissionRequired and not required are not modals.\n"
            "- 不能把未审核的建议当成需求。\n"
            "- 建议优先使用真实合同。\n\n"
            "```\nThis must not be extracted inside a fence.\n```\n\n"
            "~~~\nNor may this tilde fence line.\n~~~\n\n"
            "## Non-goals\n\n"
            "- 非目标：不做直播。\n\n"
            "## Open\n\n"
            "- 待定：结算周期。\n\n"
            "## 禁止项\n\n"
            "- 严禁伪造支付成功。\n",
            encoding="utf-8")
        # BOM must not hide the first heading.
        index = build(root, prd)
        assert index["prd"]["lines"] == prd.read_text(encoding="utf-8-sig").count("\n")
        assert len(index["sections"]) == 5, index["sections"]
        assert all(s["status"] == "EXTRACTED" for s in index["sections"])
        classes = {s["class"] for s in index["statements"]}
        assert "MUST" in classes and "SHOULD" in classes and "COULD" in classes
        assert "NON_GOAL" in classes and "OPEN" in classes and "UNCLASSIFIED" in classes
        texts = " ".join(s["text"] for s in index["statements"])
        assert "fence" not in texts and "tilde fence line" not in texts
        auto = " ".join(s["text"] for s in index["statements"] if s["class"] in {"MUST", "SHOULD", "COULD"})
        assert "Mustard" not in auto and "PermissionRequired" not in auto and "not required" not in auto
        assert any("PermissionRequired" in s["text"] and s["class"] == "UNCLASSIFIED"
                   for s in index["statements"])
        assert "建议优先" in texts and "不能把" in texts
        assert index["coverage"]["must_total"] >= 2
        assert index["coverage"]["unclassified"] >= 2
        assert index["coverage"]["orphan"] == 0
        assert index["prd"]["digest"] == index["prd"]["sha256"]
        assert index["block_parser"] == BLOCK_PARSER
        assert index["blocks"], "every non-empty block must be in the ledger"
        assert all(b["disposition"] in {"STATEMENT", "EXCLUDED"} for b in index["blocks"])
        assert all(b.get("exclude_reason") for b in index["blocks"]
                   if b["disposition"] == "EXCLUDED")
        assert index["coverage"]["blocks_total"] == len(index["blocks"])
        assert index["coverage"]["blocks_unaccounted"] == 0
        assert index["coverage"]["excluded_without_reason"] == 0
        assert (index["coverage"]["blocks_statements"]
                + index["coverage"]["blocks_excluded"] == index["coverage"]["blocks_total"])
        ranges = index["processed_ranges"]
        assert ranges and ranges[0]["start_line"] == 1
        assert ranges[-1]["end_line"] == index["prd"]["lines"]
        assert all(r.get("section_ids") and r.get("digest") for r in ranges)
        for cur, nxt in zip(ranges, ranges[1:]):
            assert cur["end_line"] + 1 == nxt["start_line"], (cur, nxt)
        assert all(s.get("sha256") for s in index["sections"])
        # The ledger is exactly the deterministic parse of the source.
        source = prd.read_text(encoding="utf-8-sig")
        display = str(index["prd"]["path"])
        assert ledger_problems(source, display, index["blocks"], index["statements"]) == []
        pruned = [b for b in index["blocks"] if b["disposition"] != "STATEMENT"]
        assert ledger_problems(source, display, pruned)
        assert range_problems(source, index["sections"], index["processed_ranges"]) == []
        bad_ranges = json.loads(json.dumps(index["processed_ranges"]))
        bad_ranges[0]["digest"] = "sha256:" + "0" * 64
        assert range_problems(source, index["sections"], bad_ranges)
        forged_blocks = json.loads(json.dumps(index["blocks"]))
        forged_blocks[0]["text"] = "伪造的块文本"
        assert any("text differs" in p
                   for p in ledger_problems(source, display, forged_blocks, index["statements"]))
        forged_statements = json.loads(json.dumps(index["statements"]))
        forged_statements[0]["text"] = "伪造的语句文本"
        assert any(("not a clause" in p) or ("text_sha256" in p)
                   for p in ledger_problems(source, display, index["blocks"], forged_statements))
        assert classify("May 2026") is None
        assert classify("may 2026") is None
        # No modal is not "no requirement": plain business prose must be
        # UNCLASSIFIED and review-required, never dropped.
        prose = root / "docs/prd/PRD2.md"
        prose.write_text(
            "# Orders\n\n"
            "用户提交订单后扣减库存。\n\n"
            "系统记录支付流水。\n\n"
            "订单取消时释放库存。\n\n"
            "作者：业务组\n",
            encoding="utf-8")
        pidx = build(root, prose)
        normalized = [s["text"] for s in pidx["statements"]]
        assert "用户提交订单后扣减库存。" in normalized
        assert "系统记录支付流水。" in normalized
        assert "订单取消时释放库存。" in normalized
        assert all(s["class"] == "UNCLASSIFIED" for s in pidx["statements"]
                   if s["text"] in normalized)
        meta = [b for b in pidx["blocks"] if b["text"].startswith("作者")]
        assert meta and meta[0]["disposition"] == "EXCLUDED"
        assert meta[0]["exclude_reason"] == "METADATA"
        assert pidx["coverage"]["blocks_unreviewed"] >= 3
        # A metadata/reference prefix never licenses the prose after it on the
        # same line; the whole line must be a value or a pure pointer.
        same = root / "docs/prd/PRD4.md"
        same.write_text(
            "# Docs\n\n作者：业务组，系统记录支付流水。\n\n"
            "参见：附录 A，订单取消时释放库存。\n\n"
            "Author: system records payments\n\n"
            "作者：系统记录支付流水\n\n"
            "作者：业务组\n\n参见附录A。\n", encoding="utf-8")
        sameidx = build(root, same)
        same_text = {s["text"]: s["class"] for s in sameidx["statements"]}
        assert same_text.get("作者：业务组，系统记录支付流水。") == "UNCLASSIFIED", same_text
        assert same_text.get("参见：附录 A，订单取消时释放库存。") == "UNCLASSIFIED", same_text
        assert same_text.get("Author: system records payments") == "UNCLASSIFIED", same_text
        assert same_text.get("作者：系统记录支付流水") == "UNCLASSIFIED", same_text
        same_blocks = {(b["text"], b["exclude_reason"]) for b in sameidx["blocks"]}
        assert ("作者：业务组", "METADATA") in same_blocks
        assert ("参见附录A。", "REFERENCE_ONLY") in same_blocks
        setext = root / "docs/prd/PRD3.md"
        setext.write_text("Title\n=====\n\n系统记录支付流水。\n", encoding="utf-8")
        sidx = build(root, setext)
        assert all("=====" not in s["text"] for s in sidx["statements"])
        assert any(s["text"] == "系统记录支付流水。" for s in sidx["statements"])
        # Horizontal rules and 1-3-space ATX headings are structure, never
        # requirements; an indented heading still starts a section.
        struct = root / "docs/prd/PRD5.md"
        struct.write_text(
            "# H\n\n=====\n\n***\n\n___\n\n  ## Scope\n\n系统必须记录流水。\n",
            encoding="utf-8")
        structidx = build(root, struct)
        struct_texts = {s["text"] for s in structidx["statements"]}
        assert "=====" not in struct_texts and "***" not in struct_texts and "___" not in struct_texts
        reasons = {b["exclude_reason"] for b in structidx["blocks"]}
        assert "STRUCTURAL_MARKDOWN" in reasons
        assert any(sec["title"] == "Scope" for sec in structidx["sections"]), structidx["sections"]
        must = next(s for s in index["statements"] if s["class"] == "MUST")
        assignments = root / "assign.json"
        assignments.write_text(json.dumps({"statements": {
            must["statement_id"]: {"task_id": "T00", "case_ids": ["A-T00-1"]}}}), encoding="utf-8")
        assigned = build(root, prd, assignments)
        assert assigned["coverage"]["must_assigned"] >= 1
        assert assigned["coverage"]["must_with_case"] >= 1
        bad = build(root, prd, Path(td) / "missing.json")
        assert bad.get("input_errors"), "a supplied but missing assignments file must fail"
        dup = root / "dup.json"
        dup.write_text(json.dumps({"statements": {
            must["statement_id"]: {"case_ids": ["A-1", "A-1"]}}}), encoding="utf-8")
        assert build(root, prd, dup).get("input_errors")
        empty = root / "empty.md"
        empty.write_text("", encoding="utf-8")
        assert build(root, empty).get("input_errors")
        # A PRD with no business statement cannot pass silently; an explicit
        # owner/reason empty review is the one recorded alternative.
        only_code = root / "docs/prd/CODE.md"
        only_code.write_text("# C\n\n```\n必须记录流水。\n```\n", encoding="utf-8")
        assert build(root, only_code).get("input_errors")
        empty_review = root / "empty-review.json"
        empty_review.write_text(json.dumps(
            {"empty_review": {"owner": "pm", "reason": "front matter only"}}), encoding="utf-8")
        code_review = build(root, only_code, empty_review)
        assert not code_review.get("input_errors"), code_review.get("input_errors")
        assert code_review.get("empty_review", {}).get("owner") == "pm"
        # COULD is optional but still accountable: a bare string cannot defer it.
        could_block = next((b for b in index["blocks"] if b.get("class") == "COULD"), {})
        could_string = root / "could-string.json"
        could_string.write_text(json.dumps(
            {"exclusions": {could_block.get("block_id"): "later"}}), encoding="utf-8")
        assert build(root, prd, could_string).get("input_errors")
        could_ok = root / "could-ok.json"
        could_ok.write_text(json.dumps({"exclusions": {could_block.get("block_id"): {
            "reason": "deferred to v2", "owner": "product", "decision": "DEFERRED"}}}), encoding="utf-8")
        could_build = build(root, prd, could_ok)
        assert not could_build.get("input_errors"), could_build.get("input_errors")
    print("PRD_INDEX SELF-TEST PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
