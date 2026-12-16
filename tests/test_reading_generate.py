"""Sinh câu hỏi đọc hiểu bằng mô hình (giả trong test), kiểm tự trả lời, chạy tiếp được."""
import json

import pytest

from src.config import load_settings
from src.reading.generate import parse_answers, parse_questions, process_passage, run

CFG = load_settings()["reading"]
KINDS = CFG["kinds"]
TEXT = ("Tom lives in a small town near the sea. Every morning he walks his dog on the beach.\n"
        "He works at a bakery and makes bread for the whole town. People say his bread is the best.\n"
        "Last year he won a prize for his cakes, and now visitors come from other cities.")


def q(kind, answer=1, evidence="Every morning he walks his dog on the beach.", options=None):
    return {"kind": kind, "question": f"Q {kind}?", "options": options or ["a", "b", "c", "d"], "answer": answer,
            "evidence": evidence}


def good_set():
    return [q("main", evidence=""), q("detail"), q("detail", 2, "He works at a bakery and makes bread for the whole town."),
            q("vocab", 0, "People say his bread is the best."), q("inference", 3, "now visitors come from other cities")]


def test_parse_questions_fenced_json():
    got = parse_questions("Here:\n```json\n" + json.dumps(good_set()) + "\n```\nDone.", TEXT, KINDS)
    assert len(got) == 5 and all(x["valid"] for x in got)


def test_parse_questions_wrong_count_none():
    assert parse_questions(json.dumps(good_set()[:4]), TEXT, KINDS) is None
    assert parse_questions("no json here", TEXT, KINDS) is None


def test_duplicate_options_invalid():
    s = good_set()
    s[1]["options"] = ["a", "A ", "c", "d"]
    got = parse_questions(json.dumps(s), TEXT, KINDS)
    assert got[1]["valid"] is False and got[0]["valid"] is True


def test_evidence_not_in_text_invalid_but_main_exempt():
    s = good_set()
    s[1]["evidence"] = "Tom hates the sea."
    s[0]["evidence"] = ""
    got = parse_questions(json.dumps(s), TEXT, KINDS)
    assert got[1]["valid"] is False and got[0]["valid"] is True


def test_parse_answers():
    assert parse_answers("1:B 2: D 3:X 4) A", 5) == [1, 3, None, 0, None]


def _answer_by_text(content: str, wanted: list[str | None]) -> str:
    """Trả lời bằng chữ cái của phương án có nội dung `wanted[i]` (phương án đã bị trộn trong lời nhắc)."""
    out, qi, letters = [], 0, {}
    for line in content.splitlines():
        line = line.strip()
        if line[:2] in ("A)", "B)", "C)", "D)"):
            letters[line[3:]] = line[0]
            if line[0] == "D":
                w = wanted[qi] if qi < len(wanted) else None
                out.append(f"{qi + 1}:{letters.get(w, 'X') if w else 'X'}")
                qi, letters = qi + 1, {}
    return " ".join(out)


class Fake:
    """Lượt sinh trả `gens`; có bài: trả theo nội dung `open_` (None = đáp án đúng); không có bài: theo `closed`."""

    def __init__(self, gens, open_=None, closed=None, multi=None):
        self.gens, self.open, self.closed, self.calls = list(gens), open_, closed, []
        self.multi = multi or set()                     # câu (chỉ số) mà lượt "liệt kê mọi phương án đúng" trả 2 chữ

    def __call__(self, messages, max_new_tokens=320):
        last = messages[-1]["content"]
        self.calls.append(last[:40])
        if "list ALL options" in last:
            right = [q["options"][q["answer"]] for q in good_set()]
            toks = _answer_by_text(last, right).split()
            return " ".join(t + ("A" if t[-1] != "A" else "B") if i in self.multi else t for i, t in enumerate(toks))
        if "Answer each" in last:
            spec = self.open if "Passage:" in last else self.closed
            if isinstance(spec, str):
                return spec
            right = [q["options"][q["answer"]] for q in good_set()]
            if spec is None:
                wanted = right if "Passage:" in last else [None] * 5
            else:
                wanted = [right[i] if i in spec else None for i in range(5)]
            return _answer_by_text(last, wanted)
        return self.gens.pop(0)


R = {"id": "reading:ose:tom-ele", "title": "Tom", "cefr": "A2", "text": TEXT}


def test_process_passage_filters():
    row = process_passage(Fake([json.dumps(good_set())], closed={0}), R, CFG)   # không có bài vẫn đoán đúng câu 1
    assert row["status"] == "ok" and row["reading_id"] == R["id"]
    passed = [x["passed"] for x in row["questions"]]
    assert passed == [False, True, True, True, True]


def test_process_passage_retries_bad_json_once():
    f = Fake(["garbage", json.dumps(good_set())])
    assert process_passage(f, R, CFG)["status"] == "ok"
    f2 = Fake(["garbage", "still bad"])
    assert process_passage(f2, R, CFG)["status"] == "invalid"
    assert sum(1 for c in f2.calls if "Answer each" not in c) == 2


