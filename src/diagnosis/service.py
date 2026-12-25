"""Chẩn đoán đầy đủ một bài viết cho ứng dụng và scripts/diagnose.py (MR1).

    models = serve_from_config()            # None nếu chưa cấu hình máy phục vụ (serve.url / TLCN_SERVE_URL)
    result = diagnose_essay(text, scores, models.corrector)
    result["mastery"]                       # khởi tạo DeBERTa đã điều chỉnh theo lỗi từng KC
Các bước: init_mastery(scores) -> Qwen sửa từng câu -> ERRANT tách chỉnh sửa -> gán KC (kc_of_edit, như kho bài)
-> số lỗi KC trên 100 từ -> adjust_mastery, chỉ cho KC có precision phát hiện >= diagnosis.min_precision.
"""
import json
import os
import time
from dataclasses import dataclass
from functools import lru_cache

from src.bank.m2 import build_connective_rule, build_errant_map
from src.config import ROOT, load_kcs, load_settings
from src.diagnosis.kc import Diagnoser, adjust_mastery, error_rates
from src.diagnosis.remote import HttpChat, HttpCorrector, HttpScorer
from src.scoring.mastery import init_mastery


@dataclass
class ServeModels:
    url: str
    corrector: HttpCorrector
    scorer: HttpScorer
    chat: HttpChat                          # MR6


def serve_from_config(cfg: dict | None = None) -> ServeModels | None:
    s = (cfg or load_settings()).get("serve") or {}
    url = os.environ.get("TLCN_SERVE_URL", s.get("url") or "").strip()
    if not url:
        return None
    key = os.environ.get("TLCN_SERVE_KEY", s.get("api_key") or "")
    timeout = float(s.get("timeout", 180))
    chat_timeout = float(((cfg or load_settings()).get("chat") or {}).get("timeout", timeout))
    return ServeModels(url, HttpCorrector(url, timeout, key), HttpScorer(url, timeout, key),
                       HttpChat(url, chat_timeout, key))


def serve_health_problem(serve: ServeModels, need: tuple[str, ...] = ("deberta", "qwen")) -> str | None:
    """Hỏi /health trước khi chạy script --serve. Trả thông điệp lỗi tiếng Việt (URL sai, máy tắt, thiếu mô hình) hoặc
    None nếu máy sẵn sàng."""
    try:
        status = serve.scorer.health()
    except Exception as e:                       # URL sai (ValueError), máy tắt (OSError), JSON hỏng...
        return f"Máy phục vụ không trả lời ({e}). Kiểm tra notebook model_serve và TLCN_SERVE_URL."
    missing = [m for m in need if not (status or {}).get(m)]
    if missing:
        names = {"deberta": "DeBERTa", "qwen": "Qwen"}
        return (f"Máy phục vụ chưa nạp đủ mô hình (health: {status}); cần "
                f"{' và '.join(names.get(m, m) for m in need)} để chẩn đoán.")
    return None


@lru_cache(maxsize=1)
def _annotator():
    import errant
    return errant.load("en")


def kc_precision(cfg: dict | None = None) -> dict[str, float]:
    """Precision chẩn đoán theo KC (W&I dev) từ diagnosis.precision_file, bỏ KC trong diagnosis.exclude_kcs (loại sau
    kiểm tay); rỗng nếu chưa chạy eval_gec. File chỉ chứa KC đạt điều kiện Wilson (src/diagnosis/reliability.py)."""
    d = (cfg or load_settings())["diagnosis"]
    path = ROOT / d["precision_file"]
    prec = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    drop = set(d.get("exclude_kcs") or [])
    return {k: v for k, v in prec.items() if k not in drop}


def diagnose_essay(text: str, scores: dict[str, float], corrector, cfg: dict | None = None) -> dict:
    """{"mastery", "mastery_deberta", "counts", "rates", "adjusted", "edits", "n_words", "seconds"}."""
    cfg = cfg or load_settings()
    kcs = load_kcs()
    m0 = init_mastery(scores, settings=cfg)
    t0 = time.time()
    d = Diagnoser(corrector, _annotator(), build_errant_map(kcs), build_connective_rule(kcs)).diagnose(text)
    rates = error_rates(d["counts"], d["n_words"])
    prec = kc_precision(cfg)
    m = adjust_mastery(m0, rates, prec, cfg)
    return {"mastery": m, "mastery_deberta": m0, "counts": dict(d["counts"]), "rates": rates,
            "adjusted": sorted((k for k in m if abs(m[k] - m0[k]) > 1e-12), key=lambda k: int(k[1:])),
            "edits": d["edits"],
            "corrected": d["corrected"], "n_words": d["n_words"], "precision": prec,
            "seconds": round(time.time() - t0, 2)}
