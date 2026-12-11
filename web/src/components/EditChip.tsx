import type { Edit } from "../api/types";

// Một chỉnh sửa: ~~gốc~~ → **sửa** + tên kỹ năng. Thêm từ / bỏ từ ghi bằng lời.
export function EditChip({ edit }: { edit: Edit }) {
  return (
    <span className="edit-chip">
      {edit.orig && edit.correction ? (<><del>{edit.orig}</del><span aria-hidden>→</span><ins>{edit.correction}</ins></>)
        : edit.correction ? (<><span className="muted">thêm</span><ins>{edit.correction}</ins></>)
        : (<><span className="muted">bỏ</span><del>{edit.orig}</del></>)}
      <span className="k">{edit.label}</span>
    </span>
  );
}
