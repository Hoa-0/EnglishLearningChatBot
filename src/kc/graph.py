"""Đồ thị kép của các KC (14 sau MR3): tiên quyết (có hướng) và tương đồng (vô hướng)."""
from functools import lru_cache

import networkx as nx

from src.config import CEFR_ORDER, load_edges, load_kcs


class SkillGraph:
    def __init__(self, kcs: list[dict] | None = None, edges: dict | None = None):
        kcs = kcs if kcs is not None else load_kcs()
        edges = edges if edges is not None else load_edges()
        self.kcs = {k["code"]: k for k in kcs}

        self.prereq = nx.DiGraph()
        self.prereq.add_nodes_from(self.kcs)
        self.prereq.add_edges_from(tuple(e) for e in edges.get("prerequisite", []))

        self.sim = nx.Graph()
        self.sim.add_nodes_from(self.kcs)
        self.sim.add_edges_from(tuple(e) for e in edges.get("similar", []))

        self.chain_length = lru_cache(maxsize=None)(self._chain_length)

    # --- truy vấn -------------------------------------------------------
    def prereqs(self, k: str) -> list[str]:
        return sorted(self.prereq.predecessors(k))

    def similar(self, k: str) -> list[str]:
        return sorted(self.sim.neighbors(k))

    def _chain_length(self, k: str) -> int:
        """Độ dài chuỗi tiên quyết dài nhất kết thúc tại k (k không có tiên quyết -> 0)."""
        preds = list(self.prereq.predecessors(k))
        return 0 if not preds else 1 + max(self.chain_length(p) for p in preds)

    # --- kiểm tra -------------------------------------------------------
    def validate(self) -> list[str]:
        """Trả về danh sách lỗi; rỗng nghĩa là đồ thị hợp lệ."""
        errors = []
        unknown = (set(self.prereq.nodes) | set(self.sim.nodes)) - set(self.kcs)
        if unknown:
            errors.append(f"KC không có trong kc.yaml: {sorted(unknown)}")
        if not nx.is_directed_acyclic_graph(self.prereq):
            errors.append(f"Đồ thị tiên quyết có chu trình: {list(nx.simple_cycles(self.prereq))}")
        for src, dst in self.prereq.edges:
            if src in self.kcs and dst in self.kcs:
                a = CEFR_ORDER.index(self.kcs[src]["cefr"])
                b = CEFR_ORDER.index(self.kcs[dst]["cefr"])
                if a > b:
                    errors.append(f"Cạnh {src}->{dst}: CEFR nguồn {self.kcs[src]['cefr']} cao hơn đích {self.kcs[dst]['cefr']}")
        for a, b in self.sim.edges:
            if self.prereq.has_edge(a, b) or self.prereq.has_edge(b, a):
                errors.append(f"Cặp {a}-{b} vừa là tiên quyết vừa là tương đồng")
        return errors
