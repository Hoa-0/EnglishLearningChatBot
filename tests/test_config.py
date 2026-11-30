import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import ROOT, db_path


def test_db_path_default(monkeypatch):
    monkeypatch.delenv("TLCN_DB", raising=False)
    assert db_path() == ROOT / "data" / "app.db"


def test_relative_tlcn_db_is_resolved_from_project_root(monkeypatch, tmp_path):
    monkeypatch.setenv("TLCN_DB", ".local/tmp.db")
    monkeypatch.chdir(tmp_path)                       # đứng ở thư mục khác vẫn ra cùng file
    assert db_path() == ROOT / ".local" / "tmp.db"


def test_absolute_tlcn_db_kept(monkeypatch, tmp_path):
    monkeypatch.setenv("TLCN_DB", str(tmp_path / "x.db"))
    assert db_path() == tmp_path / "x.db"


def test_config_is_cached_but_callers_get_independent_copies():
    from src.config import load_kcs, load_settings
    a = load_settings()
    a["planner"]["use_s_agent"] = "changed"
    a["new_key"] = 1
    b = load_settings()
    assert b["planner"]["use_s_agent"] is True and "new_key" not in b
    k = load_kcs()
    k[0]["code"] = "X"
    assert load_kcs()[0]["code"] == "K1"
