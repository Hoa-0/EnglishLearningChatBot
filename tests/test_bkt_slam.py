"""Ước lượng tham số BKT từ dữ liệu làm bài thật SLAM 2018 (en_es): đọc file, map từ → KC,
chuỗi đúng/sai theo người học, dự đoán BKT tiến và AUC."""
import random

import pytest

from src.bkt import slam

SAMPLE = """# prompt:Yo soy un niño.
# user:AAA  countries:CO  days:0.003  client:web  session:lesson  format:reverse_translate  time:9
x0101  I     PRON  Case=Nom|Number=Sing|Person=1|PronType=Prs|fPOS=PRON++PRP              nsubj  4  0
x0102  am    VERB  Mood=Ind|Number=Sing|Person=1|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBP   cop    4  1
x0103  a     DET   Definite=Ind|PronType=Art|fPOS=DET++DT                                 det    4  1
x0104  boys  NOUN  Number=Plur|fPOS=NOUN++NNS                                             ROOT   0  0

# user:BBB  countries:MX  days:1.5  client:ios  session:practice  format:listen  time:null
y0101  She    PRON  Number=Sing|fPOS=PROPN++NNP                                           nsubj  2  0
y0102  walked VERB  Mood=Ind|Tense=Past|VerbForm=Fin|fPOS=VERB++VBD                       ROOT   0  0
y0103  to     ADP   fPOS=ADP++IN                                                          case   5  1
y0104  the    DET   Definite=Def|PronType=Art|fPOS=DET++DT                                det    5  0
y0105  park   NOUN  Number=Sing|fPOS=NOUN++NN                                             obl    2  0

# user:AAA  countries:CO  days:0.001  client:web  session:lesson  format:reverse_tap  time:5
z0101  is    VERB  Mood=Ind|Number=Sing|Person=3|Tense=Pres|VerbForm=Fin|fPOS=VERB++VBZ   cop    2  0
z0102  this  DET   Number=Sing|PronType=Dem|fPOS=DET++DT                                  det    3  0
"""


def test_parse_tokens_with_user_days_format(tmp_path):
    p = tmp_path / "s.train"
    p.write_text(SAMPLE, encoding="utf-8")
    rows = list(slam.parse(p))
    assert len(rows) == 11
    assert rows[1] == {"user": "AAA", "days": 0.003, "format": "reverse_translate", "token": "am", "pos": "VERB",
                       "fpos": "VBP", "label": 1}
    assert rows[5]["user"] == "BBB" and rows[5]["fpos"] == "VBD" and rows[5]["days"] == 1.5


@pytest.mark.parametrize("token,pos,fpos,kc", [
    ("a", "DET", "DT", "K5"), ("The", "DET", "DT", "K5"), ("this", "DET", "DT", None),
    ("to", "ADP", "IN", "K8"), ("is", "VERB", "VBZ", "K4"), ("am", "VERB", "VBP", "K4"),
    ("walked", "VERB", "VBD", "K3"), ("eaten", "VERB", "VBN", "K3"), ("boys", "NOUN", "NNS", "K13"),
    ("boy", "NOUN", "NN", None), ("I", "PRON", "PRP", None)])
def test_kc_of(token, pos, fpos, kc):
    assert slam.kc_of(token, pos, fpos) == kc


def test_sequences_order_by_days_and_correct_is_inverse_label(tmp_path):
    p = tmp_path / "s.train"
    p.write_text(SAMPLE, encoding="utf-8")
    df = slam.sequences(slam.parse(p))
    a = df[df.user_id == "AAA"]
    assert list(a.skill_name) == ["K4", "K4", "K5", "K13"]            # bài days 0.001 trước bài days 0.003
    assert list(a.correct) == [1, 0, 0, 1]
    assert list(a.order_id) == sorted(a.order_id)
    assert set(df.columns) == {"user_id", "skill_name", "correct", "order_id"}


def test_forward_predicts_before_update():
    params = {"prior": 0.5, "learn": 0.0, "guess": 0.2, "slip": 0.1}
    preds = slam.forward([1, 1, 0], params)
    assert preds[0] == pytest.approx(0.5 * 0.9 + 0.5 * 0.2)
    assert preds[1] > preds[0] and preds[2] > preds[1]                # hai lần đúng làm tăng ước lượng


def test_auc():
    assert slam.auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == pytest.approx(1.0)
    assert slam.auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]) == pytest.approx(0.5)
    assert slam.auc([1, 0], [0.2, 0.8]) == pytest.approx(0.0)
    assert slam.auc([1, 1], [0.2, 0.8]) is None


def test_split_users_is_deterministic_and_disjoint():
    users = [f"u{i}" for i in range(100)]
    tr, te = slam.split_users(users, 0.2, seed=1)
    assert len(te) == 20 and not set(tr) & set(te) and slam.split_users(users, 0.2, seed=1) == (tr, te)


def _simulate(params, n_users, length, seed):
    rng = random.Random(seed)
    seqs = []
    for _ in range(n_users):
        known, seq = rng.random() < params["prior"], []
        for _ in range(rng.randint(length // 2, length)):
            p = (1 - params["slip"]) if known else params["guess"]
            seq.append(int(rng.random() < p))
            known = known or rng.random() < params["learn"]
        seqs.append(seq)
    return seqs


def test_fit_recovers_known_parameters():
    true = {"prior": 0.3, "learn": 0.1, "guess": 0.2, "slip": 0.1}
    got = slam.fit_kc(_simulate(true, 400, 40, seed=3), seed=0, starts=1)
    for k, v in true.items():
        assert got[k] == pytest.approx(v, abs=0.05), (k, got)


def test_fit_handles_long_sequences_without_underflow():
    true = {"prior": 0.5, "learn": 0.05, "guess": 0.25, "slip": 0.08}
    got = slam.fit_kc(_simulate(true, 30, 3000, seed=4), seed=0, starts=1)
    assert all(0 < got[k] < 1 for k in true) and got["slip"] == pytest.approx(0.08, abs=0.03)


def test_log_likelihood_prefers_true_parameters():
    true = {"prior": 0.3, "learn": 0.1, "guess": 0.2, "slip": 0.1}
    seqs = _simulate(true, 200, 30, seed=5)
    wrong = {"prior": 0.9, "learn": 0.4, "guess": 0.45, "slip": 0.4}
    assert slam.log_likelihood(seqs, true) > slam.log_likelihood(seqs, wrong)
