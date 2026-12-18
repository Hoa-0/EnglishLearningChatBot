import { useEffect, useState } from "react";
import { Link } from "react-router";
import { api } from "../api/client";
import type { KbHit } from "../api/types";

const GROUPS: { kind: KbHit["kind"]; label: string }[] = [
  { kind: "grammar", label: "Thẻ ngữ pháp" }, { kind: "vocab", label: "Từ vựng" },
];

// Ô tìm kiếm chung của kho tri thức (thẻ ngữ pháp + từ vựng), gõ tiếng Việt có/không dấu hoặc tiếng Anh.
export function KbSearch({ placeholder = "Tìm: khi nào dùng the, since hay for, avoid…" }: { placeholder?: string }) {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<KbHit[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    const query = q.trim();
    if (!query) { setHits(null); setErr(null); return; }
    let live = true;
    const t = setTimeout(async () => {
      try {
        const r = await api<{ hits: KbHit[] }>(`/kb/search?q=${encodeURIComponent(query)}`);
        if (live) { setHits(r.hits); setErr(null); }
      } catch (e) { if (live) setErr((e as Error).message); }
    }, 250);
    return () => { live = false; clearTimeout(t); };
  }, [q]);
  return (
    <div className="kb-search">
      <label className="sr-only" htmlFor="kb-q">Tìm trong ngữ pháp và từ vựng</label>
      <input id="kb-q" className="input" type="search" value={q} placeholder={placeholder} autoComplete="off"
        onChange={(e) => setQ(e.target.value)} />
      {err && <p className="error-inline" role="alert">{err}</p>}
      {hits && (
        <div className="kb-results" aria-live="polite">
          {hits.length === 0 ? <p className="muted small">Không tìm thấy. Thử từ khác, có dấu hoặc không dấu đều được.</p>
            : GROUPS.map((g) => {
              const items = hits.filter((h) => h.kind === g.kind);
              return items.length > 0 && (
                <div key={g.kind} className="kb-group">
                  <h4 className="muted xs">{g.label}</h4>
                  <ul>
                    {items.map((h) => (
                      <li key={h.id}>
                        <Link to={h.url}>
                          <b lang={h.kind === "vocab" ? "en" : undefined}>{h.title}</b>
                          {h.cefr && <span className="kb-level">{h.cefr}</span>}
                          <span className="muted small kb-snippet">{h.snippet}{h.label && <span className="kb-machine"> ({h.label})</span>}</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
        </div>
      )}
    </div>
  );
}
