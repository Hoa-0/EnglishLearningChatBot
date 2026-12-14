"""Script lấy mẫu câu điền từ để kiểm tay."""
import importlib.util
from pathlib import Path

from src.config import load_settings
from src.vocab.examples import build_examples
from tests.vocab_helpers import make_vocab_db

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_vocab_examples", ROOT / "scripts" / "check_vocab_examples.py")
cve = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cve)


def test_sample_deterministic_and_n(tmp_path):
    con = make_vocab_db(tmp_path)
    build_examples(con, load_settings())
    a, b = cve.sample(con, 4, 7), cve.sample(con, 4, 7)
    assert a == b and len(a) == 4
    r = a[0]
    assert "___" in r["prompt"] and r["answer"] and r["valid"] == "" and r["word"] and r["cefr"]
    assert len(cve.sample(con, 999, 7)) == con.execute("SELECT COUNT(DISTINCT word) FROM vocab_example").fetchone()[0]


def test_summarize_ignores_blank(tmp_path):
    con = make_vocab_db(tmp_path)
    build_examples(con, load_settings())
    rows = cve.sample(con, 4, 7)
    rows[0]["valid"], rows[1]["valid"], rows[2]["valid"] = "1", "1", "0"
    p = tmp_path / "s.csv"
    cve.write_csv(rows, p)
    assert cve.summarize(p) == {"n": 3, "valid": 2, "rate": 2 / 3}
