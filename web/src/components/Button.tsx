import type { ButtonHTMLAttributes } from "react";

type Variant = "teal" | "primary" | "ghost" | "quiet";
export function Button({ variant = "teal", size, block, className = "", ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: "sm" | "lg"; block?: boolean }) {
  const cls = ["btn", variant !== "teal" ? variant : "", size ?? "", block ? "block" : "", className].filter(Boolean).join(" ");
  return <button className={cls} {...rest} />;
}
