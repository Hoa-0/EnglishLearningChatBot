"""Giao diện demo một trang (ngày 8): Viết → Chẩn đoán → Lộ trình → Viết lại, và trang Nguồn.

Chạy từ thư mục project:  streamlit run app/app.py
Người dùng xác định bằng tham số ?user=... trên URL; mọi trạng thái (bài viết, mastery, lộ trình, bài đang
chờ) nằm trong DB nên tải lại trang vẫn tiếp tục đúng chỗ.
"""
import json
import sys
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bkt.store import get_mastery, load_diag, save_diagnosis, submit_attempt  # noqa: E402
from src.chat.client import tutor_from_config  # noqa: E402
from src.chat.context import build_learning_context  # noqa: E402
from src.chat.fallback import fallback_reply  # noqa: E402
from src.chat.store import (create_chat_session, get_chat_messages, list_chat_sessions,
                            save_chat_message)  # noqa: E402
from src.chat.safety import answer_leaks, pending_answer  # noqa: E402
from src.chat.session_state import activate_chat_session  # noqa: E402
from src.chat.practice import (answer_key_text, answer_text, clear_active_practice, get_active_practice,
                               pick_practice_exercise, set_active_practice)  # noqa: E402
from src.config import db_path, load_criteria, load_kcs, load_settings  # noqa: E402
from src.db import connect, create_schema  # noqa: E402
from src.diagnosis.service import diagnose_essay, serve_from_config  # noqa: E402
from src.planner.goals import select_goals  # noqa: E402
from src.planner.metrics import e_p  # noqa: E402
from src.planner.path import ExerciseBank  # noqa: E402
from src.planner.session import PathSession  # noqa: E402
from src.prompts import INSTRUCTION, load_prompts  # noqa: E402
from src.scoring import model as scoring  # noqa: E402

MIN_WORDS, MAX_WORDS = 150, 250
CRIT_VI = {"cohesion": "Liên kết", "syntax": "Cấu trúc câu", "vocabulary": "Từ vựng",
           "phraseology": "Cụm từ", "grammar": "Ngữ pháp", "conventions": "Chính tả, dấu câu"}
TYPE_VI = {"choose": "Chọn câu viết đúng", "mcq4": "Chọn đáp án đúng", "fill": "Điền vào chỗ trống (___)",
           "fix": "Sửa lại câu cho đúng", "order": "Sắp xếp các câu thành đoạn văn"}
PAGES = ["1. Viết bài", "2. Chẩn đoán", "3. Lộ trình", "4. Viết lại", "5. Gia sư AI", "Nguồn"]

st.set_page_config(page_title="Luyện viết", page_icon="✍️", layout="centered")


# --- tài nguyên dùng chung ----------------------------------------------------------
@st.cache_resource
def get_con(path: str):
    con = connect(path, check_same_thread=False)
    create_schema(con)
    return con


@st.cache_resource
def get_bank(path: str) -> ExerciseBank:
    return ExerciseBank.from_db(get_con(path))


@st.cache_data
def prompts() -> list[str]:
    return load_prompts(29)


CFG = load_settings()
CRIT = load_criteria()
KCS = {k["code"]: k for k in load_kcs()}
DB = str(db_path())
SERVE = serve_from_config(CFG)
TUTOR = tutor_from_config(CFG)
st.sidebar.caption(f"DB: `{DB}`")
st.sidebar.caption("Gia sư AI: đã cấu hình Qwen" if TUTOR else "Gia sư AI: chưa cấu hình máy phục vụ Qwen")
st.sidebar.caption(f"Máy phục vụ: `{SERVE.url}`" if SERVE else
                   "Máy phục vụ: chưa cấu hình (chấm DeBERTa trên máy, không chẩn đoán theo KC)")

