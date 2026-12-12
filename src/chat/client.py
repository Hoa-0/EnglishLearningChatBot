"""HTTP client cho endpoint /chat trên máy phục vụ Qwen."""
import json
import os
import urllib.error
import urllib.request


class HttpTutor:
    def __init__(self, url: str, timeout: float = 180.0, api_key: str = ""):
        self.base = url.rstrip("/")
        self.timeout = timeout
        self.headers = {"Content-Type": "application/json"}
        if api_key:
            self.headers["X-API-Key"] = api_key

    def chat(self, message: str, history: list[dict], context: dict, intent: str) -> dict:
        payload = {
            "message": message,
            "history": history[-8:],
            "context": context,
            "intent": intent,
        }
        req = urllib.request.Request(
            self.base + "/chat", data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers=self.headers, method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as response:
                raw = response.read().decode("utf-8")
                result = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Máy phục vụ trả về JSON không hợp lệ cho /chat") from exc
        except UnicodeDecodeError as exc:
            raise RuntimeError("Máy phục vụ trả về nội dung không phải UTF-8 cho /chat") from exc
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise RuntimeError(f"Máy phục vụ từ chối yêu cầu /chat ({exc.code}): {detail}") from exc
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise RuntimeError(f"Không gọi được chatbot tại {self.base}/chat: {exc}") from exc
        answer = result.get("answer")
        if not isinstance(answer, str) or not answer.strip():
            raise RuntimeError("Máy phục vụ không trả về nội dung answer hợp lệ")
        return result


def tutor_from_config(cfg: dict) -> HttpTutor | None:
    settings = cfg.get("serve") or {}
    url = os.environ.get("TLCN_SERVE_URL", settings.get("url") or "").strip()
    if not url:
        return None
    key = os.environ.get("TLCN_SERVE_KEY", settings.get("api_key") or "")
    return HttpTutor(url, float(settings.get("timeout", 180)), key)
