import type { Analysis, Meta } from "../api/types";
import { PracticeButton } from "./PracticeButton";

// Tóm tắt lỗi: số lỗi trên 100 từ và ba kỹ năng nhiều lỗi nhất, kỹ năng có bài trong kho thì có nút luyện thêm.
export function ErrorOverview({ errors, meta, help }: { errors: NonNullable<Analysis["errors"]>; meta: Meta; help?: string }) {
  const label = (kc: string) => meta.kcs.find((k) => k.code === kc)?.label ?? kc;
  return (
    <div className="err-ov">
      <div className="err-rate">
        <span className="num">{errors.per_100_words.toFixed(1).replace(".", ",")}</span>
        <span className="muted small">lỗi trên 100 từ</span>
      </div>
      {help && <p className="muted xs">{help}</p>}
      {errors.top_kcs.length === 0 ? <p className="muted small">Mô hình không tìm thấy lỗi nào nó chắc chắn.</p> : (
        <ol className="err-top">
          {errors.top_kcs.map((t) => (
            <li key={t.kc}>
              <span className="err-name">{label(t.kc)}</span>
              <span className="muted small num">{t.n} lỗi</span>
              {t.practice_available && <PracticeButton kc={t.kc} />}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
