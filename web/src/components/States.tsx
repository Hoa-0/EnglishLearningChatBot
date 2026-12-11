import type { ReactNode } from "react";

export function Loading({ text = "Đang tải…" }: { text?: string }) {
  return <div className="state" role="status"><div className="spinner" /><span>{text}</span></div>;
}

export function ErrorState({ message, action }: { message: string; action?: ReactNode }) {
  return <div className="state"><div className="error-box" role="alert">{message}</div>{action}</div>;
}
