"""Chạy giao diện web (API FastAPI + bản build React) bằng một lệnh.

    python scripts/serve_web.py                     # DB theo TLCN_DB (mặc định data/app.db), cổng 8000
    python scripts/serve_web.py --db data/demo.db   # hồ sơ mẫu cho demo (tạo bằng scripts/seed_demo.py)
Mở http://127.0.0.1:8000 trên trình duyệt. Cần build giao diện một lần: cd web && npm install && npm run build.
Máy phục vụ (Colab/Kaggle): đặt TLCN_SERVE_URL (+ TLCN_SERVE_KEY) trong .env; không đặt thì chấm DeBERTa trên máy.
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", help="đường dẫn DB (tương đối tính từ thư mục project); mặc định TLCN_DB hoặc data/app.db")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--host", default="127.0.0.1")
    a = ap.parse_args(argv)
    if a.db:
        os.environ["TLCN_DB"] = a.db
    from src.config import db_path, load_env, load_settings
    from src.diagnosis.service import serve_from_config
    load_env()
    db = db_path()
    print(f"DB: {db}" + ("" if db.exists() else "  (KHÔNG TÌM THẤY — chép data/app.db hoặc chạy scripts/init_db.py)"))
    serve = serve_from_config(load_settings())
    print(f"Máy phục vụ: {serve.url}" if serve else
          "Máy phục vụ: chưa cấu hình (chấm DeBERTa trên máy, không tìm lỗi theo câu; trợ lý dùng câu trả lời mẫu)")
    if not (ROOT / "web" / "dist" / "index.html").exists():
        print("Chưa có bản build giao diện. Chạy một lần:  cd web && npm install && npm run build")
        print("(API vẫn chạy ở /api, tài liệu ở /api/docs)")
    print(f"Mở trình duyệt: http://{a.host}:{a.port}")
    import uvicorn
    uvicorn.run("server.main:app", host=a.host, port=a.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
