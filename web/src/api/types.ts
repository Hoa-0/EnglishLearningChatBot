// Kiểu dữ liệu khớp phản hồi của FastAPI (server/routers/*). Giữ cùng tên trường.
export type Phase = "no_essay" | "practice" | "reviewing" | "checkpoint_due" | "ready";
// need_correct: KC viết có mastery đủ Vững nhưng còn thiếu chừng này câu đúng không gợi ý
export type Level = { label: string; level: number; need_correct?: number };

export interface SkillCard {
  code: string; label: string; description: string; example_wrong: string; example_right: string;
  criterion: string; level: number | null; level_label: string | null; need_correct?: number;
}

export interface UiConfig {
  score_bands: number[]; score_labels: string[]; mastery_bands: number[]; mastery_labels: string[];
  essay_min_words: number; essay_max_words: number; essay_hard_max_words: number; error_margin: number;
}

export interface Meta {
  app: { policy: string; path_length: number; hint_weight: number };
  criteria: { code: string; label: string }[];
  kcs: SkillCard[];
  ui: UiConfig;
  serve: { configured: boolean; url: string | null };
  analysis: { stats_help: Record<string, string>; cefr_test: CefrTest | null; drill_length: number };
}

export interface CefrTest { within_interval: number; n: number; exact?: number; within_one?: number; mean_width?: number;
                            baseline_exact?: number; baseline_within_one?: number }
export interface Cefr { label: string; low: string; high: string }
export interface EssayStats { words: number; sentences: number; avg_sentence_len: number; mattr: number | null }
export interface Analysis {
  stats: EssayStats; levels: Record<string, string>; strengths: string[]; weaknesses: string[];
  errors: null | { per_100_words: number; by_group: { key: string; n: number }[]; top_kcs: { kc: string; n: number; practice_available: boolean }[] };
  cefr: Cefr | null; cefr_test: { within_interval: number; n: number } | null;
}

export interface Me {
  user: string; phase: Phase; essay_count: number; demo: boolean; placement: PlacementState; review_due: number; words_due: number;
  mastery: Record<string, { p: number; level: number; label: string }>;
  stage: { index: number; done_steps: number; k: number; status: "active" | "done" } | null;
}

export interface Prompts { prompts: string[]; suggested: string; instruction: string }

export type Scores = Record<string, number>;
export interface Edit { orig: string; correction: string; kc: string; label: string; criterion: string; type: string }

export type Decision = "accept" | "ignore" | null;
export interface Correction {
  index: number; char_start: number; char_end: number; js_start: number; js_end: number; orig: string; correction: string; kc: string | null;
  type: string; label: string; criterion: string | null; group: string; severity: "error" | "suggestion";
  precision: number | null; decision: Decision; cause: string | null; practice_available: boolean;
  grammar_card: boolean; vocab_word: string | null;
}
export interface Corrections {
  edits: Correction[]; groups: { key: string; label: string }[];
  summary: { errors: number; suggestions: number; decided: number };
}

export interface EssayResult {
  id: number; kind: "diagnostic" | "checkpoint" | "rewrite_legacy"; round: number; prompt: string | null;
  text: string; word_count: number; created_at: string; placement_invite?: boolean;
  scores: Record<string, { value: number; label: string; level: number }>;
  summary: string; goal_criteria: string[];
  goal_kcs: (SkillCard & { errors: number; practice_available: boolean })[];
  sentences: { text: string; edits: Edit[] }[] | null;
  corrections: Corrections | null;
  compare: { previous_essay_id: number | null; before: Scores; after: Scores; e_p: number | null;
             goal_criteria: string[]; stage_index: number } | null;
  serve_error: string | null;
  analysis: Analysis;
  tech: {
    cefr: null | { probs: Record<string, number>; model: string; test: CefrTest | null };
    scores_raw: Scores; threshold: number; error_margin: number;
    diag: null | { adjusted: string[]; counts: Record<string, number>; mastery_deberta: Scores; mastery: Scores;
                   precision: Record<string, number>; n_words: number; seconds: number; alpha: number;
                   min_precision: number; edits_rebuilt: boolean };
  };
}

export interface EssayListItem {
  id: number; round: number; prompt: string | null; word_count: number; created_at: string; scores: Scores;
  kind: EssayResult["kind"];
}

export interface StageStep {
  step: number; correct: boolean; hinted: boolean; kc: string; label: string; type: string;
  before: number; after: number; criterion: string;
}

