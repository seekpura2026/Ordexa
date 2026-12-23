"""P3 legacy .xls (OLE2/CFB + BIFF8) importer tests (docs/design/P3-importers.md §16).

Real LibreOffice fixtures live in tests/fixtures/xls/; synthetic CFB/BIFF8 bytes below cover
cell record types, SST CONTINUE/rich-text, sheets, CFB variants and malformed inputs.
"""
import hashlib
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

from support import REPO, ProjectCase

sys.path.insert(0, str(REPO))
from ordexa import importers, intake, secrets, verify  # noqa: E402
from ordexa.errors import OrdexaError  # noqa: E402

FIX = REPO / "tests" / "fixtures" / "xls"
SECRET = "AKIA" + "ABCDEFGHIJKLMNOP"
SIG = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
END, FREE, DIFSECT, FATSECT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFC, 0xFFFFFFFD


def error_of(data, rel="t.xls"):
    with unittest.TestCase().assertRaises(OrdexaError) as cm:
        importers.parse(rel, data, "t")
    return cm.exception.findings[0]


def rec(rid, body=b""):
    return struct.pack("<HH", rid, len(body)) + body


def xl_str(text, high=None, flags=None):
    if high is None:
        high = any(ord(ch) > 255 for ch in text)
    raw = text.encode("utf-16le") if high else text.encode("latin-1")
    if flags is None:
        flags = 1 if high else 0
    return struct.pack("<HB", len(text), flags) + raw


def sst_entry(text, high=None, runs=0, ext=b""):
    if high is None:
        high = any(ord(ch) > 255 for ch in text)
    raw = text.encode("utf-16le") if high else text.encode("latin-1")
    flags = (1 if high else 0) | (8 if runs else 0) | (4 if ext else 0)
    out = struct.pack("<HB", len(text), flags)
    if runs:
        out += struct.pack("<H", runs)
    if ext:
        out += struct.pack("<I", len(ext))
    return out + raw + b"\x01\x00\x00\x00" * runs + ext


def sst_records(strings):
    body = struct.pack("<II", len(strings), len(strings)) + b"".join(sst_entry(s) for s in strings)
    return rec(0x00FC, body)


def short_str(name):
    high = any(ord(ch) > 255 for ch in name)
    raw = name.encode("utf-16le") if high else name.encode("latin-1")
    return struct.pack("<BB", len(name), 1 if high else 0) + raw


def bof(kind):
    return rec(0x0809, struct.pack("<HHHHII", 0x0600, kind, 0x0DBB, 0x07CC, 0, 6))


def eof():
    return rec(0x000A)


def boundsheet(name, position, kind=0, state=0):
    return rec(0x0085, struct.pack("<IBB", position, state, kind) + short_str(name))


def make_workbook(sheets, sst=None, extra_global=b""):
    """(stream, offsets): sheets are (name, records) or (name, records, kind); records exclude BOF/EOF."""
    built = []
    for item in sheets:
        if len(item) == 2:
            name, records, kind, state = item[0], item[1], 0, 0
        elif len(item) == 3:
            name, records, kind, state = item[0], item[1], item[2], 0
        else:
            name, records, kind, state = item
        built.append((name, kind, state, bof(0x0010) + records + eof()))
    body = bytearray(bof(0x0005) + extra_global)
    patches = []
    for name, kind, state, _stream in built:
        patches.append(len(body) + 4)
        body += boundsheet(name, 0, kind, state)
    if sst is not None:
        body += sst
    body += eof()
    out = bytearray(body)
    offsets = []
    for (name, kind, state, stream), patch in zip(built, patches):
        offsets.append(len(out))
        struct.pack_into("<I", out, patch, len(out))
        out += stream
    return bytes(out), offsets


def labelsst(row, col, index):
    return rec(0x00FD, struct.pack("<HHHI", row, col, 15, index))


def label(row, col, text):
    return rec(0x0204, struct.pack("<HHH", row, col, 15) + xl_str(text))


def rstring(row, col, text):
    return rec(0x00D6, struct.pack("<HHH", row, col, 15) + xl_str(text))


def number(row, col, value):
    return rec(0x0203, struct.pack("<HHHd", row, col, 15, value))


def rk_int(value, x100=False):
    return (((value & 0x3FFFFFFF) << 2) | 2 | (1 if x100 else 0)) & 0xFFFFFFFF


def rk_double(value, x100=False):
    low, high = struct.unpack("<II", struct.pack("<d", value))
    assert low == 0, "RK doubles need a zero low 32-bit half"
    return (high & 0xFFFFFFFC) | (1 if x100 else 0)


def rk(row, col, value):
    return rec(0x027E, struct.pack("<HHHI", row, col, 15, value))


def mulrk(row, first, values):
    body = struct.pack("<HH", row, first)
    body += b"".join(struct.pack("<HI", 15, value) for value in values)
    body += struct.pack("<H", first + len(values) - 1)
    return rec(0x00BD, body)


def boolerr(row, col, value, is_error=False):
    return rec(0x0205, struct.pack("<HHHBB", row, col, 15, value, 1 if is_error else 0))


def formula_result(row, col, result):
    return rec(0x0006, struct.pack("<HHH", row, col, 15) + result + struct.pack("<HIH", 0, 0, 0))


def formula_num(row, col, value):
    return formula_result(row, col, struct.pack("<d", value))


def formula_special(row, col, kind, value=0):
    return formula_result(row, col, bytes([kind, 0, value, 0, 0, 0, 0xFF, 0xFF]))


def formula_string(row, col, text):
    return formula_special(row, col, 0) + rec(0x0207, xl_str(text))


def dir_entry(name, kind, start, size):
    raw = bytearray(128)
    encoded = (name + "\0").encode("utf-16le")
    raw[:len(encoded)] = encoded
    struct.pack_into("<H", raw, 64, len(encoded))
    raw[66] = kind
    raw[67] = 1
    struct.pack_into("<III", raw, 68, FREE, FREE, FREE)
    struct.pack_into("<I", raw, 116, start)
    struct.pack_into("<Q", raw, 120, size)
    return bytes(raw)