def _readings():
    return [{"id": f"r{lv}{i}", "title": "T", "cefr": lv, "text": TEXT} for lv in ("B2", "A2", "B1") for i in range(2)]


class Server:
    def __init__(self, fail=False):
        self.fail, self.n = fail, 0

    def __call__(self, messages, max_new_tokens=320):
        self.n += 1
        if self.fail:
            raise RuntimeError("Không gọi được máy phục vụ tại http://secret: timed out")
        return Fake([json.dumps(good_set())])(messages, max_new_tokens)


def test_run_order_interleaves_levels(tmp_path):
    out = tmp_path / "q.jsonl"
    res = run(Server(), _readings(), out, CFG, sleep=lambda s: None, log=lambda *a: None)
    ids = [json.loads(line)["reading_id"] for line in out.read_text(encoding="utf-8").splitlines()]
    assert ids == ["rA20", "rB10", "rB20", "rA21", "rB11", "rB21"] and res["done"] == 6


def test_run_resumes_and_skips_done(tmp_path):
    out = tmp_path / "q.jsonl"
    run(Server(), _readings(), out, CFG, max_passages=2, sleep=lambda s: None, log=lambda *a: None)
    s = Server()
    res = run(s, _readings(), out, CFG, sleep=lambda s: None, log=lambda *a: None)
    assert res["done"] == 4 and len(out.read_text(encoding="utf-8").splitlines()) == 6


def test_run_stops_after_max_failures_without_partial_line(tmp_path):
    out = tmp_path / "q.jsonl"
    waits = []
    res = run(Server(fail=True), _readings(), out, CFG, sleep=waits.append, log=lambda *a: None, health=lambda: False)
    assert res["stopped"] == "server" and (not out.exists() or out.read_text() == "")
    assert len(waits) == CFG["max_failures"] - 1


def test_run_passage_error_when_server_healthy(tmp_path):
    out = tmp_path / "q.jsonl"
    res = run(Server(fail=True), _readings()[:2], out, CFG, sleep=lambda s: None, log=lambda *a: None,
              health=lambda: True)
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert [r["status"] for r in rows] == ["error", "error"] and res["stopped"] is None
    assert "secret" not in out.read_text(encoding="utf-8")                   # không ghi địa chỉ máy phục vụ


def test_retry_failed_redoes_invalid(tmp_path):
    out = tmp_path / "q.jsonl"
    out.write_text(json.dumps({"reading_id": "rA20", "status": "invalid"}) + "\n", encoding="utf-8")
    res = run(Server(), _readings()[2:4], out, CFG, sleep=lambda s: None, log=lambda *a: None)
    assert res["done"] == 1
    res = run(Server(), _readings()[2:4], out, CFG, retry_failed=True, sleep=lambda s: None, log=lambda *a: None)
    assert res["done"] == 1


# --- sửa sau review cuối ---------------------------------------------------------------------------------------------
def test_non_string_evidence_does_not_crash():
    s = good_set()
    s[1]["evidence"] = ["Every morning he walks his dog on the beach."]
    got = parse_questions(json.dumps(s), TEXT, KINDS)
    assert got is not None and got[1]["valid"] is False


def test_run_writes_invalid_row_on_unexpected_exception(tmp_path):
    def boom(messages, max_new_tokens=320):
        raise AttributeError("weird reply")
    out = tmp_path / "q.jsonl"
    res = run(boom, _readings()[:1], out, CFG, sleep=lambda s: None, log=lambda *a: None, health=lambda: True)
    rows = [json.loads(x) for x in out.read_text(encoding="utf-8").splitlines()]
    assert rows[0]["status"] == "invalid" and res["stopped"] is None


def test_options_shuffled_before_checks_key_follows():
    allb = good_set()
    for x in allb:
        x["answer"] = 1                                                # Qwen hay dồn đáp án ở B
    row = process_passage(Fake([json.dumps(allb)], open_="", closed=""), R, CFG)
    keys = [q["answer"] for q in row["questions"]]
    assert len(set(keys)) > 1                                         # sau khi trộn: không còn dồn ở B
    for q, orig in zip(row["questions"], allb):
        assert q["options"][q["answer"]] == orig["options"][orig["answer"]]


def test_constant_closed_reply_is_uninformative():
    class Echo(Fake):
        def __call__(self, messages, max_new_tokens=320):
            last = messages[-1]["content"]
            if "Answer each" in last and "Passage:" not in last:
                return "1:B 2:B 3:B 4:B 5:B"
            if "Answer each" in last or "list ALL options" in last:     # có bài: trả đúng đáp án sau khi trộn
                return " ".join(f"{i}:{'ABCD'[k]}" for i, k in enumerate(self.keys, start=1))
            return self.gens.pop(0)
    f = Echo([json.dumps(good_set())])
    import src.reading.generate as g
    orig = g._shuffle_q
    f.keys = []

    def spy(q, seed):
        out = orig(q, seed)
        f.keys.append(out["answer"])
        return out
    g._shuffle_q = spy
    try:
        row = process_passage(f, R, CFG)
    finally:
        g._shuffle_q = orig
    assert all(x["closed_answer"] is None for x in row["questions"])
    assert sum(x["passed"] for x in row["questions"]) == 5


