"""Đo tự động: 5 nhiệm vụ mẫu chạy qua API (đúng chuỗi request của giao diện) và thời gian phản hồi.

    python scripts/measure_tasks.py [--users 10]       # cần máy phục vụ (TLCN_SERVE_URL)

Chạy ứng dụng thật (server.main.create_app) trên MỘT BẢN SAO tạm của DB, với máy phục vụ thật. Mỗi người học giả
("bench-i") làm lần lượt 5 nhiệm vụ:
    1. essay    — nộp một bài viết ELLIPSE (150–350 từ) rồi mở trang phân tích
    2. stage    — mở chặng, làm hết 10 bài (cứ bài thứ 3 trả lời sai để có lời giải thích), sang bài sau
    3. tutor    — mở phiên trợ lý, hỏi về lỗi số 1 trong bài viết
    4. reading  — mở danh sách bài đọc B1, mở một bài, nộp câu trả lời
    5. talk     — mở tình huống đóng vai, gửi 3 lượt, kết thúc và xem tóm tắt (chấm mục tiêu)
Thời gian từng request lấy từ nhật ký api_timing (server/timing.py). Ghi data/processed/system_eval/tasks.json,
performance.json, performance.md. Không ghi gì vào DB của ứng dụng.
"""
import argparse
import json
import os
import random
import re
import shutil
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "processed" / "system_eval"
TASKS = ["essay", "stage", "tutor", "reading", "talk"]
TASK_VI = {"essay": "Viết bài chẩn đoán, xem phân tích", "stage": "Làm hết một chặng luyện tập (10 bài)",
           "tutor": "Hỏi trợ lý về một lỗi", "reading": "Đọc một bài và nộp câu trả lời",
           "talk": "Đóng vai một tình huống đến tóm tắt"}
KEY_ROUTES = {("POST", "/api/essays"): "Nộp bài viết (chấm điểm + sửa lỗi + chẩn đoán)",
              ("POST", "/api/journey/submit"): "Nộp bài luyện (sai: kèm lời giải thích của Qwen)",
              ("POST", "/api/tutor/sessions/{sid}/messages"): "Trợ lý trả lời một câu hỏi",
              ("POST", "/api/roleplay/sessions/{sid}/turns"): "Một lượt đóng vai (tìm lỗi + trả lời)",
              ("POST", "/api/roleplay/sessions/{sid}/end"): "Kết thúc đóng vai (chấm mục tiêu)",
              ("POST", "/api/reading/passages/{rid}/submit"): "Nộp bài đọc (không dùng mô hình)",
              ("GET", "/api/journey/current"): "Mở bài luyện hiện tại (không dùng mô hình)"}
SEED = 20261220