def make_cfb(streams, major=3):
    """Build a compliant CFB v3/v4 container; streams is [(name, bytes)] with mini/FAT streams."""
    ssz = 1 << (9 if major == 3 else 12)
    msz, cutoff = 64, 4096
    mini, minifat = bytearray(), []
    plans = []
    for name, data in streams:
        if len(data) < cutoff:
            if not data:
                plans.append([name, data, "mini", END])
                continue
            start = len(minifat)
            count = (len(data) + msz - 1) // msz
            for k in range(count):
                minifat.append(start + k + 1 if k < count - 1 else END)
                mini += data[k * msz:(k + 1) * msz].ljust(msz, b"\0")
            plans.append([name, data, "mini", start])
        else:
            plans.append([name, data, "fat", None])
    sectors, links = [], {}

    def alloc(data):
        if not data:
            return END
        chunks = [data[i:i + ssz].ljust(ssz, b"\0") for i in range(0, len(data), ssz)]
        idxs = []
        for chunk in chunks:
            idxs.append(len(sectors))
            sectors.append(bytearray(chunk))
        for a, b in zip(idxs, idxs[1:]):
            links[a] = b
        links[idxs[-1]] = END
        return idxs[0]

    for plan in plans:
        if plan[2] == "fat":
            plan[3] = alloc(plan[1])
    root_start = alloc(bytes(mini)) if mini else END
    if minifat:
        per = ssz // 4
        count = (len(minifat) + per - 1) // per
        entries = minifat + [FREE] * (count * per - len(minifat))
        mf_first, mf_count = alloc(struct.pack("<{}I".format(len(entries)), *entries)), count
    else:
        mf_first, mf_count = END, 0
    entries = [dir_entry("Root Entry", 5, root_start, len(mini))]
    for plan in plans:
        entries.append(dir_entry(plan[0], 2, plan[3], len(plan[1])))
    raw_dir = b"".join(entries)
    n_dir = max(1, (len(raw_dir) + ssz - 1) // ssz)
    dir_start = alloc(raw_dir.ljust(n_dir * ssz, b"\0"))
    per = ssz // 4
    base = len(sectors)
    nfat = max(1, (base + per - 1) // per)
    while True:
        ndif = 0 if nfat <= 109 else (nfat - 109 + per - 2) // (per - 1)
        if nfat * per >= base + nfat + ndif:
            break
        nfat += 1
    fat_start = len(sectors)
    sectors.extend(bytearray(ssz) for _ in range(nfat))
    difat_start = len(sectors) if ndif else END
    sectors.extend(bytearray(ssz) for _ in range(ndif))
    fat = [FREE] * (nfat * per)
    for index, nxt in links.items():
        fat[index] = nxt
    for index in range(fat_start, fat_start + nfat):
        fat[index] = FATSECT
    for index in range(difat_start, difat_start + ndif):
        fat[index] = DIFSECT
    packed = struct.pack("<{}I".format(len(fat)), *fat)
    for i in range(nfat):
        sectors[fat_start + i] = bytearray(packed[i * ssz:(i + 1) * ssz])
    numbers = list(range(fat_start, fat_start + nfat))
    for i in range(ndif):
        chunk = numbers[109 + i * (per - 1):109 + (i + 1) * (per - 1)]
        chunk += [FREE] * (per - 1 - len(chunk)) + [difat_start + i + 1 if i < ndif - 1 else END]
        sectors[difat_start + i] = bytearray(struct.pack("<{}I".format(per), *chunk))
    header = bytearray(ssz)
    header[0:8] = SIG
    struct.pack_into("<HHHHH", header, 24, 0x3E, major, 0xFFFE, 9 if major == 3 else 12, 6)
    struct.pack_into("<IIIIIIIII", header, 40, n_dir if major == 4 else 0, nfat, dir_start, 0,
                     4096, mf_first, mf_count, difat_start, ndif)
    slots = numbers[:109] + [FREE] * (109 - len(numbers[:109]))
    struct.pack_into("<109I", header, 76, *slots)
    return bytes(header) + b"".join(bytes(sector) for sector in sectors)


def xls_of(sheets, sst=None, extra_global=b"", major=3):
    stream, _offsets = make_workbook(sheets, sst, extra_global)
    return make_cfb([("Workbook", stream)], major)


class XlsFixtures(unittest.TestCase):

    def test_simple_fixture_values_identity_and_block_shape(self):
        data = (FIX / "simple.xls").read_bytes()
        headings, blocks = importers.parse("docs/simple.xls", data, "s")
        self.assertEqual(headings, [{"heading": intake.hash8("xls\nLoans"), "trail": ["Loans"],
                                     "title": "Loans", "line": 1, "level": 1}])
        self.assertEqual(len(blocks), 2)
        first, second = blocks
        self.assertEqual(first["fields"], [["id", "TC-001"], ["title", "Book A"],
                                           ["days", "3"], ["active", "1"]])
        self.assertEqual(second["fields"], [["id", "TC-002"], ["title", "图书 B"],
                                            ["days", "5"], ["active", "0"]])
        self.assertEqual(first["text"], "id: TC-001 | title: Book A | days: 3 | active: 1")
        self.assertEqual(second["text"], "id: TC-002 | title: 图书 B | days: 5 | active: 0")
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (3, 3)])
        self.assertEqual([b["kind"] for b in blocks], ["row", "row"])
        self.assertEqual([b["ident"] for b in blocks], ["TC-001", "TC-002"])
        self.assertTrue(all(b["keycol"] == 0 and b["title"] == "Loans" and b["trail"] == ["Loans"]
                            for b in blocks))
        self.assertEqual(verify._units(first), ["id: TC-001", "title: Book A", "days: 3", "active: 1"])
        self.assertEqual(intake.texts(first)[0], "id:TC-001|title:BookA|days:3|active:1")
        moved_h, moved_b = importers.parse("elsewhere/renamed.xls", data, "s")
        self.assertEqual(moved_h, headings)
        self.assertEqual([b["id"] for b in moved_b], [b["id"] for b in blocks])

    def test_multi_fixture_sheets_chinese_sparse_and_ids(self):
        data = (FIX / "multi.xls").read_bytes()
        headings, blocks = importers.parse("m.xls", data, "m")
        self.assertEqual([h["title"] for h in headings], ["Loans", "Notes"])
        self.assertEqual([h["heading"] for h in headings],
                         [intake.hash8("xls\nLoans"), intake.hash8("xls\nNotes")])
        self.assertEqual(len(blocks), 4)
        notes = blocks[2:]
        self.assertEqual([b["ident"] for b in notes], ["N-1", "N-2"])
        self.assertEqual(notes[1]["fields"], [["code", "N-2"], ["note", "第二条"]])
        self.assertEqual(notes[1]["text"], "code: N-2 | note: 第二条")
        self.assertTrue(all(b["keycol"] == 0 for b in blocks))
        self.assertEqual([(b["line"], b["end"]) for b in notes], [(2, 2), (3, 3)])
        self.assertTrue(all(b["heading"] == headings[1]["heading"] for b in notes))

    def test_features_fixture_formula_error_boolean_continue_and_rich_text(self):
        data = (FIX / "features.xls").read_bytes()
        headings, blocks = importers.parse("f.xls", data, "f")
        self.assertEqual([h["title"] for h in headings], ["Features"])
        self.assertEqual(len(blocks), 1)
        fields = {name: value for name, value in blocks[0]["fields"]}
        self.assertEqual(blocks[0]["ident"], "F-1")
        self.assertEqual((blocks[0]["line"], blocks[0]["end"]), (2, 2))
        self.assertEqual(fields["flag_t"], "true")
        self.assertEqual(fields["flag_f"], "false")
        self.assertEqual(fields["error"], "#DIV/0!")
        self.assertEqual(fields["fstr"], "abcd")
        self.assertEqual(fields["fnum"], "42")
        self.assertEqual(fields["rich"], "Rich text")
        self.assertEqual(len(fields["long_ascii"]), 9000)
        self.assertEqual(fields["long_ascii"], "A" * 9000)
        self.assertEqual(len(fields["long_cjk"]), 3000)
        self.assertEqual(fields["long_cjk"], "中" * 3000)


