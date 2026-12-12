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


# --- .env --------------------------------------------------------------------------------
def test_load_env_parses_and_follows_file_changes(monkeypatch, tmp_path):
    import os
    from src import config
    monkeypatch.setattr(config, "_FROM_ENV_FILE", {})
    for k in ("TLCN_T_URL", "TLCN_T_KEY", "TLCN_T_SHELL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("TLCN_T_SHELL", "from-shell")
    env = tmp_path / ".env"
    env.write_text('# chú thích\nexport TLCN_T_URL="https://a.trycloudflare.com"\nTLCN_T_KEY=abc  # khóa\n'
                   "TLCN_T_SHELL=from-file\n", encoding="utf-8")
    config.load_env(env)
    assert os.environ["TLCN_T_URL"] == "https://a.trycloudflare.com"
    assert os.environ["TLCN_T_KEY"] == "abc"
    assert os.environ["TLCN_T_SHELL"] == "from-shell"          # biến của shell được ưu tiên
    env.write_text("TLCN_T_URL=https://b.trycloudflare.com\n", encoding="utf-8")
    config.load_env(env)                                        # sửa file -> nhận URL mới, gỡ khóa đã xóa
    assert os.environ["TLCN_T_URL"] == "https://b.trycloudflare.com"
    assert "TLCN_T_KEY" not in os.environ
    env.unlink()
    config.load_env(env)
    assert "TLCN_T_URL" not in os.environ and os.environ["TLCN_T_SHELL"] == "from-shell"


def test_kc_display_fields_present():
    from src.config import load_kcs, load_settings
    kcs = load_kcs()
    assert len(kcs) == 14
    for k in kcs:
        for f in ("label_vi", "example_wrong", "example_right"):
            assert isinstance(k.get(f), str) and k[f].strip(), (k["code"], f)
        assert k["example_wrong"] != k["example_right"]
    ui = load_settings()["ui"]
    for key in ("score_bands", "score_labels", "mastery_bands", "mastery_labels",
                "essay_min_words", "essay_max_words", "essay_hard_max_words"):
        assert key in ui
    for b, lab in (("score_bands", "score_labels"), ("mastery_bands", "mastery_labels")):
        assert ui[b] == sorted(ui[b]) and len(ui[lab]) == len(ui[b]) + 1
    assert ui["essay_min_words"] < ui["essay_max_words"] < ui["essay_hard_max_words"]


# --- Nội dung trang phân tích ------------------------------------------------------------
def test_analysis_content_present():
    from src.config import load_analysis, load_criteria, load_kcs, load_settings
    kcs = load_kcs()
    assert len(kcs) == 14
    for k in kcs:
        assert k["cause_vi"].strip(), k["code"]
        ex = k["explain_example"]
        assert set(ex) == {"wrong", "right", "explanation"}, k["code"]
        assert all(str(v).strip() for v in ex.values()), k["code"]
    levels = load_analysis()["levels"]
    assert set(levels) == set(load_criteria())
    assert all(len(v) == 3 and all(s.strip() for s in v) for v in levels.values())
    assert set(load_settings()["analysis"]) == {"cefr_interval_mass", "cefr_min_words_train",
                                                "drill_length", "mattr_window"}
