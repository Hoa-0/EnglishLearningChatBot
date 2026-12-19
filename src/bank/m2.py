"""Đọc file M2 (BEA-2019) và tạo câu chỉ còn đúng một lỗi của một KC.

Định dạng M2:
    S <câu đã tách token>
    A <start> <end>|||<loại lỗi>|||<chuỗi sửa>|||REQUIRED|||-NONE-|||<mã người gán>
Các câu cách nhau một dòng trống. Loại lỗi ERRANT có dạng <thao tác>:<nhãn>,
thao tác là M (thiếu), R (thay), U (thừa); riêng `noop` và `UNK` không có thao tác.
"""
import re
from dataclasses import dataclass, field
from typing import Iterable

ANNOTATOR = 0          # chỉ lấy người gán số 0
NOOP = "noop"
UNK = "UNK"


@dataclass(frozen=True)
class Edit:
    start: int
    end: int
    etype: str          # ví dụ "R:VERB:TENSE"
    correction: str     # chuỗi token cách nhau bởi dấu cách; "" nghĩa là xóa


@dataclass
class Sentence:
    index: int                      # số thứ tự câu trong file, bắt đầu từ 0
    tokens: list[str]
    edits: list[Edit] = field(default_factory=list)


@dataclass(frozen=True)
class Variant:
    """Một câu chỉ còn đúng một lỗi (wrong) và câu đã sửa hết (correct)."""
    sentence_index: int
    kc: str
    label: str          # nhãn ERRANT không có thao tác, ví dụ "VERB:TENSE"
    op: str             # M / R / U
    etype: str          # loại lỗi gốc, ví dụ "R:VERB:TENSE"
    wrong: str
    correct: str
    relabel: str | None = None      # lý do gán KC khác với bảng ERRANT, ví dụ "connective"


@dataclass(frozen=True)
class ConnectiveRule:
    """Luật gán lại lỗi từ nối sang KC từ nối, lấy từ kc.yaml."""
    kc: str                             # KC đích (K11)
    words: frozenset[str]               # danh sách từ nối, chữ thường
    labels: frozenset[str]              # nhãn ERRANT được phép gán lại
    group_of: dict[str, int] = field(default_factory=dict)   # từ -> số nhóm đồng nghĩa
    meaning_of: dict[str, frozenset[str]] = field(default_factory=dict)  # từ -> các nhóm nghĩa

    def same_group(self, a: str, b: str) -> bool:
        ga, gb = self.group_of.get(_phrase(a)), self.group_of.get(_phrase(b))
        return ga is not None and ga == gb

    def meanings_of(self, w: str) -> frozenset[str]:
        return self.meaning_of.get(_phrase(w), frozenset())


# --- đọc file ------------------------------------------------------------
def parse_m2(lines: Iterable[str]) -> list[Sentence]:
    sents: list[Sentence] = []
    cur: Sentence | None = None
    for raw in lines:
        line = raw.rstrip("\r\n")
        if line.startswith("S "):
            cur = Sentence(index=len(sents), tokens=line[2:].split())
            sents.append(cur)
        elif line.startswith("A ") and cur is not None:
            edit = _parse_edit(line[2:])
            if edit is not None:
                cur.edits.append(edit)
    return sents


def read_m2(path) -> list[Sentence]:
    with open(path, encoding="utf-8") as f:
        return parse_m2(f)


def _parse_edit(body: str) -> Edit | None:
    span, etype, correction, _req, _comment, annotator = body.split("|||")
    if int(annotator) != ANNOTATOR or etype == NOOP:
        return None
    start, end = (int(x) for x in span.split())
    return Edit(start, end, etype, "" if correction == "-NONE-" else correction)


# --- loại lỗi và KC ------------------------------------------------------
def split_type(etype: str) -> tuple[str | None, str]:
    """"R:VERB:TENSE" -> ("R", "VERB:TENSE"); "UNK" -> (None, "UNK")."""
    head, _, rest = etype.partition(":")
    if head in ("M", "R", "U") and rest:
        return head, rest
    return None, etype


def build_errant_map(kcs: list[dict]) -> dict[str, str]:
    """Nhãn ERRANT -> mã KC, lấy từ trường `errant` của kc.yaml."""
    mapping: dict[str, str] = {}
    for k in kcs:
        for label in k.get("errant", []):
            if label in mapping:
                raise ValueError(f"Nhãn {label} gán cho cả {mapping[label]} và {k['code']}")
            mapping[label] = k["code"]
    return mapping


