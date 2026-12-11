import { Link } from "react-router";
import { Card } from "./Card";
import { Pill } from "./Pill";

// Trang khung cho kỹ năng Giai đoạn 2: nói rõ sẽ có gì (theo ROADMAP), không phải trang trống.
export function ComingSoon({ icon, title, intro, items, phase }: { icon: string; title: string; intro: string; items: string[]; phase: string }) {
  return (
    <div className="stack-lg">
      <Card>
        <div className="soon-hero">
          <div className="soon-icon" aria-hidden>{icon}</div>
          <div className="stack">
            <div className="row"><h1>{title}</h1><Pill tone="gray">Sắp có ({phase})</Pill></div>
            <p className="muted" style={{ maxWidth: "62ch" }}>{intro}</p>
          </div>
        </div>
      </Card>
      <Card title="Trang này sẽ có">
        <ul className="soon-list">
          {items.map((t, i) => <li key={i}><b aria-hidden>✦</b><span>{t}</span></li>)}
        </ul>
      </Card>
      <p className="muted small">Trong lúc chờ, bạn vẫn luyện viết được ở <Link to="/journey">Hành trình viết</Link>.</p>
    </div>
  );
}
