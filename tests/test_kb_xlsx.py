"""Đọc xlsx bằng thư viện chuẩn: shared strings, inline strings, vị trí cột theo tham chiếu ô."""
import zipfile

import pytest

from src.kb.xlsx import read_xlsx

WORKBOOK = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
 xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>"""
RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
 Target="worksheets/sheet1.xml"/></Relationships>"""
SST = """<?xml version="1.0" encoding="UTF-8"?>
<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<si><t>word</t></si><si><t>definition</t></si><si><t>go</t></si><si><r><t>to </t></r><r><t>move</t></r></si></sst>"""
SHEET = """<?xml version="1.0" encoding="UTF-8"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>
<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>
<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c><c r="D2" t="inlineStr"><is><t>x</t></is></c></row>
<row r="3"><c r="A3"><v>12</v></c></row>
</sheetData></worksheet>"""


def _xlsx(path):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", WORKBOOK)
        z.writestr("xl/_rels/workbook.xml.rels", RELS)
        z.writestr("xl/sharedStrings.xml", SST)
        z.writestr("xl/worksheets/sheet1.xml", SHEET)
    return path


def test_read_xlsx_shared_and_inline_strings(tmp_path):
    rows = read_xlsx(_xlsx(tmp_path / "a.xlsx"))
    assert rows[0][:2] == ["word", "definition"]
    assert rows[1] == ["go", "to move", "", "x"]
    assert rows[2][0] == "12"


def test_read_xlsx_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        read_xlsx(tmp_path / "none.xlsx")
