import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import { motion, useReducedMotion } from "framer-motion";
import { api } from "../api/client";
import type { Me, UserItem } from "../api/types";
import { Logo } from "../components/AppShell";
import { Button } from "../components/Button";
import { Pill } from "../components/Pill";
import { SkillMeter } from "../components/SkillMeter";
import { APP_NAME, APP_TAGLINE } from "../theme/brand";
import { useProfile } from "../state/profile";
import { useAppData } from "../state/app";

// Khối minh họa ở hero: một câu tiếng Anh thật được đánh dấu, sửa, rồi nấc kỹ năng tăng — đúng vòng học của sản phẩm.
function DemoCard() {
  const reduce = useReducedMotion();
  const [stage, setStage] = useState(0);
  useEffect(() => {
    if (reduce) { setStage(3); return; }
    const t = [setTimeout(() => setStage(1), 700), setTimeout(() => setStage(2), 1600), setTimeout(() => setStage(3), 2500)];
    return () => t.forEach(clearTimeout);
  }, [reduce]);
  return (
    <motion.div className="demo-card" initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: reduce ? 0 : 0.45 }}
      aria-label="Ví dụ: một câu có lỗi được đánh dấu và sửa">
      <div className="spread"><b>Bài viết của bạn</b><Pill tone="gray">ví dụ</Pill></div>
      <p className="demo-text">
        Many students think online classes are easier.{" "}
        <span className={`demo-sent ${stage >= 1 ? "marked" : ""}`}>My sister {stage >= 2 ? <><del className="bad">go</del> <ins className="good">goes</ins></> : "go"} to school by bus every day.</span>{" "}
        She says it gives her time to read.
      </p>
      <motion.div initial={false} animate={{ opacity: stage >= 2 ? 1 : 0, height: stage >= 2 ? "auto" : 0 }} style={{ overflow: "hidden" }}>
        <div className="stack" style={{ gap: 10 }}>
          <div className="row"><Pill tone="red">Chia động từ theo chủ ngữ</Pill><span className="muted small">Chủ ngữ số ít → động từ thêm -s</span></div>
          <div style={{ maxWidth: 280 }}><SkillMeter level={stage >= 3 ? 2 : 1} from={1} label={stage >= 3 ? "Khá, sau 3 bài luyện" : "Đang học"} /></div>
        </div>
      </motion.div>
    </motion.div>
  );
}

function ProfilePicker() {
  const { setName } = useProfile();
  const { reloadMe } = useAppData();
  const nav = useNavigate();
  const [users, setUsers] = useState<UserItem[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [name, setNew] = useState("");
  useEffect(() => { api<{ users: UserItem[] }>("/users").then((d) => setUsers(d.users)).catch((e) => setErr(e.message)); }, []);
  const go = async (n: string) => {
    setName(n);
    try {
      const me = await api<Me>("/me");
      await reloadMe();
      nav(me.phase === "no_essay" ? "/onboarding/write" : "/home");
    } catch (e) { setErr((e as Error).message); }
  };
  return (
    <div className="card profile-panel" id="start">
      <form className="stack" onSubmit={(e) => { e.preventDefault(); if (name.trim()) void go(name.trim()); }}>
        <h2>Bắt đầu với hồ sơ mới</h2>
        <p className="muted">Nhập tên của bạn. Không cần mật khẩu: tiến độ được lưu theo tên, quay lại lúc nào cũng tiếp tục được.</p>
        <label className="sr-only" htmlFor="newname">Tên hồ sơ</label>
        <input id="newname" className="input" value={name} onChange={(e) => setNew(e.target.value)} placeholder="Ví dụ: Lan" maxLength={40} />
        <div><Button variant="primary" size="lg" disabled={!name.trim()}>Viết bài đầu tiên</Button></div>
      </form>
      <div className="stack">
        <h3>Hoặc tiếp tục hồ sơ đã có</h3>
        {err && <div className="error-box">{err}</div>}
        {users === null && !err && <p className="muted">Đang tải…</p>}
        {users && users.length === 0 && <p className="muted">Chưa có hồ sơ nào.</p>}
        <div className="profile-list">
          {users?.map((u) => (
            <button key={u.name} className="profile-btn" onClick={() => void go(u.name)}>
              <span className="avatar" aria-hidden>{u.name.charAt(0).toUpperCase()}</span>
              <span>{u.name}</span>
              {u.demo && <Pill tone="orange">người học giả lập</Pill>}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

export function Landing() {
  const { name } = useProfile();
  const { me } = useAppData();
  const nav = useNavigate();
  return (
    <div className="landing">
      <div className="landing-top">
        <div className="landing-top-in"><Logo /><Link className="link" to="/about">Hệ thống hoạt động thế nào?</Link></div>
      </div>
      <div>
        <section className="hero">
          <div className="hero-in">
            <div>
              <h1>{APP_TAGLINE}</h1>
              <p className="lead">Viết một đoạn tiếng Anh, {APP_NAME} chỉ ra bạn đang yếu kỹ năng nào, rồi giao bài luyện ngắn đúng chỗ đó. Sau mỗi chặng, viết lại để thấy mình tiến bộ.</p>
              <div className="cta-row">
                {name && me ? <Button variant="primary" size="lg" onClick={() => nav(me.phase === "no_essay" ? "/onboarding/write" : "/home")}>Tiếp tục, {name}</Button>
                  : <Button variant="primary" size="lg" onClick={() => document.getElementById("newname")?.focus()}>Bắt đầu</Button>}
                <span className="cta-note">Một đoạn 150–250 từ, khoảng 15 phút</span>
              </div>
            </div>
            <DemoCard />
          </div>
        </section>
        <section className="landing-steps" aria-label="Cách học">
          {[
            ["Viết", "Một đoạn văn 150–250 từ theo đề bạn chọn. Không cần hoàn hảo — lỗi chính là thứ giúp tìm ra chỗ cần luyện."],
            ["Nhận chẩn đoán", "Điểm sáu mặt của bài viết bằng lời dễ hiểu, các câu có lỗi được đánh dấu, và những kỹ năng bạn nên luyện trước."],
            ["Luyện đúng chỗ yếu", "Từng chặng 10 bài ngắn chọn theo mức nắm vững của bạn; sai thì có giải thích ngay. Hết chặng, viết bài kiểm tra."],
          ].map(([t, d], i) => (
            <div className="step-card" key={t}><div className="step-num">{i + 1}</div><h3>{t}</h3><p className="muted">{d}</p></div>
          ))}
        </section>
        <section className="profiles"><ProfilePicker /></section>
      </div>
      <footer className="landing-foot">Đồ án tốt nghiệp — dự án cá nhân, không công bố. Dữ liệu và giấy phép: <Link to="/about">Giới thiệu hệ thống</Link>.</footer>
    </div>
  );
}
