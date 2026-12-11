"""Số liệu thành lời cho giao diện."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.config import load_kcs, load_settings
from src.ui_labels import mastery_change, mastery_level, score_label, skill_card

UI = load_settings()["ui"]


def test_score_label_bands():
    assert score_label(2.99, UI) == {"label": "Cần luyện", "level": 0}
    assert score_label(3.0, UI) == {"label": "Khá", "level": 1}
    assert score_label(3.74, UI)["level"] == 1
    assert score_label(3.75, UI) == {"label": "Tốt", "level": 2}


def test_mastery_level_bands():
    assert mastery_level(0.39, UI)["level"] == 0
    assert mastery_level(0.4, UI) == {"label": "Đang học", "level": 1}
    assert mastery_level(0.625, UI)["level"] == 2
    assert mastery_level(0.75, UI) == {"label": "Vững", "level": 3}


def test_mastery_change_by_band():
    assert mastery_change(0.6, 0.63, UI) == "up"
    assert mastery_change(0.5, 0.55, UI) == "same"
    assert mastery_change(0.63, 0.6, UI) == "down"


def test_skill_card_fields():
    kc = next(k for k in load_kcs() if k["code"] == "K4")
    c = skill_card("K4", kc, 0.7, UI)
    assert c["code"] == "K4" and c["label"] == kc["label_vi"] and c["criterion"] == "grammar"
    assert c["example_wrong"] and c["example_right"] and c["description"]
    assert c["level"] == 2 and c["level_label"] == "Khá"
