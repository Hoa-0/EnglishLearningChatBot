"""Bài tập từ lỗi trong bài viết của chính người học (không dùng mô hình ngôn ngữ).

Như kho ERRANT ngày 3: câu "sai" = câu gốc đã sửa mọi lỗi khác (chỉ còn lỗi đích), câu "đúng" = sửa hết; mỗi chỉnh sửa
thành một bài `choose` và một bài `fix` — nhưng dạng "phần in đậm" (src/bank/focus.py): đề là câu sai với chỗ lỗi in
đậm, đáp án chỉ là phần đó (câu có thể còn lỗi bộ sửa không phát hiện; kiểm tay 50 bài 2026-12-20: hỏi cả câu chỉ 72%
hợp lệ với chỉnh sửa Qwen). Chỉ lấy KC có độ chính xác phát hiện ≥ personal.own_errors.min_precision.
Bài lưu trong bảng exercise với owner_user_id; không vào ExerciseBank chung.
"""
import json
import random
import sqlite3

from src.bank.errant_bank import _NORM, is_clean
from src.bank.focus import mark_change
from src.bank.grade import normalize
from src.bank.m2 import Variant
from src.diagnosis.service import kc_precision
from src.planner.agents import pick_exercise
from src.personal.sentences import apply_in_sentence, sentence_edits

_SKIP_TYPES = ("UNK", "OTHER")


def variants_from_essay(text: str, diag: dict, precision: dict[str, float], min_precision: float,
                        clean_cfg: dict) -> list[tuple[int, Variant]]:
    edits = (diag or {}).get("edits") or []
    out = []
    for i, e in enumerate(edits):
        kc, etype = e.get("kc"), e.get("type") or ""
        if not kc or precision.get(kc, 0) < min_precision or any(t in etype for t in _SKIP_TYPES):
            continue
        found = sentence_edits(text, edits, i)
        if not found:
            continue
        raw, local, li = found
        others = set(range(len(local))) - {li}
        wrong = apply_in_sentence(raw, local, others).translate(_NORM)
        correct = apply_in_sentence(raw, local, set(range(len(local)))).translate(_NORM)
        if normalize(wrong) == normalize(correct) or not (is_clean(wrong, clean_cfg) and is_clean(correct, clean_cfg)):
            continue
        op, _, label = etype.partition(":")
        out.append((i, Variant(sentence_index=e.get("sentence", 0), kc=kc, label=label, op=op, etype=etype,
                               wrong=wrong, correct=correct)))
    return out


def focus_exercises(v: Variant, meta: dict, difficulty: float, rng: random.Random) -> list[dict]:
    """Một bài `choose` (chọn cách viết đúng cho phần in đậm) và một bài `fix` (sửa phần in đậm)."""
    marked = mark_change(v.wrong, v.correct)
    if marked is None:
        return []
    prompt, wrong, right = marked
    source = {"corpus": meta["corpus"], "file": meta["file"], "essay_id": meta["essay_id"],
              "sentence": v.sentence_index, "errant": v.etype}
    common = {"kc": v.kc, "difficulty": difficulty, "cefr": meta.get("cefr"), "source": source, "prompt": prompt,
              "answer": right}
    options = [wrong, right]
    rng.shuffle(options)
    return [{"type": "choose", "options": options, **common}, {"type": "fix", "options": None, **common}]


def build_own_exercises(con: sqlite3.Connection, user_id: str, essay_id: int, text: str, diag: dict | None,
                        mastery: dict[str, float], precision: dict[str, float], min_precision: float,
                        clean_cfg: dict) -> int:
    """Lưu bài cá nhân của một bài viết (không trùng: cùng bài viết + chỉnh sửa + dạng). Trả số bài mới.
    Người gọi lo giao dịch."""
    if not diag:
        return 0
    have = {(r[0], r[1]) for r in con.execute(
        "SELECT json_extract(source, '$.edit_index'), type FROM exercise WHERE owner_user_id = ? "
        "AND json_extract(source, '$.essay_id') = ?", (user_id, essay_id))}
    n = 0
    for idx, v in variants_from_essay(text, diag, precision, min_precision, clean_cfg):
        meta = {"corpus": "own", "file": None, "essay_id": essay_id}
        for ex in focus_exercises(v, meta, float(mastery.get(v.kc, 0.5)), random.Random(f"own:{essay_id}:{idx}")):
            if (idx, ex["type"]) in have:
                continue
            source = {"corpus": "own", "essay_id": essay_id, "edit_index": idx, "errant": v.etype}
            con.execute(
                "INSERT INTO exercise(kc, type, prompt, options, answer, difficulty, cefr, source, owner_user_id) "
                "VALUES (?,?,?,?,?,?,NULL,?,?)",
                (ex["kc"], ex["type"], ex["prompt"],
                 None if ex["options"] is None else json.dumps(ex["options"], ensure_ascii=False),
                 json.dumps(ex["answer"], ensure_ascii=False), min(max(ex["difficulty"], 0.0), 1.0),
                 json.dumps(source, ensure_ascii=False), user_id))
            n += 1
    return n


def generate_for_essay(con: sqlite3.Connection, user_id: str, essay_id: int, text: str, diag: dict | None,
                       mastery: dict[str, float], settings: dict) -> int:
    """Gọi từ save_diagnosis (trong giao dịch của nó): đọc ngưỡng và độ chính xác từ cấu hình."""
    return build_own_exercises(con, user_id, essay_id, text, diag, mastery, kc_precision(settings),
                               settings["personal"]["own_errors"]["min_precision"], settings["bank"])


def pick_own(con: sqlite3.Connection, user_id: str, kc: str, mk: float, seen: dict[int, int],
             rng: random.Random) -> dict | None:
    """Bài cá nhân chưa làm của người này cho KC này (chỉnh sửa gốc chưa bị "bỏ qua"), chọn như D-Agent; None nếu hết."""
    rows = [{"id": r[0], "kc": r[1], "difficulty": float(r[2]), "type": r[3]} for r in con.execute(
        "SELECT x.id, x.kc, x.difficulty, x.type FROM exercise x WHERE x.owner_user_id = ? AND x.kc = ? "
        "AND NOT EXISTS (SELECT 1 FROM edit_decision d WHERE d.decision = 'ignore' "
        "AND d.essay_id = json_extract(x.source, '$.essay_id') AND d.edit_index = json_extract(x.source, '$.edit_index')) "
        "ORDER BY x.id", (user_id, kc))]
    unseen = [r for r in rows if r["id"] not in seen]
    return pick_exercise(unseen, mk, {}, rng) if unseen else None
