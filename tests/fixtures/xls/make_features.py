#!/usr/bin/env python3
"""Build ``features.xlsx`` for the real ``features.xls`` fixture (tests/fixtures/xls/README.md).

Usage: ``python3 make_features.py /tmp/features.xlsx`` then convert with LibreOffice:
``soffice --headless --convert-to xls --outdir tests/fixtures/xls /tmp/features.xlsx``.
"""
import sys
import zipfile
from xml.sax.saxutils import escape

HEADERS = ["id", "flag_t", "flag_f", "error", "fstr", "fnum", "long_ascii", "long_cjk", "rich"]
CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/'
    'package/2006/content-types"><Default Extension="rels" ContentType="application/'
    'vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/'
    'xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'
)
ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
    'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
)
WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/'
    'spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships"><sheets><sheet name="Features" sheetId="1" r:id="rId1"/></sheets></workbook>'
)
BOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/'
    'package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
)


def inline(ref, text):
    return '<c r="{}" t="inlineStr"><is><t xml:space="preserve">{}</t></is></c>'.format(
        ref, escape(text))


def sheet_xml():
    head = "".join(inline("{}1".format(chr(65 + i)), name) for i, name in enumerate(HEADERS))
    row = [
        inline("A2", "F-1"),
        '<c r="B2" t="b"><v>1</v></c>',
        '<c r="C2" t="b"><v>0</v></c>',
        '<c r="D2" t="e"><v>#DIV/0!</v></c>',
        '<c r="E2" t="str"><f>CONCATENATE("ab","cd")</f><v>abcd</v></c>',
        '<c r="F2"><f>21*2</f><v>42</v></c>',
        inline("G2", "A" * 9000),
        inline("H2", "中" * 3000),
        '<c r="I2" t="inlineStr"><is><r><t>Rich </t></r><r><t>text</t></r></is></c>',
    ]
    return ('<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/'
            'spreadsheetml/2006/main"><sheetData><row r="1">{}</row><row r="2">{}</row></sheetData>'
            '</worksheet>').format(head, "".join(row))


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "features.xlsx"
    files = {
        "[Content_Types].xml": CONTENT_TYPES,
        "_rels/.rels": ROOT_RELS,
        "xl/workbook.xml": WORKBOOK,
        "xl/_rels/workbook.xml.rels": BOOK_RELS,
        "xl/worksheets/sheet1.xml": sheet_xml(),
    }
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, value in files.items():
            archive.writestr(name, value)
    print("wrote " + target)


if __name__ == "__main__":
    main()