export interface StageSummary {
  index: number; path_id: string; status: "active" | "done"; k: number; goal_criteria: string[];
  start_essay_id: number | null; goal_skills: SkillCard[]; steps: StageStep[];
  checkpoint: { essay_id: number; before: Scores; after: Scores; e_p: number | null } | null;
}

export interface JourneyResponse { phase: Phase; stages: StageSummary[] }

export interface PlannerTech { kc: string; agent: string; difficulty: number; mastery: number; reason: string; policy: string }

export type ExerciseType = "choose" | "mcq4" | "fill" | "fix" | "order";

export interface Question {
  exercise_id: number; step: number; type: ExerciseType; type_label: string; prompt: string;
  options: string[] | null; skill: SkillCard; hinted: boolean; source_label: string; tech: PlannerTech;
}

export interface Review {
  exercise_id: number; step: number; correct: boolean; type: ExerciseType; type_label: string; prompt: string;
  options: string[] | null; your_answer: string | null; key: string; skill: SkillCard;
  mastery: { before: number; after: number; delta: number; change: "up" | "down" | "same";
             level_before: Level; level_after: Level };
  hinted: boolean; hint_weight: number; bkt_note: string | null; source_label: string;
  suggestions: Suggestion[]; is_last: boolean;
  tech: PlannerTech & { before: number; after: number; hint_weight: number;
                        bkt: { learn: number; slip: number; guess: Record<string, number> } };
}

export interface ReviewCore {
  exercise_id: number; step: number; correct: boolean; type: ExerciseType; type_label: string; prompt: string;
  options: string[] | null; your_answer: string | null; key: string; skill: SkillCard;
  mastery: Review["mastery"]; hinted: boolean; hint_weight: number; bkt_note: string | null; is_last: boolean; source_label: string;
  suggestions?: Suggestion[];
  tech: { kc: string; before: number; after: number; hint_weight: number; bkt: Review["tech"]["bkt"] };
}

export interface DrillQuestion extends Omit<Question, "tech"> { tech: { kc: string; difficulty: number; mastery: number | null } }
export interface DrillReview extends ReviewCore { explain: string; tech: ReviewCore["tech"] & { difficulty: number } }
export interface DrillCurrent {
  mode: "question" | "review" | "done" | "none"; drill_id: string | null; kc: string | null; skill: SkillCard | null;
  point?: string | null; point_name?: string | null;
  question: DrillQuestion | null; review: DrillReview | null; progress: { step: number; k: number };
  summary: null | { kc: string; n: number; correct: number; before: number | null; after: number | null; skill: SkillCard;
                    level_before: Level | null; level_after: Level | null };
}

export interface ChatSource { label: string; url: string | null; kc?: string; word?: string }
export interface ChatMeta {
  intent?: string | null; refs?: { n: number } | null; sources?: ChatSource[]; out_of_range?: boolean;
  drill?: { drill_id: string; kc: string; resumed: boolean };
}
export interface ChatMsg { id: number; role: "user" | "assistant"; kind: "explain" | "hint" | "free"; text: string; source: "llm" | "template" | null; meta?: ChatMeta | null }
export interface Suggestion { label: string; intent: string }

export interface Current {
  mode: "question" | "review" | "stage_done" | "none";
  question: Question | null; review: Review | null; progress: { step: number; k: number }; chat: ChatMsg[];
}

export interface ChatThread { messages: ChatMsg[]; suggestions: Suggestion[]; free_allowed: boolean; mode: "llm" | "template" }

export interface SkillDetail extends SkillCard {
  p: number | null; attempts: number; recent_accuracy: number | null; recent_errors: { orig: string; correction: string }[];
  grammar_card: boolean; practice_available: boolean;
}
export interface SkillsResponse { groups: { criterion: string; label: string; skills: SkillDetail[] }[] }

export interface TechGraph {
  nodes: { code: string; label: string; criterion: string; p: number | null; goal: boolean; current: boolean }[];
  edges: { from: string; to: string; kind: "prereq" | "similar" }[];
}

export interface UserItem { name: string; demo: boolean }

