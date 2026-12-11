import { createContext, useCallback, useContext, useState, type ReactNode } from "react";

const KEY = "profile";
export const getProfile = (): string | null => localStorage.getItem(KEY);

const Ctx = createContext<{ name: string | null; setName: (n: string | null) => void }>({ name: null, setName: () => {} });

export function ProfileProvider({ children }: { children: ReactNode }) {
  const [name, set] = useState<string | null>(getProfile());
  const setName = useCallback((n: string | null) => {
    if (n) localStorage.setItem(KEY, n); else localStorage.removeItem(KEY);
    set(n);
  }, []);
  return <Ctx.Provider value={{ name, setName }}>{children}</Ctx.Provider>;
}

export const useProfile = () => useContext(Ctx);