class XlsCells(unittest.TestCase):

    def test_types_labelsst_inline_rk_mulrk_boolerr_and_formulas(self):
        strings = ["id", "name", "num", "t", "f", "err", "fstr", "fnum", "fb", "fe", "fe2",
                   "R-1", "Alice", "calc"]
        idx = {s: i for i, s in enumerate(strings)}
        header = b"".join(labelsst(0, c, idx[name]) for c, name in enumerate(
            ["id", "name", "num", "t", "f", "err", "fstr", "fnum", "fb", "fe", "fe2"]))
        row = b"".join([
            labelsst(1, 0, idx["R-1"]), labelsst(1, 1, idx["Alice"]),
            number(1, 2, 3.0), boolerr(1, 3, 1), boolerr(1, 4, 0),
            boolerr(1, 5, 0x07, True), formula_string(1, 6, "calc"),
            formula_num(1, 7, 42.0), formula_special(1, 8, 1, 0),
            formula_special(1, 9, 2, 0x2A), formula_special(1, 10, 3),
        ])
        data = xls_of([("S", header + row)], sst_records(strings))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [
            ["id", "R-1"], ["name", "Alice"], ["num", "3"], ["t", "true"], ["f", "false"],
            ["err", "#DIV/0!"], ["fstr", "calc"], ["fnum", "42"], ["fb", "false"],
            ["fe", "#N/A"], ["fe2", ""]])
        self.assertEqual(blocks[0]["ident"], "R-1")

    def test_label_rstring_inline_high_byte_rk_variants_and_number_formatting(self):
        header = b"".join([
            label(0, 0, "id"), label(0, 1, "inline"), rstring(0, 2, "rstr"), label(0, 3, "rk1"),
            label(0, 4, "rk2"), label(0, 5, "rkd"), label(0, 6, "mul1"), label(0, 7, "mul2"),
            label(0, 8, "n0"), label(0, 9, "nfrac"), label(0, 10, "nbig"),
        ])
        row = b"".join([
            label(1, 0, "T-1"), label(1, 1, "内联中文"), rstring(1, 2, "rs 中文"),
            rk(1, 3, rk_int(1234)), rk(1, 4, rk_int(1234, True)), rk(1, 5, rk_double(1.5)),
            mulrk(1, 6, [rk_int(7), rk_int(-2, True)]),
            number(1, 8, -0.0), number(1, 9, 0.1), number(1, 10, 1e20),
        ])
        data = xls_of([("S", header + row)])
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [
            ["id", "T-1"], ["inline", "内联中文"], ["rstr", "rs 中文"], ["rk1", "1234"],
            ["rk2", "12.34"], ["rkd", "1.5"], ["mul1", "7"], ["mul2", "-0.02"],
            ["n0", "0"], ["nfrac", "0.1"], ["nbig", "1e+20"]])

    def test_boolerr_codes_unknown_error_and_mulrk_rk_double_x100(self):
        codes = [0x00, 0x07, 0x0F, 0x17, 0x1D, 0x24, 0x2A, 0x2B]
        labels = ["null", "div0", "value", "ref", "name", "num", "na", "other"]
        header = b"".join(label(0, c, name) for c, name in enumerate(["id"] + labels + ["d"]))
        row = label(1, 0, "E-1")
        row += b"".join(boolerr(1, 1 + c, code, True) for c, code in enumerate(codes))
        row += rk(1, 9, rk_double(150.0, True))
        data = xls_of([("S", header + row)])
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [
            ["id", "E-1"], ["null", "#NULL!"], ["div0", "#DIV/0!"], ["value", "#VALUE!"],
            ["ref", "#REF!"], ["name", "#NAME?"], ["num", "#NUM!"], ["na", "#N/A"],
            ["other", "#ERROR(0x2B)"], ["d", "1.5"]])

    def test_formula_string_record_continue_and_hidden_sheet_visibility(self):
        header = label(0, 0, "id") + label(0, 1, "v")
        row = (label(1, 0, "H-1")
               + formula_special(1, 1, 0) + rec(0x0207, struct.pack("<HB", 4, 0) + b"ab")
               + rec(0x003C, b"\x00cd"))
        hidden = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "H-2") + label(1, 1, "ok")
        data = xls_of([("Visible", header + row, 0, 0), ("Hidden", hidden, 0, 1),
                       ("VeryHidden", hidden, 0, 2)])
        headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual([h["title"] for h in headings], ["Visible", "Hidden", "VeryHidden"])
        self.assertEqual(blocks[0]["fields"], [["id", "H-1"], ["v", "abcd"]])
        self.assertEqual(len(blocks), 3)
        self.assertEqual(blocks[1]["fields"], [["id", "H-2"], ["v", "ok"]])

    def test_escaping_redaction_secret_sheet_name_and_identity(self):
        sheet = "S " + SECRET
        header = label(0, 0, "id") + label(0, 1, "note") + label(0, 2, "other " + SECRET)
        row = (label(1, 0, "T-1")
               + label(1, 1, "a|b\\c\n\t" + SECRET) + label(1, 2, "x"))
        data = xls_of([(sheet, header + row)])
        headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(headings[0]["title"], "S <redacted>")
        self.assertEqual(headings[0]["trail"], ["S <redacted>"])
        self.assertEqual(headings[0]["heading"], intake.hash8("xls\n" + sheet))
        self.assertEqual(blocks[0]["fields"], [
            ["id", "T-1"], ["note", "a\\|b\\\\c\\n\\t<redacted>"],
            ["other <redacted>", "x"]])
        self.assertEqual(blocks[0]["ident"], "T-1")
        self.assertEqual(blocks[0]["keycol"], 0)
        dumped = json.dumps({"headings": headings, "blocks": blocks}, ensure_ascii=False)
        self.assertNotIn(SECRET, dumped)
        self.assertEqual(secrets.find(dumped), [])

    def test_duplicate_coordinate_last_wins_blank_and_unknown_records_ignored(self):
        sst = sst_records(["id", "a", "b", "X-1", "first", "last", "", "sparse"])
        header = label(0, 0, "id") + label(0, 1, "a") + label(0, 2, "b")
        row = (label(1, 0, "X-1") + label(1, 1, "first") + label(1, 1, "last")
               + boolerr(1, 2, 0, False) + rec(0x0201, struct.pack("<HHH", 1, 2, 15))
               + rec(0x00BE, struct.pack("<HHHH", 2, 2, 2, 15)) + rec(0x1234, b"skip")
               + label(2, 0, "X-2"))
        data = xls_of([("S", header + row)], sst)
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(len(blocks), 2)
        self.assertEqual(blocks[0]["fields"], [["id", "X-1"], ["a", "last"], ["b", "false"]])
        self.assertEqual(blocks[1]["fields"], [["id", "X-2"], ["a", ""], ["b", ""]])

    def test_empty_string_cell_ignored_and_empty_sheets_skipped(self):
        strings = ["id", "v", "A-1", "ok", ""]
        idx = {s: i for i, s in enumerate(strings)}
        empty_records = rec(0x0201, struct.pack("<HHH", 0, 0, 15))
        sheet_a = b"".join([labelsst(0, 0, idx["id"]), labelsst(0, 1, idx["v"]),
                            labelsst(1, 0, idx["A-1"]), labelsst(1, 1, idx[""]),
                            labelsst(2, 0, idx["A-1"]), labelsst(2, 1, idx["ok"])])
        data = xls_of([("Empty", empty_records), ("Data", sheet_a)], sst_records(strings))
        headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual([h["title"] for h in headings], ["Data"])
        self.assertEqual([b["text"] for b in blocks],
                         ["id: A-1 | v:", "id: A-1 | v: ok"])
        self.assertEqual([(b["line"], b["end"]) for b in blocks], [(2, 2), (3, 3)])

    def test_duplicate_last_wins_over_formula_string_and_whitespace_rows(self):
        header = label(0, 0, "id") + label(0, 1, "v")
        row = label(1, 0, "D-1") + formula_string(1, 1, "old") + label(1, 1, "new")
        blank = label(2, 0, "   ")
        data = xls_of([("S", header + row + blank)])
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["fields"], [["id", "D-1"], ["v", "new"]])
        self.assertEqual(blocks[0]["line"], 2)


