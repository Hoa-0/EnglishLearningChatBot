"""
DeBERTa-v3 Automated Essay Scoring (AES) Microservice
Tác giả: Nhóm TLCN (DeBERTa-v3 + KnowLP)
Chức năng:
  1. Nạp mô hình fine-tuned DeBERTa-v3 (deberta_scoring_final).
  2. Chấm điểm 6 tiêu chí học thuật trên thang [1.0, 5.0]:
     Cohesion, Syntax, Vocabulary, Phraseology, Grammar, Conventions.
  3. Xác định các tiêu chí yếu (< threshold tau = 3.0) để kích hoạt
     bộ suy diễn đồ thị tri thức KnowLP cập nhật lộ trình học tập.
  4. Sinh nhận xét chi tiết & gợi ý cải thiện tương ứng từng tiêu chí.
"""

import os
import time
from typing import Dict, List, Optional
import torch
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from transformers import AutoTokenizer, AutoModelForSequenceClassification

# ------------------------------------------------------------------------------
# CẤU HÌNH MÔ HÌNH & NGƯỠNG KÍCH HOẠT KNOWLP
# ------------------------------------------------------------------------------
MODEL_DIR = r"C:\TLCN\project_chatbot\deberta_scoring_final"
MAX_LENGTH = 512
WEAK_THRESHOLD = float(os.getenv("KNOWLP_THRESHOLD", "3.35"))

CRITERIA_NAMES = [
    "cohesion",
    "syntax",
    "vocabulary",
    "phraseology",
    "grammar",
    "conventions",
]

FEEDBACK_TEMPLATES: Dict[str, Dict[str, str]] = {
    "cohesion": {
        "low": "Tính mạch lạc giữa các câu/đoạn còn rời rạc. Cần bổ sung từ nối logic (Furthermore, However, Consequently) và câu chủ đề rõ ràng đầu mỗi đoạn.",
        "mid": "Bố cục đoạn văn tương đối rõ ràng, tuy nhiên chuyển ý giữa các luận điểm phụ có thể mượt mà hơn bằng các cụm từ liên kết học thuật.",
        "high": "Mạch văn logic, liên kết chặt chẽ giữa mở bài, thân bài và kết luận.",
    },
    "syntax": {
        "low": "Cấu trúc câu còn đơn điệu, chủ yếu dùng câu đơn. Nên kết hợp thêm câu ghép, mệnh đề quan hệ (which, that) và mệnh đề nhượng bộ (although, whereas).",
        "mid": "Đã có sự kết hợp giữa câu đơn và câu phức, cần chú ý kiểm soát độ dài câu để tránh lỗi thiếu thành phần chính.",
        "high": "Cấu trúc cú pháp đa dạng, linh hoạt và kiểm soát tốt các mệnh đề phức tạp.",
    },
    "vocabulary": {
        "low": "Vốn từ vựng còn lặp lại và thiên về văn nói. Nên thay thế các từ phổ thông bằng từ vựng học thuật chính xác theo ngữ cảnh.",
        "mid": "Từ vựng đáp ứng đủ ý diễn đạt, có thể nâng cấp thêm các từ đồng nghĩa học thuật để tăng tính thuyết phục.",
        "high": "Vốn từ phong phú, sử dụng từ vựng học thuật chính xác và tự nhiên.",
    },
    "phraseology": {
        "low": "Cách kết hợp từ (collocations) còn chịu ảnh hưởng dịch từng từ từ tiếng Việt. Cần luyện tập các cụm từ cố định chuẩn tiếng Anh.",
        "mid": "Diễn đạt rõ ý nhưng một số cụm từ chưa thật sự tự nhiên; nên tích lũy thêm collocations theo chủ đề.",
        "high": "Sử dụng cụm từ cố định và cách diễn đạt tự nhiên như người bản ngữ.",
    },
    "grammar": {
        "low": "Còn tồn tại lỗi chia thì động từ, hòa hợp chủ - vị hoặc dùng sai mạo từ/giới từ. Cần rà soát lại ngữ pháp nền tảng.",
        "mid": "Ngữ pháp cơ bản ổn định, thỉnh thoảng còn sai sót nhỏ ở mạo từ hoặc chia động từ trong câu phức.",
        "high": "Độ chính xác ngữ pháp cao, kiểm soát tốt thì và cấu trúc câu.",
    },
    "conventions": {
        "low": "Cần lưu ý lỗi chính tả, viết hoa đầu câu/danh từ riêng và cách đặt dấu phẩy, dấu chấm để tránh lỗi dính câu (run-on sentences).",
        "mid": "Quy chuẩn trình bày tương đối tốt, chỉ cần kiểm tra lại một vài vị trí ngắt câu bằng dấu phẩy.",
        "high": "Trình bày chuẩn xác về chính tả, viết hoa và dấu câu.",
    },
}

