import type { ReactNode } from "react";
import { Link, NavLink, useNavigate } from "react-router";
import { APP_NAME } from "../theme/brand";
import { useProfile } from "../state/profile";
import { useTechMode } from "../state/techMode";
import { useAppData } from "../state/app";
import { DemoBadge } from "./DemoBadge";

const NAV = [
  { to: "/home", ico: "🏠", label: "Hôm nay" },
  { to: "/journey", ico: "🧭", label: "Hành trình viết" },
  { to: "/skills", ico: "🎯", label: "Kỹ năng" },
  { to: "/tutor", ico: "💡", label: "Trợ lý", extra: true },
  { to: "/talk", ico: "💬", label: "Giao tiếp", extra: true },
  { to: "/history", ico: "🗂️", label: "Bài đã viết", extra: true },
  { to: "/grammar", ico: "📘", label: "Ngữ pháp", extra: true },
  { to: "/words", ico: "🃏", label: "Học từ", extra: true },
  { to: "/reading", ico: "📖", label: "Đọc hiểu", extra: true },
  { to: "/vocab", ico: "🔤", label: "Từ điển", extra: true },
  { to: "/mistakes", ico: "📝", label: "Sổ lỗi", extra: true },
  { to: "/progress", ico: "📈", label: "Tiến bộ", extra: true },
];
const SOON: { to: string; ico: string; label: string }[] = [];   // kỹ năng sắp có (hiện chưa có)

export function Logo() {
  return (
    <Link to="/" className="brand" aria-label={`${APP_NAME} — trang đầu`}>
      <span className="brand-mark" aria-hidden>
        <svg width="18" height="18" viewBox="0 0 32 32"><path d="M5 9l4 15 7-12 7 12 4-15" fill="none" stroke="#fff" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" /></svg>
      </span>
      {APP_NAME}
    </Link>
  );
}

export function TechSwitch() {
  const [on, setOn] = useTechMode();
  return (
    <label className="switch">
      <input type="checkbox" checked={on} onChange={(e) => setOn(e.target.checked)} aria-label="Chi tiết kỹ thuật" />
      <span className="switch-track" aria-hidden />
      <span className="switch-label">Chi tiết kỹ thuật</span>
    </label>
  );
}

export function TopBar() {
  const { name, setName } = useProfile();
  const nav = useNavigate();
  return (
    <header className="topbar">
      <Logo />
      <div className="topbar-right">
        <TechSwitch />
        {name && (
          <button className="profile-chip" onClick={() => { setName(null); nav("/"); }} title="Đổi hồ sơ">
            <span className="avatar" aria-hidden>{name.trim().charAt(0).toUpperCase()}</span>
            <span>{name}</span>
            <span className="sr-only">— đổi hồ sơ</span>
          </button>
        )}
      </div>
    </header>
  );
}

export function SideNav() {
  return (
    <nav className="sidenav" aria-label="Điều hướng chính">
      {NAV.map((n) => (
        <NavLink key={n.to} to={n.to} className={({ isActive }) => `nav-item ${isActive ? "active" : ""} ${n.extra ? "extra" : ""}`}>
          <span className="ico" aria-hidden>{n.ico}</span>{n.label}
        </NavLink>
      ))}
      {SOON.length > 0 && <div className="nav-group">Sắp có</div>}
      {SOON.map((n) => (
        <NavLink key={n.to} to={n.to} className={({ isActive }) => `nav-item extra ${isActive ? "active" : ""}`}>
          <span className="ico" aria-hidden>{n.ico}</span>{n.label}<span className="soon">sắp có</span>
        </NavLink>
      ))}
      <div className="nav-foot"><Link to="/about">Hệ thống hoạt động thế nào?</Link></div>
    </nav>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const { me } = useAppData();
  return (
    <div className="shell">
      <TopBar />
      <div className="body">
        <SideNav />
        <main className="main" id="main">
          {me?.demo && <DemoBadge />}
          {children}
        </main>
      </div>
    </div>
  );
}
