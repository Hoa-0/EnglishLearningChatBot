// Gọi API: tự gắn header X-User (tên hồ sơ, mã hóa URL); lỗi HTTP ném ApiError với thông điệp tiếng Việt của server.
import { getProfile } from "../state/profile";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const name = getProfile();
  if (name) headers.set("X-User", encodeURIComponent(name));
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "Không kết nối được máy chủ của ứng dụng. Kiểm tra lệnh python scripts/serve_web.py còn chạy.");
  }
  if (!res.ok) {
    let message = `Lỗi ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") message = body.detail;
      else if (Array.isArray(body.detail)) message = "Dữ liệu gửi lên không hợp lệ.";
    } catch { /* không phải JSON */ }
    throw new ApiError(res.status, message);
  }
  return res.json() as Promise<T>;
}

export const post = <T>(path: string, body?: unknown) =>
  api<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) });