# DB phải tồn tại sẵn và đã nạp KC + kho bài: sqlite3 tự tạo file rỗng nếu đường dẫn sai (vd. TLCN_DB trỏ
# tới file chưa có), khi đó ghi mastery sẽ lỗi khóa ngoại vì bảng kc trống.
if not Path(DB).exists():
    st.error(f"Không tìm thấy DB `{DB}`. Kiểm tra biến môi trường TLCN_DB (đường dẫn tương đối tính từ thư mục "
             "project), hoặc bỏ biến này để dùng `data/app.db`. Muốn chạy trên bản sao: chép `data/app.db` "
             "sang đường dẫn đó trước.")
    st.stop()
con = get_con(DB)
n_kc = con.execute("SELECT COUNT(*) FROM kc").fetchone()[0]
n_ex = con.execute("SELECT COUNT(*) FROM exercise").fetchone()[0]
if n_kc < len(KCS) or n_ex == 0:
    st.error(f"DB `{DB}` chưa sẵn sàng: {n_kc}/{len(KCS)} KC, {n_ex} bài tập. Chạy từ thư mục project: "
             "`python scripts/init_db.py` rồi `python scripts/load_bank.py` (hoặc chép `data/app.db` đã nạp sẵn).")
    st.stop()


def kc_label(code: str) -> str:
    return f"{code} {KCS[code]['name']}"


def source_label(src: dict) -> str:
    if src.get("corpus"):
        names = {"wi": "Write & Improve (BEA-2019)", "fce": "FCE (BEA-2019)"}
        return f"Câu lỗi thật của người học — {names.get(src['corpus'], src['corpus'])}, bài {src.get('essay_id', '?')}"
    book = {"bissonnette": "Bissonnette, ESL Grammar The Way You Like It (CC BY-NC 4.0)",
            "british_council": "British Council LearnEnglish – Writing (dùng cá nhân)",
            "college_esl_writers": "College ESL Writers (CC BY-NC-SA 4.0)"}.get(src.get("book"), src.get("book"))
    detail = src.get("title") or src.get("section") or ""
    extra = f", {src['exercise']}" if src.get("exercise") else ""
    level = f" {src['level']}" if src.get("level") else ""
    return f"{book}{level} — {detail}{extra}".strip(" —")


def essays(user: str) -> tuple[dict | None, dict | None]:
    """(bài chẩn đoán gần nhất, bài viết lại sau nó)."""
    first = con.execute("SELECT * FROM essay WHERE user_id = ? AND round = 1 ORDER BY id DESC LIMIT 1",
                        (user,)).fetchone()
    if first is None:
        return None, None
    second = con.execute("SELECT * FROM essay WHERE user_id = ? AND round = 2 AND id > ? ORDER BY id DESC LIMIT 1",
                         (user, first["id"])).fetchone()
    return dict(first), (dict(second) if second else None)


def scores_of(essay: dict) -> dict[str, float]:
    return {c: essay[c] for c in CRIT}


def score_text(text: str) -> dict[str, float]:
    if SERVE:
        try:
            with st.spinner("Đang chấm bài viết trên máy phục vụ…"):
                return SERVE.scorer.score(text)
        except RuntimeError as e:
            st.warning(f"Máy phục vụ không chấm được ({e}); chấm bằng DeBERTa trên máy này.")
    with st.spinner("Đang chấm bài viết (khoảng 3 giây; lần đầu cần nạp mô hình)…"):
        return scoring.get_scorer().score(text)


def diagnose_kc(text: str, scores: dict[str, float]) -> dict | None:
    """Chẩn đoán lỗi theo KC bằng Qwen trên máy phục vụ (MR1); None nếu chưa cấu hình hoặc lỗi."""
    if not SERVE:
        return None
    try:
        with st.spinner("Đang tìm lỗi theo từng KC (Qwen sửa từng câu, khoảng 15–30 giây)…"):
            return diagnose_essay(text, scores, SERVE.corrector, CFG)
    except RuntimeError as e:
        st.warning(f"Không chẩn đoán được theo KC ({e}); mức thành thạo chỉ dựa trên điểm DeBERTa.")
        return None


