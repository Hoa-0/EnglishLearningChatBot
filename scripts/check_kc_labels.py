"""Kiểm tay 100 chỉnh sửa của hệ thống: chỉnh sửa có đúng không, nhãn kỹ năng (KC) có đúng không.

    python scripts/check_kc_labels.py --build        # tạo .local/kc_check/kiem_tay_100.html
    python scripts/check_kc_labels.py --summarize    # sau khi tải kết quả về .local/kc_check/ket_qua.csv
    python scripts/check_kc_labels.py --build --kcs K7 K10 --per-kc 50
        # đợt thêm cho vài KC, bỏ các chỉnh sửa đã chấm ở đợt đầu: bảng chấm .local/kc_check/ket_qua_k7_k10.csv
        # (Excel) + huong_dan_cham_k7_k10.md, hoặc trang kiem_tay_k7_k10.html (tải kết quả ra cùng tên CSV)
    python scripts/check_kc_labels.py --summarize --kcs K7 K10   # đọc ket_qua_k7_k10.csv

Đợt thêm quyết định KC còn được dùng trong chẩn đoán không (chốt trước khi chấm, 2026-12-25): một mục "đúng" khi chỗ
sửa đúng VÀ nhãn KC đúng ("không chắc" tính là chưa đúng); KC giữ lại nếu cận dưới Wilson 95% của tỉ lệ đúng
>= diagnosis.min_wilson_lower (50 mục: cần >= 32 đúng), không thì thêm vào diagnosis.exclude_kcs.

Chỉnh sửa lấy như ứng dụng: câu W&I dev (data/processed/gec/dev.jsonl) và câu Qwen + LoRA đã sửa
(dev_pred.jsonl), ERRANT tách chỉnh sửa, gán KC bằng đúng hàm của ứng dụng (src.diagnosis.kc.sentence_edits). Chọn
100 chỉnh sửa có KC, lần lượt qua các KC (seed cố định). Câu chữ là dữ liệu dẫn xuất Cambridge nên trang chấm và kết
quả từng dòng chỉ ở .local/; chỉ phần tổng hợp (số đếm) ghi vào data/processed/system_eval/kc_check.json.
Trang HTML chạy offline (không tải gì từ mạng), tự lưu tiến độ trong trình duyệt, nút "Tải kết quả" xuất CSV.
"""
import argparse
import csv
import json
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / ".local" / "kc_check"
HTML, RESULT = OUT / "kiem_tay_100.html", OUT / "ket_qua.csv"
SUMMARY = ROOT / "data" / "processed" / "system_eval" / "kc_check.json"
SEED, N = 20261220, 100


def _kc_key(code: str) -> int:
    return int(code[1:])


def sample(edits: list[dict], n: int, seed: int) -> list[dict]:
    """n chỉnh sửa, lần lượt qua các KC (K1, K2, …); KC hết thì KC khác bù. Thứ tự trình bày xáo theo seed."""
    rng = random.Random(seed)
    by = defaultdict(list)
    for e in edits:
        by[e["kc"]].append(e)
    pools = []
    for kc in sorted(by, key=_kc_key):
        items = list(by[kc])
        rng.shuffle(items)
        pools.append(items)
    out = []
    while len(out) < n and any(pools):
        for p in pools:
            if p and len(out) < n:
                out.append(p.pop())
    rng.shuffle(out)
    return out


def pick_for_kcs(pool: list[dict], kcs: list[str], per_kc: int, exclude: set[str], seed: int) -> list[dict]:
    """Đợt thêm: per_kc chỉnh sửa cho mỗi KC trong kcs, bỏ id đã chấm (exclude); thứ tự trình bày xáo theo seed."""
    rng = random.Random(seed)
    out = []
    for kc in kcs:
        items = [e for e in pool if e["kc"] == kc and e["id"] not in exclude]
        rng.shuffle(items)
        out += items[:per_kc]
    rng.shuffle(out)
    return out


