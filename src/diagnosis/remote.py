"""Gọi mô hình chạy trên máy phục vụ (notebooks/model_serve.ipynb) — MR1.

    corrector = HttpCorrector("https://<tên>.trycloudflare.com")
    corrector(["He go home."])                 # -> ["He goes home."]     (Qwen + LoRA, POST /correct)
    scorer = HttpScorer("https://<tên>.trycloudflare.com")
    scorer.score("<bài viết>")                 # -> {"cohesion": 3.1, ...} (DeBERTa, POST /score)
API: POST {url}/correct {"sentences": [...]} -> {"corrected": [...]}; POST {url}/score {"texts": [...]} ->
{"scores": [{tiêu chí: điểm}], "goal_thresholds": {...}}; GET {url}/health -> {"deberta": bool, "qwen": bool};
POST {url}/chat {"messages": [{"role", "content"}], "max_new_tokens"} -> {"reply": "..."} (MR6: Qwen gốc, tắt
adapter GEC).
Khóa API (tùy chọn) gửi trong header X-API-Key. Dùng urllib của thư viện chuẩn, không thêm thư viện.
"""
import json
import urllib.error
import urllib.request

from src.config import load_criteria


class _Client:
    def __init__(self, url: str, timeout: float = 180.0, api_key: str = ""):
        self.base = url.rstrip("/")
        self.timeout = timeout
        self.headers = {"Content-Type": "application/json"}
        if api_key:
            self.headers["X-API-Key"] = api_key

    def _call(self, path: str, payload: dict | None = None) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(self.base + path, data=data, headers=self.headers,
                                     method="GET" if payload is None else "POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise RuntimeError(f"Không gọi được máy phục vụ tại {self.base + path}: {e}") from e

    def health(self) -> dict:
        return self._call("/health")


class HttpCorrector(_Client):
    def __init__(self, url: str, timeout: float = 180.0, api_key: str = ""):
        super().__init__(url, timeout, api_key)
        self.url = self.base + "/correct"

    def __call__(self, sentences: list[str]) -> list[str]:
        if not sentences:
            return []
        out = self._call("/correct", {"sentences": sentences}).get("corrected", [])
        if len(out) != len(sentences):
            raise RuntimeError(f"API trả về {len(out)} câu, khác số câu gửi đi ({len(sentences)})")
        return out


class HttpScorer(_Client):
    """Cùng giao diện với src.scoring.model.Scorer (score, score_batch, goal_thresholds)."""

    def __init__(self, url: str, timeout: float = 180.0, api_key: str = ""):
        super().__init__(url, timeout, api_key)
        self.goal_thresholds: dict[str, float] = {}

    def score_batch(self, texts: list[str], **_) -> list[dict[str, float]]:
        if any(not t or not t.strip() for t in texts):
            raise ValueError("Bài viết rỗng")
        res = self._call("/score", {"texts": texts})
        self.goal_thresholds = res.get("goal_thresholds") or self.goal_thresholds
        crit = load_criteria()
        out = []
        for row in res.get("scores", []):
            missing = set(crit) - set(row)
            if missing:
                raise RuntimeError(f"Máy phục vụ trả thiếu tiêu chí: {sorted(missing)}")
            out.append({c: float(row[c]) for c in crit})
        if len(out) != len(texts):
            raise RuntimeError(f"API trả về {len(out)} kết quả, khác số bài gửi đi ({len(texts)})")
        return out

    def score(self, text: str) -> dict[str, float]:
        return self.score_batch([text])[0]


class HttpChat(_Client):
    """Chatbot giải thích lỗi (MR6): Qwen gốc trên máy phục vụ, POST /chat."""

    def __call__(self, messages: list[dict], max_new_tokens: int = 320) -> str:
        if not messages:
            raise ValueError("Cần ít nhất một tin nhắn")
        reply = self._call("/chat", {"messages": messages, "max_new_tokens": int(max_new_tokens)}).get("reply")
        if not isinstance(reply, str) or not reply.strip():
            raise RuntimeError("Máy phục vụ trả lời rỗng")
        return reply.strip()
