// Thẻ ghi nhớ một từ: mặt trước là từ, lật ra nghĩa (tiếng Việt kèm nhãn nếu máy dịch chưa kiểm, định nghĩa tiếng Anh),
// câu ví dụ trong bài đọc và link mục từ. Người học tự đánh giá "Nhớ" / "Chưa nhớ" — không tính vào mức nắm vững.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { post } from "../api/client";
import type { WordCardData } from "../api/types";
import { Button } from "./Button";

const POS_VI: Record<string, string> = { noun: "danh từ", verb: "động từ", adjective: "tính từ", adverb: "trạng từ",
  preposition: "giới từ", pronoun: "đại từ", conjunction: "liên từ", determiner: "từ hạn định", number: "số từ",
  "modal auxiliary": "động từ khuyết thiếu", interjection: "thán từ", "be-verb": "trợ động từ", "do-verb": "trợ động từ",
  "have-verb": "trợ động từ", "infinitive-to": "to trước động từ nguyên mẫu" };
export const posVi = (pos: string[]) => pos.map((p) => POS_VI[p] ?? p).join(", ");

export function WordCard({ card, onRate, busy }: { card: WordCardData; onRate: (remembered: boolean) => void; busy: boolean }) {
  const [open, setOpen] = useState(false);
  useEffect(() => { setOpen(false); }, [card.word]);
  const m = card.meaning;
  return (
    <section className={`word-card ${open ? "open" : ""}`} aria-live="polite">
      <div className="word-front">
        <p className="word-big" lang="en">{card.word}</p>
        <p className="muted small">{posVi(card.pos)}{card.box ? ` · hộp ${card.box}` : " · từ mới"}</p>
      </div>
      {open ? (
        <div className="word-back stack">
          {m.vi && <p className="word-vi">{m.vi}{m.vi_label && <span className="kb-machine"> ({m.vi_label})</span>}</p>}
          <p lang="en" className="word-en">{m.en}</p>
          {card.example && <blockquote className="word-example" lang="en">{card.example.sentence}
            {card.example.reading_title && <cite className="muted xs"> — {card.example.reading_title} (OneStopEnglish)</cite>}</blockquote>}
          <Link to={`/vocab/${encodeURIComponent(card.word)}`} className="small">Xem mục từ</Link>
          <div className="row">
            <Button variant="ghost" onClick={() => onRate(false)} disabled={busy}>Chưa nhớ</Button>
            <Button variant="primary" onClick={() => onRate(true)} disabled={busy}>Nhớ</Button>
          </div>
        </div>
      ) : (
        <Button variant="primary" onClick={() => setOpen(true)}>Lật thẻ</Button>
      )}
    </section>
  );
}

// Lần lượt từng thẻ; mỗi lần bấm gửi /words/cards/rate rồi sang thẻ sau.
export function CardDeck({ cards, onDone, doneText }: { cards: WordCardData[]; onDone: () => void; doneText: string }) {
  const [i, setI] = useState(0);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [tally, setTally] = useState({ yes: 0, no: 0 });
  const sending = useRef(false);
  if (cards.length === 0 || i >= cards.length) {
    return (
      <div className="stack">
        {cards.length > 0 && <p>{doneText} Nhớ {tally.yes}, chưa nhớ {tally.no}.</p>}
        <div className="row"><Button variant="primary" onClick={onDone}>Xong</Button></div>
      </div>
    );
  }
  const rate = async (remembered: boolean) => {
    if (sending.current) return;
    sending.current = true; setBusy(true); setErr(null);
    try {
      await post("/words/cards/rate", { word: cards[i].word, remembered });
      setTally((t) => (remembered ? { ...t, yes: t.yes + 1 } : { ...t, no: t.no + 1 }));
      setI(i + 1);
    } catch (e) { setErr((e as Error).message); }
    finally { sending.current = false; setBusy(false); }
  };
  return (
    <div className="stack">
      <p className="muted small">Thẻ {i + 1}/{cards.length}</p>
      <WordCard card={cards[i]} onRate={(r) => void rate(r)} busy={busy} />
      {err && <div className="error-box">{err}</div>}
    </div>
  );
}
