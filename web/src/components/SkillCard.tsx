import type { ReactNode } from "react";
import { Link } from "react-router";
import type { SkillCard as Skill } from "../api/types";
import { SkillMeter } from "./SkillMeter";
import { Pill } from "./Pill";
import { PracticeButton } from "./PracticeButton";

// Thẻ kỹ năng: tên dễ hiểu, mô tả, ví dụ sai → đúng, nấc nắm vững; practice: nút luyện thêm 5 bài.
export function SkillCard({ skill, errors, children, practice, grammarCard }:
  { skill: Skill; errors?: number; children?: ReactNode; practice?: boolean; grammarCard?: boolean }) {
  return (
    <div className="skill-card">
      <div className="spread">
        <h4>{skill.label}</h4>
        {errors !== undefined && errors > 0 && <Pill tone="red">{errors} lỗi trong bài</Pill>}
      </div>
      <p className="muted small">{skill.description}</p>
      <div className="example" aria-label="Ví dụ">
        <span className="w">{skill.example_wrong}</span>
        <span className="r">{skill.example_right}</span>
      </div>
      <SkillMeter level={skill.level} label={skill.level_label} need={skill.need_correct} />
      {children}
      {(practice || grammarCard) && (
        <div className="row">
          {practice && <PracticeButton kc={skill.code} />}
          {grammarCard && <Link className="btn quiet sm" to={`/grammar/${skill.code}`}>Thẻ ngữ pháp</Link>}
        </div>
      )}
    </div>
  );
}