def word_box(key: str, prompt_name: str, ref_words: int | None = None) -> str | None:
    """Ô viết có đếm từ; trả về bài viết khi bấm nộp và đủ điều kiện."""
    st.markdown(f"**Đề:** {prompt_name}  \n*{INSTRUCTION}*")
    text = st.text_area("Bài viết của bạn", key=key, height=260)
    n = len(text.split())
    ok = n >= MIN_WORDS
    msg = f"Số từ: **{n}** (cần {MIN_WORDS}–{MAX_WORDS})"
    if ref_words and abs(n - ref_words) > 0.2 * ref_words:
        msg += f" — nên giữ độ dài gần bài đầu ({ref_words} từ, ±20%) để so sánh công bằng"
    (st.caption if ok else st.warning)(msg)
    if n > MAX_WORDS:
        st.info("Bài dài hơn 250 từ vẫn được chấm, nhưng ứng dụng được thiết kế cho đoạn 150–250 từ.")
    if st.button("Nộp bài", key=key + "_submit", disabled=not ok, type="primary"):
        return text
    return None


# --- người dùng -------------------------------------------------------------------
st.title("Luyện viết tiếng Anh")
user = st.query_params.get("user", "")
if not user:
    st.write("Nhập tên để bắt đầu (tên được lưu trên địa chỉ trang để tải lại vẫn tiếp tục).")
    name = st.text_input("Tên người dùng")
    if st.button("Bắt đầu", disabled=not name.strip()):
        st.query_params["user"] = name.strip()
        st.rerun()
    st.stop()

first, second = essays(user)
session = PathSession.load(con, user, bank=get_bank(DB), settings=CFG) if first else None
# Trang mặc định theo tiến độ. Lộ trình xong nhưng chưa viết lại: vẫn ở trang 3 để thấy phản hồi bài cuối
# và bảng tổng kết; chỉ khi đã có bài viết lại mới mở trang 4.
stage = (0 if first is None else 1 if session is None else 3 if second is not None else 2)
st.sidebar.markdown(f"Người dùng: **{user}**")
page = st.sidebar.radio("Trang", PAGES, index=stage, key=f"page_{stage}")
if st.sidebar.button("Đổi người dùng"):
    st.query_params.clear()
    st.rerun()


# --- 1. Viết ------------------------------------------------------------------------
def page_write():
    st.header("1. Viết bài chẩn đoán")
    if first:
        st.success(f"Bạn đã nộp bài chẩn đoán (đề: {first['prompt']}, {first['word_count']} từ). Xem trang 2.")
        with st.expander("Bài đã nộp"):
            st.write(first["text"])
        return
    names = prompts()
    prompt_name = st.selectbox("Chọn đề", names, key="prompt_pick")
    text = word_box("essay1", prompt_name)
    if text:
        scores = score_text(text)
        diag = diagnose_kc(text, scores)
        save_diagnosis(con, user, text, scores, prompt=prompt_name,
                       mastery=diag["mastery"] if diag else None, diag=diag)
        st.rerun()


# --- 2. Chẩn đoán -------------------------------------------------------------------
def score_chart(scores: dict[str, float], goal_crit: list[str]) -> alt.LayerChart:
    """Thanh ngang theo thứ tự tiêu chí chuẩn, trục 1–5, tiêu chí mục tiêu tô màu khác, vạch ngưỡng."""
    df = pd.DataFrame({"Tiêu chí": [CRIT_VI[c] for c in CRIT], "Điểm": [scores[c] for c in CRIT],
                       "Gốc": 1.0, "Loại": ["Mục tiêu" if c in goal_crit else "Khác" for c in CRIT]})
    order = [CRIT_VI[c] for c in CRIT]
    bars = alt.Chart(df).mark_bar().encode(          # thanh đi từ 1 (đáy thang điểm), không từ 0
        x=alt.X("Gốc:Q", scale=alt.Scale(domain=[1, 5], nice=False), title="Điểm (1–5)",
                axis=alt.Axis(values=[1, 2, 3, 4, 5])),
        x2="Điểm:Q",
        y=alt.Y("Tiêu chí:N", sort=order, title=None, axis=alt.Axis(labelOverlap=False, labelLimit=160)),
        color=alt.Color("Loại:N", scale=alt.Scale(domain=["Mục tiêu", "Khác"], range=["#d9534f", "#5b8def"]),
                        legend=alt.Legend(title=None, orient="bottom")),
        tooltip=["Tiêu chí", alt.Tooltip("Điểm:Q", format=".2f")])
    rule = alt.Chart(pd.DataFrame({"x": [CFG["goals"]["score_threshold"]]})).mark_rule(
        strokeDash=[4, 4], color="gray").encode(x="x:Q")
    return (bars + rule).properties(height=280)


