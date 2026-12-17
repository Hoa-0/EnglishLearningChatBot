import type { ReactNode } from "react";

export function Card({ title, aside, children, className = "", flat = false }:
  { title?: ReactNode; aside?: ReactNode; children: ReactNode; className?: string; flat?: boolean }) {
  return (
    <section className={`card ${flat ? "flat" : ""} ${className}`}>
      {(title || aside) && <div className="card-title">{typeof title === "string" ? <h3>{title}</h3> : title}{aside}</div>}
      {children}
    </section>
  );
}
