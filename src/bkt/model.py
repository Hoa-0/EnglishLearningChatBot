"""Bayesian Knowledge Tracing chuẩn cho một KC (Corbett & Anderson).

    hậu nghiệm, đúng: post = m(1-s) / (m(1-s) + (1-m)g)
    hậu nghiệm, sai:  post = m·s / (m·s + (1-m)(1-g))
    bước học (sau MỌI câu trả lời): m' = post + (1-post)·learn
guess g theo dạng bài (settings.yaml: bkt.guess), slip s và learn chung.

Hệ quả của bước học sau câu sai: trả lời sai luôn làm hậu nghiệm giảm, nhưng mastery sau cập nhật chỉ giảm
khi m trên điểm cân bằng (choose 0.1875, mcq4 0.1731, fill/fix/order 0.1687 với s=0.1, learn=0.15);
dưới mức đó mastery được kéo lên điểm cân bằng vì mỗi lần làm bài vẫn là một cơ hội học.
"""
EPS = 1e-6          # giữ mastery trong (0, 1): bảng mastery có CHECK (p > 0 AND p < 1)


def guess_for(kind: str, params: dict) -> float:
    try:
        return params["guess"][kind]
    except KeyError:
        raise ValueError(f"Không có tham số guess cho dạng bài {kind}") from None


def posterior(m: float, correct: bool, kind: str, params: dict) -> float:
    """Xác suất đã thành thạo sau khi thấy câu trả lời, trước bước học."""
    s, g = params["slip"], guess_for(kind, params)
    if correct:
        return m * (1 - s) / (m * (1 - s) + (1 - m) * g)
    return m * s / (m * s + (1 - m) * (1 - g))


def bkt_update(m: float, correct: bool, kind: str, params: dict) -> float:
    post = posterior(m, correct, kind, params)
    out = post + (1 - post) * params["learn"]
    return min(1 - EPS, max(EPS, out))