class XlsSst(unittest.TestCase):

    def test_sst_continue_split_compressed_and_option_byte(self):
        body1 = struct.pack("<II", 1, 1) + struct.pack("<HB", 10, 0) + b"abcd"
        body2 = b"\x00" + b"efghij"
        data = xls_of([("S", label(0, 0, "id") + label(0, 1, "v")
                        + label(1, 0, "C-1") + labelsst(1, 1, 0))],
                      rec(0x00FC, body1) + rec(0x003C, body2))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "C-1"], ["v", "abcdefghij"]])

    def test_sst_continue_utf16_and_switched_encoding_option(self):
        # String 1: UTF-16 "中A中" with the first char in SST and the rest in CONTINUE (option 0x01).
        body1 = struct.pack("<II", 2, 2) + struct.pack("<HB", 3, 1) + "中".encode("utf-16le")
        body2 = b"\x01" + "A中".encode("utf-16le")
        # String 2 starts in the CONTINUE after string 1: compressed "xy", then split to UTF-16 "中".
        body2 += struct.pack("<HB", 3, 0) + b"xy"
        body3 = b"\x01" + "中".encode("utf-16le")
        sheet = (label(0, 0, "id") + label(0, 1, "v")
                 + label(1, 0, "U-1") + labelsst(1, 1, 0)
                 + label(1, 2, "u2") + labelsst(1, 3, 1))
        header = label(0, 2, "v2") + label(0, 3, "v3")
        data = xls_of([("S", sheet + header)],
                      rec(0x00FC, body1) + rec(0x003C, body2) + rec(0x003C, body3))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [
            ["id", "U-1"], ["v", "中A中"], ["v2", "u2"], ["v3", "xy中"]])

    def test_sst_rich_text_runs_and_extension_span_continue_without_option_bytes(self):
        chars = "中B".encode("utf-16le")
        runs = b"\x01\x02\x03\x04"
        ext = b"EXT!"
        body1 = (struct.pack("<II", 1, 1) + struct.pack("<HBHI", 2, 0x0D, 1, len(ext))
                 + chars + runs[:2])
        body2 = runs[2:] + ext
        sheet = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "R-1") + labelsst(1, 1, 0)
        data = xls_of([("S", sheet)], rec(0x00FC, body1) + rec(0x003C, body2))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "R-1"], ["v", "中B"]])

    def test_sst_multi_string_continue_and_labelsst_oob(self):
        body1 = struct.pack("<II", 3, 3) + struct.pack("<HB", 2, 0) + b"id"
        body2 = (struct.pack("<HB", 1, 0) + b"v"
                 + struct.pack("<HB", 3, 0) + b"X-1")
        sheet = labelsst(0, 0, 0) + labelsst(0, 1, 1) + labelsst(1, 0, 2) + labelsst(1, 1, 1)
        data = xls_of([("S", sheet)], rec(0x00FC, body1) + rec(0x003C, body2))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "X-1"], ["v", "v"]])
        bad = xls_of([("S", labelsst(0, 0, 0) + labelsst(0, 1, 0) + labelsst(1, 0, 2)
                       + labelsst(1, 1, 3))], rec(0x00FC, body1) + rec(0x003C, body2))
        finding = error_of(bad)
        self.assertEqual(finding.code, "I02")
        self.assertIn("shared string 3 out of range", finding.message)

    def test_sst_errors(self):
        sheet = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "S-1") + label(1, 1, "x")
        cases = [
            (rec(0x00FC, b"\x01\x00"), "truncated"),
            (rec(0x00FC, struct.pack("<II", 1, 1) + struct.pack("<HB", 1, 0x20) + b"x"),
             "invalid string flags"),
            (rec(0x00FC, struct.pack("<II", 1, 1) + struct.pack("<HB", 2, 0) + b"x"),
             "truncated"),
            (rec(0x00FC, struct.pack("<II", 1, 1) + struct.pack("<HB", 30000, 0)),
             "truncated"),
            (rec(0x00FC, struct.pack("<II", 1, 500001)), "shared strings"),
            (rec(0x00FC, struct.pack("<II", 1, 1) + struct.pack("<HB", 0, 0) + b"x"),
             "trailing bytes"),
            (rec(0x00FC, struct.pack("<II", 2, 2) + struct.pack("<HB", 4, 0) + b"abcd"
                 + struct.pack("<HB", 1, 0)), "truncated"),
        ]
        for sst, fragment in cases:
            data = xls_of([("S", sheet)], sst)
            finding = error_of(data)
            self.assertEqual(finding.code, "I02", fragment)
            self.assertIn(fragment, finding.message)
        missing_sheet = (labelsst(0, 0, 0) + labelsst(0, 1, 0)
                         + labelsst(1, 0, 1) + labelsst(1, 1, 2))
        missing = xls_of([("S", missing_sheet)])
        self.assertIn("has no SST record", error_of(missing).message)

    def test_sst_header_split_across_continue_without_option_byte(self):
        body1 = struct.pack("<II", 2, 2) + sst_entry("id") + struct.pack("<B", 4)
        body2 = struct.pack("<BB", 0, 0) + b"name"
        sheet = (label(0, 0, "id") + label(0, 1, "v")
                 + label(1, 0, "N-1") + labelsst(1, 1, 1))
        data = xls_of([("S", sheet)], rec(0x00FC, body1) + rec(0x003C, body2))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "N-1"], ["v", "name"]])

    def test_sst_rich_text_runs_and_custom_rich_ext(self):
        custom = struct.pack("<II", 1, 1) + sst_entry("中B", runs=2, ext=b"xyz")
        sheet = (label(0, 0, "id") + label(0, 1, "v")
                 + label(1, 0, "C-1") + labelsst(1, 1, 0))
        data = xls_of([("S", sheet)], rec(0x00FC, custom))
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "C-1"], ["v", "中B"]])


