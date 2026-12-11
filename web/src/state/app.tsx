// Dữ liệu dùng chung toàn ứng dụng: cấu hình hiển thị (meta) và hồ sơ hiện tại (me).
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { useApi } from "../api/useApi";
import type { Me, Meta } from "../api/types";
import { useProfile } from "./profile";

interface AppData { meta: Meta | null; me: Me | null; reloadMe: () => Promise<void>; meError: string | null }
const Ctx = createContext<AppData>({ meta: null, me: null, reloadMe: async () => {}, meError: null });

export function AppDataProvider({ children }: { children: ReactNode }) {
  const { name } = useProfile();
  const meta = useApi<Meta>("/meta");
  const me = useApi<Me>(name ? `/me?u=${encodeURIComponent(name)}` : null);
  const { setData } = me;
  useEffect(() => { if (!name) setData(null); }, [name, setData]);
  return (
    <Ctx.Provider value={{ meta: meta.data, me: name ? me.data : null, reloadMe: me.reload, meError: me.error?.message ?? null }}>
      {children}
    </Ctx.Provider>
  );
}

export const useAppData = () => useContext(Ctx);
export const critLabel = (meta: Meta | null, code: string) => meta?.criteria.find((c) => c.code === code)?.label ?? code;
