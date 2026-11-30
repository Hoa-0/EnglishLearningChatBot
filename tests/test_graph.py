from src.config import load_criteria, load_kcs
from src.kc.graph import SkillGraph


def test_graph_is_valid():
    assert SkillGraph().validate() == []


def test_fourteen_kcs_cover_all_criteria():
    kcs = load_kcs()                                     # MR3: 12 + K13, K14
    assert len(kcs) == 14
    assert len({k["code"] for k in kcs}) == 14
    assert {k["criterion"] for k in kcs} == set(load_criteria())


def test_counts_and_queries():
    g = SkillGraph()
    assert g.prereq.number_of_edges() == 9
    assert g.sim.number_of_edges() == 6
    assert g.prereqs("K10") == ["K3", "K4", "K9"]
    assert g.similar("K4") == ["K13", "K3"]
    assert g.prereqs("K14") == ["K7"]
    assert g.chain_length("K2") == 0
    assert g.chain_length("K12") == 4   # K2 -> K9 -> K10 -> K11 -> K12


def test_detects_cycle_and_cefr_order():
    kcs = [
        {"code": "A", "cefr": "A1"},
        {"code": "B", "cefr": "B1"},
    ]
    cyc = SkillGraph(kcs, {"prerequisite": [["A", "B"], ["B", "A"]], "similar": []})
    assert any("chu trình" in e for e in cyc.validate())
    bad = SkillGraph(kcs, {"prerequisite": [["B", "A"]], "similar": []})
    assert any("CEFR" in e for e in bad.validate())