# ------------------------------------------------------------------------------
# KHỞI TẠO ỨNG DỤNG FASTAPI & NẠP MÔ HÌNH
# ------------------------------------------------------------------------------
app = FastAPI(
    title="DeBERTa-v3 Essay Scoring Service",
    description="API đánh giá bài luận tiếng Anh 6 tiêu chí tích hợp hệ thống KnowLP",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
tokenizer = None
model = None


@app.on_event("startup")
def load_deberta_model():
    global tokenizer, model
    if not os.path.exists(MODEL_DIR):
        print(f"[WARNING] Không tìm thấy thư mục mô hình tại {MODEL_DIR}. Chạy ở chế độ kiểm thử cấu trúc.")
        return
    print(f"[INFO] Đang nạp DeBERTa-v3 từ {MODEL_DIR} lên thiết bị {device}...")
    tokenizer = AutoTokenizer.from_pretrained(MODEL_DIR)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL_DIR)
    # Dùng FP16 trên GPU để tối ưu VRAM & tốc độ suy luận, FP32 trên CPU
    if device.type == "cuda":
        model = model.half()
    model.to(device)
    model.eval()
    print("[INFO] Nạp mô hình DeBERTa-v3 hoàn tất!")


# ------------------------------------------------------------------------------
# DATA CONTRACTS (REQUEST / RESPONSE SCHEMAS)
# ------------------------------------------------------------------------------
class EssayEvaluationRequest(BaseModel):
    user_id: Optional[int] = Field(None, description="ID học viên trong MySQL")
    prompt_id: Optional[int] = Field(None, description="ID đề bài luận")
    essay_text: str = Field(..., min_length=20, description="Nội dung bài luận tiếng Anh")


class CriterionFeedback(BaseModel):
    criterion: str
    score: float
    level: str
    comment: str


class KnowLPTriggerPayload(BaseModel):
    should_update_path: bool
    threshold_tau: float
    weak_criteria: List[str]
    recommended_skill: str


class EssayEvaluationResponse(BaseModel):
    scores: Dict[str, float]
    overall_score: float
    word_count: int
    inference_time_ms: float
    feedback_details: List[CriterionFeedback]
    knowlp_trigger: KnowLPTriggerPayload


def build_feedback(scores: Dict[str, float]) -> List[CriterionFeedback]:
    details = []
    for crit, val in scores.items():
        if val < WEAK_THRESHOLD:
            lvl = "Cần cải thiện"
            msg = FEEDBACK_TEMPLATES[crit]["low"]
        elif val < 4.0:
            lvl = "Khá"
            msg = FEEDBACK_TEMPLATES[crit]["mid"]
        else:
            lvl = "Tốt"
            msg = FEEDBACK_TEMPLATES[crit]["high"]
        details.append(CriterionFeedback(criterion=crit, score=val, level=lvl, comment=msg))
    return details


# ------------------------------------------------------------------------------
# ENDPOINTS
# ------------------------------------------------------------------------------
@app.get("/health")
def health_check():
    return {
        "status": "ok",
        "model_loaded": model is not None,
        "device": str(device),
        "threshold_tau": WEAK_THRESHOLD,
    }


@app.post("/api/v1/evaluate-essay", response_model=EssayEvaluationResponse)
def evaluate_essay(req: EssayEvaluationRequest):
    text = req.essay_text.strip()
    if not text:
        raise HTTPException(status_code=400, detail="Nội dung bài luận không được để trống.")

    word_count = len(text.split())
    t0 = time.perf_counter()

    if model is None or tokenizer is None:
        raise HTTPException(
            status_code=503,
            detail=f"Mô hình chưa được nạp. Hãy đặt thư mục deberta_scoring_final tại: {os.path.abspath(MODEL_DIR)}",
        )

    inputs = tokenizer(
        text,
        truncation=True,
        max_length=MAX_LENGTH,
        return_tensors="pt",
    ).to(device)

    with torch.no_grad():
        outputs = model(**inputs)
        # Kẹp biên giá trị dự đoán về thang chuẩn [1.0, 5.0]
        raw_preds = torch.clamp(outputs.logits[0], min=1.0, max=5.0).cpu().tolist()

    scores = {crit: round(float(val), 2) for crit, val in zip(CRITERIA_NAMES, raw_preds)}
    overall_score = round(sum(scores.values()) / len(scores), 2)
    weak_criteria = [crit.upper() for crit, val in scores.items() if val < WEAK_THRESHOLD]

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)

    return EssayEvaluationResponse(
        scores=scores,
        overall_score=overall_score,
        word_count=word_count,
        inference_time_ms=elapsed_ms,
        feedback_details=build_feedback(scores),
        knowlp_trigger=KnowLPTriggerPayload(
            should_update_path=len(weak_criteria) > 0,
            threshold_tau=WEAK_THRESHOLD,
            weak_criteria=weak_criteria,
            recommended_skill="WRITING",
        ),
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("deberta_api:app", host="0.0.0.0", port=8001, reload=False)
