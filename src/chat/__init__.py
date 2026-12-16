"""Chatbot giải thích lỗi (MR6): khung phụ, chỉ đọc trạng thái — không chấm điểm, không đổi mastery hay lộ trình.

    context.py   dựng ngữ cảnh (bài tập vừa làm, bài viết + chẩn đoán, lý do planner chọn bài)
    templates.py câu trả lời mẫu theo KC khi không có máy phục vụ
    bot.py       ChatBot: explain / hint / ask — Qwen qua POST /chat nếu có, không thì mẫu; chặn gợi ý lộ đáp án
    store.py     lưu/đọc lịch sử chat (bảng chat)
"""
