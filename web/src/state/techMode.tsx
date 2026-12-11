import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

const KEY = "techMode";
const Ctx = createContext<[boolean, (v: boolean) => void]>([false, () => {}]);

export function TechModeProvider({ children }: { children: ReactNode }) {
  const [on, set] = useState(localStorage.getItem(KEY) === "1");
  const setOn = useCallback((v: boolean) => { localStorage.setItem(KEY, v ? "1" : "0"); set(v); }, []);
  return <Ctx.Provider value={[on, setOn]}>{children}</Ctx.Provider>;
}

export const useTechMode = () => useContext(Ctx);
