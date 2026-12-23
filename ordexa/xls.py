"""Zero-dependency legacy .xls importer (OLE2/CFB + BIFF8; docs/design/P3-importers.md §16).

Reads the ``Workbook`` stream of an OLE2 compound file (Excel 97-2003 BIFF8), ignoring macros,
VBA and external-link storages. Each non-empty worksheet becomes a synthetic heading named after
the sheet; its first non-empty row is the header and each later non-empty row is a ``kind:"row"``
block via the shared table builder. Cell values stay raw text (no styles, dates or formula
evaluation; cached formula results are read). An HTML table saved with an ``.xls`` extension is
delegated to the HTML table importer. All failures are I02 and the input file is never changed.
"""
import math
import struct

from ordexa import html_tables, importers, intake, secrets
from ordexa.errors import OrdexaError

MAX_FILE = 32 * 1024 * 1024
MAX_ROWS, MAX_COLUMNS, MAX_CELLS = 1048576, 16384, 500000
MAX_DIR, MAX_STREAMS, MAX_RECORDS = 4096, 2048, 1000000
MAX_STRING, MAX_SST, MAX_EXT = 32767, 500000, 1048576
SIG = b"\xD0\xCF\x11\xE0\xA1\xB1\x1A\xE1"
END, FREE, DIFSECT, FATSECT = 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFC, 0xFFFFFFFD
REGULAR = 0xFFFFFFFA
SAFE_INT = 9007199254740992
ERRORS = {0x00: "#NULL!", 0x07: "#DIV/0!", 0x0F: "#VALUE!", 0x17: "#REF!", 0x1D: "#NAME?",
          0x24: "#NUM!", 0x2A: "#N/A"}
BOF, EOF, FILEPASS, BOUNDSHEET, SST, CONTINUE = 0x0809, 0x000A, 0x002F, 0x0085, 0x00FC, 0x003C
LABELSST, LABEL, RSTRING, NUMBER, RK, MULRK = 0x00FD, 0x0204, 0x00D6, 0x0203, 0x027E, 0x00BD
BOOLERR, FORMULA, STRING = 0x0205, 0x0006, 0x0207
XML_SS = b"urn:schemas-microsoft-com:office:spreadsheet"


def _fail(rel, message):
    raise OrdexaError("I02", rel, message)


def _sector(rel, data, ssz, total, n):
    if n >= total:
        _fail(rel, "OLE2/CFB sector {} is outside the file ({} sectors)".format(n, total))
    raw = data[(n + 1) * ssz:(n + 2) * ssz]
    if len(raw) != ssz:
        _fail(rel, "OLE2/CFB sector {} is truncated".format(n))
    return raw


def _chain(rel, fat, total, start, max_sectors, what):
    """Sector list of a FAT chain starting at ``start`` up to ENDOFCHAIN (loops/out-of-range refused)."""
    if start == END:
        return []
    seen, out, cur = set(), [], start
    while cur != END:
        if cur == FREE or cur == FATSECT or cur == DIFSECT or cur >= REGULAR:
            _fail(rel, "OLE2/CFB {} chain is broken at sector {:#x}".format(what, cur))
        if cur >= total:
            _fail(rel, "OLE2/CFB {} chain points outside the file (sector {})".format(what, cur))
        if cur in seen:
            _fail(rel, "OLE2/CFB {} chain loops at sector {}".format(what, cur))
        seen.add(cur)
        out.append(cur)
        if len(out) > max_sectors:
            _fail(rel, "OLE2/CFB {} chain is too long (limit {} sectors)".format(what, max_sectors))
        if cur >= len(fat):
            _fail(rel, "OLE2/CFB {} chain points past the FAT (sector {})".format(what, cur))
        cur = fat[cur]
    return out


