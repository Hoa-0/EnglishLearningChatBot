"""Thân request (Pydantic). Phản hồi trả dict JSON, cấu trúc mô tả ở từng endpoint và web/src/api/types.ts."""
from typing import Literal

from pydantic import BaseModel


class EssayIn(BaseModel):
    text: str
    prompt: str


class ExerciseRef(BaseModel):
    exercise_id: int


class SubmitIn(BaseModel):
    exercise_id: int
    answer: int | str | list[str] | list[int]     # order: câu theo thứ tự hoặc chỉ số phương án


class DecisionItem(BaseModel):
    index: int
    decision: Literal["accept", "ignore"] | None


class DrillIn(BaseModel):
    kc: str


class ExplainIn(BaseModel):
    index: int


class DecisionsIn(BaseModel):
    decisions: list[DecisionItem]
    source: Literal["single", "bulk"] = "single"


class TutorIn(BaseModel):
    question: str
    focus_index: int | None = None


class ChatIn(BaseModel):
    context: str                      # "exercise" | "essay"
    step: int | None = None
    essay_id: int | None = None
    question: str
    intent: str | None = None
    focus_index: int | None = None    # số lỗi người học vừa bấm "Hỏi thêm trợ lý" (1-based, như trên màn hình)


class RoleplayStartIn(BaseModel):
    situation: str


class RoleplayTurnIn(BaseModel):
    text: str
