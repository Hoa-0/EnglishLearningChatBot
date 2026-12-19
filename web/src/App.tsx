import { useEffect, type ReactNode } from "react";
import { BrowserRouter, Link, Navigate, Route, Routes, useLocation } from "react-router";
import { AppShell } from "./components/AppShell";
import { useProfile } from "./state/profile";
import { Reading, ReadingPassage } from "./pages/Reading";
import { Roleplay } from "./pages/Roleplay";
import { Progress } from "./pages/Progress";
import { Mistakes } from "./pages/Mistakes";
import { Placement, Review } from "./pages/Quiz";
import { Grammar, GrammarCardPage } from "./pages/Grammar";
import { GrammarPoint } from "./pages/GrammarPoint";
import { Vocab, VocabEntryPage } from "./pages/Vocab";
import { WordGroup, Words } from "./pages/Words";
import { WordsReview } from "./pages/WordsReview";
import { Tutor } from "./pages/Tutor";
import { Landing } from "./pages/Landing";
import { WriteEssay } from "./pages/WriteEssay";
import { EssayResult } from "./pages/EssayResult";
import { Home } from "./pages/Home";
import { Journey } from "./pages/Journey";
import { Skills } from "./pages/Skills";
import { History } from "./pages/History";
import { Practice } from "./pages/Practice";
import { Drill } from "./pages/Drill";
import { About } from "./pages/About";

// Trang cần hồ sơ: chưa chọn hồ sơ thì về trang đầu.
function Private({ children }: { children: ReactNode }) {
  const { name } = useProfile();
  return name ? <AppShell>{children}</AppShell> : <Navigate to="/" replace />;
}

// Sang trang khác thì về đầu trang (React Router không tự làm).
function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => { window.scrollTo({ top: 0 }); }, [pathname]);
  return null;
}

// Địa chỉ không có: báo rõ thay vì lặng lẽ về trang đầu.
function NotFound() {
  const { name } = useProfile();
  const body = (
    <div className="stack-lg">
      <div className="page-head">
        <h1>Không có trang này</h1>
        <p>Địa chỉ bạn mở không tồn tại hoặc đã đổi.</p>
      </div>
      <p><Link className="btn" to={name ? "/home" : "/"}>{name ? "Về trang Hôm nay" : "Về trang đầu"}</Link></p>
    </div>
  );
  return name ? <AppShell>{body}</AppShell> : <main className="main">{body}</main>;
}

export default function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <Routes>
        <Route path="/" element={<Landing />} />
        <Route path="/about" element={<About />} />
        <Route path="/onboarding/write" element={<Private><WriteEssay kind="first" /></Private>} />
        <Route path="/checkpoint" element={<Private><WriteEssay kind="checkpoint" /></Private>} />
        <Route path="/essays/:id" element={<Private><EssayResult /></Private>} />
        <Route path="/home" element={<Private><Home /></Private>} />
        <Route path="/journey" element={<Private><Journey /></Private>} />
        <Route path="/practice" element={<Private><Practice /></Private>} />
        <Route path="/drill" element={<Private><Drill /></Private>} />
        <Route path="/skills" element={<Private><Skills /></Private>} />
        <Route path="/history" element={<Private><History /></Private>} />
        <Route path="/tutor" element={<Private><Tutor /></Private>} />
        <Route path="/tutor/:sessionId" element={<Private><Tutor /></Private>} />
        <Route path="/grammar" element={<Private><Grammar /></Private>} />
        <Route path="/grammar/point/:id" element={<Private><GrammarPoint /></Private>} />
        <Route path="/grammar/:kc" element={<Private><GrammarCardPage /></Private>} />
        <Route path="/vocab" element={<Private><Vocab /></Private>} />
        <Route path="/vocab/:word" element={<Private><VocabEntryPage /></Private>} />
        <Route path="/words" element={<Private><Words /></Private>} />
        <Route path="/words/review" element={<Private><WordsReview /></Private>} />
        <Route path="/words/:group" element={<Private><WordGroup /></Private>} />
        <Route path="/reading" element={<Private><Reading /></Private>} />
        <Route path="/reading/:id" element={<Private><ReadingPassage /></Private>} />
        <Route path="/talk" element={<Private><Roleplay /></Private>} />
        <Route path="/talk/:sessionId" element={<Private><Roleplay /></Private>} />
        <Route path="/mistakes" element={<Private><Mistakes /></Private>} />
        <Route path="/progress" element={<Private><Progress /></Private>} />
        <Route path="/placement" element={<Private><Placement /></Private>} />
        <Route path="/review" element={<Private><Review /></Private>} />
        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  );
}