def _fat_headers(rel, data, ssz, total, header, fat_count, first_dif, dif_count):
    """FAT sector numbers from the 109 header DIFAT slots plus any DIFAT sector chain."""
    fat_sectors, seen = [], set()
    values = struct.unpack_from("<109I", header, 76)
    chunks = [values]
    if dif_count:
        if dif_count > total:
            _fail(rel, "OLE2/CFB header declares {} DIFAT sector(s), more than the file has ({} sectors)".format(
                dif_count, total))
        if first_dif >= REGULAR:
            _fail(rel, "OLE2/CFB header DIFAT is missing but {} DIFAT sector(s) are declared".format(dif_count))
        cur, per = first_dif, ssz // 4 - 1
        for index in range(dif_count):
            if cur in seen or cur >= total:
                _fail(rel, "OLE2/CFB DIFAT chain has a loop or out-of-range sector {}".format(cur))
            seen.add(cur)
            vals = struct.unpack("<{}I".format(ssz // 4), _sector(rel, data, ssz, total, cur))
            chunks.append(vals[:per])
            nxt = vals[-1]
            if index == dif_count - 1:
                if nxt not in (END, FREE):
                    _fail(rel, "OLE2/CFB DIFAT chain continues past its declared {} sector(s)".format(dif_count))
            elif nxt >= REGULAR:
                _fail(rel, "OLE2/CFB DIFAT chain ends early at sector {}".format(cur))
            cur = nxt
    elif first_dif not in (END, FREE):
        _fail(rel, "OLE2/CFB header declares no DIFAT sectors but links sector {}".format(first_dif))
    for chunk in chunks:
        for value in chunk:
            if value in (FREE, END):
                continue
            if value >= REGULAR:
                _fail(rel, "OLE2/CFB DIFAT contains invalid mark {:#x}".format(value))
            if value >= total:
                _fail(rel, "OLE2/CFB DIFAT references sector {} outside the file ({} sectors)".format(value, total))
            if value in fat_sectors:
                _fail(rel, "OLE2/CFB DIFAT lists FAT sector {} twice".format(value))
            fat_sectors.append(value)
    if len(fat_sectors) != fat_count:
        _fail(rel, "OLE2/CFB header counts {} FAT sector(s) but the DIFAT lists {}".format(
            fat_count, len(fat_sectors)))
    return fat_sectors


def _entry(rel, raw, index, major):
    kind = raw[66]
    if kind == 0:
        return None
    if kind not in (1, 2, 5):
        _fail(rel, "OLE2/CFB directory entry {} has invalid object type {}".format(index, kind))
    nlen = struct.unpack_from("<H", raw, 64)[0]
    if nlen < 2 or nlen > 64 or nlen % 2:
        _fail(rel, "OLE2/CFB directory entry {} has an invalid name length {}".format(index, nlen))
    if raw[nlen - 2:nlen] != b"\0\0":
        _fail(rel, "OLE2/CFB directory entry {} name is not terminated".format(index))
    try:
        name = raw[:nlen - 2].decode("utf-16le")
    except UnicodeDecodeError:
        _fail(rel, "OLE2/CFB directory entry {} has an invalid UTF-16LE name".format(index))
    size = struct.unpack_from("<Q", raw, 120)[0]
    if major == 3 and size >> 32:
        _fail(rel, "OLE2/CFB v3 directory entry {} has a non-zero high 32-bit stream size".format(index))
    if size > MAX_FILE:
        _fail(rel, "OLE2/CFB directory entry {} stream is too large ({} bytes; limit {} MiB)".format(
            index, size, MAX_FILE >> 20))
    return {"name": name, "kind": kind, "start": struct.unpack_from("<I", raw, 116)[0], "size": size}


def _read_fat(rel, data, fat, ssz, total, start, size, what):
    if size == 0:
        return b""
    if size > MAX_FILE:
        _fail(rel, "{} is too large ({} bytes; limit {} MiB)".format(what, size, MAX_FILE >> 20))
    out = bytearray()
    for sector_no in _chain(rel, fat, total, start, (size + ssz - 1) // ssz, what):
        out += _sector(rel, data, ssz, total, sector_no)
        if len(out) >= size:
            break
    if len(out) < size:
        _fail(rel, "{} ends before its declared {} bytes (truncated chain)".format(what, size))
    return bytes(out[:size])


def _mini_chain(rel, mfat, msize, start, size, what):
    if size == 0:
        return []
    need = (size + msize - 1) // msize
    out, seen, cur = [], set(), start
    while cur != END:
        if cur >= REGULAR:
            _fail(rel, "OLE2/CFB {} mini chain is broken at mini sector {:#x}".format(what, cur))
        if cur >= len(mfat):
            _fail(rel, "OLE2/CFB {} mini chain points past the mini FAT (mini sector {})".format(what, cur))
        if cur in seen:
            _fail(rel, "OLE2/CFB {} mini chain loops at mini sector {}".format(what, cur))
        seen.add(cur)
        out.append(cur)
        if len(out) > need:
            _fail(rel, "OLE2/CFB {} mini chain is too long (limit {} sectors)".format(what, need))
        cur = mfat[cur]
    if len(out) < need:
        _fail(rel, "{} ends before its declared {} bytes (truncated mini chain)".format(what, size))
    return out


def _cfb_workbook(rel, data):
    """The Workbook stream bytes from an OLE2/CFB container (validated headers, FAT, directory, chains)."""
    if len(data) < 512:
        _fail(rel, "not a valid OLE2/CFB .xls file: file is too short ({} bytes)".format(len(data)))
    minor, major, order, sshift, mshift = struct.unpack_from("<HHHHH", data, 24)
    if major not in (3, 4):
        _fail(rel, "OLE2/CFB version {}.{} is not supported; only Excel 97-2003 .xls (CFB v3/v4) is".format(
            major, minor))
    if order != 0xFFFE:
        _fail(rel, "OLE2/CFB header has an invalid byte-order mark {:#06x}".format(order))
    if mshift != 6:
        _fail(rel, "OLE2/CFB header has an invalid mini sector shift {} (expected 6)".format(mshift))
    expected = 9 if major == 3 else 12
    if sshift != expected:
        _fail(rel, "OLE2/CFB v{} header has sector shift {} (expected {} for {}-byte sectors)".format(
            major, sshift, expected, 512 if expected == 9 else 4096))
    ssz, msz = 1 << sshift, 1 << mshift
    if len(data) < ssz:
        _fail(rel, "not a valid OLE2/CFB .xls file: file is shorter than its header sector")
    total = len(data) // ssz - 1
    header = data[:ssz]
    _ndir, fat_count, first_dir, _txn, cutoff, first_mf, mf_count, first_dif, dif_count = \
        struct.unpack_from("<IIIIIIIII", header, 40)
    if cutoff != 4096:
        _fail(rel, "OLE2/CFB header has an invalid mini stream cutoff {} (expected 4096)".format(cutoff))
    if not fat_count or fat_count > total:
        _fail(rel, "OLE2/CFB header has an invalid FAT sector count {} ({} sectors in file)".format(
            fat_count, total))
    fat_secs = _fat_headers(rel, data, ssz, total, header, fat_count, first_dif, dif_count)
    fat = []
    for sector_no in fat_secs:
        fat.extend(struct.unpack("<{}I".format(ssz // 4), _sector(rel, data, ssz, total, sector_no)))
    dir_secs = _chain(rel, fat, total, first_dir, MAX_DIR * 128 // ssz + 1, "directory")
    if not dir_secs:
        _fail(rel, "OLE2/CFB container has no directory sectors")
    directory = b"".join(_sector(rel, data, ssz, total, n) for n in dir_secs)
    if len(directory) > MAX_DIR * 128:
        _fail(rel, "OLE2/CFB directory is too large (limit {} entries)".format(MAX_DIR))
    entries = []
    for index in range(len(directory) // 128):
        entry = _entry(rel, directory[index * 128:(index + 1) * 128], index, major)
        if entry is not None:
            entries.append(entry)
    if len(entries) > MAX_DIR:
        _fail(rel, "OLE2/CFB directory has too many entries ({}; limit {})".format(len(entries), MAX_DIR))
    streams = [e for e in entries if e["kind"] == 2]
    if len(streams) > MAX_STREAMS:
        _fail(rel, "OLE2/CFB container has too many streams ({}; limit {})".format(len(streams), MAX_STREAMS))
    roots = [e for e in entries if e["kind"] == 5]
    if len(roots) != 1:
        _fail(rel, "OLE2/CFB container must have exactly one root entry (found {})".format(len(roots)))
    root = roots[0]
    books = [e for e in streams if e["name"].lower() == "workbook"]
    if len(books) > 1:
        _fail(rel, "OLE2/CFB container has duplicate Workbook streams")
    if not books:
        if any(e["name"].lower() == "book" for e in streams):
            _fail(rel, "unsupported legacy .xls: only BIFF8 (Excel 97-2003) with a Workbook stream is "
                       "supported; BIFF5/7 (Book stream) is not supported")
        _fail(rel, "OLE2/CFB container has no Workbook stream; the file is not an Excel BIFF8 workbook "
                   "(macros and other storages are ignored)")
    book = books[0]
    if book["size"] == 0:
        _fail(rel, "Workbook stream is empty")
    if book["size"] >= cutoff:
        return _read_fat(rel, data, fat, ssz, total, book["start"], book["size"], "Workbook stream")
    if mf_count == 0:
        _fail(rel, "OLE2/CFB workbook uses the mini stream but the header declares no mini FAT")
    if mf_count > total:
        _fail(rel, "OLE2/CFB header declares {} mini FAT sector(s), more than the file has".format(mf_count))
    mf_secs = _chain(rel, fat, total, first_mf, mf_count, "mini FAT")
    if len(mf_secs) != mf_count:
        _fail(rel, "OLE2/CFB header counts {} mini FAT sector(s) but the chain has {}".format(
            mf_count, len(mf_secs)))
    mfat = []
    for sector_no in mf_secs:
        mfat.extend(struct.unpack("<{}I".format(ssz // 4), _sector(rel, data, ssz, total, sector_no)))
    if root["size"] == 0:
        _fail(rel, "OLE2/CFB workbook uses the mini stream but the root mini stream is empty")
    mini = _read_fat(rel, data, fat, ssz, total, root["start"], root["size"], "root mini stream")
    sectors = _mini_chain(rel, mfat, msz, book["start"], book["size"], "Workbook stream")
    out = bytearray()
    for index in sectors:
        offset = index * msz
        if offset >= len(mini):
            _fail(rel, "Workbook mini stream sector {} is outside the root mini stream".format(index))
        out += mini[offset:offset + msz]
    if len(out) < book["size"]:
        _fail(rel, "Workbook stream ends before its declared {} bytes (truncated mini chain)".format(
            book["size"]))
    return bytes(out[:book["size"]])


class _Reader:
    """Sequential reader over a BIFF8 record plus its CONTINUE bodies (option bytes only mid-character-data)."""

    def __init__(self, rel, segs, what):
        self.rel, self.segs, self.what = rel, list(segs), what
        self.i = self.pos = 0

    def _seek(self):
        while self.i < len(self.segs) and self.pos >= len(self.segs[self.i]):
            self.i += 1
            self.pos = 0

    def raw(self, n):
        out = bytearray()
        while n:
            self._seek()
            if self.i >= len(self.segs):
                _fail(self.rel, "{} is truncated (needs {} more byte(s))".format(self.what, n))
            seg = self.segs[self.i]
            take = min(n, len(seg) - self.pos)
            out += seg[self.pos:self.pos + take]
            self.pos += take
            n -= take
        return bytes(out)

    def chars(self, cch, high):
        out, left, started = [], cch, False
        while left:
            if self.i >= len(self.segs):
                _fail(self.rel, "{} is truncated inside its character data".format(self.what))
            if self.pos >= len(self.segs[self.i]):
                self.i += 1
                self.pos = 0
                if self.i >= len(self.segs):
                    _fail(self.rel, "{} is truncated inside its character data".format(self.what))
                if started:
                    high = bool(self.raw(1)[0] & 1)
            seg = self.segs[self.i]
            avail = len(seg) - self.pos
            if high:
                take = min(left, avail // 2)
                if not take:
                    _fail(self.rel, "{} splits a UTF-16 character across records or is truncated".format(
                        self.what))
                out.append(seg[self.pos:self.pos + 2 * take].decode("utf-16le"))
                self.pos += 2 * take
            else:
                take = min(left, avail)
                out.append(seg[self.pos:self.pos + take].decode("latin-1"))
                self.pos += take
            left -= take
            started = True
        return "".join(out)

    def done(self):
        self._seek()
        return self.i >= len(self.segs)


def _xlstring(reader, rel, what):
    cch = struct.unpack("<H", reader.raw(2))[0]
    if cch > MAX_STRING:
        _fail(rel, "{} declares {} characters (limit {})".format(what, cch, MAX_STRING))
    flags = reader.raw(1)[0]
    if flags & ~0x0D:
        _fail(rel, "{} has invalid string flags {:#04x}".format(what, flags))
    runs = struct.unpack("<H", reader.raw(2))[0] if flags & 0x08 else 0
    ext = struct.unpack("<I", reader.raw(4))[0] if flags & 0x04 else 0
    if ext > MAX_EXT:
        _fail(rel, "{} has oversized rich-text extension data ({} bytes)".format(what, ext))
    text = reader.chars(cch, bool(flags & 0x01))
    if runs:
        reader.raw(runs * 4)
    if ext:
        reader.raw(ext)
    return text


def _sst(rel, segs):
    reader = _Reader(rel, segs, "SST record")
    _total, unique = struct.unpack("<II", reader.raw(8))
    if unique > MAX_SST:
        _fail(rel, "SST declares {} shared strings (limit {})".format(unique, MAX_SST))
    out = [_xlstring(reader, rel, "SST string {}".format(i + 1)) for i in range(unique)]
    if not reader.done():
        _fail(rel, "SST record has trailing bytes after its {} declared string(s)".format(unique))
    return out


def _number(rel, value, where):
    if not math.isfinite(value):
        _fail(rel, "{} has a non-finite numeric value".format(where))
    if value == 0:
        return "0"
    if value.is_integer() and abs(value) <= SAFE_INT:
        return str(int(value))
    return repr(value)


def _rk(rk):
    if rk & 2:
        value = rk >> 2
        if value & 0x20000000:
            value -= 0x40000000
        value = float(value)
    else:
        value = struct.unpack("<d", struct.pack("<II", 0, rk & 0xFFFFFFFC))[0]
    return value / 100.0 if rk & 1 else value


def _error_text(code):
    return ERRORS.get(code, "#ERROR(0x{:02X})".format(code))


def _cell_text(rel, shown, rid, body, sst, where):
    """Decode one simple cell record into [(row, col, text)] (empty list for ignored/blank cells)."""
    if len(body) < 4:
        _fail(rel, "{} cell record 0x{:04X} is truncated".format(where, rid))
    row, col = struct.unpack_from("<HH", body, 0)

    def check(r, c):
        if r >= MAX_ROWS:
            _fail(rel, "worksheet '{}' cell row {} is out of range (1..{})".format(shown, r + 1, MAX_ROWS))
        if c >= MAX_COLUMNS:
            _fail(rel, "worksheet '{}' cell column {} is out of range (A..XFD; 1..{})".format(
                shown, c + 1, MAX_COLUMNS))

    check(row, col)
    if rid == LABELSST:
        if len(body) < 10:
            _fail(rel, "{} LABELSST record is truncated".format(where))
        index = struct.unpack_from("<I", body, 6)[0]
        if sst is None:
            _fail(rel, "worksheet '{}' cell {} uses a shared string but the workbook has no SST record".format(
                shown, _label(row, col)))
        if index >= len(sst):
            _fail(rel, "worksheet '{}' cell {} references shared string {} out of range ({} available)".format(
                shown, _label(row, col), index, len(sst)))
        return [(row, col, sst[index])]
    if rid == NUMBER:
        if len(body) < 14:
            _fail(rel, "{} NUMBER record is truncated".format(where))
        value = struct.unpack_from("<d", body, 6)[0]
        return [(row, col, _number(rel, value, "worksheet '{}' cell {}".format(shown, _label(row, col))))]
    if rid == RK:
        if len(body) < 10:
            _fail(rel, "{} RK record is truncated".format(where))
        rk = struct.unpack_from("<I", body, 6)[0]
        return [(row, col, _number(rel, _rk(rk), "worksheet '{}' cell {}".format(shown, _label(row, col))))]
    if rid == BOOLERR:
        if len(body) < 8:
            _fail(rel, "{} BOOLERR record is truncated".format(where))
        value, flag = body[6], body[7]
        if flag == 0:
            if value not in (0, 1):
                _fail(rel, "worksheet '{}' cell {} has an invalid boolean value {:#04x}".format(
                    shown, _label(row, col), value))
            return [(row, col, "true" if value else "false")]
        if flag == 1:
            return [(row, col, _error_text(value))]
        _fail(rel, "worksheet '{}' cell {} has an invalid BOOLERR flag {}".format(
            shown, _label(row, col), flag))
    return []


def _label(row, col):
    return "{}{}".format(importers._col_name(col), row + 1)


def _skipped_cont(recs, index):
    """CONTINUE records directly following record ``index`` (worksheet string records)."""
    out, i = [], index + 1
    while i < len(recs) and recs[i][1] == CONTINUE:
        out.append(recs[i][2])
        i += 1
    return out, i


def _sheet_cells(rel, recs, index, name, sst):
    """Parse one worksheet substream starting at record ``index`` into reused table_blocks."""
    shown = secrets.redact(name)
    off, rid, body = recs[index]
    if rid != BOF:
        _fail(rel, "BOUNDSHEET for worksheet '{}' points to offset {} which is not a BOF record".format(
            shown, off))
    _bof(rel, body, "worksheet '{}'".format(shown), 0x0010)
    rows, total, found_eof = {}, 0, False
    i = index + 1
    while i < len(recs):
        off, rid, body = recs[i]
        if rid == EOF:
            found_eof = True
            i += 1
            break
        if rid == BOF:
            _fail(rel, "worksheet '{}' has an unexpected BOF record at offset {}".format(shown, off))
        if rid == FILEPASS:
            _fail(rel, "encrypted .xls workbook (FILEPASS) is not supported; remove the password protection")
        where = "worksheet '{}' offset {}".format(shown, off)
        updates = []
        if rid in (LABELSST, NUMBER, RK, BOOLERR):
            updates = _cell_text(rel, shown, rid, body, sst, where)
        elif rid in (LABEL, RSTRING):
            if len(body) < 6:
                _fail(rel, "{} record 0x{:04X} is truncated".format(where, rid))
            rw, col = struct.unpack_from("<HH", body, 0)
            if rw >= MAX_ROWS or col >= MAX_COLUMNS:
                _fail(rel, "worksheet '{}' cell {} is out of range".format(shown, _label(rw, col)))
            conts, j = _skipped_cont(recs, i)
            reader = _Reader(rel, [body[6:]] + conts, "worksheet '{}' cell {} inline string".format(
                shown, _label(rw, col)))
            updates = [(rw, col, _xlstring(reader, rel, "worksheet '{}' inline string".format(shown)))]
            i = j - 1
        elif rid == MULRK:
            if len(body) < 12 or (len(body) - 6) % 6 or (len(body) - 6) // 6 < 1:
                _fail(rel, "{} MULRK record is malformed or truncated".format(where))
            rw, first = struct.unpack_from("<HH", body, 0)
            count = (len(body) - 6) // 6
            last = struct.unpack_from("<H", body, len(body) - 2)[0]
            if last != first + count - 1:
                _fail(rel, "{} MULRK record has inconsistent column range {}-{} for {} values".format(
                    where, first, last, count))
            for n in range(count):
                col = first + n
                if rw >= MAX_ROWS or col >= MAX_COLUMNS:
                    _fail(rel, "worksheet '{}' cell {} is out of range".format(shown, _label(rw, col)))
                rk = struct.unpack_from("<I", body, 4 + n * 6 + 2)[0]
                updates.append((rw, col, _number(
                    rel, _rk(rk), "worksheet '{}' cell {}".format(shown, _label(rw, col)))))
        elif rid == FORMULA:
            if len(body) < 22:
                _fail(rel, "{} FORMULA record is truncated".format(where))
            rw, col = struct.unpack_from("<HH", body, 0)
            if rw >= MAX_ROWS or col >= MAX_COLUMNS:
                _fail(rel, "worksheet '{}' cell {} is out of range".format(shown, _label(rw, col)))
            result = body[6:14]
            if result[6:8] == b"\xFF\xFF":
                kind = result[0]
                if kind == 0:
                    if i + 1 >= len(recs) or recs[i + 1][1] != STRING:
                        _fail(rel, "worksheet '{}' cell {} formula result is a string but no STRING record "
                                   "follows".format(shown, _label(rw, col)))
                    conts, j = _skipped_cont(recs, i + 1)
                    reader = _Reader(rel, [recs[i + 1][2]] + conts, "worksheet '{}' STRING record".format(
                        shown))
                    text = _xlstring(reader, rel, "worksheet '{}' STRING record".format(shown))
                    if not reader.done():
                        _fail(rel, "worksheet '{}' STRING record has trailing bytes".format(shown))
                    updates = [(rw, col, text)]
                    i = j - 1
                elif kind == 1:
                    if result[2] not in (0, 1):
                        _fail(rel, "worksheet '{}' cell {} formula has an invalid boolean result {:#04x}".format(
                            shown, _label(rw, col), result[2]))
                    updates = [(rw, col, "true" if result[2] else "false")]
                elif kind == 2:
                    updates = [(rw, col, _error_text(result[2]))]
                elif kind == 3:
                    updates = []
                else:
                    _fail(rel, "worksheet '{}' cell {} formula has an invalid cached result kind {:#04x}".format(
                        shown, _label(rw, col), kind))
            else:
                value = struct.unpack("<d", result)[0]
                updates = [(rw, col, _number(
                    rel, value, "worksheet '{}' cell {}".format(shown, _label(rw, col))))]
        for r, c, text in updates:
            if text == "":
                continue
            total += 1
            if total > MAX_CELLS:
                _fail(rel, "worksheet '{}' exceeds the {} cell limit".format(shown, MAX_CELLS))
            rows.setdefault(r, {})[c] = text
        i += 1
    if not found_eof:
        _fail(rel, "worksheet '{}' has no EOF record (truncated sheet substream)".format(shown))
    used = [(r + 1, cells) for r, cells in sorted(rows.items()) if any(v.strip() for v in cells.values())]
    if not used:
        return None
    heading = importers.table_heading("xls", name)
    return heading, importers.table_blocks(rel, "XLS sheet", shown, heading, used)


def _bof(rel, body, where, substream):
    if len(body) < 8:
        _fail(rel, "{} BOF record is truncated".format(where))
    version, kind = struct.unpack_from("<HH", body, 0)
    if version != 0x0600:
        _fail(rel, "unsupported BIFF version {:#06x} in {}; only BIFF8 (Excel 97-2003) .xls is supported".format(
            version, where))
    if kind != substream:
        _fail(rel, "{} BOF record has substream type {:#06x} (expected {:#06x})".format(
            where, kind, substream))


def _boundsheet(rel, offset, body):
    if len(body) < 8:
        _fail(rel, "BOUNDSHEET record at offset {} is truncated".format(offset))
    position, _state, kind = struct.unpack_from("<IBB", body, 0)
    cch, flags = body[6], body[7]
    if flags & 0xFE:
        _fail(rel, "BOUNDSHEET record at offset {} has invalid string flags {:#04x}".format(offset, flags))
    need = 8 + cch * (2 if flags & 1 else 1)
    if len(body) < need:
        _fail(rel, "BOUNDSHEET record at offset {} has a truncated sheet name".format(offset))
    try:
        name = body[8:need].decode("utf-16le" if flags & 1 else "latin-1")
    except UnicodeDecodeError:
        _fail(rel, "BOUNDSHEET record at offset {} has an invalid sheet name".format(offset))
    return position, kind, name


def _workbook(rel, stream, alias):
    recs, pos = [], 0
    while pos < len(stream):
        if len(stream) - pos < 4:
            _fail(rel, "Workbook stream has a truncated BIFF record header at offset {}".format(pos))
        rid, length = struct.unpack_from("<HH", stream, pos)
        if pos + 4 + length > len(stream):
            _fail(rel, "BIFF record 0x{:04X} at offset {} extends past the Workbook stream".format(rid, pos))
        recs.append((pos, rid, stream[pos + 4:pos + 4 + length]))
        if len(recs) > MAX_RECORDS:
            _fail(rel, "Workbook stream has too many BIFF records (limit {})".format(MAX_RECORDS))
        pos += 4 + length
    if not recs or recs[0][1] != BOF:
        _fail(rel, "Workbook stream does not start with a BIFF8 BOF record; only BIFF8 (Excel 97-2003) "
                   ".xls is supported")
    _bof(rel, recs[0][2], "workbook globals", 0x0005)
    bounds, sst, found_eof = [], None, False
    i = 1
    while i < len(recs):
        off, rid, body = recs[i]
        if rid == EOF:
            found_eof = True
            i += 1
            break
        if rid == BOF:
            _fail(rel, "unexpected additional BOF record in workbook globals at offset {}".format(off))
        if rid == FILEPASS:
            _fail(rel, "encrypted .xls workbook (FILEPASS) is not supported; remove the password protection")
        if rid == BOUNDSHEET:
            bounds.append(_boundsheet(rel, off, body))
        elif rid == SST:
            if sst is not None:
                _fail(rel, "Workbook has more than one SST record")
            segs, j = [body], i + 1
            while j < len(recs) and recs[j][1] == CONTINUE:
                segs.append(recs[j][2])
                j += 1
            sst = _sst(rel, segs)
            i = j
            continue
        i += 1
    if not found_eof:
        _fail(rel, "Workbook globals have no EOF record (truncated workbook)")
    if not bounds:
        _fail(rel, "XLS workbook has no worksheets; add a worksheet with a header row and data")
    by_off = {r[0]: n for n, r in enumerate(recs)}
    headings, blocks, seen = [], [], set()
    for position, kind, name in bounds:
        if kind != 0x00:
            continue
        if not name.strip():
            _fail(rel, "XLS workbook has a worksheet with an empty name")
        if name in seen:
            _fail(rel, "XLS workbook has duplicate worksheet name '{}'".format(secrets.redact(name)))
        seen.add(name)
        if position not in by_off:
            _fail(rel, "BOUNDSHEET for worksheet '{}' points to offset {}, which is not a BIFF record "
                       "boundary".format(secrets.redact(name), position))
        got = _sheet_cells(rel, recs, by_off[position], name, sst)
        if got is not None:
            headings.append(got[0])
            blocks.extend(got[1])
    if not headings:
        _fail(rel, "XLS workbook has no non-empty worksheets; add a header row and at least one data row")
    return headings, intake.assign_ids(alias, blocks)


def parse(rel, data, alias):
    """Parse .xls bytes into (headings, blocks); malformed/unsupported workbooks raise I02."""
    if not isinstance(data, (bytes, bytearray)):
        _fail(rel, "XLS source must be read as binary")
    data = bytes(data)
    if len(data) > MAX_FILE:
        _fail(rel, "XLS file is too large ({} bytes; limit {} MiB)".format(len(data), MAX_FILE >> 20))
    if data[:8] == SIG:
        return _workbook(rel, _cfb_workbook(rel, data), alias)
    low = data.lower()
    if data[:2] in (b"\xFF\xFE", b"\xFE\xFF"):
        low = data.decode("utf-16", "ignore").lower().encode("utf-8")
    if XML_SS in low or (low.lstrip()[:5] == b"<?xml" and b"<workbook" in low):
        _fail(rel, "XML Spreadsheet 2003 (.xls XML) is not supported; save the workbook as .xlsx or a "
                   "BIFF8 .xls")
    if b"<table" in low:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            _fail(rel, "not an OLE2/CFB .xls file, and its HTML content is not UTF-8 text")
        return html_tables.parse(rel, text, alias)
    _fail(rel, "not an OLE2/CFB .xls workbook (missing signature); only BIFF8 Excel 97-2003 .xls or an "
               "HTML table saved as .xls is supported")
