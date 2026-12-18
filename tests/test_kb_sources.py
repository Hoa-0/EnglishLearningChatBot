"""Đọc nguồn kho tri thức (dữ liệu giả cùng định dạng file thật trong data/raw/kb/)."""
import zipfile

from src.kb.sources import attach_levels, load_cefr_levels, load_ngsl, load_onestop

SHEET_HEAD = ('<?xml version="1.0" encoding="UTF-8"?><worksheet '
              'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>')


def _defs_xlsx(path, rows):
    cells = "".join(
        f'<row r="{i}"><c r="A{i}" t="inlineStr"><is><t>{a}</t></is></c>'
        f'<c r="B{i}" t="inlineStr"><is><t>{b}</t></is></c></row>' for i, (a, b) in enumerate(rows, 1))
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels",
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="x" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", SHEET_HEAD + cells + "</sheetData></worksheet>")
    return path


def _ngsl(tmp_path):
    defs = _defs_xlsx(tmp_path / "defs.xlsx", [("Word", "Definitons"), ("go", "to move or travel"),
                                                ("e-mail", "message sent by computer"), ("book", "thing with pages")])
    forms = tmp_path / "forms.csv"
    forms.write_text("## comment line\r\n## another\r\nbook,books\r\nemail,emails,e-mail\r\ngo,goes,went,going,gone\r\n",
                     encoding="utf-8")
    stats = tmp_path / "stats.csv"
    stats.write_text("Lemma,SFI Rank,SFI,Adjusted Frequency per Million (U)\ngo,30,1,1\nbook,200,1,1\nemail,900,1,1\n",
                     encoding="utf-8")
    return load_ngsl(defs, forms, stats)


def test_load_ngsl_reads_definitions_and_forms(tmp_path):
    words = {w["word"]: w for w in _ngsl(tmp_path)}
    assert set(words) == {"go", "book", "email"}
    assert words["go"]["rank"] == 30 and words["go"]["definition_en"] == "to move or travel"
    assert {"go", "went", "gone"} <= set(words["go"]["forms"])
    assert words["email"]["definition_en"] == "message sent by computer"     # e-mail ↔ email
    assert words["go"]["example_en"] is None


def _cefr(tmp_path):
    cj = tmp_path / "cefrj.csv"
    cj.write_text("headword,pos,CEFR,CoreInventory 1,CoreInventory 2,Threshold\n"
                  "book,noun,A1,,,\nbook,verb,A2,,,\na.m./A.M./am/AM,adverb,A1,,,\nshared,adjective,B1,,,\n",
                  encoding="utf-8")
    oc = tmp_path / "octanove.csv"
    oc.write_text("headword,pos,CEFR,notes\ncloak,noun,C1,\nshared,adjective,C2,\n", encoding="utf-8")
    return load_cefr_levels([cj, oc])


def test_cefr_levels_lowest_and_fallback(tmp_path):
    levels = _cefr(tmp_path)
    vocab = [{"word": "book"}, {"word": "cloak"}, {"word": "zebra"}, {"word": "am"}]
    attach_levels(vocab, levels)
    v = {x["word"]: x for x in vocab}
    assert v["book"]["cefr"] == "A1" and sorted(v["book"]["cefr_by_pos"]) == [("noun", "A1"), ("verb", "A2")]
    assert v["book"]["pos"] == ["noun", "verb"]
    assert v["cloak"]["cefr"] == "C1"
    assert v["zebra"]["cefr"] is None and v["zebra"]["cefr_by_pos"] == [] and v["zebra"]["pos"] == []
    assert v["am"]["cefr"] == "A1"


def test_cefr_j_wins_over_octanove(tmp_path):
    vocab = [{"word": "shared"}]
    attach_levels(vocab, _cefr(tmp_path))
    assert vocab[0]["cefr"] == "B1"


def test_load_onestop_levels(tmp_path):
    for sub, lvl in (("Ele-Txt", "ele"), ("Int-Txt", "int"), ("Adv-Txt", "adv")):
        d = tmp_path / sub
        d.mkdir()
        (d / f"Arctic mapping-{lvl}.txt").write_text("﻿The Arctic is cold. \nIt is big.\n", encoding="utf-8")
    items = load_onestop(tmp_path)
    assert len(items) == 3 and len({i["id"] for i in items}) == 3
    assert sorted(i["cefr"] for i in items) == ["A2", "B1", "B2"]
    ele = next(i for i in items if i["cefr"] == "A2")
    assert ele["id"] == "reading:ose:arctic-mapping-ele" and ele["title"] == "Arctic mapping"
    assert not ele["text"].startswith("﻿") and ele["words"] == 7
    assert "Elementary" in ele["level_note"]
