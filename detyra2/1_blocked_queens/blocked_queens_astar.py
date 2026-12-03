"""
Blocked N-Queens solved with A*.

N queens on an N x N board where some squares are blocked; no two queens may
attack each other.

We fill the board row by row: a state is the list of queen columns placed so far,
each step adds a queen in the next row, every step costs 1, and the goal is N queens.

Heuristics:
    h1  queens still to place (N - k)                           admissible
    h2  unusable squares in the empty rows                      not admissible
    h3  h1, or infinity if an empty row has no free square      admissible
    h4  (ours) h3, or infinity if the remaining queens can't    admissible
        even be placed as rooks; ties broken with h2

Run:
    python blocked_queens_astar.py
    python blocked_queens_astar.py --n 16 --block 0.25 --seed 3
    python blocked_queens_astar.py --file instance.lp
"""

import argparse
import heapq
import itertools
import random
import re
import time

INF = float("inf")


# ----------------------------------------------------------------------------
# Instances
# ----------------------------------------------------------------------------

def parse_asp(text):
    """Read num(i). and block(i,j). facts (1-based) from the ASP format."""
    n = len(re.findall(r"num\(\s*\d+\s*\)", text))
    blocked = {(int(i) - 1, int(j) - 1)
               for i, j in re.findall(r"block\(\s*(\d+)\s*,\s*(\d+)\s*\)", text)}
    return n, blocked


def any_solution(n, rng):
    """A random solution of the normal N-queens problem."""
    cols = []

    def dfs(row, used_c, used_d1, used_d2):
        if row == n:
            return True
        order = list(range(n))
        rng.shuffle(order)
        for c in order:
            if c in used_c or row - c in used_d1 or row + c in used_d2:
                continue
            cols.append(c)
            if dfs(row + 1, used_c | {c}, used_d1 | {row - c}, used_d2 | {row + c}):
                return True
            cols.pop()
        return False

    dfs(0, frozenset(), frozenset(), frozenset())
    return cols


def generate(n, density, seed, solvable=True):
    """Random board with density*N*N blocked squares.
    With solvable=True we hide a solution first and never block its squares."""
    rng = random.Random(seed)
    keep = set()
    if solvable:
        keep = {(r, c) for r, c in enumerate(any_solution(n, rng))}
    cells = [(r, c) for r in range(n) for c in range(n) if (r, c) not in keep]
    rng.shuffle(cells)
    return set(cells[: int(density * n * n)])


EXAMPLE = """num(1). num(2). num(3). num(4).
block(1,1). block(2,2). block(4,3)."""


def builtin_instances():
    """The example from the assignment plus some generated boards."""
    out = [("example 4x4 (ASP)",) + parse_asp(EXAMPLE)]
    for n, dens, seed in [(8, 0.20, 1), (12, 0.25, 2), (16, 0.25, 3),
                          (20, 0.30, 4), (24, 0.30, 5)]:
        out.append((f"N={n}, {int(dens * 100)}% blocked", n, generate(n, dens, seed)))
    # last column fully blocked, so there is no solution
    out.append(("N=10, unsolvable", 10, {(r, 9) for r in range(10)} | generate(10, 0.1, 6)))
    return out


# ----------------------------------------------------------------------------
# Board helpers
# ----------------------------------------------------------------------------

class Board:
    def __init__(self, n, blocked):
        self.n = n
        self.blocked = set(blocked)

    def free_cells(self, state):
        """Usable columns for each empty row."""
        n, k = self.n, len(state)
        used_c = set(state)
        d1 = {r - c for r, c in enumerate(state)}
        d2 = {r + c for r, c in enumerate(state)}
        return [[c for c in range(n)
                 if (r, c) not in self.blocked and c not in used_c
                 and r - c not in d1 and r + c not in d2]
                for r in range(k, n)]

    def show(self, state):
        rows = []
        for r in range(self.n):
            line = []
            for c in range(self.n):
                if r < len(state) and state[r] == c:
                    line.append("Q")
                elif (r, c) in self.blocked:
                    line.append("#")
                else:
                    line.append(".")
            rows.append(" ".join(line))
        return "\n".join(rows)

    def valid(self, state):
        if len(state) != self.n:
            return False
        for r, c in enumerate(state):
            if (r, c) in self.blocked:
                return False
        for (r1, c1), (r2, c2) in itertools.combinations(enumerate(state), 2):
            if c1 == c2 or abs(r1 - r2) == abs(c1 - c2):
                return False
        return True


def has_rook_matching(free):
    """Can every empty row get its own column if we ignore diagonals?
    Bipartite matching (Kuhn's algorithm)."""
    match_col = {}

    def augment(r, seen):
        for c in free[r]:
            if c in seen:
                continue
            seen.add(c)
            if c not in match_col or augment(match_col[c], seen):
                match_col[c] = r
                return True
        return False

    # rows with fewer options first, so it fails faster
    for r in sorted(range(len(free)), key=lambda i: len(free[i])):
        if not augment(r, set()):
            return False
    return True