def build_connective_rule(kcs: list[dict]) -> ConnectiveRule | None:
    """Lấy từ KC có trường `connectives` trong kc.yaml (K11). ERRANT gán nhãn theo từ loại,
    nên lỗi từ nối rơi vào ADV (however), PREP (despite, because), OTHER (moreover -> in addition)."""
    found = [k for k in kcs if k.get("connectives")]
    if not found:
        return None
    if len(found) > 1:
        raise ValueError(f"Nhiều KC khai báo connectives: {[k['code'] for k in found]}")
    k = found[0]
    words = frozenset(_phrase(w) for w in k["connectives"])
    group_of: dict[str, int] = {}
    for i, group in enumerate(k.get("connective_synonyms", [])):
        for w in map(_phrase, group):
            if w not in words:
                raise ValueError(f"Từ đồng nghĩa '{w}' không có trong connectives của {k['code']}")
            if w in group_of:
                raise ValueError(f"Từ '{w}' nằm trong hai nhóm đồng nghĩa")
            group_of[w] = i
    meaning_of: dict[str, set[str]] = {}
    meanings = k.get("connective_meanings")
    if meanings:                     # nhóm nghĩa (rộng hơn nhóm đồng nghĩa): dùng chọn phương án nhiễu
        for name, ws in meanings.items():
            for w in map(_phrase, ws):
                if w not in words:
                    raise ValueError(f"Từ '{w}' trong nhóm nghĩa {name} không có trong connectives")
                meaning_of.setdefault(w, set()).add(name)
        missing = sorted(words - set(meaning_of))
        if missing:
            raise ValueError(f"Từ nối chưa có nhóm nghĩa: {missing}")
    return ConnectiveRule(k["code"], words, frozenset(k.get("connective_from", [])), group_of,
                          {w: frozenset(m) for w, m in meaning_of.items()})


def _phrase(text: str) -> str:
    return " ".join(text.lower().replace(",", " ").split())


def _is_connective_edit(edit: Edit, tokens: list[str], words: frozenset[str]) -> bool:
    """Hai phía đều là từ nối; lỗi thiếu/thừa thì phía còn lại là từ nối."""
    src, dst = _phrase(" ".join(tokens[edit.start:edit.end])), _phrase(edit.correction)
    if src == dst:
        return False
    if src and dst:
        return src in words and dst in words
    return (src or dst) in words


# --- áp chỉnh sửa --------------------------------------------------------
def apply_edits(tokens: list[str], edits: Iterable[Edit]) -> list[str]:
    """Áp các chỉnh sửa (không chồng lấn) từ phải sang trái để vị trí không bị lệch.
    Nhiều chỉnh sửa chèn cùng một vị trí giữ nguyên thứ tự trong file."""
    out = list(tokens)
    ordered = sorted(enumerate(edits), key=lambda p: (p[1].start, p[1].end, p[0]), reverse=True)
    for _, e in ordered:
        out[e.start:e.end] = e.correction.split()
    return out


_NO_SPACE_BEFORE = re.compile(r" ([.,!?;:%)\]}]|n't|'s|'re|'ve|'ll|'d|'m)(?=[\s\"]|$)", re.IGNORECASE)
_NO_SPACE_AFTER = re.compile(r"([(\[{$]) ")
# Mảnh của từ viết thiếu dấu nháy bị tách khi tách token: "dont" -> "do nt", "its" -> "it s",
# "Im" -> "I m". Ghép lại như người học viết, chỉ khi đứng ngay sau chữ cái ("5 m" giữ nguyên).
_FRAGMENT = re.compile(r"(?<=[A-Za-z]) (nt|s|m)(?=[\s.,!?;:\"]|$)", re.IGNORECASE)
# M2 tách "high-rise" thành "high - rise"; văn bản gốc viết liền nhiều gấp ~4 lần viết cách,
# nên ghép lại khi hai bên là chữ cái (số như "10 - 12" giữ nguyên)
_HYPHEN = re.compile(r"(?<=[A-Za-z]) - (?=[A-Za-z])")
_OPEN_Q, _CLOSE_Q = "\x01", "\x02"      # dấu tạm để ghép ngoặc kép mở / đóng


