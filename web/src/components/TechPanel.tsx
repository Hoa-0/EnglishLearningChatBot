import type { ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useTechMode } from "../state/techMode";

// Khối "Chi tiết kỹ thuật": chỉ hiện khi bật công tắc ở thanh trên (dành cho lúc bảo vệ).
export function TechPanel({ title, children }: { title: string; children: ReactNode }) {
  const [on] = useTechMode();
  return (
    <AnimatePresence initial={false}>
      {on && (
        <motion.div className="tech" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }}
          exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }} style={{ overflow: "hidden" }}>
          <h4>{title}</h4>
          {children}
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export const f2 = (x: number | null | undefined) => (x == null ? "—" : x.toFixed(2));
export const f3 = (x: number | null | undefined) => (x == null ? "—" : x.toFixed(3));