def candidates(per_kc: int = 20, seed: int = SEED, kcs: list[str] | None = None) -> list[dict]:
    """Chỉnh sửa có KC từ các câu dev (xáo theo seed), dừng khi mỗi KC (hoặc mỗi KC trong `kcs`) đủ per_kc hoặc hết câu."""
    from src.bank.m2 import build_connective_rule, build_errant_map
    from src.config import load_kcs
    from src.diagnosis.kc import sentence_edits
    from src.diagnosis.service import _annotator
    from src.diagnosis.spans import split_sentences_with_offsets
    all_kcs = load_kcs()
    wanted = set(kcs) if kcs else {k["code"] for k in all_kcs}
    ann, emap, rule = _annotator(), build_errant_map(all_kcs), build_connective_rule(all_kcs)
    read = lambda p: {d["id"]: d for d in map(json.loads, open(p, encoding="utf-8"))}   # noqa: E731
    src, pred = read(ROOT / "data/processed/gec/dev.jsonl"), read(ROOT / "data/processed/gec/dev_pred.jsonl")
    ids = sorted(set(src) & set(pred))
    random.Random(seed).shuffle(ids)
    count, out = Counter(), []
    for lid in ids:
        text, fixed = src[lid]["src"], pred[lid]["pred"]
        sents = split_sentences_with_offsets(text)
        if len(sents) != 1 or text == fixed:
            continue
        for j, e in enumerate(sentence_edits(text, sents, [fixed], ann, emap, rule)):
            if e["kc"] in wanted and count[e["kc"]] < per_kc:
                count[e["kc"]] += 1
                out.append({"id": f"{lid}#{j}", "kc": e["kc"], "type": e["type"], "sentence": text, "orig": e["orig"],
                            "correction": e["correction"], "char_start": e["char_start"], "char_end": e["char_end"],
                            "corrected": fixed})
        if len(count) == len(wanted) and min(count.values()) >= per_kc:
            break
    return out