// Kho tri thức (/api/kb)
export interface KbHit { id: string; kind: "grammar" | "vocab"; title: string; snippet: string; label: string | null; kc: string | null; cefr: string | null; url: string }
export interface GrammarSummary { kc: string; title: string; name: string; cefr: string; criterion: string; rule: string }
export interface GrammarPair { wrong: string; right: string; explanation: string | null }
export interface GrammarCard extends GrammarSummary {
  id: string; points: string[]; pairs: GrammarPair[]; cause_vi: string; sources: string[]; source: string; license: string;
  see_also: { kc: string; title: string; available: boolean }[]; practice_available: boolean;
}
export interface VocabEntry {
  word: string; rank: number | null; pos: string[]; cefr: string | null; cefr_by_pos: [string, string][];
  definition_en: string | null; example_en: string | null; meaning_vi: string | null; meaning_vi_label: string | null;
  forms: string[]; source: string; license: string;
}
export interface VocabPage { words: VocabEntry[]; total: number; page: number; size: number }

// Trò chuyện chung với trợ lý (/api/tutor)
export interface TutorSession { id: string; title: string | null; created_at: string; updated_at: string }
export interface TutorThread { session: TutorSession; messages: ChatMsg[]; suggestions: { label: string; intent: null }[]; mode: "llm" | "template" }

