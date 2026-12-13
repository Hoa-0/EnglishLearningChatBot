"""Giải tham chiếu "lỗi thứ hai", "câu đó"… bằng luật, trên các đối tượng đánh số trên màn hình."""
import pytest

from src.chat.refs import ChatObject, edit_objects, resolve
from src.config import load_kcs

OBJS = [ChatObject(n=i, kind="edit", kc="K4", label=f"lỗi {i}", ctx={}) for i in (1, 2, 3)]


@pytest.mark.parametrize("q", ["lỗi thứ hai sai gì", "lỗi số 2", "lỗi thứ 2 là sao", "LOI THU HAI",
                               "cái lỗi thứ hai ấy", "loi so 2 sai gi vay", "Lỗi 2 sai ở đâu?"])
def test_ordinal_words_and_digits(q):
    r = resolve(q, OBJS, None)
    assert r.mentioned and r.target is not None and r.target.n == 2 and not r.out_of_range


def test_first_last_next():
    assert resolve("Vì sao lỗi đầu tiên phải sửa?", OBJS, None).target.n == 1
    assert resolve("lỗi thứ nhất", OBJS, None).target.n == 1
    assert resolve("Lỗi cuối cùng sai gì?", OBJS, None).target.n == 3
    assert resolve("Còn lỗi tiếp theo thì sao?", OBJS, 1).target.n == 2
    r = resolve("lỗi tiếp theo", OBJS, 3)
    assert r.out_of_range and r.requested == 4 and r.target is None


@pytest.mark.parametrize("q", ["câu đó sai gì", "giải thích lỗi đó", "nó nghĩa là gì", "Tại sao lỗi này lại dùng were?",
                               "chỗ ấy sửa sao"])
def test_deixis_uses_focus(q):
    r = resolve(q, OBJS, 2)
    assert r.mentioned and r.target.n == 2
    r = resolve(q, OBJS, None)
    assert r.mentioned and r.target is None and not r.out_of_range


def test_out_of_range():
    r = resolve("Lỗi thứ 15 là gì?", OBJS, None)
    assert r.out_of_range and r.requested == 15 and r.target is None
    r = resolve("lỗi thứ hai", [], None)
    assert r.out_of_range and r.requested == 2


def test_no_reference():
    r = resolve("khi nào dùng the", OBJS, 2)
    assert not r.mentioned and r.target is None


def test_sau_not_six():
    assert resolve("lỗi sau thì sao", OBJS, 1).target.n == 2
    assert resolve("lỗi thứ sáu", OBJS, None).requested == 6
    assert resolve("lỗi thứ năm", OBJS, None).requested == 5


def test_exercise_object_deixis():
    ex = [ChatObject(n=None, kind="exercise", kc="K5", label="bài", ctx={"kc": "K5"})]
    r = resolve("câu này sai chỗ nào", ex, 0)
    assert r.target is ex[0]


def test_edit_objects_numbering():
    text = "She go to school. He like it."
    edits = [{"orig": "go", "correction": "goes", "kc": "K4", "char_start": 4, "char_end": 6, "type": "R:VERB:SVA"},
             {"orig": "like", "correction": "likes", "kc": "K4", "char_start": 21, "char_end": 25,
              "type": "R:VERB:SVA"},
             {"orig": "", "correction": ",", "kc": None, "char_start": 16, "char_end": 16, "type": "M:PUNCT"}]
    objs = edit_objects(text, edits, {k["code"]: k for k in load_kcs()})
    assert [o.n for o in objs] == [1, 2, 3] and objs[1].kc == "K4"
    assert objs[0].ctx["orig"] == "go" and objs[0].ctx["correction"] == "goes"
    assert objs[0].ctx["sentence"] == "She go to school."


@pytest.mark.parametrize("q", ["cho 3 ví dụ về thì hiện tại hoàn thành", "Cho hai bài luyện về mạo từ",
                               "cho minh 2 vi du"])
def test_cho_number_is_not_a_reference(q):
    assert not resolve(q, OBJS, None).mentioned


def test_cho_accented_still_reference():
    assert resolve("chỗ 2 sai gì", OBJS, None).target.n == 2


@pytest.mark.parametrize("q,n", [("lỗi thứ mười hai", 12), ("lỗi mười một sai gì", 11), ("lỗi thứ mười lăm", 15),
                                 ("lỗi số mười bốn", 14), ("lỗi thứ mười tư", 14), ("lỗi mười chín", 19),
                                 ("lỗi thứ mười", 10), ("lỗi thứ hai mươi", 20), ("lỗi thứ hai mươi mốt", 21),
                                 ("lỗi thứ hai mươi lăm là gì", 25), ("lỗi hai sai gì", 2)])
def test_compound_vietnamese_numbers(q, n):
    assert resolve(q, OBJS, None).requested == n