def page_diagnose():
    st.header("2. Chẩn đoán")
    if not first:
        st.info("Hãy viết bài ở trang 1 trước.")
        return
    scores = scores_of(first)
    mastery = get_mastery(con, user)
    goal_crit, goal_kcs = (session.goal_criteria, session.state.goals) if session else select_goals(scores, mastery)
    st.altair_chart(score_chart(scores, goal_crit), width="stretch")
    st.caption(f"Thang 1–5; vạch đứt: ngưỡng {CFG['goals']['score_threshold']}. Sai số của mô hình khoảng "
               "±0,47 điểm mỗi tiêu chí, chỉ nên xem như ước lượng.")

    low = [c for c in CRIT if scores[c] < CFG["goals"]["score_threshold"]]
    reason = (f"điểm dưới {CFG['goals']['score_threshold']}" if low
              else f"không tiêu chí nào dưới {CFG['goals']['score_threshold']}, nên chọn "
                   f"{CFG['goals']['fallback_lowest']} tiêu chí thấp nhất")
    st.markdown(f"**Tiêu chí mục tiêu** ({reason}): " + ", ".join(f"{CRIT_VI[c]} ({scores[c]:.2f})" for c in goal_crit))
    st.markdown("**KC cần luyện** (mức thành thạo dưới θ = "
                f"{CFG['mastery']['theta']}): " + (", ".join(kc_label(k) for k in goal_kcs) or "không có"))

    diag = load_diag(con, first["id"])
    rows = [{"KC": kc_label(k), "Tiêu chí": CRIT_VI[v["criterion"]], "Mức thành thạo": round(mastery[k], 2),
             "Mục tiêu": "✔" if k in goal_kcs else ""} for k, v in KCS.items()]
    if diag:
        for r, k in zip(rows, KCS):
            r["Từ điểm DeBERTa"] = round(diag["mastery_deberta"][k], 2)
            r["Lỗi phát hiện"] = diag["counts"].get(k, 0)
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    if diag:
        show_diag(diag)
    else:
        st.caption("Mức thành thạo lấy từ điểm DeBERTa (mọi KC cùng tiêu chí bằng nhau). Bật máy phục vụ "
                   "(notebooks/model_serve.ipynb) để chẩn đoán lỗi theo từng KC.")
    if session is None:
        if st.button("Bắt đầu lộ trình 10 bài", type="primary"):
            PathSession.start(con, user, bank=get_bank(DB), settings=CFG)
            st.rerun()


def show_diag(diag: dict):
    adj = diag["adjusted"]
    st.markdown(f"**Chẩn đoán theo KC** ({diag['n_words']} từ, {len(diag['edits'])} chỉnh sửa, "
                f"{diag['seconds']} giây): " + (", ".join(
                    f"{kc_label(k)} {diag['mastery_deberta'][k]:.2f} → **{diag['mastery'][k]:.2f}**" for k in adj)
                    or "không KC nào cần hạ mức thành thạo."))
    skipped = sorted((k for k in diag["counts"] if k not in adj),
                     key=lambda k: int(k[1:]))
    if skipped:
        st.caption("Có lỗi nhưng không điều chỉnh (độ chính xác phát hiện trên W&I dev chưa đủ "
                   f"{CFG['diagnosis']['min_precision']}): " + ", ".join(kc_label(k) for k in skipped))
    with st.expander("Các lỗi mô hình tìm thấy"):
        ed = [e for e in diag["edits"] if e["kc"]]
        if ed:
            st.dataframe(pd.DataFrame([{"Câu": e["sentence"] + 1, "KC": kc_label(e["kc"]), "Loại": e["type"],
                                        "Gốc": e["orig"] or "∅", "Sửa": e["correction"] or "∅"} for e in ed]),
                         hide_index=True, width="stretch")
        else:
            st.write("Không tìm thấy lỗi thuộc KC nào.")