# ----------------------------------------------------------------------------
# Heuristics: each returns (h, tie_break), smaller is better
# ----------------------------------------------------------------------------

def h1_remaining(board, state, free):
    return board.n - len(state), 0


def h2_blocked_squares(board, state, free):
    return sum(board.n - len(f) for f in free), 0


def h3_forward_check(board, state, free):
    if any(len(f) == 0 for f in free):
        return INF, 0
    return board.n - len(state), 0


def h4_rook_relaxation(board, state, free):
    if any(len(f) == 0 for f in free) or not has_rook_matching(free):
        return INF, 0
    return board.n - len(state), sum(board.n - len(f) for f in free)


HEURISTICS = {
    "h1": ("remaining queens N-k", h1_remaining, True),
    "h2": ("unusable squares in empty rows", h2_blocked_squares, False),
    "h3": ("forward checking (inf on empty row)", h3_forward_check, True),
    "h4": ("rook relaxation + h2 tie-break (proposed)", h4_rook_relaxation, True),
}


# ----------------------------------------------------------------------------
# A*
# ----------------------------------------------------------------------------

def astar(board, heuristic, max_expansions=50_000, on_expand=None):
    """Expand the node with the smallest f = g + h.
    Ties go to the smaller tie_break, then to the older node."""
    counter = itertools.count()
    start = ()
    free = board.free_cells(start)
    h, tb = heuristic(board, start, free)
    stats = {"expanded": 0, "generated": 1, "pruned": 0, "max_frontier": 1}
    if h == INF:
        stats["pruned"] += 1
        return None, stats
    frontier = [(h, tb, next(counter), start, free)]

    while frontier:
        f, _, _, state, free = heapq.heappop(frontier)
        g = len(state)
        if g == board.n:
            return state, stats
        stats["expanded"] += 1
        if on_expand:                           # for the GUI animation
            on_expand(state, f)
        if stats["expanded"] > max_expansions:
            stats["cutoff"] = True
            return None, stats
        for c in free[0]:                       # free[0] is the next row
            child = state + (c,)
            child_free = board.free_cells(child)
            h, tb = heuristic(board, child, child_free)
            stats["generated"] += 1
            if h == INF:
                stats["pruned"] += 1
                continue
            heapq.heappush(frontier, (g + 1 + h, tb, next(counter), child, child_free))
        stats["max_frontier"] = max(stats["max_frontier"], len(frontier))
    return None, stats


def run_instance(name, n, blocked, which, limit, show=True):
    board = Board(n, blocked)
    print(f"\n=== {name}  (N={n}, blocked={len(blocked)}) ===")
    print(f"{'heuristic':<44}{'expanded':>10}{'generated':>11}{'pruned':>9}"
          f"{'frontier':>10}{'time s':>9}  result")
    results = {}
    solution = None
    for key in which:
        label, fn, adm = HEURISTICS[key]
        t0 = time.perf_counter()
        sol, st = astar(board, fn, limit)
        dt = time.perf_counter() - t0
        if sol is not None:
            assert board.valid(sol)
            res = "solved"
            solution = solution or sol
        elif st.get("cutoff"):
            res = f"stopped (> {limit} expansions)"
        else:
            res = "no solution"
        tag = f"{key} {label}" + ("" if adm else " *")
        print(f"{tag:<44}{st['expanded']:>10}{st['generated']:>11}{st['pruned']:>9}"
              f"{st['max_frontier']:>10}{dt:>9.3f}  {res}")
        results[key] = (st, dt, res)
    if show and solution is not None:
        print("\n" + board.show(solution))
        print("ASP: " + " ".join(f"queen({r + 1},{c + 1})." for r, c in enumerate(solution)))
    return results


def main():
    ap = argparse.ArgumentParser(description="Blocked N-Queens with A*")
    ap.add_argument("--file", help="instance in ASP format (num/block facts)")
    ap.add_argument("--n", type=int, help="generate a random N x N instance")
    ap.add_argument("--block", type=float, default=0.25, help="blocked fraction")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--h", default="h1,h2,h3,h4", help="heuristics to run")
    ap.add_argument("--limit", type=int, default=50_000, help="max expansions")
    a = ap.parse_args()
    which = a.h.split(",")

    if a.file:
        with open(a.file) as fh:
            n, blocked = parse_asp(fh.read())
        run_instance(a.file, n, blocked, which, a.limit)
    elif a.n:
        run_instance(f"random N={a.n}", a.n, generate(a.n, a.block, a.seed), which, a.limit)
    else:
        for name, n, blocked in builtin_instances():
            run_instance(name, n, blocked, which, a.limit, show=(n <= 12))
    print("\n* = not admissible")


if __name__ == "__main__":
    main()