class XlsSheetsAndErrors(unittest.TestCase):

    def test_chart_and_macro_sheets_skipped_and_unicode_sheet_name(self):
        header = label(0, 0, "id") + label(0, 1, "v")
        data = xls_of([
            ("Chart", label(0, 0, "id"), 0x02),
            ("Macro", label(0, 0, "id"), 0x01),
            ("数据 Sheet", header + label(1, 0, "P-1") + label(1, 1, "ok")),
        ])
        headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual([h["title"] for h in headings], ["数据 Sheet"])
        self.assertEqual(headings[0]["heading"], intake.hash8("xls\n数据 Sheet"))
        self.assertEqual(blocks[0]["fields"], [["id", "P-1"], ["v", "ok"]])

    def test_sheet_header_and_range_errors(self):
        header = label(0, 0, "id") + label(0, 1, "v")
        cases = [
            (("S", header), "header row but no data rows"),
            (("S", label(0, 0, "id") + label(0, 1, "id")
              + label(1, 0, "1") + label(1, 1, "2")), "duplicate column name 'id'"),
            (("S", label(0, 0, "id") + label(0, 2, "v")
              + label(1, 0, "1") + label(1, 2, "2")), "empty header name"),
            (("S", label(0, 0, "id") + label(1, 0, "1") + label(1, 1, "extra")),
             "beyond the header"),
            (("S", label(0, 0, "id") + label(0, 16384, "v")), "out of range"),
            (("S", label(0, 0, "id") + formula_special(1, 0, 3)), "no data rows"),
        ]
        for sheet, fragment in cases:
            finding = error_of(xls_of([sheet]))
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
        empty = xls_of([
            ("Empty", rec(0x0201, struct.pack("<HHH", 0, 0, 15))),
            ("Blank", rec(0x0201, struct.pack("<HHH", 1, 1, 15))),
        ])
        self.assertIn("no non-empty worksheets", error_of(empty).message)
        self.assertIn("no worksheets", error_of(xls_of([])).message)
        dup = make_workbook([("S", header + label(1, 0, "1") + label(1, 1, "2")),
                             ("S", header + label(1, 0, "1") + label(1, 1, "2"))])[0]
        self.assertIn("duplicate worksheet name", error_of(make_cfb([("Workbook", dup)])).message)
        both = make_workbook([(" ", header + label(1, 0, "1") + label(1, 1, "2"))])[0]
        self.assertIn("empty name", error_of(make_cfb([("Workbook", both)])).message)

    def test_cell_value_errors_and_record_truncation(self):
        header = label(0, 0, "id") + label(0, 1, "v")
        cases = [
            (boolerr(1, 0, 2, False), "invalid boolean"),
            (rec(0x0205, struct.pack("<HHHBB", 1, 0, 15, 1, 2)), "invalid BOOLERR flag"),
            (formula_special(1, 0, 7), "invalid cached result kind"),
            (formula_special(1, 0, 1, 2), "invalid boolean result"),
            (formula_special(1, 0, 0), "no STRING record follows"),
            (formula_result(1, 0, b"\x00\x00\x00\x00\x00\x00\xF8\x7F"), "non-finite numeric"),
            (number(1, 0, float("nan")), "non-finite numeric"),
            (rec(0x00FD, b"\x00\x00"), "truncated"),
            (rec(0x0203, b"\x00\x00"), "truncated"),
            (rec(0x0006, b"\x00\x00"), "truncated"),
        ]
        for cell, fragment in cases:
            data = xls_of([("S", header + label(1, 1, "ok") + cell)])
            finding = error_of(data)
            self.assertEqual(finding.code, "I02", fragment)
            self.assertIn(fragment, finding.message, fragment)
        bad_flags = xls_of([("S", header + rec(0x0204, struct.pack("<HHH", 1, 0, 15)
                                               + struct.pack("<HB", 1, 0x40) + b"x"))])
        self.assertIn("invalid string flags", error_of(bad_flags).message)
        bad_mulrk = xls_of([("S", header + rec(0x00BD, struct.pack("<HH", 1, 0)
                                               + struct.pack("<HIH", 15, 0, 1)))])
        self.assertIn("inconsistent column range", error_of(bad_mulrk).message)
        bad_formula_col = xls_of([("S", header + rec(0x0006, struct.pack("<HHH", 1, 16384, 15)
                                                     + b"\x00" * 8 + struct.pack("<HIH", 0, 0, 0)))])
        self.assertIn("out of range", error_of(bad_formula_col).message)

    def test_biff_truncation_bof_version_type_and_filepass(self):
        header = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "1") + label(1, 1, "2")
        stream, _ = make_workbook([("S", header)])
        for bad, fragment in (
                (stream[:10], "extends past"),
                (stream + b"\x01\x02", "truncated BIFF record header"),
                (rec(0x0001, b"x"), "does not start with a BIFF8 BOF"),
                (bof(0x0010) + eof(), "workbook globals BOF record has substream type"),
                (stream[:4] + struct.pack("<HH", 0x0500, 5) + stream[8:], "unsupported BIFF version")):
            finding = error_of(make_cfb([("Workbook", bad)]))
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
        pass_xls = make_cfb([("Workbook", make_workbook(
            [("S", header)], extra_global=rec(0x002F, b"\x00" * 4))[0])])
        self.assertIn("encrypted .xls", error_of(pass_xls).message)
        no_eof = make_workbook([("S", header)])[0]
        no_eof = no_eof[:len(no_eof) - 4]
        self.assertIn("worksheet 'S' has no EOF record",
                      error_of(make_cfb([("Workbook", no_eof)])).message)
        global_no_eof = bof(0x0005) + boundsheet("S", 0)
        self.assertIn("no EOF record", error_of(make_cfb([("Workbook", global_no_eof)])).message)
        wrong_sheet_bof = bof(0x0005) + boundsheet("S", 0) + eof()
        self.assertIn("substream type", error_of(make_cfb([("Workbook", wrong_sheet_bof)])).message)
        bad_offset = bytearray(make_workbook([("S", header)])[0])
        struct.pack_into("<I", bad_offset, len(bof(0x0005)) + 4, 3)
        self.assertIn("not a BIFF record boundary",
                      error_of(make_cfb([("Workbook", bytes(bad_offset))])).message)
        unexpected = make_workbook([("S", header)], extra_global=bof(0x0005))[0]
        self.assertIn("unexpected additional BOF", error_of(make_cfb([("Workbook", unexpected)])).message)