PAGE = """<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{--ink:#1f2a2e;--muted:#5f6b70;--line:#d9e0e2;--ok:#1f7a4d;--bad:#b3261e;--warn:#9a6700;--bg:#f6f8f8;--accent:#0f5e66}
*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:var(--ink);background:var(--bg)}
main{max-width:760px;margin:0 auto;padding:24px 16px 80px}
h1{font-size:22px;margin:0 0 4px}.muted{color:var(--muted)}.small{font-size:14px}
.bar{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:2}
.prog{flex:1;min-width:160px;height:8px;background:var(--line);border-radius:4px;overflow:hidden}.prog>i{display:block;height:100%;background:var(--accent)}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px;margin-top:16px}
.sent{font-size:18px;line-height:1.7}.sent mark{background:#fde7e5;color:var(--bad);text-decoration:line-through;padding:0 2px;border-radius:3px}
.fix{font-size:17px;margin:8px 0}.fix del{color:var(--bad)}.fix ins{color:var(--ok);text-decoration:none;font-weight:600}
.kc{display:inline-block;background:#e6f0f1;color:var(--accent);border-radius:6px;padding:2px 8px;font-weight:600}
fieldset{border:0;padding:0;margin:14px 0 0}legend{font-weight:600;margin-bottom:6px}
.opts{display:flex;gap:8px;flex-wrap:wrap}.opts label{border:1px solid var(--line);border-radius:8px;padding:6px 12px;cursor:pointer;background:#fff}
.opts input{margin-right:6px}.opts label:has(input:checked){border-color:var(--accent);background:#e6f0f1}
select,textarea{font:inherit;border:1px solid var(--line);border-radius:8px;padding:6px 8px;background:#fff}textarea{width:100%;min-height:40px}
button{font:inherit;border:0;border-radius:8px;padding:8px 14px;background:var(--accent);color:#fff;cursor:pointer}button.ghost{background:#fff;color:var(--accent);border:1px solid var(--accent)}
button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible{outline:3px solid #8cc8cf;outline-offset:2px}
.nav{display:flex;justify-content:space-between;margin-top:16px}.done{color:var(--ok);font-weight:600}
details{margin-top:12px}summary{cursor:pointer;color:var(--accent)}
</style></head><body><main>
<h1>__TITLE__</h1>
<p class="muted small">Mỗi mục là một chỗ hệ thống sửa trong câu của người học, kèm kỹ năng (KC) hệ thống gán cho lỗi đó.
Trả lời hai câu hỏi. Tiến độ tự lưu trong trình duyệt này; xong thì bấm <b>Tải kết quả</b> và chép file vào
<code>.local/kc_check/__RESULT__</code>. Phím tắt: 1 Đúng · 2 Sai · 3 Không chắc (chỉnh sửa), Q Đúng · W Sai (kỹ năng), ←/→ chuyển mục.</p>
<div class="bar"><span id="pos"></span><div class="prog"><i id="progbar"></i></div><span id="cnt" class="small muted"></span>
<button id="dl">Tải kết quả</button></div>
<div id="card" class="card"></div>
<div class="nav"><button class="ghost" id="prev">← Mục trước</button><button class="ghost" id="next">Mục sau →</button></div>
<details><summary>Danh sách kỹ năng (KC)</summary><ul id="kclist" class="small"></ul></details>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
const D=JSON.parse(document.getElementById('data').textContent),KEY='__KEY__';
const S=JSON.parse(localStorage.getItem(KEY)||'{}');let i=+(localStorage.getItem(KEY+':i')||0);
const kcName=c=>{const k=D.kcs.find(x=>x.code===c);return k?k.code+' · '+k.label:c};
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
D.kcs.forEach(k=>{const li=document.createElement('li');li.textContent=k.code+' · '+k.label+(k.desc?' — '+k.desc:'');document.getElementById('kclist').appendChild(li)});
function save(){localStorage.setItem(KEY,JSON.stringify(S));localStorage.setItem(KEY+':i',i);count()}
function complete(r){return r&&r.sua&&r.kc&&(r.kc==='dung'||r.kc_la)}
function count(){const n=D.items.filter(it=>complete(S[it.id])).length;document.getElementById('cnt').textContent=n+'/'+D.items.length+' đã chấm';
 document.getElementById('progbar').style.width=(100*n/D.items.length)+'%'}
function radio(name,val,cur,label){return `<label><input type="radio" name="${name}" value="${val}" ${cur===val?'checked':''}>${label}</label>`}
function show(){const it=D.items[i],r=S[it.id]||{};const s=it.sentence;
 const sent=esc(s.slice(0,it.char_start))+(it.char_end>it.char_start?'<mark>'+esc(s.slice(it.char_start,it.char_end))+'</mark>':'<mark>&nbsp;^&nbsp;</mark>')+esc(s.slice(it.char_end));
 const opts=D.kcs.map(k=>`<option value="${k.code}" ${r.kc_la===k.code?'selected':''}>${esc(k.code+' · '+k.label)}</option>`).join('');
 document.getElementById('pos').textContent='Mục '+(i+1)+'/'+D.items.length;
 document.getElementById('card').innerHTML=`<div class="sent" lang="en">${sent}</div>
 <div class="fix">${!it.orig?`Hệ thống thêm: <ins lang="en">${esc(it.correction)}</ins>`:!it.correction?`Hệ thống bỏ: <del lang="en">${esc(it.orig)}</del>`:`Hệ thống sửa: <del lang="en">${esc(it.orig)}</del> → <ins lang="en">${esc(it.correction)}</ins>`}</div>
 <div class="small muted">Câu sau khi hệ thống sửa toàn bộ: <span lang="en">${esc(it.corrected)}</span></div>
 <p>Kỹ năng hệ thống gán: <span class="kc">${esc(kcName(it.kc))}</span></p>
 <fieldset><legend>1. Chỗ sửa này có đúng không?</legend><div class="opts">
 ${radio('sua','dung',r.sua,'Đúng (câu gốc sai ở đây, sửa hợp lý)')}${radio('sua','sai',r.sua,'Sai (câu gốc vốn đúng, hoặc sửa sai)')}${radio('sua','khong_chac',r.sua,'Không chắc')}</div></fieldset>
 <fieldset><legend>2. Kỹ năng gán cho lỗi này có đúng không?</legend><div class="opts">
 ${radio('kc','dung',r.kc,'Đúng')}${radio('kc','sai',r.kc,'Sai')}</div>
 <div id="la" style="margin-top:8px;${r.kc==='sai'?'':'display:none'}">Kỹ năng đúng là: <select id="kcla"><option value="">— chọn —</option>${opts}<option value="none" ${r.kc_la==='none'?'selected':''}>Không thuộc kỹ năng nào</option></select></div></fieldset>
 <fieldset><legend>Ghi chú (không bắt buộc)</legend><textarea id="note">${esc(r.note||'')}</textarea></fieldset>
 <p class="small">${complete(r)?'<span class="done">✓ Đã chấm mục này</span>':'<span class="muted">Chưa chấm xong</span>'}</p>`;
 document.querySelectorAll('input[name=sua]').forEach(x=>x.onchange=()=>set('sua',x.value));
 document.querySelectorAll('input[name=kc]').forEach(x=>x.onchange=()=>{set('kc',x.value);if(x.value==='dung')set('kc_la','');show()});
 document.getElementById('kcla').onchange=e=>set('kc_la',e.target.value);
 document.getElementById('note').oninput=e=>set('note',e.target.value,true)}
function set(k,v,quiet){const it=D.items[i];S[it.id]=Object.assign({},S[it.id],{[k]:v});save();if(!quiet&&k!=='kc')show()}
function go(d){i=Math.max(0,Math.min(D.items.length-1,i+d));save();show();window.scrollTo(0,0)}
document.getElementById('prev').onclick=()=>go(-1);document.getElementById('next').onclick=()=>go(1);
document.addEventListener('keydown',e=>{if(e.target.tagName==='TEXTAREA'||e.target.tagName==='SELECT')return;
 const m={'1':['sua','dung'],'2':['sua','sai'],'3':['sua','khong_chac'],'q':['kc','dung'],'w':['kc','sai']}[e.key.toLowerCase()];
 if(m){set(m[0],m[1]);if(m[0]==='kc'){if(m[1]==='dung')set('kc_la','');show()}}
 if(e.key==='ArrowRight')go(1);if(e.key==='ArrowLeft')go(-1)});
document.getElementById('dl').onclick=()=>{const q=v=>'"'+String(v??'').replace(/"/g,'""')+'"';
 const rows=[['id','kc','sua_dung','kc_dung','kc_dung_la','ghi_chu']].concat(D.items.map(it=>{const r=S[it.id]||{};return[it.id,it.kc,r.sua||'',r.kc||'',r.kc_la||'',r.note||'']}));
 const blob=new Blob(['\\ufeff'+rows.map(r=>r.map(q).join(',')).join('\\r\\n')],{type:'text/csv;charset=utf-8'});
 const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download='__RESULT__';a.click()};
count();show();
</script></body></html>
"""


