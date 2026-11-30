import importlib.util
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "fetch_bissonnette", Path(__file__).resolve().parents[1] / "scripts" / "fetch_bissonnette.py")
fb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(fb)


def test_lessons_with_dots_get_distinct_files(tmp_path):
    a = fb.local_name("02%3A_Book_2/2.01%3A_Two-word_Verbs/2.1.01%3A_Lesson_1", tmp_path)
    b = fb.local_name("02%3A_Book_2/2.01%3A_Two-word_Verbs/2.1.02%3A_Lesson_2", tmp_path)
    assert a != b
    assert a.name == "2.1.01__Lesson_1.html"
    assert a.parent == tmp_path / "02__Book_2" / "2.01__Two-word_Verbs"


def test_page_and_its_children_do_not_collide(tmp_path):
    page = fb.local_name("02%3A_Book_2", tmp_path)
    child = fb.local_name("02%3A_Book_2/2.11%3A_Answer_Key", tmp_path)
    assert page == tmp_path / "02__Book_2.html"
    assert child.parent == tmp_path / "02__Book_2"
