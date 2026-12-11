import type { ReactNode } from "react";
import type { SkillCard as Skill } from "../api/types";
import { SkillMeter } from "./SkillMeter";
import { Pill } from "./Pill";

// Thẻ kỹ năng: tên dễ hiểu, mô tả, ví dụ sai → đúng, nấc nắm vững.
export function SkillCard({ skill, errors, children }: { skill: Skill; errors?: number; children?: ReactNode }) {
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
      <SkillMeter level={skill.level} label={skill.level_label} />
      {children}
    </div>
  );
}
