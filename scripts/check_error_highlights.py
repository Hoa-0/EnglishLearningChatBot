"""Kiểm vị trí tô lỗi trên bài W&I dev thật (văn bản gốc của người học) — xuất trang HTML để soát tay.

    python scripts/check_error_highlights.py --serve        # chẩn đoán thật qua máy phục vụ (Qwen + ERRANT)
    python scripts/check_error_highlights.py                 # không máy phục vụ: "bộ sửa" là chỉnh sửa vàng của W&I

Đọc data/raw/wi+locness/json/*.dev.json (chỉ đọc). Kết quả là dữ liệu dẫn xuất Cambridge nên ghi vào .local/
(gitignore), không commit. In số chỉnh sửa lệch (đoạn tô khác chữ gốc) — phải bằng 0.
"""
import argparse
import html
import json
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

WI_DEV = ROOT / "data" / "raw" / "wi+locness" / "json"


def check_essay(text: str, diag: dict) -> list[dict]:
    """Các chỉnh sửa có đoạn tô không khớp chữ gốc."""
    return [e for e in diag.get("edits", [])
            if not (0 <= e["char_start"] <= e["char_end"] <= len(text) and text[e["char_start"]:e["char_end"]] == e["orig"])]


def load_dev(n: int, seed: int, min_words: int = 120, max_words: int = 400) -> list[dict]:
    rows = []
    for f in sorted(WI_DEV.glob("*.dev.json")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                if min_words <= len(d["text"].split()) <= max_words:
                    gold = d.get("edits") or []
                    rows.append({"id": d["id"], "text": d["text"], "gold": gold[0][1] if gold else []})
    return random.Random(seed).sample(rows, min(n, len(rows)))


def render(essays: list[dict]) -> str:
    parts = ["<!doctype html><meta charset='utf-8'><title>Kiểm vị trí tô lỗi</title><style>"
             "body{font:15px/1.6 system-ui;max-width:900px;margin:24px auto}mark{background:#ffe3e6;border-bottom:2px solid #c42b3c}"
             "mark.ins{background:#e6f6d5;border-bottom:2px solid #3f8f1f}.essay{border:1px solid #ccc;border-radius:8px;padding:12px 16px;margin:18px 0}"
             "pre{white-space:pre-wrap;font:inherit}table{border-collapse:collapse;font-size:13px}td,th{border:1px solid #ddd;padding:3px 6px}"
             ".bad{background:#fdd}</style><h1>Kiểm vị trí tô lỗi trên W&amp;I dev</h1>"]
    for i, e in enumerate(essays, 1):
        text, edits = e["text"], sorted(e["diag"].get("edits", []), key=lambda x: (x["char_start"], x["char_end"]))
        out, pos = [], 0
        for ed in edits:
            if ed["char_start"] < pos:
                continue
            out.append(html.escape(text[pos:ed["char_start"]]))
            seg = text[ed["char_start"]:ed["char_end"]]
            cls = " class='ins'" if not seg else ""
            out.append(f"<mark{cls} title='{html.escape(ed['correction'])}'>{html.escape(seg) or '^'}</mark>")
            pos = ed["char_end"]
        out.append(html.escape(text[pos:]))
        bad = {id(x) for x in e["bad"]}
        rows = "".join(f"<tr class='{'bad' if id(ed) in bad else ''}'><td>{html.escape(ed['orig'])}</td>"
                       f"<td>{html.escape(text[ed['char_start']:ed['char_end']])}</td><td>{html.escape(ed['correction'])}</td>"
                       f"<td>{ed.get('kc') or ''}</td><td>{ed.get('type')}</td></tr>" for ed in edits)
        parts.append(f"<div class='essay'><h3>{i}. {html.escape(e['id'])} — {len(edits)} chỉnh sửa, lệch {len(e['bad'])}</h3>"
                     f"<pre>{''.join(out)}</pre><table><tr><th>orig</th><th>đoạn tô</th><th>sửa</th><th>KC</th><th>loại</th></tr>{rows}</table></div>")
    return "".join(parts)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--serve", action="store_true")
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", default=".local/error_highlight_check")
    a = ap.parse_args(argv)
    from src.config import load_env, load_settings
    from src.diagnosis.service import diagnose_essay, serve_from_config, serve_health_problem
    cfg = load_settings()
    corrector = lambda sents: list(sents)                       # noqa: E731 — bộ sửa đồng nhất
    if a.serve:
        load_env()
        serve = serve_from_config(cfg)
        if serve is None:
            raise SystemExit("--serve cần TLCN_SERVE_URL (máy phục vụ)")
        problem = serve_health_problem(serve, need=("qwen",))   # URL sai/máy tắt: báo rõ, không in traceback
        if problem:
            raise SystemExit(problem)
        corrector = serve.corrector
    essays, total, n_bad, t0 = [], 0, 0, time.time()
    for d in load_dev(a.n, a.seed):
        try:
            diag = (diagnose_essay(d["text"], _dummy_scores(), corrector, cfg) if a.serve
                    else _gold_diag(d["text"], d["gold"]))
        except (RuntimeError, OSError) as e:
            raise SystemExit(f"Máy phục vụ lỗi ở bài {d['id']} ({e}); chạy lại khi máy ổn định.")
        bad = check_essay(d["text"], diag)
        essays.append({**d, "diag": diag, "bad": bad})
        total += len(diag.get("edits", []))
        n_bad += len(bad)
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    (out / "index.html").write_text(render(essays), encoding="utf-8")
    summary = {"essays": len(essays), "edits": total, "misaligned": n_bad, "serve": a.serve,
               "seconds": round(time.time() - t0, 1)}
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(essays)} bài, {total} chỉnh sửa, misaligned {n_bad} → {out / 'index.html'}")
    return 0 if n_bad == 0 else 1


def _dummy_scores() -> dict:
    """diagnose_essay cần điểm 6 tiêu chí để tính mastery khởi tạo; ở đây chỉ kiểm vị trí nên dùng 3,0."""
    from src.config import load_criteria
    return {c: 3.0 for c in load_criteria()}


def gold_corrector(text: str, gold: list) -> list[str]:
    """Câu đã sửa theo chỉnh sửa vàng W&I ([start, end, sửa] theo ký tự trên văn bản gốc), cùng thứ tự câu tách được.
    Dùng thay Qwen khi không có máy phục vụ: kiểm vị trí tô trên văn bản thật, nhiều lỗi."""
    from src.diagnosis.spans import split_sentences_with_offsets
    out = []
    for sent, start, cmap in split_sentences_with_offsets(text):
        s0, s1 = start, cmap[-1] + 1
        piece = text[s0:s1]
        for a, b, cor in sorted((g for g in gold if s0 <= g[0] and g[1] <= s1), key=lambda g: g[0], reverse=True):
            piece = piece[:a - s0] + (cor or "") + piece[b - s0:]
        out.append(" ".join(piece.split()))
    return out


def _gold_diag(text: str, gold: list) -> dict:
    from src.bank.m2 import build_connective_rule, build_errant_map
    from src.config import load_kcs
    from src.diagnosis.kc import Diagnoser
    from src.diagnosis.service import _annotator
    kcs = load_kcs()
    fixed = gold_corrector(text, gold)
    return Diagnoser(lambda s: fixed, _annotator(), build_errant_map(kcs), build_connective_rule(kcs)).diagnose(text)


if __name__ == "__main__":
    sys.exit(main())