def render_html(items: list[dict], kcs: list[dict], title: str = "Kiểm tay 100 chỉnh sửa", key: str = "kc_check_v1",
                result: str = "ket_qua.csv") -> str:
    data = json.dumps({"items": items, "kcs": kcs}, ensure_ascii=False).replace("</", "<\\/")
    page = PAGE.replace("__TITLE__", title).replace("__KEY__", key).replace("__RESULT__", result)
    return page.replace("__DATA__", data)


SHEET_FIELDS = ["id", "kc", "ky_nang", "cau", "cho_sua", "sua_thanh", "cau_sau_sua",
                "sua_dung", "kc_dung", "kc_dung_la", "ghi_chu"]

GUIDE = """# Hướng dẫn chấm: chỉnh sửa và nhãn kỹ năng ({kcs})

File `{sheet}` có {n} dòng, mỗi dòng là một chỗ hệ thống (Qwen đã tinh chỉnh) sửa trong một câu tiếng Anh của người
học, kèm kỹ năng (KC) hệ thống gán cho lỗi đó. Mở bằng Excel, điền 4 cột cuối, lưu lại **đúng tên file, dạng CSV
UTF-8**. Đừng sửa các cột khác, đừng đổi thứ tự cột.

## Các cột để đọc

- `cau`: câu gốc của người học; chỗ bị sửa nằm trong ngoặc vuông, `[^]` là chỗ hệ thống chèn thêm từ.
- `cho_sua` → `sua_thanh`: hệ thống đổi chữ nào thành chữ nào (`(thêm)`: chèn từ mới, `(bỏ)`: xóa từ).
- `cau_sau_sua`: cả câu sau khi hệ thống sửa mọi chỗ (để xem ngữ cảnh).
- `kc`, `ky_nang`: kỹ năng hệ thống gán cho chỗ sửa này.

## Các cột cần điền

| Cột | Giá trị | Ý nghĩa |
|---|---|---|
| `sua_dung` | `dung` | Câu gốc sai ở đúng chỗ này và cách sửa hợp lý |
| | `sai` | Câu gốc vốn đúng ở chỗ này, hoặc sửa sai, hoặc sửa thành câu khác nghĩa |
| | `khong_chac` | Không quyết được (tính là chưa đúng) |
| `kc_dung` | `dung` / `sai` | Kỹ năng gán có đúng loại lỗi của chỗ sửa này không (xét cả khi chỗ sửa sai: lỗi định sửa thuộc kỹ năng nào) |
| `kc_dung_la` | mã KC, hoặc `none` | Chỉ điền khi `kc_dung` = `sai`: kỹ năng đúng là gì; `none` nếu không thuộc kỹ năng nào |
| `ghi_chu` | tự do | Không bắt buộc |

Viết đúng các giá trị trên, chữ thường, không dấu. Một chỗ sửa vừa thay từ vừa đổi dạng: chấm theo lỗi chính.

## Danh sách kỹ năng

{kc_list}

## Kết quả dùng để làm gì (chốt trước khi chấm)

Một dòng tính là **đúng** khi `sua_dung` = `dung` VÀ `kc_dung` = `dung`. Kỹ năng được giữ trong chẩn đoán (điều chỉnh
mức thành thạo, tô "lỗi") nếu cận dưới khoảng tin cậy Wilson 95% của tỉ lệ đúng ≥ 0,5 — với 50 dòng là **≥ 32 dòng
đúng**; không đạt thì kỹ năng đó chỉ hiện là "gợi ý". Ngưỡng không đổi sau khi xem kết quả.
"""


