import { Fragment, type ReactNode } from "react";

// Markdown tối giản cho lời trợ lý và nội dung SOURCES.md: đoạn, danh sách "- ", tiêu đề "#", **đậm**, _nghiêng_,
// `mã`, [liên kết](url). Dựng bằng phần tử React (không dùng innerHTML) nên không có nguy cơ chèn mã.
function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*[^*]+\*\*|(?<![\p{L}\p{N}_])_[^_\s][^_]*_(?![\p{L}\p{N}_])|`[^`]+`|\[[^\]]+\]\((?:[^()\s]|\([^()\s]*\))+\))/gu;
  let last = 0, m: RegExpExecArray | null, i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    if (t.startsWith("**")) out.push(<b key={i++}>{t.slice(2, -2)}</b>);
    else if (t.startsWith("`")) out.push(<code key={i++}>{t.slice(1, -1)}</code>);
    else if (t.startsWith("[")) {
      const mm = /^\[([^\]]+)\]\(((?:[^()\s]|\([^()\s]*\))+)\)$/.exec(t)!;
      const safe = /^https?:\/\//.test(mm[2]);
      out.push(safe ? <a key={i++} href={mm[2]} target="_blank" rel="noreferrer">{mm[1]}</a> : mm[1]);
    } else out.push(<i key={i++}>{t.slice(1, -1)}</i>);
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ text, headings = false }: { text: string; headings?: boolean }) {
  const blocks = text.replace(/\r/g, "").split(/\n\s*\n/);
  return (
    <>
      {blocks.map((b, bi) => {
        const lines = b.split("\n").filter((l) => l.trim());
        if (!lines.length) return null;
        if (headings && /^#{1,4}\s/.test(lines[0]) && lines.length === 1) {
          const level = lines[0].match(/^#+/)![0].length;
          const content = inline(lines[0].replace(/^#+\s*/, ""));
          return level <= 2 ? <h3 key={bi} className="md-h">{content}</h3> : <h4 key={bi} className="md-h">{content}</h4>;
        }
        if (lines.length >= 2 && lines.every((l) => l.trim().startsWith("|"))) {
          const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
          const [head, , ...body] = lines;
          return (
            <div key={bi} className="md-table-wrap"><table className="md-table">
              <thead><tr>{cells(head).map((c, ci) => <th key={ci}>{inline(c)}</th>)}</tr></thead>
              <tbody>{body.map((r, ri) => <tr key={ri}>{cells(r).map((c, ci) => <td key={ci}>{inline(c)}</td>)}</tr>)}</tbody>
            </table></div>
          );
        }
        if (lines.every((l) => /^\s*[-*]\s+/.test(l))) {
          return <ul key={bi} className="md-ul">{lines.map((l, li) => <li key={li}>{inline(l.replace(/^\s*[-*]\s+/, ""))}</li>)}</ul>;
        }
        return <p key={bi} className="md-p">{lines.map((l, li) => <Fragment key={li}>{li > 0 && <br />}{inline(l)}</Fragment>)}</p>;
      })}
    </>
  );
}