// Cá nhân hóa: bài kiểm tra đầu vào và lượt ôn (cùng dạng với luyện thêm), sổ lỗi, tiến bộ.
export type PlacementState = "none" | "skipped" | "done";
export interface QuizQuestion extends Omit<DrillQuestion, "hinted" | "tech"> {
  own: boolean; tech: { kc: string; difficulty: number; mastery: number | null; ladder: number | null };
}
export interface QuizSummary {
  kind: "placement" | "review"; n: number; correct: number;
  changed?: { kc: string; label: string; before: number; after: number }[];
  level?: { low: string; high: string } | null;
  results?: { kc: string; label: string; correct: number; n: number }[];
}
export interface QuizCurrent {
  mode: "question" | "review" | "done" | "none"; quiz_id: string | null;
  question: QuizQuestion | null; review: DrillReview | null; summary: QuizSummary | null;
  progress: { step: number; k: number };
}
export interface ReviewStatus { due: { kc: string; label: string }[]; next_on: string | null }
export interface MistakeItem {
  id: number; kc: string; label: string; error_type: string | null; original: string; correction: string;
  source: "essay" | "exercise" | "conversation"; created_at: string; link: string | null;
}
export interface MistakesResponse { items: MistakeItem[]; counts_7d: Record<string, number>; total: number; practice_kcs: string[] }
export interface ProgressEssay {
  id: number; created_at: string; kind: "first" | "checkpoint"; word_count: number; scores: Scores;
  cefr: Cefr | null; errors_per_100: number | null;
}
export interface ProfileRow { skill: string; level_low: string | null; level_high: string | null; status: "done" | "skipped"; detail: Record<string, unknown> }
export interface ProgressResponse {
  essays: ProgressEssay[]; mastery: Record<string, { p: number; at: string; source: string }[]>;
  profile: Record<string, ProfileRow>; labels: Record<string, string>;
  summary: { attempts: number; days_active: number; mastered: string[]; reviewing: string[] };
  vocab: VocabProgress;
  reading: ReadingProgress;
  talk: TalkProgress;
}
// Thực hành hội thoại đóng vai (/talk, P3 phần B)
export interface RoleplayGoal { id: string; vi: string; phrases: string[] }
export interface RoleplaySituation { id: string; cefr: "A2" | "B1" | "B2"; title_vi: string; learner_goal_vi: string; bot_role: string; role_vi: string; vocab: string[]; goals: RoleplayGoal[] }
export interface TalkLevel { level: string; p: number; label: string; practiced: boolean }
export interface TalkProgress { sessions: number; goals_total: number; goals_done: number; levels: TalkLevel[] }
export interface RoleplayError { kc: string; kc_name: string; orig: string; correction: string; sentence: string; sentence_fixed: string }
export interface RoleplayTurn { id: number; role: "user" | "bot" | "side"; text: string; side: boolean; source: string | null; errors: RoleplayError[] }
export interface RoleplaySummary {
  turns: number; total_errors: number;
  errors: { kc: string; name: string; count: number; examples: { original: string; correction: string }[] }[];
  vocab: { word: string; meaning: string | null; used: boolean }[];
  // mục tiêu giao tiếp: null khi phiên không có lượt tiếng Anh (hoặc phiên cũ, trước khi có chấm mục tiêu)
  goals?: { id: string; vi: string; achieved: boolean; line: number | null; evidence: string | null }[] | null;
  talk_mastery?: { level: string; before: number; after: number } | null;
}
export interface RoleplaySession { id: string; status: "active" | "done"; situation: RoleplaySituation | null; turns: RoleplayTurn[]; summary: RoleplaySummary | null }
export interface RoleplayHome {
  available: boolean; message: string | null; situations: RoleplaySituation[]; mastery: TalkLevel[];
  sessions: { id: string; situation: string; title_vi: string | null; status: "active" | "done"; created_at: string }[];
}
// Học từ vựng (/words): nhóm NGSL theo cấp, thẻ Leitner theo từ, lượt học chọn nghĩa / điền từ
export interface WordMeaning { vi: string | null; vi_label: string | null; en: string }
export interface WordLevel { level: string; groups: number; mastered: number; words: number }
export interface WordGroupRow {
  id: string; label: string; level: string; size: number; mastery: number | null; mastered: boolean;
  level_label: Level | null; new_words: number; cards: number; correct_words: number; need_words: number;
}
export interface WordGroupDetail {
  id: string; label: string; level: string; mastery: number | null; mastered: boolean; level_label: Level | null;
  correct_words: number; need_words: number;
  words: { word: string; pos: string[]; meaning: WordMeaning; box: number | null; has_example: boolean }[];
}
export interface WordCardData { word: string; pos: string[]; meaning: WordMeaning; box: number | null; example: { sentence: string; reading_title: string | null } | null }
export interface GradedMeaning { text: string; lang: "vi" | "en" }
export interface WordQuestionData {
  kind: "meaning" | "fill"; type: "mcq4" | "fill"; word?: string; prompt: string; pos: string[]; options: string[] | null;
  lang?: "vi" | "en"; hint?: { first_letter: string; meaning: GradedMeaning }; reading_title?: string | null; step: number;
}
export interface WordReview {
  step: number; correct: boolean; word: string; kind: "meaning" | "fill"; your_answer: string | null; key: string;
  item: Omit<WordQuestionData, "step">; is_last: boolean;
  mastery: { before: number; after: number; level_before: Level; level_after: Level };
}
export interface WordSessionState {
  mode: "question" | "review" | "done" | "none"; session_id: string | null; group: { id: string; label: string } | null;
  question: WordQuestionData | null; review: WordReview | null; progress: { step: number; k: number } | null;
  summary: null | { group_id: string; n: number; correct: number; before: number | null; after: number | null; mastered: boolean;
                    correct_words: number | null; need_words: number | null;
                    level_before: Level | null; level_after: Level | null };
}
export interface VocabProgress { levels: { level: string; groups: number; mastered: number }[]; boxes: Record<string, number>; cards: number }
// Điểm ngữ pháp (/grammar, /grammar/point/:id) và "Hôm nay nên làm"
export interface GrammarPointRow {
  id: string; kc: string; name_vi: string; exercises: number; reviewed: boolean;
  n: number; correct: number; recent_n: number; recent_correct: number;
}
export interface GrammarPointDetail extends GrammarPointRow {
  rule_vi?: string; examples?: { wrong: string; right: string }[]; kc_label: string; mastery: number | null; level: Level | null;
}
export interface GrammarPointsResponse {
  kcs: { kc: string; label: string; mastery: number | null; level: Level | null; points: GrammarPointRow[] }[];
  other_kcs: string[];
}
export interface TodayItem { kind: string; title: string; detail: string; to: string }
// Đọc hiểu (/reading)
export interface ReadingLevel { level: string; passages: number; read: number }
export interface ReadingItem { id: string; title: string; cefr: string; words: number; n_questions: number; last: { correct: number; n: number } | null }
export interface ReadingQuestion { id: number; kind: string; kind_label: string; question: string; options: string[] }
export interface HardWord { word: string; form: string; cefr: string; meaning: WordMeaning }
export interface ReadingPassageData {
  id: string; title: string; cefr: string; text: string; source: string; license: string; label: string;
  questions: ReadingQuestion[]; hard_words: HardWord[];
}
export interface ReadingResult {
  correct: number; n: number;
  results: { question_id: number; correct: boolean; answer: number; key: number; evidence: string | null; skill: string }[];
  skills: { skill: string; label: string; before: number; after: number; level_after: Level }[];
}
export interface ReadingProgress { read: number; by_level: Record<string, number>; skills: { skill: string; label: string; p: number; level: Level; practiced: boolean }[] }