def sheet_rows(items: list[dict], labels: dict[str, str]) -> list[dict]:
    """Bảng chấm CSV: câu gốc có ngoặc vuông quanh chỗ sửa, các cột chấm để trống."""
    rows = []
    for it in items:
        s, a, b = it["sentence"], it["char_start"], it["char_end"]
        marked = s[:a] + ("[" + s[a:b] + "]" if b > a else "[^]") + s[b:]
        rows.append({"id": it["id"], "kc": it["kc"], "ky_nang": labels.get(it["kc"], ""), "cau": marked,
                     "cho_sua": it["orig"] or "(thêm)", "sua_thanh": it["correction"] or "(bỏ)",
                     "cau_sau_sua": it["corrected"], "sua_dung": "", "kc_dung": "", "kc_dung_la": "", "ghi_chu": ""})
    return rows


def decide(rows: list[dict], cfg: dict) -> dict:
    """Đợt thêm: theo KC, số mục đã chấm, số mục đúng (chỗ sửa đúng VÀ nhãn đúng), cận dưới Wilson, giữ hay loại."""
    from src.diagnosis.reliability import wilson_lower
    d = cfg["diagnosis"]
    out = {}
    for r in rows:
        if not (r.get("sua_dung") and r.get("kc_dung")):
            continue
        b = out.setdefault(r["kc"], {"n": 0, "ok": 0})
        b["n"] += 1
        b["ok"] += r["sua_dung"] == "dung" and r["kc_dung"] == "dung"
    for b in out.values():
        b["wilson_lower"] = wilson_lower(b["ok"], b["n"], float(d["wilson_z"]))
        b["keep"] = b["wilson_lower"] >= d["min_wilson_lower"]
    return dict(sorted(out.items(), key=lambda t: _kc_key(t[0])))


def summarize(rows: list[dict]) -> dict:
    graded = [r for r in rows if r.get("sua_dung") and r.get("kc_dung")]
    n = len(graded)
    by = defaultdict(lambda: {"n": 0, "kc_ok": 0, "correction_ok": 0})
    conf = Counter()
    for r in graded:
        b = by[r["kc"]]
        b["n"] += 1
        b["kc_ok"] += r["kc_dung"] == "dung"
        b["correction_ok"] += r["sua_dung"] == "dung"
        if r["kc_dung"] == "sai":
            conf[f"{r['kc']}→{r.get('kc_dung_la') or '?'}"] += 1
    return {"n_rows": len(rows), "n_graded": n,
            "kc_accuracy": sum(b["kc_ok"] for b in by.values()) / n if n else None,
            "correction_valid_rate": sum(b["correction_ok"] for b in by.values()) / n if n else None,
            "correction_unsure": sum(r["sua_dung"] == "khong_chac" for r in graded),
            "by_kc": dict(sorted(by.items(), key=lambda t: _kc_key(t[0]))), "confusions": dict(conf.most_common())}


def first_round_ids() -> set[str]:
    """id các chỉnh sửa đã chấm ở đợt đầu (đọc từ trang đợt đầu, có cả khi chưa tải kết quả)."""
    if RESULT.exists():
        with open(RESULT, encoding="utf-8-sig", newline="") as f:
            return {r["id"] for r in csv.DictReader(f)}
    if HTML.exists():
        raw = HTML.read_text(encoding="utf-8").split('<script id="data" type="application/json">', 1)[1]
        return {e["id"] for e in json.loads(raw.split("</script>", 1)[0].replace("<\\/", "</"))["items"]}
    return set()