def test_parse_answers_ignores_words_and_prefers_last_line():
    assert parse_answers("1. According to the passage 2. Based on it", 2) == [None, None]
    assert parse_answers("Let me think: 1:A\nFinal: 1:C 2:D", 2) == [2, 3]


def test_run_stops_after_consecutive_error_rows(tmp_path):
    out = tmp_path / "q.jsonl"
    res = run(Server(fail=True), _readings(), out, CFG, sleep=lambda s: None, log=lambda *a: None, health=lambda: True)
    assert res["stopped"] == "server" and len(out.read_text(encoding="utf-8").splitlines()) == CFG["max_failures"]


def test_evidence_near_verbatim_accepted_short_rejected():
    text = 'Amazon applied for " .shop", " .world" and other names last year in the United States.'
    s = good_set()
    s[1]["evidence"] = 'Amazon applied for ".shop", ".world" and other names last year'
    s[2]["evidence"] = "the"
    got = parse_questions(json.dumps(s), text, KINDS)
    assert got[1]["valid"] is True and got[2]["valid"] is False


# --- chạy song song (máy phục vụ có nhiều bản Qwen) ---------------------------------------------------------------
class SlowServer(Server):
    """Ghi lại số lời gọi chạy cùng lúc."""

    def __init__(self, fail=False):
        super().__init__(fail)
        import threading
        self.lock, self.active, self.peak = threading.Lock(), 0, 0

    def __call__(self, messages, max_new_tokens=320):
        import time as _t
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
        try:
            _t.sleep(0.03)
            return super().__call__(messages, max_new_tokens)
        finally:
            with self.lock:
                self.active -= 1


def test_run_workers_parallel_keeps_order(tmp_path):
    out = tmp_path / "q.jsonl"
    s = SlowServer()
    res = run(s, _readings(), out, CFG, sleep=lambda s: None, log=lambda *a: None, workers=2)
    ids = [json.loads(line)["reading_id"] for line in out.read_text(encoding="utf-8").splitlines()]
    assert ids == ["rA20", "rB10", "rB20", "rA21", "rB11", "rB21"] and res["done"] == 6
    assert s.peak == 2


def test_run_workers_respects_max_passages(tmp_path):
    out = tmp_path / "q.jsonl"
    res = run(SlowServer(), _readings(), out, CFG, max_passages=3, sleep=lambda s: None, log=lambda *a: None,
              workers=2)
    assert res["done"] == 3 and res["stopped"] == "limit"
    assert len(out.read_text(encoding="utf-8").splitlines()) == 3


def test_run_workers_dead_server_stops_without_lines(tmp_path):
    out = tmp_path / "q.jsonl"
    res = run(SlowServer(fail=True), _readings(), out, CFG, sleep=lambda s: None, log=lambda *a: None,
              health=lambda: False, workers=2)
    assert res["stopped"] == "server" and (not out.exists() or out.read_text() == "")


def test_pick_workers_defaults_to_server_replicas():
    from src.reading.generate import pick_workers
    assert pick_workers(None, {"chat": True}) == 1                     # máy phục vụ cũ: không báo số bản
    assert pick_workers(None, {"qwen_replicas": 2}) == 2
    assert pick_workers(1, {"qwen_replicas": 2}) == 1                  # người chạy chọn thì theo người chạy
    assert pick_workers(None, {"qwen_replicas": 0}) == 1


def test_second_correct_option_rejected():
    row = process_passage(Fake([json.dumps(good_set())], multi={2}), R, CFG)
    assert [x["passed"] for x in row["questions"]] == [True, True, False, True, True]
    assert row["questions"][2]["unique"] is False and len(row["questions"][2]["all_correct"]) == 2


def test_parse_all_correct_and_vocab_term():
    from src.reading.generate import parse_all_correct, vocab_term_ok
    assert parse_all_correct("ok\n1:B 2:AC 3:X 4:B,D", 5) == [{1}, {0, 2}, None, {1, 3}, None]
    text = "Bonuses are a method of payment that can be used with discretion."
    assert not vocab_term_ok({"kind": "vocab", "question": "What does the word 'discreetly' mean?"}, text)
    assert vocab_term_ok({"kind": "vocab", "question": "What does 'discretion' mean here?"}, text)
    assert vocab_term_ok({"kind": "detail", "question": "What does 'xyz' mean?"}, text)
    assert vocab_term_ok({"kind": "vocab", "question": "What does the word mean?"}, text)


def test_recheck_row_only_narrows_passed():
    from src.reading.generate import recheck_row
    row = process_passage(Fake([json.dumps(good_set())], closed={0}), R, CFG)
    for q in row["questions"]:
        for k in ("unique", "all_correct", "term_ok"):
            q.pop(k)
    out = recheck_row(Fake([], multi={3}), row, TEXT, CFG)
    assert [x["passed"] for x in out["questions"]] == [False, True, True, False, True]
    assert recheck_row(Fake([]), out, TEXT, CFG) is out             # đã kiểm rồi: không gọi lại