def percentile(xs: list[float], q: float) -> float:
    """Phân vị theo hạng gần nhất."""
    s = sorted(xs)
    k = max(1, -(-len(s) * q // 100))
    return s[int(k) - 1]


def timing_summary(rows) -> list[dict]:
    by = defaultdict(list)
    for route, method, status, ms in rows:
        by[(route, method)].append((status, ms))
    out = []
    for (route, method), v in sorted(by.items()):
        ok = [ms / 1000 for st, ms in v if st < 400]
        out.append({"route": route, "method": method, "n": len(v), "errors": sum(st >= 400 for st, _ in v),
                    "p50_s": round(percentile(ok, 50), 3) if ok else None,
                    "p95_s": round(percentile(ok, 95), 3) if ok else None, "max_s": round(max(ok), 3) if ok else None})
    return out


def task_summary(runs: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for r in runs:
        by[r["task"]].append(r)
    return [{"task": t, "name": TASK_VI.get(t, t), "runs": len(v), "completion": sum(r["ok"] for r in v) / len(v),
             "requests_mean": mean(r["requests"] for r in v), "seconds_mean": round(mean(r["seconds"] for r in v), 2),
             "errors": [r["error"] for r in v if r.get("error")]} for t, v in by.items()]


# --- chạy thật ----------------------------------------------------------------------------------------------------
class Runner:
    def __init__(self, client, user: str):
        self.c, self.h, self.n = client, {"X-User": quote(user)}, 0

    def req(self, method: str, url: str, **kw):
        self.n += 1
        r = self.c.request(method, url, headers=self.h, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"{method} {url} → {r.status_code}: {r.text[:160]}")
        return r.json() if r.content else {}


def _essays(n: int) -> list[str]:
    import pandas as pd
    df = pd.read_csv(ROOT / "data/raw/ellipse/ELLIPSE_Final_github_train.csv", usecols=["full_text"])
    words = df["full_text"].str.split().str.len()
    df = df[(words >= 150) & (words <= 350)]
    return [" ".join(t.split()) for t in df.sample(n=n, random_state=SEED)["full_text"]]


def run_tasks(client, con, user: str, essay: str, talk_turns: list[str]) -> list[dict]:
    from src.bank.answers import wrong_answer
    from src.bkt.store import load_exercise
    out = []

    def task(name, fn):
        r, t0 = Runner(client, user), time.perf_counter()
        try:
            fn(r)
            out.append({"task": name, "ok": True, "requests": r.n, "seconds": time.perf_counter() - t0})
        except Exception as e:                                  # noqa: BLE001 — ghi lại, sang nhiệm vụ sau
            out.append({"task": name, "ok": False, "requests": r.n, "seconds": time.perf_counter() - t0,
                        "error": re.sub(r"https?://\S+", "<máy phục vụ>", str(e))[:200]})

    def essay_task(r):
        eid = r.req("POST", "/api/essays", json={"text": essay, "prompt": "ELLIPSE"})["id"]
        r.req("GET", f"/api/essays/{eid}")

    def stage_task(r):
        r.req("POST", "/api/journey/stages")
        for i in range(10):
            q = r.req("GET", "/api/journey/current")["question"]
            ex = load_exercise(con, q["exercise_id"])
            ans = wrong_answer(ex) if i % 3 == 2 else ex["answer"]
            r.req("POST", "/api/journey/submit", json={"exercise_id": q["exercise_id"], "answer": ans})
            r.req("POST", "/api/journey/next")
        if r.req("GET", "/api/journey/current")["mode"] != "stage_done":
            raise RuntimeError("chặng chưa xong sau 10 bài")

    def tutor_task(r):
        sid = r.req("POST", "/api/tutor/sessions")["session"]["id"]
        msgs = r.req("POST", f"/api/tutor/sessions/{sid}/messages", json={"question": "Giải thích lỗi số 1 giúp mình"})
        if not msgs.get("messages"):
            raise RuntimeError("trợ lý không trả lời")

    def reading_task(r):
        ps = r.req("GET", "/api/reading/passages", params={"level": "B1"})["items"]
        p = r.req("GET", f"/api/reading/passages/{ps[0]['id']}")
        r.req("POST", f"/api/reading/passages/{p['id']}/submit", json={"answers": {str(q["id"]): 0 for q in p["questions"]}})

    def talk_task(r):
        sid = r.req("POST", "/api/roleplay/sessions", json={"situation": "cafe_order"})["session"]["id"]
        for t in talk_turns:
            r.req("POST", f"/api/roleplay/sessions/{sid}/turns", json={"text": t})
        if not r.req("POST", f"/api/roleplay/sessions/{sid}/end")["summary"]:
            raise RuntimeError("không có tóm tắt")

    for name, fn in zip(TASKS, (essay_task, stage_task, tutor_task, reading_task, talk_task)):
        task(name, fn)
    return out


def server_info(h: dict) -> dict:
    return {"gpus": h.get("gpus"), "qwen_replicas": h.get("qwen_replicas") or 1, "qwen_4bit": h.get("qwen_4bit"),
            "qwen_model": h.get("qwen_model")}


def render_md(tasks: list[dict], perf: list[dict], server: dict | None = None) -> str:
    s = server_info(server or {})
    lines = [f"Máy phục vụ lúc đo: {s['gpus']} GPU, {s['qwen_replicas']} bản Qwen ({s['qwen_model']}, "
             f"4-bit: {s['qwen_4bit']}), qua tunnel; một người dùng tại một thời điểm.", "",
             "## Năm nhiệm vụ mẫu (chạy qua API)", "", "| Nhiệm vụ | Số lần | Hoàn thành | Request TB | Thời gian TB (s) |",
             "|---|---|---|---|---|"]
    lines += [f"| {t['name']} | {t['runs']} | {t['completion']:.0%} | {t['requests_mean']:.1f} | {t['seconds_mean']} |"
              for t in tasks]
    lines += ["", "## Thời gian phản hồi", "", "| Thao tác | Route | n | Lỗi | Trung vị (s) | p95 (s) | Lớn nhất (s) |",
              "|---|---|---|---|---|---|---|"]
    for p in perf:
        name = KEY_ROUTES.get((p["method"], p["route"]))
        if name:
            lines.append(f"| {name} | {p['method']} {p['route']} | {p['n']} | {p['errors']} | {p['p50_s']} | "
                         f"{p['p95_s']} | {p['max_s']} |")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--users", type=int, default=10)
    a = ap.parse_args(argv)
    from fastapi.testclient import TestClient
    from src import config
    from src.db import connect, create_schema
    for k, v in config.load_env().items():
        os.environ.setdefault(k, v)
    from src.diagnosis.service import serve_from_config
    serve = serve_from_config(config.load_settings())
    health = {}
    try:                                                # phải TRẢ LỜI được: không đo nhầm chế độ dự phòng
        health = serve.chat.health() if serve is not None else {}
        ok = bool(health.get("chat"))
    except RuntimeError:
        ok = False
    if not ok:
        print("Cần máy phục vụ đang chạy: bật notebooks/model_serve.ipynb và đặt TLCN_SERVE_URL.")
        return 1
    from scripts.eval_talk_goals import SETS, load_cases
    case = next(c for c in load_cases(SETS["v2"]) if c["situation"] == "cafe_order")
    turns = [t for r, t in case["turns"] if r == "user"][:3]
    tmp = Path(tempfile.mkdtemp()) / "measure_tasks.db"
    shutil.copy(config.db_path(), tmp)
    from server.main import create_app
    con = connect(tmp)
    create_schema(con)                                  # bản sao có thể chưa có bảng api_timing (DB cũ)
    con.execute("DELETE FROM api_timing")
    con.commit()
    runs = []
    with TestClient(create_app(str(tmp))) as client:
        for i, essay in enumerate(_essays(a.users)):
            user = f"bench-{i}"
            res = run_tasks(client, con, user, essay, turns)
            runs += res
            print(f"  {user}: " + ", ".join(f"{r['task']} {'ok' if r['ok'] else 'LỖI'} {r['seconds']:.1f}s" for r in res),
                  flush=True)
    rows = con.execute("SELECT route, method, status, ms FROM api_timing").fetchall()
    con.close()
    tasks, perf = task_summary(runs), timing_summary([tuple(r) for r in rows])
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "tasks.json").write_text(json.dumps({"users": a.users, "server": server_info(health), "tasks": tasks},
                                               ensure_ascii=False, indent=2) + "\n",
                                    encoding="utf-8")
    (OUT / "performance.json").write_text(json.dumps(perf, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "performance.md").write_text(render_md(tasks, perf, health), encoding="utf-8")
    print(render_md(tasks, perf, health))
    return 0


if __name__ == "__main__":
    random.seed(SEED)
    sys.exit(main())
