"""Script của kho tri thức: đánh giá truy xuất, dịch nghĩa từ vựng, lấy mẫu kiểm tay."""
import csv

from scripts import eval_kb_search, review_vocab_sample, translate_vocab


def test_recall_at_k_any_relevant():
    qs = [{"q": "a", "group": "grammar", "relevant": ["grammar:K1", "grammar:K2"]},
          {"q": "b", "group": "grammar", "relevant": ["grammar:K3"]},
          {"q": "c", "group": "vocab_en_vi", "relevant": ["vocab:go"]}]
    results = {"a": ["vocab:x", "grammar:K2"], "b": ["vocab:x", "vocab:y", "vocab:z", "grammar:K3"],
               "c": ["vocab:go"]}
    r = eval_kb_search.recall_at_k(qs, lambda q: results[q], k=3)
    assert r["n"] == 3 and abs(r["recall"] - 2 / 3) < 1e-9
    assert r["by_group"]["grammar"] == {"n": 2, "recall": 0.5} and r["by_group"]["vocab_en_vi"]["recall"] == 1.0
    assert [m["q"] for m in r["misses"]] == ["b"] and r["misses"][0]["got"] == ["vocab:x", "vocab:y", "vocab:z"]


def test_eval_requires_confirmed(tmp_path):
    assert eval_kb_search.main(["--db", str(tmp_path / "x.db")]) == 2


def test_parse_reply_filters():
    reply = ("go: đi; di chuyển\n- avoid: tránh\nzebra: ngựa vằn\nbook:\n"
             f"house: {'nhà ' * 30}\nkhông phải dòng hợp lệ")
    assert translate_vocab.parse_reply(reply, ["go", "avoid", "book", "house"]) == {"go": "đi; di chuyển",
                                                                                     "avoid": "tránh"}


def test_parse_reply_long_keeps_part_before_semicolon():
    reply = ("noun: danh từ; từ chỉ con người, nơi chốn, vật thể, tính chất, ý tưởng hoặc hành động\n"
             f"tree: {'cây ' * 20}; thực vật\n"
             f"house: nhà; {'chỗ ở ' * 20}")
    assert translate_vocab.parse_reply(reply, ["noun", "tree", "house"]) == {"noun": "danh từ", "house": "nhà"}


def test_build_prompt_lists_all_words():
    batch = [{"word": "go", "pos": ["verb"], "definition_en": "to move"},
             {"word": "book", "pos": [], "definition_en": "thing with pages"}]
    msgs = translate_vocab.build_prompt(batch)
    user = next(m["content"] for m in msgs if m["role"] == "user")
    assert "go (verb): to move" in user and "book: thing with pages" in user


def test_translate_resumes(tmp_path):
    out = tmp_path / "vocab_vi.csv"
    with open(out, "w", encoding="utf-8", newline="") as f:
        csv.writer(f).writerows([["word", "meaning_vi"], ["go", "đi"], ["book", "sách"]])
    sent = []

    def fake_chat(messages, max_new_tokens=320):
        words = [line.split(":")[0].split(" (")[0] for line in messages[-1]["content"].splitlines()
                 if ":" in line and not line.startswith("Dịch")]
        sent.extend(words)
        return "\n".join(f"{w}: nghĩa {w}" for w in words)

    entries = [{"word": w, "pos": [], "definition_en": "d"} for w in ("go", "book", "avoid", "rent", "cheap")]
    n = translate_vocab.translate(entries, out, fake_chat, batch=2)
    assert n == 3 and sorted(sent) == ["avoid", "cheap", "rent"]
    with open(out, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert [r["word"] for r in rows] == ["go", "book", "avoid", "rent", "cheap"]


def test_sample_deterministic():
    words = [f"w{i}" for i in range(500)]
    a = review_vocab_sample.sample(words, 100, 42)
    assert a == review_vocab_sample.sample(words, 100, 42) and len(set(a)) == 100
    assert review_vocab_sample.sample(words[:10], 100, 42) == sorted(words[:10], key=words.index)