def extra_round(kcs: list[str], per_kc: int, build: bool, summarize_: bool) -> int:
    from src.config import load_kcs, load_settings
    tag = "_".join(k.lower() for k in kcs)
    html, result = OUT / f"kiem_tay_{tag}.html", OUT / f"ket_qua_{tag}.csv"
    summary = SUMMARY.with_name(f"kc_check_{tag}.json")
    if build:
        exclude = first_round_ids()
        items = pick_for_kcs(candidates(per_kc + len(exclude), SEED, kcs), kcs, per_kc, exclude, SEED + 1)
        labels = [{"code": k["code"], "label": k.get("label_vi") or k["name"], "desc": k.get("description", "")}
                  for k in load_kcs()]
        OUT.mkdir(parents=True, exist_ok=True)
        html.write_text(render_html(items, labels, title=f"Kiểm tay {', '.join(kcs)}", key=f"kc_check_{tag}",
                                    result=result.name), encoding="utf-8")
        if result.exists():
            print(f"Giữ nguyên {result.relative_to(ROOT)} (đã có, có thể đã chấm).")
        else:                                           # bảng chấm CSV (Excel) thay cho trang HTML, cùng định dạng kết quả
            with open(result, "w", encoding="utf-8-sig", newline="") as f:
                w = csv.DictWriter(f, SHEET_FIELDS)
                w.writeheader()
                w.writerows(sheet_rows(items, {k["code"]: k["label"] for k in labels}))
        guide = OUT / f"huong_dan_cham_{tag}.md"
        guide.write_text(GUIDE.format(kcs=", ".join(kcs), sheet=result.name, n=len(items),
                                      kc_list="\n".join(f"- {k['code']} · {k['label']}: {k['desc']}" for k in labels)),
                         encoding="utf-8")
        print(f"Đã tạo {html.relative_to(ROOT)}, {result.relative_to(ROOT)}, {guide.relative_to(ROOT)} ({len(items)} chỉnh sửa; theo KC {dict(Counter(e['kc'] for e in items))};"
              f" bỏ {len(exclude)} chỉnh sửa đã chấm ở đợt đầu).")
        return 0
    if summarize_:
        if not result.exists():
            print(f"Chưa có {result.relative_to(ROOT)}: bấm 'Tải kết quả' trên trang rồi chép file vào đó.")
            return 1
        with open(result, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        res = {**summarize(rows), "decision": decide(rows, load_settings())}
        if res["n_graded"] < len(rows):
            print(f"Mới chấm xong {res['n_graded']}/{len(rows)} dòng (cần điền cả sua_dung và kc_dung).")
            if res["n_graded"] == 0:
                return 1
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res["decision"], ensure_ascii=False, indent=2))
        drop = [k for k, b in res["decision"].items() if not b["keep"]]
        print(f"KC cần thêm vào diagnosis.exclude_kcs: {drop or 'không có'}")
        return 0
    return 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--summarize", action="store_true")
    ap.add_argument("--kcs", nargs="+", help="đợt thêm chỉ cho các KC này (vd. K7 K10)")
    ap.add_argument("--per-kc", type=int, default=50, help="số chỉnh sửa mỗi KC của đợt thêm")
    a = ap.parse_args(argv)
    if a.kcs:
        return extra_round(a.kcs, a.per_kc, a.build, a.summarize)
    if a.build:
        from src.config import load_kcs
        items = sample(candidates(), N, SEED)
        kcs = [{"code": k["code"], "label": k.get("label_vi") or k["name"], "desc": k.get("description", "")}
               for k in load_kcs()]
        OUT.mkdir(parents=True, exist_ok=True)
        HTML.write_text(render_html(items, kcs), encoding="utf-8")
        print(f"Đã tạo {HTML.relative_to(ROOT)} ({len(items)} chỉnh sửa; theo KC {dict(Counter(e['kc'] for e in items))}).")
        return 0
    if a.summarize:
        if not RESULT.exists():
            print(f"Chưa có {RESULT.relative_to(ROOT)}: bấm 'Tải kết quả' trên trang rồi chép file vào đó.")
            return 1
        with open(RESULT, encoding="utf-8-sig", newline="") as f:
            res = summarize(list(csv.DictReader(f)))
        SUMMARY.parent.mkdir(parents=True, exist_ok=True)
        SUMMARY.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    ap.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
