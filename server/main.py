"""Ứng dụng FastAPI: API dưới /api và bản build giao diện (web/dist) ở mọi đường dẫn khác.

    uvicorn server.main:app                  # DB theo TLCN_DB (mặc định data/app.db)
    python scripts/serve_web.py --db data/demo.db
"""
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from server import timing
from server.deps import db_file
from server.routers import chat, drills, essays, journey, kb, meta, personal, roleplay, skills, tech, tutor, vocab_practice, grammar_points, reading

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "dist"


def create_app(db_path: str | None = None) -> FastAPI:
    app = FastAPI(title="Luyện viết tiếng Anh — API", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.db_path = db_path
    timing.install(app, db_file)                    # nhật ký thời gian phản hồi (bảng api_timing)
    if os.environ.get("TLCN_DEV") == "1":
        app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                           allow_methods=["*"], allow_headers=["*"])
    for r in (meta, essays, journey, drills, chat, skills, tech, kb, tutor, personal, roleplay, vocab_practice, grammar_points, reading):
        app.include_router(r.router)
    if (DIST / "index.html").exists():
        _mount_spa(app)
    return app


def _mount_spa(app: FastAPI) -> None:
    """Tệp tĩnh có thật thì trả tệp; đường dẫn khác (trừ /api) trả index.html để router của React xử lý."""
    if (DIST / "assets").exists():
        app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(404, "Không có endpoint này")
        f = (DIST / full_path).resolve()
        if full_path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")


app = create_app()
