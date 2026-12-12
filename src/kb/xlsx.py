"""Đọc bảng tính .xlsx bằng thư viện chuẩn (zipfile + xml.etree), không cần openpyxl.

Chỉ đọc giá trị ô dạng chuỗi: shared strings, inline strings, số (giữ nguyên chuỗi trong XML). Vị trí cột lấy từ
tham chiếu ô (`D2`), nên ô trống ở giữa vẫn giữ đúng cột.
"""
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
      "p": "http://schemas.openxmlformats.org/package/2006/relationships"}


def _col(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n - 1


def _text(el) -> str:
    return "".join(t.text or "" for t in el.iter(f"{{{NS['m']}}}t"))


def _sheet_path(z: zipfile.ZipFile, sheet: int) -> str:
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rid = wb.findall("m:sheets/m:sheet", NS)[sheet].get(f"{{{NS['r']}}}id")
    rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
    target = next(r.get("Target") for r in rels.findall("p:Relationship", NS) if r.get("Id") == rid)
    target = target.lstrip("/")
    return target if target.startswith("xl/") else "xl/" + target


def read_xlsx(path: Path | str, sheet: int = 0) -> list[list[str]]:
    """Mọi hàng của một trang tính, mỗi hàng là list chuỗi (ô trống = ""), độ dài theo ô cuối có dữ liệu."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(path)
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = [_text(si) for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", NS)]
        root = ET.fromstring(z.read(_sheet_path(z, sheet)))
    rows = []
    for row in root.iter(f"{{{NS['m']}}}row"):
        cells: dict[int, str] = {}
        for i, c in enumerate(row.findall("m:c", NS)):
            ref = c.get("r")
            col = _col(ref) if ref else i
            t = c.get("t")
            if t == "inlineStr":
                val = _text(c.find("m:is", NS))
            else:
                v = c.find("m:v", NS)
                val = "" if v is None else (v.text or "")
                if t == "s" and val:
                    val = shared[int(val)]
            cells[col] = val
        width = max(cells) + 1 if cells else 0
        rows.append([cells.get(i, "") for i in range(width)])
    return rows