# --- 3. Lộ trình --------------------------------------------------------------------
def answer_widget(ex: dict, key: str):
    """Ô trả lời theo dạng bài; trả về câu trả lời (None nếu chưa trả lời đủ)."""
    kind, opts = ex["type"], ex["options"]
    if kind in ("choose", "mcq4"):
        if kind == "mcq4" or not ex["prompt"].startswith("Chọn câu"):
            st.markdown(f"> {ex['prompt']}")
        pick = st.radio("Chọn một phương án", opts, index=None, key=key)
        return None if pick is None else opts.index(pick)
    if kind == "fill":
        st.markdown(f"> {ex['prompt']}")
        v = st.text_input("Từ điền vào chỗ trống", key=key)
        return v.strip() or None
    if kind == "fix":
        st.markdown(f"> {ex['prompt']}")
        v = st.text_input("Câu đã sửa (sửa trực tiếp câu dưới đây)", value=ex["prompt"], key=key)
        return v.strip() or None
    if kind == "order":
        picked = st.multiselect("Bấm chọn các câu theo đúng thứ tự", opts, key=key)
        return picked if len(picked) == len(opts) else None
    st.error(f"Dạng bài lạ: {kind}")
    return None


def show_feedback(fb: dict):
    key = fb["key"]
    if isinstance(key, list):
        key_text = "  \n".join(f"{i}. {s}" for i, s in enumerate(key, 1)) if fb["type"] == "order" else " / ".join(key)
    else:
        key_text = key
    delta = fb["after"] - fb["before"]
    head = f"Bài {fb['step']} — {'✅ Đúng' if fb['correct'] else '❌ Chưa đúng'}"
    body = (f"**Đáp án:** {key_text}  \n"
            f"Mức thành thạo {kc_label(fb['kc'])}: {fb['before']:.2f} → **{fb['after']:.2f}** ({delta:+.2f})")
    (st.success if fb["correct"] else st.warning)(f"{head}  \n{body}")
    if not fb["correct"] and delta > 0:
        st.caption("Mức thành thạo vẫn tăng nhẹ dù trả lời sai: mô hình BKT coi mỗi lần luyện là một cơ hội học.")


def page_path():
    st.header("3. Lộ trình luyện tập")
    if session is None:
        st.info("Hãy xem chẩn đoán và bấm “Bắt đầu lộ trình” ở trang 2.")
        return
    fb = session.last_feedback()
    if fb:
        show_feedback(fb)
    cur = session.current()
    if cur is None:
        st.info(f"Đã xong lộ trình ({session.step} bài). Chọn **4. Viết lại** ở thanh bên để viết bài mới "
                "và xem tiến bộ.")
        if session.history():
            st.dataframe(pd.DataFrame([{"Bài": h["step"], "KC": kc_label(h["kc"]), "Tác tử": h["agent"],
                                        "Độ khó": h["difficulty"], "Kết quả": "đúng" if h["correct"] else "sai",
                                        "Thành thạo": f"{h['before']:.2f} → {h['after']:.2f}"}
                                       for h in session.history()]), hide_index=True, width="stretch")
        return
    ex = cur["exercise"]
    st.progress(session.step / session.k, text=f"Bài {cur['step']} / tối đa {session.k}")
    if cur["agent"] == "S":
        tag = f"S — luyện so sánh với {kc_label(session.state.current)}"
    else:
        tag = ("P — theo lợi ích kỳ vọng" if CFG["planner"].get("policy") == "knowlp_g" else "P — theo lộ trình")
    st.markdown(f"**KC:** {kc_label(cur['kc'])} · **Tác tử:** {tag} · **Độ khó:** {ex['difficulty']:.2f}")
    st.markdown(f"**{TYPE_VI[ex['type']]}**")
    st.caption("Nguồn: " + source_label(json.loads(ex["source"])))
    answer = answer_widget(ex, key=f"ans_{session.path_id}_{cur['step']}")
    if st.button("Nộp bài tập", type="primary", disabled=answer is None, key=f"go_{session.path_id}_{cur['step']}"):
        session.submit(answer)
        st.rerun()