class XlsCfb(unittest.TestCase):

    def test_v4_sector_size_and_fat_stored_workbook_stream(self):
        header = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "V-1") + label(1, 1, "ok")
        stream, _ = make_workbook([("S", header)], extra_global=rec(0x1234, b"x" * 5000))
        self.assertGreater(len(stream), 4096)
        data = make_cfb([("Workbook", stream)], major=4)
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "V-1"], ["v", "ok"]])

    def test_difat_chain_followed_for_large_container(self):
        header = label(0, 0, "id") + label(1, 0, "D-1")
        stream, _ = make_workbook([("S", header)])
        data = make_cfb([("Workbook", stream), ("Junk", b"x" * 7_300_000)])
        fat_count = struct.unpack_from("<I", data, 44)[0]
        self.assertGreater(fat_count, 109)
        self.assertGreater(struct.unpack_from("<I", data, 72)[0], 0)
        _headings, blocks = importers.parse("t.xls", data, "t")
        self.assertEqual(blocks[0]["fields"], [["id", "D-1"]])

    def test_workbook_lookup_book_missing_and_duplicates(self):
        header = label(0, 0, "id") + label(1, 0, "1")
        stream, _ = make_workbook([("S", header)])
        for streams, fragment in (
                ([("Book", stream)], "BIFF5/7 (Book stream) is not supported"),
                ([("Macros", b"x" * 10)], "no Workbook stream"),
                ([("Workbook", stream), ("workbook", stream)], "duplicate Workbook streams")):
            finding = error_of(make_cfb(streams))
            self.assertEqual(finding.code, "I02")
            self.assertIn(fragment, finding.message)
        self.assertIn("empty", error_of(make_cfb([("Workbook", b"")])).message)

    def test_header_and_difat_validation(self):
        header = label(0, 0, "id") + label(1, 0, "1")
        valid = make_cfb([("Workbook", make_workbook([("S", header)])[0])])
        cases = [
            (0, b"\x00", "missing signature"),
            (26, struct.pack("<H", 5), "OLE2/CFB version"),
            (28, struct.pack("<H", 0), "byte-order"),
            (30, struct.pack("<H", 10), "sector shift"),
            (32, struct.pack("<H", 7), "mini sector shift"),
            (44, struct.pack("<I", 0), "invalid FAT sector count"),
            (44, struct.pack("<I", 2), "DIFAT lists"),
            (48, struct.pack("<I", 999999), "outside the file"),
            (56, struct.pack("<I", 2048), "cutoff"),
            (68, struct.pack("<I", 0), "no DIFAT sectors but links"),
            (72, struct.pack("<I", 999999), "DIFAT sector(s), more than"),
            (76, struct.pack("<I", 0xFFFFFFFB), "DIFAT contains invalid mark"),
        ]
        for offset, patch, fragment in cases:
            raw = bytearray(valid)
            raw[offset:offset + len(patch)] = patch
            finding = error_of(bytes(raw))
            self.assertEqual(finding.code, "I02", fragment)
            self.assertIn(fragment, finding.message)
        self.assertIn("file is too short", error_of(SIG + b"\x00" * 20).message)
        raw = bytearray(valid)
        struct.pack_into("<H", raw, 28, 0)
        self.assertIn("invalid byte-order", error_of(bytes(raw)).message)

    def test_entry_validation_and_fat_minifat_chains(self):
        header = label(0, 0, "id") + label(1, 0, "1")
        stream, _ = make_workbook([("S", header)])
        small = bytearray(make_cfb([("Workbook", stream)]))
        first_dir = struct.unpack_from("<I", small, 48)[0]
        fat_sec = struct.unpack_from("<I", small, 76)[0]
        entry = (first_dir + 1) * 512 + 128
        dir_off = (first_dir + 1) * 512
        fat_off = (fat_sec + 1) * 512
        cases = []
        raw = bytearray(small)
        struct.pack_into("<I", raw, entry + 124, 1)
        cases.append((raw, "high 32-bit stream size"))
        raw = bytearray(small)
        raw[entry + 66] = 7
        cases.append((raw, "invalid object type"))
        raw = bytearray(small)
        struct.pack_into("<H", raw, entry + 64, 3)
        cases.append((raw, "invalid name length"))
        raw = bytearray(small)
        struct.pack_into("<H", raw, entry + 64, 4)
        raw[entry:entry + 4] = b"ABCD"
        cases.append((raw, "not terminated"))
        raw = bytearray(small)
        raw[entry:entry + 4] = b"\x00\xD8\x00\x00"
        struct.pack_into("<H", raw, entry + 64, 4)
        cases.append((raw, "invalid UTF-16LE name"))
        raw = bytearray(small)
        struct.pack_into("<I", raw, 64, 0)
        cases.append((raw, "no mini FAT"))
        mf_off = (struct.unpack_from("<I", small, 60)[0] + 1) * 512
        raw = bytearray(small)
        struct.pack_into("<I", raw, mf_off, 0)
        cases.append((raw, "mini chain loops"))
        raw = bytearray(small)
        struct.pack_into("<I", raw, mf_off, 999999)
        cases.append((raw, "mini chain points past the mini FAT"))
        raw = bytearray(small)
        struct.pack_into("<Q", raw, dir_off + 120, 0)
        cases.append((raw, "root mini stream is empty"))
        raw = bytearray(small)
        struct.pack_into("<I", raw, 48, first_dir)
        struct.pack_into("<I", raw, fat_off + first_dir * 4, first_dir)
        cases.append((raw, "directory chain loops"))
        raw = bytearray(small)
        struct.pack_into("<I", raw, 48, 999999)
        cases.append((raw, "outside the file"))
        for raw, fragment in cases:
            finding = error_of(bytes(raw))
            self.assertEqual(finding.code, "I02", fragment)
            self.assertIn(fragment, finding.message, fragment)

    def test_fat_chain_loop_out_of_range_truncated_stream_and_difat_loop(self):
        header = label(0, 0, "id") + label(0, 1, "v") + label(1, 0, "F-1") + label(1, 1, "ok")
        stream, _ = make_workbook([("S", header)], extra_global=rec(0x1234, b"x" * 5000))
        valid = bytearray(make_cfb([("Workbook", stream)]))
        fat_sec = struct.unpack_from("<I", valid, 76)[0]
        fat_off = (fat_sec + 1) * 512
        first_dir = struct.unpack_from("<I", valid, 48)[0]
        entry = (first_dir + 1) * 512 + 128
        raw = bytearray(valid)
        struct.pack_into("<I", raw, fat_off, 0)
        finding = error_of(bytes(raw))
        self.assertIn("Workbook stream chain loops", finding.message)
        raw = bytearray(valid)
        struct.pack_into("<I", raw, fat_off, 999999)
        self.assertIn("outside the file", error_of(bytes(raw)).message)
        raw = bytearray(valid)
        struct.pack_into("<Q", raw, entry + 120, len(stream) + 4096)
        self.assertIn("ends before its declared", error_of(bytes(raw)).message)
        # Invalid FAT marker midway along the Workbook stream chain.
        raw = bytearray(valid)
        struct.pack_into("<I", raw, fat_off + 4, FREE)
        self.assertIn("chain is broken", error_of(bytes(raw)).message)
        # DIFAT sector chain loop: header says two DIFAT sectors starting at sector 0; sector 0
        # points back to itself as the next DIFAT sector.
        raw = bytearray(valid)
        struct.pack_into("<I", raw, 68, 0)
        struct.pack_into("<I", raw, 72, 2)
        struct.pack_into("<I", raw, 512 + 508, 0)
        finding = error_of(bytes(raw))
        self.assertIn("DIFAT", finding.message)
        self.assertIn("loop", finding.message)
        raw = bytearray(valid)
        struct.pack_into("<I", raw, 68, 999999)
        struct.pack_into("<I", raw, 72, 1)
        self.assertIn("DIFAT", error_of(bytes(raw)).message)


