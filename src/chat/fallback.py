"""Phản hồi dự phòng theo dữ liệu đã có khi máy Qwen chưa được cấu hình."""


def fallback_reply(message: str, intent: str, context: dict) -> str:
    exercise = context.get("current_exercise")
    if intent == "hint" and exercise:
        weakest = next((k for k in context.get("weakest_kcs", [])
                        if k.get("kc") == exercise.get("kc")), None)
        description = (weakest or {}).get("description") or "Hãy xác định kiến thức chính mà câu hỏi đang kiểm tra."
        return (
            f"Bài hiện tại thuộc {exercise.get('kc')} – { (weakest or {}).get('name', 'kiến thức cần luyện') }. "
            f"Gợi ý: {description} Trước khi chọn đáp án, hãy xác định chủ ngữ, động từ hoặc cấu trúc "
            "đang được kiểm tra. Đây là gợi ý, không phải đáp án."
        )

    if intent == "explain":
        errors = (context.get("diagnosis") or {}).get("errors") or []
        if errors:
            lines = []
            for item in errors[:4]:
                lines.append(
                    f"- {item.get('orig') or '(thiếu/thừa)'} → {item.get('correction') or '(điều chỉnh)'} "
                    f"({item.get('kc') or 'chưa gán KC'}; {item.get('type') or 'loại lỗi chưa rõ'})."
                )
            return "Dựa trên chẩn đoán bài viết, đây là một số điểm cần xem lại:\n" + "\n".join(lines) + \
                "\nMáy AI chưa được kết nối nên phần giải thích quy tắc chi tiết chưa khả dụng."
        attempt = context.get("last_attempt")
        if attempt:
            return (
                f"Lượt làm gần nhất ở {attempt.get('kc')} được ghi nhận là "
                f"{'đúng' if attempt.get('correct') else 'chưa đúng'}. "
                f"Đáp án tham chiếu: {attempt.get('answer_key')}. "
                "Hãy đối chiếu với câu hỏi và xác định quy tắc mà bài tập đang kiểm tra."
            )

    if intent == "recommend":
        weak = context.get("weakest_kcs") or []
        if weak:
            lines = [f"- {x['kc']} {x['name']} (mastery {x['mastery']:.2f}, CEFR {x['cefr']}): {x['description']}"
                     for x in weak[:3]]
            reply = "Theo dữ liệu mastery hiện tại, bạn nên ưu tiên ôn:\n" + "\n".join(lines)
            if exercise:
                reply += (
                    f"\n\nLộ trình đang đề xuất bài ở {exercise.get('kc')}: "
                    f"{exercise.get('prompt')}"
                )
            return reply + "\nHãy làm bài được đề xuất rồi theo dõi mức mastery sau khi hoàn thành."

    return (
        "Mình đã nhận được câu hỏi. Tuy nhiên, máy phục vụ Qwen chưa được cấu hình nên hiện chỉ có thể "
        "hiển thị gợi ý dựa trên dữ liệu hệ thống. Hãy bật máy phục vụ trong notebooks/model_serve.ipynb "
        "để sử dụng hội thoại AI đa lượt."
    )
