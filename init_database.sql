-- ============================================================================
-- HỆ THỐNG HỖ TRỢ HỌC TIẾNG ANH CÁ NHÂN HÓA (DEBERTA-V3 + KNOWLP)
-- Cơ sở dữ liệu thống nhất (MySQL 8.0+)
-- ============================================================================

CREATE DATABASE IF NOT EXISTS ai_english_tutor
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ai_english_tutor;

SET FOREIGN_KEY_CHECKS = 0;
DROP TABLE IF EXISTS writing_submissions;
DROP TABLE IF EXISTS writing_prompts;
DROP TABLE IF EXISTS learning_path_items;
DROP TABLE IF EXISTS learning_paths;
DROP TABLE IF EXISTS test_attempts;
DROP TABLE IF EXISTS placement_questions;
DROP TABLE IF EXISTS lesson_graph_edges;
DROP TABLE IF EXISTS lessons;
DROP TABLE IF EXISTS categories;
DROP TABLE IF EXISTS users;
SET FOREIGN_KEY_CHECKS = 1;

-- ----------------------------------------------------------------------------
-- 1. BẢNG NGƯỜI DÙNG (USERS)
-- ----------------------------------------------------------------------------
CREATE TABLE users (
    user_id INT AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    role ENUM('ADMIN', 'LEARNER') NOT NULL DEFAULT 'LEARNER',
    target_goal ENUM('ACADEMIC', 'WORKPLACE', 'TRAVEL', 'DAILY_LIFE') DEFAULT 'ACADEMIC',
    current_level ENUM('BEGINNER', 'INTERMEDIATE', 'UPPER_INTERMEDIATE') DEFAULT 'BEGINNER',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 2. BẢNG DANH MỤC KỸ NĂNG & CHỦ ĐỀ (CATEGORIES)
-- ----------------------------------------------------------------------------
CREATE TABLE categories (
    category_id INT AUTO_INCREMENT PRIMARY KEY,
    skill_type ENUM('VOCABULARY', 'READING', 'WRITING', 'SPEAKING') NOT NULL,
    topic_name VARCHAR(100) NOT NULL,
    description TEXT,
    UNIQUE KEY uq_skill_topic (skill_type, topic_name)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 3. BẢNG KHO BÀI HỌC DO ADMIN QUẢN TRỊ (LESSONS - ĐỈNH V CỦA ĐỒ THỊ KNOWLP)
-- ----------------------------------------------------------------------------
CREATE TABLE lessons (
    lesson_id INT AUTO_INCREMENT PRIMARY KEY,
    category_id INT NOT NULL,
    title VARCHAR(200) NOT NULL,
    difficulty_level TINYINT NOT NULL COMMENT '1: Cơ bản, 2: Trung cấp, 3: Nâng cao',
    mapped_criterion ENUM('COHESION', 'SYNTAX', 'VOCABULARY', 'PHRASEOLOGY', 'GRAMMAR', 'CONVENTIONS', 'GENERAL') DEFAULT 'GENERAL',
    content LONGTEXT NOT NULL,
    estimated_minutes INT DEFAULT 15,
    created_by INT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_lesson_category FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE,
    CONSTRAINT fk_lesson_admin FOREIGN KEY (created_by) REFERENCES users(user_id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 4. BẢNG CẠNH ĐỒ THỊ TRI THỨC KÉP (KNOWLP: G_p TIÊN QUYẾT & G_s TƯƠNG ĐỒNG)
-- ----------------------------------------------------------------------------
CREATE TABLE lesson_graph_edges (
    edge_id INT AUTO_INCREMENT PRIMARY KEY,
    from_lesson_id INT NOT NULL,
    to_lesson_id INT NOT NULL,
    edge_type ENUM('PREREQUISITE', 'SIMILARITY') NOT NULL COMMENT 'PREREQUISITE = G_p (DAG), SIMILARITY = G_s',
    weight DECIMAL(3,2) DEFAULT 1.00,
    CONSTRAINT fk_edge_from FOREIGN KEY (from_lesson_id) REFERENCES lessons(lesson_id) ON DELETE CASCADE,
    CONSTRAINT fk_edge_to FOREIGN KEY (to_lesson_id) REFERENCES lessons(lesson_id) ON DELETE CASCADE,
    UNIQUE KEY uq_edge (from_lesson_id, to_lesson_id, edge_type)
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 5. BẢNG NGÂN HÀNG CÂU HỎI TEST ĐẦU VÀO (PLACEMENT_QUESTIONS)
-- ----------------------------------------------------------------------------
CREATE TABLE placement_questions (
    question_id INT AUTO_INCREMENT PRIMARY KEY,
    skill_type ENUM('VOCABULARY', 'READING', 'WRITING', 'SPEAKING') NOT NULL,
    mapped_criterion ENUM('COHESION', 'SYNTAX', 'VOCABULARY', 'PHRASEOLOGY', 'GRAMMAR', 'CONVENTIONS', 'GENERAL') DEFAULT 'GENERAL',
    question_text TEXT NOT NULL,
    option_a VARCHAR(255) NOT NULL,
    option_b VARCHAR(255) NOT NULL,
    option_c VARCHAR(255) NOT NULL,
    option_d VARCHAR(255) NOT NULL,
    correct_option CHAR(1) NOT NULL
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 6. BẢNG LƯU KẾT QUẢ KIỂM TRA ĐẦU VÀO CỦA NGƯỜI HỌC (TEST_ATTEMPTS)
-- ----------------------------------------------------------------------------
CREATE TABLE test_attempts (
    attempt_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    vocab_score DECIMAL(4,2) DEFAULT 0.00,
    reading_score DECIMAL(4,2) DEFAULT 0.00,
    writing_score DECIMAL(4,2) DEFAULT 0.00,
    speaking_score DECIMAL(4,2) DEFAULT 0.00,
    total_score DECIMAL(4,2) DEFAULT 0.00,
    taken_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_attempt_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 7. BẢNG LỘ TRÌNH HỌC CÁ NHÂN HÓA DO KNOWLP SINH RA (LEARNING_PATHS)
-- ----------------------------------------------------------------------------
CREATE TABLE learning_paths (
    path_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    trigger_source ENUM('PLACEMENT_TEST', 'ESSAY_FEEDBACK', 'MANUAL_GOAL') NOT NULL,
    target_goal VARCHAR(50) NOT NULL,
    status ENUM('ACTIVE', 'COMPLETED', 'ARCHIVED') DEFAULT 'ACTIVE',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_path_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 8. BẢNG CHI TIẾT CÁC BƯỚC TRONG LỘ TRÌNH (LEARNING_PATH_ITEMS)
-- ----------------------------------------------------------------------------
CREATE TABLE learning_path_items (
    item_id INT AUTO_INCREMENT PRIMARY KEY,
    path_id INT NOT NULL,
    lesson_id INT NOT NULL,
    step_order INT NOT NULL,
    reason_tag VARCHAR(150) COMMENT 'Ví dụ: Bổ trợ tiêu chí Grammar < 3.0 từ DeBERTa',
    is_completed BOOLEAN DEFAULT FALSE,
    completed_at TIMESTAMP NULL,
    CONSTRAINT fk_item_path FOREIGN KEY (path_id) REFERENCES learning_paths(path_id) ON DELETE CASCADE,
    CONSTRAINT fk_item_lesson FOREIGN KEY (lesson_id) REFERENCES lessons(lesson_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 9. BẢNG ĐỀ BÀI LUYỆN VIẾT LUẬN (WRITING_PROMPTS)
-- ----------------------------------------------------------------------------
CREATE TABLE writing_prompts (
    prompt_id INT AUTO_INCREMENT PRIMARY KEY,
    category_id INT NOT NULL,
    title VARCHAR(200) NOT NULL,
    prompt_text TEXT NOT NULL,
    min_words INT DEFAULT 150,
    max_words INT DEFAULT 400,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_prompt_category FOREIGN KEY (category_id) REFERENCES categories(category_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ----------------------------------------------------------------------------
-- 10. BẢNG BÀI NỘP & KẾT QUẢ CHẤM 6 TIÊU CHÍ DEBERTA (WRITING_SUBMISSIONS)
--     (Gộp chung bài nộp & kết quả đánh giá theo đúng góp ý của giảng viên)
-- ----------------------------------------------------------------------------
CREATE TABLE writing_submissions (
    submission_id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    prompt_id INT NOT NULL,
    essay_text LONGTEXT NOT NULL,
    word_count INT NOT NULL,
    cohesion_score DECIMAL(3,2) NOT NULL,
    syntax_score DECIMAL(3,2) NOT NULL,
    vocabulary_score DECIMAL(3,2) NOT NULL,
    phraseology_score DECIMAL(3,2) NOT NULL,
    grammar_score DECIMAL(3,2) NOT NULL,
    conventions_score DECIMAL(3,2) NOT NULL,
    overall_score DECIMAL(3,2) NOT NULL,
    weak_criteria VARCHAR(255) COMMENT 'Danh sách tiêu chí < 3.0 kích hoạt KnowLP',
    feedback_json JSON COMMENT 'Nhận xét chi tiết từng tiêu chí trả về cho UI',
    submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_sub_user FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE,
    CONSTRAINT fk_sub_prompt FOREIGN KEY (prompt_id) REFERENCES writing_prompts(prompt_id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ============================================================================
-- DỮ LIỆU MẪU (SEED DATA) PHỤC VỤ DEMO & KIỂM THỬ HỆ THỐNG
-- ============================================================================

INSERT INTO users (username, password_hash, full_name, email, role, target_goal, current_level) VALUES
('admin', '$2b$12$demo_hash_admin', 'Quản trị viên Hệ thống', 'admin@aitutor.edu.vn', 'ADMIN', 'ACADEMIC', 'UPPER_INTERMEDIATE'),
('hoa_sv', '$2b$12$demo_hash_hoa', 'Hồng Phước Hòa', 'hoa.student@hcmute.edu.vn', 'LEARNER', 'ACADEMIC', 'INTERMEDIATE'),
('thanh_sv', '$2b$12$demo_hash_thanh', 'Nguyễn Văn Thành', 'thanh.student@hcmute.edu.vn', 'LEARNER', 'TRAVEL', 'BEGINNER');

-- Danh mục kỹ năng & chủ đề (4 kỹ năng x 4 chủ đề = 16 danh mục)
INSERT INTO categories (skill_type, topic_name, description) VALUES
('VOCABULARY', 'Academic English', 'Từ vựng học thuật phục vụ viết luận và đọc tài liệu'),
('VOCABULARY', 'Workplace & Office', 'Từ vựng giao tiếp công sở, email và họp nhóm'),
('VOCABULARY', 'Travel & Tourism', 'Từ vựng du lịch, sân bay, khách sạn và hỏi đường'),
('VOCABULARY', 'Daily Communication', 'Từ vựng giao tiếp đời sống hằng ngày'),
('READING', 'Academic English', 'Đọc hiểu đoạn văn học thuật và phân tích lập luận'),
('READING', 'Workplace & Office', 'Đọc hiểu báo cáo, thông báo nội bộ và hợp đồng cơ bản'),
('READING', 'Travel & Tourism', 'Đọc hiểu biển báo, lịch trình và cẩm nang du lịch'),
('READING', 'Daily Communication', 'Đọc hiểu tin tức ngắn và hội thoại thực tế'),
('WRITING', 'Academic English', 'Kỹ năng viết luận nghị luận (Opinion & Discussion Essays)'),
('WRITING', 'Workplace & Office', 'Kỹ năng viết email chuyên nghiệp và báo cáo ngắn'),
('WRITING', 'Travel & Tourism', 'Viết nhật ký hành trình và đánh giá trải nghiệm'),
('WRITING', 'Daily Communication', 'Viết đoạn văn mô tả thói quen và quan điểm cá nhân'),
('SPEAKING', 'Academic English', 'Thuyết trình ngắn và trả lời câu hỏi học thuật'),
('SPEAKING', 'Workplace & Office', 'Phỏng vấn xin việc và trao đổi công việc'),
('SPEAKING', 'Travel & Tourism', 'Hội thoại thực tế khi đi du lịch nước ngoài'),
('SPEAKING', 'Daily Communication', 'Giao tiếp phản xạ chủ đề quen thuộc');

-- Kho bài học mẫu (24 bài học phủ đủ 4 kỹ năng & ánh xạ 6 tiêu chí DeBERTa)
INSERT INTO lessons (category_id, title, difficulty_level, mapped_criterion, content, estimated_minutes, created_by) VALUES
-- Vocabulary (1-6)
(1, 'Từ vựng Học thuật Cốt lõi: Diễn đạt Quan điểm & Lập luận', 1, 'VOCABULARY', 'Nội dung bài học về các động từ và tính từ học thuật thay thế từ thông dụng (argue, demonstrate, significant, crucial)...', 15, 1),
(1, 'Collocations Học thuật Nâng cao trong Viết luận', 2, 'PHRASEOLOGY', 'Cách kết hợp cụm từ tự nhiên: play a pivotal role, pose a threat to, exert an influence on...', 20, 1),
(2, 'Từ vựng Công sở: Email & Báo cáo Tiến độ', 1, 'VOCABULARY', 'Hệ thống từ vựng giao tiếp công việc: deadline, agenda, collaborate, follow up, confirm...', 15, 1),
(2, 'Cụm động từ (Phrasal Verbs) Thông dụng Nơi làm việc', 2, 'PHRASEOLOGY', 'Các cụm động từ chuẩn xác: carry out, bring up, put off, look into...', 20, 1),
(3, 'Từ vựng Du lịch: Thủ tục Sân bay & Đặt phòng Khách sạn', 1, 'VOCABULARY', 'Từ vựng thiết yếu: boarding pass, itinerary, reservation, check-in, customs...', 15, 1),
(4, 'Từ vựng Đời sống: Diễn đạt Thói quen & Sở thích', 1, 'VOCABULARY', 'Từ vựng mô tả hoạt động hằng ngày và cảm xúc cá nhân...', 15, 1),
-- Writing & Grammar/Syntax/Cohesion/Conventions (7-14)
(9, 'Nền tảng Ngữ pháp: Hòa hợp Chủ - Vị & Chia thì Chuẩn xác', 1, 'GRAMMAR', 'Quy tắc chia động từ trong câu phức và cách dùng thì Hiện tại đơn, Hiện tại hoàn thành trong bài luận...', 20, 1),
(9, 'Xây dựng Cấu trúc Câu Ghép và Câu Phức (Compound & Complex Sentences)', 2, 'SYNTAX', 'Sử dụng mệnh đề quan hệ, mệnh đề trạng ngữ (although, whereas, despite) để đa dạng hóa cú pháp...', 25, 1),
(9, 'Từ nối và Phương tiện Liên kết Đoạn văn (Cohesive Devices)', 2, 'COHESION', 'Phân loại từ nối theo chức năng: Bổ sung (Furthermore), Tương phản (Nevertheless), Kết quả (Consequently)...', 20, 1),
(9, 'Quy chuẩn Dấu câu, Viết hoa và Chính tả Học thuật', 1, 'CONVENTIONS', 'Cách dùng dấu phẩy trước liên từ, dấu chấm phẩy và tránh lỗi run-on sentences...', 15, 1),
(9, 'Cấu trúc Bài luận 4 Đoạn Chuẩn (Introduction - Body - Conclusion)', 2, 'COHESION', 'Hướng dẫn viết Thesis Statement, Topic Sentence và phát triển luận điểm có ví dụ minh họa...', 25, 1),
(10, 'Cấu trúc Viết Email Trang trọng & Bán trang trọng', 1, 'CONVENTIONS', 'Quy tắc mở đầu, trình bày yêu cầu và kết thư chuyên nghiệp...', 15, 1),
(11, 'Viết Đoạn văn Mô tả Trải nghiệm Du lịch Sinh động', 1, 'VOCABULARY', 'Cách dùng tính từ miêu tả không gian, ẩm thực và văn hóa địa phương...', 15, 1),
(12, 'Luyện viết Đoạn văn Ngắn về Thói quen Hằng ngày', 1, 'GRAMMAR', 'Thực hành viết đoạn văn 120-150 từ kiểm soát chặt chẽ thì động từ và giới từ...', 15, 1),
-- Reading (15-19)
(5, 'Kỹ năng Skimming & Scanning Đoạn văn Học thuật', 1, 'GENERAL', 'Phương pháp xác định ý chính của đoạn và tìm từ khóa nhanh trong bài đọc...', 20, 1),
(5, 'Phân tích Lập luận & Suy luận Ngữ nghĩa trong Bài đọc', 2, 'COHESION', 'Nhận diện quan hệ nhân quả và thái độ tác giả trong văn bản...', 25, 1),
(6, 'Đọc hiểu Thông báo & Email Công việc', 1, 'GENERAL', 'Thực hành đọc nhanh yêu cầu công việc và xác định hành động cần thực hiện...', 15, 1),
(7, 'Đọc hiểu Lịch trình Tour & Hướng dẫn Điểm đến', 1, 'GENERAL', 'Đọc hiểu thông tin thời gian, địa điểm và quy định tại khu du lịch...', 15, 1),
(8, 'Đọc hiểu Tin tức Ngắn Chủ đề Đời sống', 1, 'GENERAL', 'Luyện đọc hiểu các bản tin 200-300 từ...', 15, 1),
-- Speaking (20-24)
(13, 'Cấu trúc Trả lời Câu hỏi Nêu Quan điểm (Opinion Speaking)', 2, 'COHESION', 'Áp dụng công thức AREA (Answer - Reason - Example - Alternative) khi nói...', 20, 1),
(14, 'Giới thiệu Bản thân & Kinh nghiệm trong Phỏng vấn', 1, 'PHRASEOLOGY', 'Mẫu câu tự nhiên giới thiệu điểm mạnh và mục tiêu nghề nghiệp...', 15, 1),
(15, 'Hội thoại Hỏi đường & Gọi món tại Nhà hàng', 1, 'PHRASEOLOGY', 'Các mẫu câu giao tiếp lịch sự và phản xạ nhanh khi đi du lịch...', 15, 1),
(15, 'Xử lý Tình huống Phát sinh tại Sân bay & Khách sạn', 2, 'SYNTAX', 'Cách đặt câu hỏi và trình bày vấn đề thất lạc hành lý, đổi phòng...', 20, 1),
(16, 'Luyện Phản xạ Giao tiếp Chủ đề Hằng ngày', 1, 'GENERAL', 'Thực hành hội thoại ngắn về học tập, công việc và sở thích...', 15, 1);

-- Cạnh đồ thị tri thức KnowLP (G_p: Tiên quyết, G_s: Tương đồng)
INSERT INTO lesson_graph_edges (from_lesson_id, to_lesson_id, edge_type, weight) VALUES
(1, 2, 'PREREQUISITE', 1.00),
(7, 8, 'PREREQUISITE', 1.00),
(8, 9, 'PREREQUISITE', 0.90),
(9, 11, 'PREREQUISITE', 1.00),
(10, 11, 'PREREQUISITE', 0.85),
(15, 16, 'PREREQUISITE', 1.00),
(5, 22, 'PREREQUISITE', 0.90),
(22, 23, 'PREREQUISITE', 1.00),
(3, 4, 'PREREQUISITE', 0.95),
-- Cạnh tương đồng G_s phục vụ Học phân biệt (Discrimination Learning)
(1, 3, 'SIMILARITY', 0.75),
(2, 4, 'SIMILARITY', 0.80),
(7, 14, 'SIMILARITY', 0.85),
(10, 12, 'SIMILARITY', 0.75);

-- Đề luyện viết luận mẫu (Writing Prompts)
INSERT INTO writing_prompts (category_id, title, prompt_text, min_words, max_words) VALUES
(9, 'School Uniforms in High Schools', 'Some people believe that students should be required to wear school uniforms, while others think students should be allowed to choose their own clothes. Discuss both views and give your own opinion.', 150, 400),
(9, 'Online Learning vs. Traditional Classroom', 'With the rapid growth of technology, online learning has become increasingly popular. Do the advantages of online education outweigh its disadvantages?', 150, 400),
(10, 'Remote Work Productivity', 'Many companies now allow employees to work from home several days a week. How does remote work affect team collaboration and personal productivity?', 150, 350),
(11, 'Sustainable Tourism', 'International tourism brings economic benefits to local communities, but it can also harm the environment. What measures can be taken to promote sustainable travel?', 150, 350);

-- Câu hỏi kiểm tra đầu vào mẫu (Placement Questions)
INSERT INTO placement_questions (skill_type, mapped_criterion, question_text, option_a, option_b, option_c, option_d, correct_option) VALUES
('VOCABULARY', 'VOCABULARY', 'Regular exercise plays a _____ role in maintaining both physical and mental health.', 'pivotal', 'trivial', 'fragile', 'vague', 'A'),
('VOCABULARY', 'PHRASEOLOGY', 'The committee decided to _____ an investigation into the sudden drop in product quality.', 'carry out', 'put off', 'give up', 'turn down', 'A'),
('WRITING', 'GRAMMAR', 'Neither the manager nor the employees _____ aware of the schedule change until this morning.', 'was', 'were', 'is', 'has been', 'B'),
('WRITING', 'COHESION', 'The initial prototype failed the stress test; _____, the engineering team redesigned the frame.', 'nevertheless', 'consequently', 'meanwhile', 'otherwise', 'B'),
('READING', 'GENERAL', 'Based on the passage: "While solar energy reduces carbon emissions, high initial installation costs remain a barrier." What is the main challenge mentioned?', 'Lack of sunlight', 'High upfront setup expenses', 'Short battery lifespan', 'Government restrictions', 'B'),
('SPEAKING', 'PHRASEOLOGY', 'Which response is most natural when politely asking for directions at a train station?', 'Tell me where platform 4 is.', 'Excuse me, could you tell me how to get to platform 4?', 'I want platform 4 now.', 'Where is going platform 4?', 'B');

-- Kết quả test & Lộ trình mẫu cho user hoa_sv
INSERT INTO test_attempts (user_id, vocab_score, reading_score, writing_score, speaking_score, total_score) VALUES
(2, 3.80, 4.00, 2.75, 3.50, 3.51);

INSERT INTO learning_paths (user_id, trigger_source, target_goal, status) VALUES
(2, 'PLACEMENT_TEST', 'ACADEMIC', 'ACTIVE');

INSERT INTO learning_path_items (path_id, lesson_id, step_order, reason_tag, is_completed) VALUES
(1, 7, 1, 'Nền tảng tiên quyết (Gp) cải thiện Writing', TRUE),
(1, 8, 2, 'Nâng cao cấu trúc câu phức (Syntax)', FALSE),
(1, 9, 3, 'Cải thiện tính liên kết đoạn văn (Cohesion)', FALSE),
(1, 11, 4, 'Hoàn thiện cấu trúc bài luận học thuật', FALSE);