class XlsFallbackAndDetect(unittest.TestCase):

    def test_html_disguised_as_xls_uses_html_importer(self):
        text = ("<table><caption>Main</caption><tr><th>id</th><th>note</th></tr>"
                "<tr><td>T-1</td><td>a|b</td></tr></table>")
        headings, blocks = importers.parse("t.xls", text.encode("utf-8"), "t")
        self.assertEqual([h["title"] for h in headings], ["Main"])
        self.assertEqual(blocks[0]["fields"], [["id", "T-1"], ["note", "a\\|b"]])
        self.assertEqual(blocks[0]["line"], 1)
        nested = "<table><tr><td><table><tr><td>x</td></tr></table></td></tr></table>"
        self.assertIn("nested table", error_of(nested.encode("utf-8")).message)
        self.assertIn("not UTF-8", error_of(b"<table>\xff</table>").message)
        self.assertIn("missing signature", error_of(b"<p>none</p>").message)

    def test_xml_spreadsheet_and_non_cfb_errors_size_and_detect(self):
        xml = (b'<?xml version="1.0"?><Workbook xmlns="urn:schemas-microsoft-com:office:spreadsheet">'
               b"<Worksheet><Table><Row><Cell><Data ss:Type=\"String\">id</Data></Cell></Row>"
               b"<Row><Cell><Data ss:Type=\"String\">1</Data></Cell></Row></Table></Worksheet></Workbook>")
        finding = error_of(xml)
        self.assertEqual(finding.code, "I02")
        self.assertIn("XML Spreadsheet 2003", finding.message)
        xml_text = xml.decode("utf-8")
        utf16 = b"\xFF\xFE" + xml_text.encode("utf-16le")
        self.assertIn("XML Spreadsheet 2003", error_of(utf16).message)
        self.assertIn("missing signature", error_of(b"not an xls at all").message)
        self.assertIn("file is too large", error_of(b"\0" * (32 * 1024 * 1024 + 1)).message)
        with self.assertRaises(OrdexaError):
            importers.parse("t.xls", "text not bytes", "t")
        self.assertEqual(importers.detect("a.xls"), "xls")
        self.assertEqual(importers.detect("a.XLS"), "xls")
        self.assertIn(".xls", importers.SUPPORTED)
        for path in ("a.xlsm", "a.txt", "README"):
            with self.assertRaises(OrdexaError) as cm:
                importers.detect(path)
            self.assertEqual(cm.exception.findings[0].code, "I02")
            self.assertIn("unsupported source format", cm.exception.findings[0].message)


