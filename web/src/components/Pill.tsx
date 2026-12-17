import type { ReactNode } from "react";

export function Pill({ tone = "teal", children, title }: { tone?: "teal" | "orange" | "red" | "fix" | "gray" | "navy"; children: ReactNode; title?: string }) {
  return <span className={`pill ${tone === "teal" ? "" : tone}`} title={title}>{children}</span>;
}

// Nhãn điểm theo nấc: 0 Cần luyện (đỏ), 1 Khá (cam), 2 Tốt (xanh ngọc)
export const scoreTone = (level: number) => (level === 0 ? "red" : level === 1 ? "orange" : "teal") as "red" | "orange" | "teal";
