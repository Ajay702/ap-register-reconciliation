"""Min-cost assignment (Hungarian algorithm, O(n^3), stdlib only) with an 'unmatched' option.

`assign(rows, cols, cost, unmatched_row, unmatched_col)` solves a sparse bipartite
matching where every row and column may also stay unmatched at a fixed price. A pair is
chosen only when it is cheaper than leaving both sides open, and ties between
near-identical candidates are settled globally instead of first-come-first-served.
"""
from __future__ import annotations

from typing import Callable, Hashable, Sequence

BIG = 1e9


def hungarian(a: list[list[float]]) -> list[int]:
    """Square or wide matrix (n <= m). Returns col index for each row (e-maxx formulation)."""
    n = len(a)
    if n == 0:
        return []
    m = len(a[0])
    assert n <= m, "hungarian() needs rows <= cols"
    u = [0.0] * (n + 1)
    v = [0.0] * (m + 1)
    p = [0] * (m + 1)
    way = [0] * (m + 1)
    for i in range(1, n + 1):
        p[0] = i
        j0 = 0
        minv = [float("inf")] * (m + 1)
        used = [False] * (m + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta = float("inf")
            j1 = 0
            row = a[i0 - 1]
            ui0 = u[i0]
            for j in range(1, m + 1):
                if not used[j]:
                    cur = row[j - 1] - ui0 - v[j]
                    if cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            for j in range(m + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break
    ans = [-1] * n
    for j in range(1, m + 1):
        if p[j]:
            ans[p[j] - 1] = j - 1
    return ans


def assign(rows: Sequence[Hashable], cols: Sequence[Hashable],
           cost: Callable[[Hashable, Hashable], float | None],
           unmatched_row: float, unmatched_col: float) -> list[tuple[Hashable, Hashable, float]]:
    """Optimal sparse matching. cost() returns None for infeasible pairs."""
    n, m = len(rows), len(cols)
    if n == 0 or m == 0:
        return []
    size = n + m
    mat = [[BIG] * size for _ in range(size)]
    feasible = False
    for i, r in enumerate(rows):
        for j, c in enumerate(cols):
            x = cost(r, c)
            if x is not None:
                mat[i][j] = x
                feasible = True
        mat[i][m + i] = unmatched_row  # row i stays open
    for j in range(m):
        mat[n + j][j] = unmatched_col  # column j stays open
        for k in range(n):
            mat[n + j][m + k] = 0.0  # dummy-dummy
    if not feasible:
        return []
    sol = hungarian(mat)
    out = []
    for i in range(n):
        j = sol[i]
        if j < m and mat[i][j] < BIG:
            out.append((rows[i], cols[j], mat[i][j]))
    return out


class UnionFind:
    def __init__(self):
        self.p: dict = {}

    def find(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def components(edges: list[tuple[Hashable, Hashable]]) -> list[tuple[list, list]]:
    """Split a bipartite candidate graph into connected components (rows, cols)."""
    uf = UnionFind()
    for r, c in edges:
        uf.union(("r", r), ("c", c))
    groups: dict = {}
    for r, c in edges:
        g = groups.setdefault(uf.find(("r", r)), (set(), set()))
        g[0].add(r)
        g[1].add(c)
    return [(sorted(g[0], key=str), sorted(g[1], key=str)) for g in groups.values()]