# --- 4. Viết lại --------------------------------------------------------------------
def page_rewrite():
    st.header("4. Viết lại và đo tiến bộ")
    if session is None or session.status != "done":
        st.info("Hãy hoàn thành lộ trình ở trang 3 trước.")
        return
    if second is None:
        names = prompts()
        idx = names.index(first["prompt"]) if first["prompt"] in names else 0
        prompt_name = st.selectbox("Đề (mặc định: cùng đề với bài đầu)", names, index=idx, key="prompt2")
        text = word_box("essay2", prompt_name, ref_words=first["word_count"])
        if text:
            scores = score_text(text)
            save_diagnosis(con, user, text, scores, prompt=prompt_name, round_=2, init=False)
            st.rerun()
        return
    s1, s2 = scores_of(first), scores_of(second)
    goals = session.goal_criteria
    df = pd.DataFrame([{"Tiêu chí": CRIT_VI[c] + (" (mục tiêu)" if c in goals else ""), "Trước": s1[c],
                        "Sau": s2[c], "Thay đổi": round(s2[c] - s1[c], 2)} for c in CRIT])
    st.dataframe(df, hide_index=True, width="stretch")
    value = e_p(s1, s2, goals)
    st.metric("E_p trên các tiêu chí mục tiêu", "—" if value is None else f"{value:+.3f}")
    st.caption("E_p = tổng mức tăng điểm / tổng khoảng còn có thể tăng (5 − điểm đầu), chỉ tính tiêu chí mục tiêu. "
               "Sai số DeBERTa (~0,47/tiêu chí) có thể lớn hơn mức tiến bộ sau 10 bài; một người học không đủ để kết luận.")
    st.caption("Muốn làm vòng mới: bấm “Đổi người dùng” ở thanh bên và nhập tên khác.")