def detokenize(tokens: list[str]) -> str:
    # Ngoặc kép xen kẽ mở / đóng: mở thì dính từ sau, đóng thì dính từ trước
    marked, is_open = [], False
    for t in tokens:
        if t == '"':
            is_open = not is_open
            marked.append('"' + _OPEN_Q if is_open else _CLOSE_Q + '"')
        else:
            marked.append(t)
    text = " ".join(marked).replace(_OPEN_Q + " ", "").replace(" " + _CLOSE_Q, "")
    text = text.replace(_OPEN_Q, "").replace(_CLOSE_Q, "")

    prev = None
    while prev != text:                 # lặp vì regex không tự chồng khớp ("know it 's ." )
        prev = text
        text = _NO_SPACE_BEFORE.sub(r"\1", text)
    text = _FRAGMENT.sub(r"\1", text)
    return _HYPHEN.sub("-", _NO_SPACE_AFTER.sub(r"\1", text))


# --- gán KC cho một chỉnh sửa ------------------------------------------------
def _part_to(edit: Edit, tokens: list[str], errant_map: dict[str, str],
             kc: str | None) -> tuple[str | None, str | None]:
    """ERRANT gắn PART cho "to" đứng trước động từ, nên lỗi to-V và giới từ đi kèm (capable to → of)
    rơi vào KC cụm động từ. Nếu kc.yaml khai báo `PART:to_inf` / `PART:to_prep` thì gán lại:
    phía sửa là một giới từ khác "to" → giới từ đi kèm; còn lại → to-V. Tiểu từ thật (up, out…) giữ nguyên."""
    src = " ".join(tokens[edit.start:edit.end]).lower()
    dst = edit.correction.lower()
    if "to" not in (src, dst):
        return kc, None
    if src == "to" and dst and dst != "to" and " " not in dst:
        target, reason = errant_map.get("PART:to_prep"), "dependent_preposition"
    else:
        target, reason = errant_map.get("PART:to_inf"), "to_infinitive"
    return (target, reason) if target else (kc, None)
def kc_of_edit(edit: Edit, tokens: list[str], errant_map: dict[str, str],
               connective_rule: ConnectiveRule | None = None) -> tuple[str, str | None] | None:
    """(KC, lý do gán lại) cho một chỉnh sửa ERRANT, hoặc None nếu không thuộc KC nào / là đổi từ đồng nghĩa.
    Dùng chung cho kho bài tập (ngày 3) và chẩn đoán theo KC (MR1) để hai nơi gán KC giống hệt nhau."""
    op, label = split_type(edit.etype)
    if op is None:
        return None
    kc, relabel = errant_map.get(label), None
    if label == "PART":
        kc, relabel = _part_to(edit, tokens, errant_map, kc)
    rule = connective_rule
    if rule is not None and label in rule.labels and _is_connective_edit(edit, tokens, rule.words):
        src = " ".join(tokens[edit.start:edit.end])
        if op == "R" and rule.same_group(src, edit.correction):
            return None                     # đổi từ đồng nghĩa: câu "sai" không sai
        if kc != rule.kc:
            kc, relabel = rule.kc, "connective"
    return None if kc is None else (kc, relabel)


# --- sinh câu một lỗi ----------------------------------------------------
def single_error_variants(sent: Sentence, errant_map: dict[str, str],
                          connective_rule: ConnectiveRule | None = None) -> list[Variant]:
    """Với mỗi chỉnh sửa thuộc một KC: áp mọi chỉnh sửa khác -> câu còn đúng lỗi đó.
    Câu có UNK bị bỏ vì người gán không đưa ra bản sửa, nên không biết câu đúng.
    Nếu có `connective_rule`, lỗi từ nối mang nhãn trong tập cho phép được gán sang KC từ nối."""
    if any(split_type(e.etype)[1] == UNK for e in sent.edits):
        return []
    correct = detokenize(apply_edits(sent.tokens, sent.edits))
    variants = []
    for i, target in enumerate(sent.edits):
        hit = kc_of_edit(target, sent.tokens, errant_map, connective_rule)
        if hit is None:
            continue
        kc, relabel = hit
        op, label = split_type(target.etype)
        others = sent.edits[:i] + sent.edits[i + 1:]
        wrong = detokenize(apply_edits(sent.tokens, others))
        if wrong == correct:
            continue
        variants.append(Variant(sent.index, kc, label, op, target.etype, wrong, correct, relabel))
    return variants