class XlsFlow(ProjectCase):

    def setUp(self):
        super().setUp()
        self.ordexa("init", expect=0)

    def write_bytes(self, rel, data):
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def source(self, alias):
        return json.loads((self.root / ".ordexa" / "sources" / (alias + ".json")).read_text("utf-8"))

    def workbook(self, note="ok", secret=None):
        header = label(0, 0, "id") + label(0, 1, "name") + label(0, 2, "note")
        rows = (label(1, 0, "T-1") + label(1, 1, "Alice") + label(1, 2, note)
                + label(2, 0, "T-2") + label(2, 1, "Bob") + label(2, 2, secret or "plain"))
        return xls_of([("Users", header + rows)])

    def test_register_blocks_anchor_move_drift_and_bad_files(self):
        data = self.workbook()
        self.write_bytes("docs/sla.xls", data)
        out = self.ordexa("intake", "add", "docs/sla.xls", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/sla.xls as 'sla': 2 blocks (2 new, 0 changed)", out)
        record = self.source("sla")
        self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Users"])
        self.assertTrue(all(b["kind"] == "row" and b["fields"] for b in record["blocks"]))
        listing = self.ordexa("intake", "blocks", "--source", "sla", expect=0)[1]
        self.assertIn("] Users (line 1)", listing)
        self.assertIn("docs/sla.xls:2  id: T-1 | name: Alice | note: ok", listing)
        self.assertIn("docs/sla.xls:3  id: T-2 | name: Bob | note: plain", listing)
        out = self.ordexa("verify", expect=1)[1]
        self.assertIn("E05 docs/sla.xls:2", out)
        self.assertNotIn("E14", out)
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)), [])
        ids = {b["ident"]: b["id"] for b in record["blocks"]}
        changed = self.workbook("edited")
        self.write_bytes("docs/sla.xls", changed)
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)),
                         [("docs/sla.xls", "changed since intake")])
        out = self.ordexa("intake", "add", "docs/sla.xls", "--kind", "prd", expect=0)[1]
        self.assertIn("1 changed: 1 anchored", out)
        updated = self.source("sla")
        new_ids = {b["ident"]: b["id"] for b in updated["blocks"]}
        self.assertEqual(new_ids["T-2"], ids["T-2"])
        self.assertNotEqual(new_ids["T-1"], ids["T-1"])
        change = next(c for c in updated["changed"] if c.get("ident") == "T-1")
        self.assertEqual((change["how"], change["successor"]), ("id T-1", new_ids["T-1"]))
        (self.root / "docs" / "sla.xls").unlink()
        self.write_bytes("docs/moved.xls", changed)
        out = self.ordexa("intake", "add", "docs/moved.xls", "--kind", "prd", "--as", "sla", expect=0)[1]
        self.assertIn("2 blocks (0 new, 0 changed)", out)
        self.assertEqual({b["id"] for b in self.source("sla")["blocks"]},
                         {b["id"] for b in updated["blocks"]})
        registry = self.root / ".ordexa" / "sources" / "sla.json"
        before = registry.read_bytes()
        self.write_bytes("docs/moved.xls", b"definitely not an OLE2 workbook")
        code, out = self.ordexa("intake", "add", "docs/moved.xls", "--kind", "prd", "--as", "sla")
        self.assertEqual(code, 1, out)
        self.assertIn("I02", out)
        self.assertIn("missing signature", out)
        self.assertEqual(registry.read_bytes(), before)
        self.write_bytes("docs/bad.xls", xls_of([("Bad", label(0, 0, "id"))]))
        code, out = self.ordexa("intake", "add", "docs/bad.xls", "--kind", "prd")
        self.assertEqual(code, 1, out)
        self.assertIn("header row but no data rows", out)
        self.assertEqual(sorted(p.name for p in (self.root / ".ordexa" / "sources").glob("*.json")),
                         ["sla.json"])

    def test_html_disguised_as_xls_registers_as_html_table(self):
        text = "<table><caption>Web</caption><tr><th>id</th><th>v</th></tr>"
        text += "<tr><td>W-1</td><td>ok</td></tr></table>"
        self.write("docs/web.xls", text)
        out = self.ordexa("intake", "add", "docs/web.xls", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/web.xls as 'web': 1 blocks (1 new, 0 changed)", out)
        record = self.source("web")
        self.assertEqual(record["sha256"], hashlib.sha256(text.encode("utf-8")).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Web"])
        self.assertEqual(record["blocks"][0]["ident"], "W-1")

    def test_secret_redaction_in_registry_and_display(self):
        data = self.workbook(note=SECRET, secret=SECRET)
        self.write_bytes("docs/secret.xls", data)
        self.ordexa("intake", "add", "docs/secret.xls", "--kind", "prd", expect=0)
        raw = (self.root / ".ordexa" / "sources" / "secret.json").read_text("utf-8")
        self.assertNotIn(SECRET, raw)
        self.assertIn("<redacted>", raw)
        listing = self.ordexa("intake", "blocks", "--source", "secret", expect=0)[1]
        self.assertNotIn(SECRET, listing)
        self.assertIn("<redacted>", listing)

    def test_real_fixture_registration_hash_and_drift(self):
        data = (FIX / "multi.xls").read_bytes()
        self.write_bytes("docs/multi.xls", data)
        out = self.ordexa("intake", "add", "docs/multi.xls", "--kind", "prd", expect=0)[1]
        self.assertIn("Registered docs/multi.xls as 'multi': 4 blocks (4 new, 0 changed)", out)
        record = self.source("multi")
        self.assertEqual(record["sha256"], hashlib.sha256(data).hexdigest())
        self.assertEqual([h["title"] for h in record["headings"]], ["Loans", "Notes"])
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)), [])
        self.write_bytes("docs/multi.xls", data[:-1] + bytes([data[-1] ^ 1]))
        self.assertEqual(intake.source_drift(self.root, intake.load_sources(self.root)),
                         [("docs/multi.xls", "changed since intake")])


if __name__ == "__main__":
    unittest.main()