# --- 5. Gia sư AI --------------------------------------------------------------------
def page_tutor():
    st.header("5. Gia sư AI đa lượt")
    st.caption(
        "Hỏi về lỗi trong bài viết, yêu cầu giải thích lại, xin gợi ý cho bài tập hoặc "
        "luyện tập theo những KC bạn còn yếu. Hội thoại được lưu để tiếp tục sau khi tải lại trang."
    )

    state_key = f"tutor_session_id_{user}"
    history_widget_key = f"tutor_history_{user}"
    sessions = list_chat_sessions(con, user)
    active_id = st.session_state.get(state_key)
    known_ids = {item["id"] for item in sessions}

    if st.button("＋ Cuộc trò chuyện mới", key="new_tutor_session"):
        new_id = create_chat_session(con, user)
        # Cập nhật cả phiên logic và selectbox trước khi widget được dựng.
        # Xóa widget key đôi khi khiến Streamlit khôi phục lựa chọn cũ từ frontend.
        activate_chat_session(st.session_state, user, new_id)
        st.rerun()

    if active_id not in known_ids:
        # Mở lại phiên gần nhất khi quay lại trang; chỉ tạo phiên mới nếu người học chưa có lịch sử.
        if sessions:
            active_id = sessions[0]["id"]
        else:
            active_id = create_chat_session(con, user)
            sessions = list_chat_sessions(con, user)
        activate_chat_session(st.session_state, user, active_id)

    if sessions:
        selected_id = st.selectbox(
            "Lịch sử trò chuyện",
            options=[item["id"] for item in sessions],
            index=next((i for i, item in enumerate(sessions) if item["id"] == active_id), 0),
            format_func=lambda sid: next(
                (item["title"] for item in sessions if item["id"] == sid), "Cuộc trò chuyện"
            ),
            key=history_widget_key,
        )
        if selected_id != active_id:
            st.session_state[state_key] = selected_id
            st.rerun()

    if TUTOR is None:
        st.info(
            "Máy phục vụ Qwen chưa được cấu hình. Trang vẫn lưu hội thoại và có phản hồi dự phòng "
            "dựa trên dữ liệu học tập; muốn dùng AI đa lượt, hãy chạy notebooks/model_serve.ipynb "
            "với endpoint /chat."
        )

    context_preview = build_learning_context(con, user, intent="question")
    weak = context_preview.get("weakest_kcs") or []
    if weak:
        st.caption(
            "Các KC mastery thấp nhất: " +
            ", ".join(f'{item["kc"]} {item["name"]} ({item["mastery"]:.2f})' for item in weak[:3])
        )

    messages = get_chat_messages(con, user, active_id)
    for item in messages:
        with st.chat_message(item["role"]):
            st.markdown(item["content"])
            if item["role"] == "assistant":
                if item.get("source") == "qwen-base":
                    st.caption("Trợ lý AI · Qwen3 base (đã tắt LoRA sửa lỗi)")
                elif item.get("source") == "fallback":
                    st.caption("Phản hồi dự phòng theo dữ liệu hệ thống")

    st.divider()
    st.subheader("Luyện tập từng câu theo KC còn yếu")
    st.caption(
        "Bài tập được lấy từ ngân hàng của hệ thống, chấm bằng đáp án chuẩn trong cơ sở dữ liệu. "
        "Với câu trắc nghiệm, ứng dụng chỉ đưa ra câu có đúng một lựa chọn được chấm là đúng. "
        "Đáp án được giữ kín cho đến khi bạn nộp bài."
    )
    practice_ex = get_active_practice(con, user, active_id)
    if practice_ex:
        p_kc = practice_ex["kc"]
        p_mastery = next((x["mastery"] for x in weak if x["kc"] == p_kc), None)
        st.markdown(f"**KC:** {kc_label(p_kc)}" +
                    (f" · **Mastery hiện tại:** {p_mastery:.2f}" if p_mastery is not None else ""))
        st.markdown(f"**{TYPE_VI[practice_ex['type']]}**")
        p_source = json.loads(practice_ex["source"]) if practice_ex.get("source") else {}
        st.caption("Nguồn: " + source_label(p_source))
        practice_answer = answer_widget(
            practice_ex, key=f"tutor_practice_answer_{active_id}_{practice_ex['id']}"
        )
        if st.button(
            "Nộp câu trả lời",
            type="primary",
            disabled=practice_answer is None,
            key=f"tutor_practice_submit_{active_id}_{practice_ex['id']}",
        ):
            feedback = submit_attempt(
                con, user, practice_ex["id"], practice_answer, agent="rule", params=CFG["bkt"]
            )
            learner_text = answer_text(practice_ex, practice_answer)
            key_text = answer_key_text(practice_ex)
            visible_user_message = f"Em vừa trả lời bài luyện tập {p_kc}: {learner_text}"
            save_chat_message(con, user, active_id, "user", visible_user_message, intent="explain")

            explain_prompt = (
                "Người học vừa hoàn thành một câu luyện tập lấy từ ngân hàng của hệ thống. "
                f"KC: {p_kc} – {KCS[p_kc]['name']}.\n"
                f"Câu hỏi: {practice_ex['prompt']}\n"
                f"Phản hồi của người học: {learner_text}\n"
                f"Kết quả chấm theo đáp án chuẩn: {'ĐÚNG' if feedback['correct'] else 'CHƯA ĐÚNG'}.\n"
                f"Đáp án chuẩn: {key_text}\n"
                f"Mastery KC: {feedback['before']:.2f} → {feedback['after']:.2f}.\n\n"
                "Hãy giải thích bằng tiếng Việt vì sao câu trả lời đúng hoặc chưa đúng, nêu quy tắc "
                "ngữ pháp/từ vựng liên quan và một ví dụ ngắn. Đáp án chỉ được tiết lộ lúc này vì "
                "người học đã nộp bài. Không tự tạo câu hỏi mới trong phản hồi này."
            )
            practice_context = build_learning_context(con, user, intent="explain")
            practice_history = [
                {"role": m["role"], "content": m["content"]} for m in messages[-8:]
            ]
            answer, source = "", "fallback"
            if TUTOR is not None:
                try:
                    with st.spinner("Gia sư AI đang giải thích kết quả bài làm…"):
                        result = TUTOR.chat(explain_prompt, practice_history, practice_context, "explain")
                    answer = result["answer"].strip()
                    source = "qwen-base"
                except RuntimeError as exc:
                    st.warning(f"Không gọi được Qwen ({exc}). Hiển thị phản hồi dự phòng.")
                    answer = ""
            if not answer:
                answer = (
                    f"{'Chính xác!' if feedback['correct'] else 'Chưa chính xác.'} "
                    f"Đáp án tham chiếu: {key_text}. "
                    f"Mastery {kc_label(p_kc)}: {feedback['before']:.2f} → {feedback['after']:.2f}. "
                    "Hãy xem lại quy tắc của KC này trước khi làm câu tiếp theo."
                )
            save_chat_message(
                con, user, active_id, "assistant", answer, intent="explain", source=source,
                context_json=json.dumps(practice_context, ensure_ascii=False),
            )
            clear_active_practice(con, user, active_id)
            st.rerun()
    else:
        if st.button("Bắt đầu một câu luyện tập", type="primary", key=f"tutor_practice_start_{active_id}"):
            latest_context = build_learning_context(con, user, intent="question")
            next_exercise = pick_practice_exercise(
                con, user, latest_context.get("weakest_kcs") or []
            )
            if next_exercise is None:
                st.info("Không còn câu chưa làm phù hợp trong các KC yếu hiện tại.")
            else:
                set_active_practice(con, user, active_id, next_exercise["id"])
                st.rerun()

    intent_labels = {
        "Hỏi đáp tự do": "question",
        "Gợi ý bài tập, không tiết lộ đáp án": "hint",
        "Giải thích lỗi sai gần nhất": "explain",
        "Gợi ý nội dung nên ôn": "recommend",
    }
    with st.form("tutor_send_form", clear_on_submit=True):
        intent_label = st.selectbox("Chế độ hỗ trợ", list(intent_labels))
        question = st.text_area(
            "Tin nhắn của bạn",
            placeholder="Ví dụ: Vì sao trong câu này phải dùng goes thay vì go?",
            height=90,
            max_chars=2000,
        )
        send = st.form_submit_button("Gửi câu hỏi", type="primary")

    if send and question.strip():
        intent = intent_labels[intent_label]
        history = [{"role": m["role"], "content": m["content"]} for m in messages[-8:]]
        context = build_learning_context(con, user, intent=intent)
        save_chat_message(con, user, active_id, "user", question, intent=intent)
        answer, source = "", "fallback"
        if TUTOR is not None:
            try:
                result = TUTOR.chat(question.strip(), history, context, intent)
                answer = result["answer"].strip()
                source = "qwen-base"
            except RuntimeError as exc:
                st.warning(f"Không gọi được Qwen ({exc}). Hệ thống dùng phản hồi dự phòng.")
        if not answer:
            answer = fallback_reply(question, intent, context)
        if intent == "hint" and answer_leaks(answer, pending_answer(con, user)):
            st.warning("Đã thay phản hồi vì phát hiện nội dung có thể tiết lộ đáp án bài tập.")
            answer = fallback_reply(question, intent, context)
            source = "fallback"
        save_chat_message(
            con, user, active_id, "assistant", answer, intent=intent, source=source,
            context_json=json.dumps(context, ensure_ascii=False),
        )
        st.rerun()


# --- Nguồn --------------------------------------------------------------------------
def page_sources():
    st.header("Nguồn dữ liệu và tài liệu")
    st.markdown((ROOT / "SOURCES.md").read_text(encoding="utf-8"))
    st.caption(f"Đề viết: tên đề lấy từ ELLIPSE (CC BY 4.0); câu hướng dẫn do dự án viết. {INSTRUCTION}")


{PAGES[0]: page_write, PAGES[1]: page_diagnose, PAGES[2]: page_path,
 PAGES[3]: page_rewrite, PAGES[4]: page_tutor, PAGES[5]: page_sources}[page]()
