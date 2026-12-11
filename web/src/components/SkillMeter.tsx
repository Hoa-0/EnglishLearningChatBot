import { motion, useReducedMotion } from "framer-motion";

// Thanh 4 nấc: Mới bắt đầu / Đang học / Khá / Vững. from: nấc trước (để chạy hiệu ứng tăng/giảm).
export function SkillMeter({ level, label, from, showLabel = true }: { level: number | null; label: string | null; from?: number; showLabel?: boolean }) {
  const reduce = useReducedMotion();
  const lv = level ?? -1;
  const start = from ?? lv;
  return (
    <div className="meter" role="img" aria-label={label ? `Mức nắm vững: ${label}` : "Chưa có dữ liệu"}>
      <div className="meter-bars">
        {[0, 1, 2, 3].map((i) => (
          <span key={i}>
            {(i <= lv || i <= start) && (
              <motion.i
                initial={{ scaleX: i <= start ? 1 : 0, opacity: 1 }}
                animate={{ scaleX: i <= lv ? 1 : 0 }}
                transition={{ duration: reduce ? 0 : 0.35, delay: reduce ? 0 : 0.25 + 0.12 * Math.abs(i - start) }}
              />
            )}
          </span>
        ))}
      </div>
      {showLabel && <div className="meter-label"><span>{label ?? "Chưa có dữ liệu"}</span></div>}
    </div>
  );
}
