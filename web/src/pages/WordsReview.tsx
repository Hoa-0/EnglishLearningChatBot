// Ôn thẻ từ vựng đến hạn (lịch Leitner theo từ): nhớ → lần sau xa hơn, chưa nhớ → ôn lại ngày mai.
import { Link, useNavigate } from "react-router";
import { useApi } from "../api/useApi";
import type { WordCardData } from "../api/types";
import { ErrorState, Loading } from "../components/States";
import { CardDeck } from "../components/WordCard";
import { useAppData } from "../state/app";

export function WordsReview() {
  const nav = useNavigate();
  const { reloadMe } = useAppData();
  const due = useApi<{ cards: WordCardData[]; total_due: number }>("/words/cards/due");
  if (due.error) return <ErrorState message={due.error.message} />;
  if (!due.data) return <Loading />;
  const { cards, total_due } = due.data;
  return (
    <div className="stack-lg">
      <div className="page-head"><Link to="/words" className="small">← Học từ vựng</Link><h1>Ôn từ hôm nay</h1>
        <p>Từ được nhắc lại sau 1, 3, 7, 14 rồi 30 ngày. Nhớ thì lần sau xa hơn; chưa nhớ thì ôn lại vào ngày mai.
          {total_due > cards.length && ` Còn ${total_due} từ đến hạn, mỗi lượt ôn tối đa ${cards.length} từ.`}</p></div>
      {cards.length === 0
        ? <p className="muted">Hôm nay chưa có từ nào đến hạn ôn. <Link to="/words">Học nhóm từ mới</Link>.</p>
        : <CardDeck cards={cards} doneText="Đã ôn xong lượt này." onDone={() => { void reloadMe(); nav("/words"); }} />}
    </div>
  );
}
