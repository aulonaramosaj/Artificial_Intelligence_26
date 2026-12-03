"""
Killer Sudoku solved as a CSP.

Normal Sudoku rules, plus cages: the digits in a cage are all different and add
up to the cage sum.

Model: 81 variables (the cells), domain 1..9, AllDifferent on every row, column,
box and cage, and a sum constraint on every cage.

We compare four solvers:
    BT      plain backtracking
    FC      + forward checking (also checks the cage sums)
    FC+MRV  + pick the cell with the fewest options first
    MAC     + full propagation after every step: singles, hidden singles
            and the cage sums

Puzzle file: 9 lines of cage letters, then 'letter=sum' for every cage.
Given digits are optional, written as r<row>c<col>=<digit>, e.g. r1c2=3.

Run:
    python killer_sudoku_csp.py                 # built-in puzzles, all four levels
    python killer_sudoku_csp.py --mode MAC
    python killer_sudoku_csp.py --file my.txt   # puzzle copied from sudoku.com/killer
    python killer_sudoku_csp.py --generate 5    # new random puzzle with a unique solution
"""

import argparse
import random
import re
import time

DIGITS = frozenset(range(1, 10))
CELLS = range(81)
ROWS = [[r * 9 + c for c in range(9)] for r in range(9)]
COLS = [[r * 9 + c for r in range(9)] for c in range(9)]
BOXES = [[(br + i) * 9 + bc + j for i in range(3) for j in range(3)]
         for br in (0, 3, 6) for bc in (0, 3, 6)]
UNITS = ROWS + COLS + BOXES
PEERS = [set() for _ in CELLS]
for u in UNITS:
    for a in u:
        PEERS[a].update(x for x in u if x != a)


PUZZLES = {
    # --generate 1, cages of up to 4 cells, unique solution
    "easy": """
ABCCDEEFG
AHCIJKFFL
MHNIIKKLL
ONNNIPPQR
OOSSPPTQQ
UUSVWTTQX
YUSVWTZZa
YYbVWccZa
ddbeeecfa
A=5 B=6 C=15 D=5 E=15 F=20 G=2 H=16 I=21 J=2 K=22 L=8 M=2 N=12 O=18 P=22
Q=21 R=5 S=19 T=16 U=14 V=18 W=15 X=6 Y=20 Z=8 a=24 b=10 c=11 d=5 e=17 f=5
""",
    # seed 2, cages of up to 6 cells, unique solution
    "hard": """
AABCCDDEE
AAFCGDHIE
AAFJGKIIL
MNFJOKIPL
QQQJKKRPL
SQTJUUUVW
SXTTTYZVW
SXTTabWWW
XXXaaaacW
A=31 B=3 C=19 D=16 E=14 F=16 G=9 H=7 I=23 J=16 K=24 L=11 M=2 N=3 O=7 P=7
Q=25 R=2 S=12 T=33 U=10 V=16 W=32 X=20 Y=6 Z=1 a=25 b=7 c=8
""",
}


# ----------------------------------------------------------------------------
# Puzzle
# ----------------------------------------------------------------------------

class Killer:
    def __init__(self, cages, givens=None):
        """cages: list of (sum, [cells]); givens: {cell: digit} (optional)."""
        self.cages = [(s, list(cs)) for s, cs in cages]
        self.givens = dict(givens or {})
        self.cage_of = [None] * 81
        for i, (_, cs) in enumerate(self.cages):
            for c in cs:
                if self.cage_of[c] is not None:
                    raise ValueError(f"cell {c} is in two cages")
                self.cage_of[c] = i
        if None in self.cage_of:
            raise ValueError("every cell must be in a cage")
        if sum(s for s, _ in self.cages) != 405:
            raise ValueError(f"cage sums add up to {sum(s for s, _ in self.cages)}, expected 405")
        # neighbours of a cell: same row, column, box or cage
        self.nbrs = [PEERS[c] | {x for x in self.cages[self.cage_of[c]][1] if x != c}
                     for c in CELLS]

    @staticmethod
    def parse(text):
        lines = [l.strip() for l in text.strip().splitlines() if l.strip()]
        grid = "".join(lines[:9])
        if len(grid) != 81:
            raise ValueError("need 9 lines of 9 cage letters")
        sums, givens = {}, {}
        for tok in " ".join(lines[9:]).split():
            k, v = tok.split("=")
            m = re.fullmatch(r"r([1-9])c([1-9])", k)
            if m:                                           # given digit
                givens[(int(m.group(1)) - 1) * 9 + int(m.group(2)) - 1] = int(v)
            else:
                sums[k] = int(v)
        cells = {}
        for i, ch in enumerate(grid):
            cells.setdefault(ch, []).append(i)
        missing = set(cells) - set(sums)
        if missing:
            raise ValueError(f"no sum given for cage(s) {sorted(missing)}")
        return Killer([(sums[k], cs) for k, cs in cells.items()], givens), grid, sums

    def to_text(self):
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
        grid = [""] * 81
        for i, (_, cs) in enumerate(self.cages):
            for c in cs:
                grid[c] = letters[i]
        rows = ["".join(grid[r * 9:(r + 1) * 9]) for r in range(9)]
        sums = " ".join(f"{letters[i]}={s}" for i, (s, _) in enumerate(self.cages))
        given = " ".join(f"r{c // 9 + 1}c{c % 9 + 1}={v}" for c, v in sorted(self.givens.items()))
        return "\n".join(rows) + "\n" + sums + ("\n" + given if given else "")

    def check(self, sol):
        if any(sol[c] != v for c, v in self.givens.items()):
            return False
        for u in UNITS:
            if {sol[c] for c in u} != set(DIGITS):
                return False
        for s, cs in self.cages:
            vals = [sol[c] for c in cs]
            if len(set(vals)) != len(vals) or sum(vals) != s:
                return False
        return True


def show(sol, killer=None):
    out = []
    for r in range(9):
        if r in (3, 6):
            out.append("------+-------+------")
        row = [str(sol[r * 9 + c]) if sol[r * 9 + c] else "." for c in range(9)]
        out.append(" ".join(row[0:3]) + " | " + " ".join(row[3:6]) + " | " + " ".join(row[6:9]))
    return "\n".join(out)


# ----------------------------------------------------------------------------
# Solver
# ----------------------------------------------------------------------------

class Contradiction(Exception):
    pass


class CSPSolver:
    MODES = ("BT", "FC", "FC+MRV", "MAC")

    def __init__(self, killer, mode="MAC", rng=None, max_nodes=2_000_000):
        self.k = killer
        self.mode = mode
        self.rng = rng                     # shuffles values, used by the generator
        self.max_nodes = max_nodes
        self.nodes = 0
        self.backtracks = 0

    # ---- consistency checks -------------------------------------------------

    def consistent(self, assign, cell, v):
        """Can cell take v, looking only at cells that are already filled?"""
        for p in PEERS[cell]:
            if assign[p] == v:
                return False
        s, cs = self.k.cages[self.k.cage_of[cell]]
        vals = [assign[c] for c in cs if assign[c] and c != cell] + [v]
        if len(set(vals)) != len(vals):
            return False
        total, free = sum(vals), len(cs) - len(vals)
        if free == 0:
            return total == s
        # can the empty cells still reach the sum with unused digits?
        unused = sorted(DIGITS - set(vals))
        return sum(unused[:free]) <= s - total <= sum(unused[-free:])

    def cage_supports(self, dom, cage):
        """For each cell of the cage, the digits that appear in at least one
        valid way to fill the cage."""
        s, cs = self.k.cages[cage]
        order = sorted(cs, key=lambda c: len(dom[c]))
        support = {c: set() for c in cs}
        chosen = {}

        def dfs(i, total, used):
            if i == len(order):
                if total == s:
                    for c, v in chosen.items():
                        support[c].add(v)
                    return True
                return False
            left = len(order) - i
            unused = sorted(DIGITS - used)
            need = s - total
            if need < sum(unused[:left]) or need > sum(unused[-left:]):
                return False
            c = order[i]
            found = False
            for v in dom[c]:
                if v in used or v > need:
                    continue
                chosen[c] = v
                if dfs(i + 1, total + v, used | {v}):
                    found = True
                del chosen[c]
            return found

        dfs(0, 0, frozenset())
        return support

    def propagate(self, dom, changed):
        """Keep propagating until nothing changes; Contradiction if a cell runs out."""
        queue = list(changed)
        cage_queue = {self.k.cage_of[c] for c in changed}
        while queue or cage_queue:
            while queue:
                c = queue.pop()
                if len(dom[c]) == 1:                       # naked single
                    v = next(iter(dom[c]))
                    for p in self.k.nbrs[c]:
                        if v in dom[p]:
                            dom[p] = dom[p] - {v}
                            if not dom[p]:
                                raise Contradiction
                            queue.append(p)
                            cage_queue.add(self.k.cage_of[p])
            for unit in UNITS:                             # hidden singles
                for v in DIGITS:
                    places = [c for c in unit if v in dom[c]]
                    if not places:
                        raise Contradiction
                    if len(places) == 1 and len(dom[places[0]]) > 1:
                        dom[places[0]] = frozenset({v})
                        queue.append(places[0])
                        cage_queue.add(self.k.cage_of[places[0]])
            while cage_queue and not queue:                # cage sum GAC
                cage = cage_queue.pop()
                sup = self.cage_supports(dom, cage)
                for c, vals in sup.items():
                    if not vals:
                        raise Contradiction
                    if vals != dom[c]:
                        dom[c] = frozenset(vals)
                        queue.append(c)
                        for p in self.k.nbrs[c]:
                            cage_queue.add(self.k.cage_of[p])

    def forward_check(self, dom, assign, cell, v):
        """Remove v from the neighbours and drop cage values that can't reach the sum."""
        for p in self.k.nbrs[cell]:
            if v in dom[p]:
                dom[p] = dom[p] - {v}
                if not dom[p]:
                    raise Contradiction
        self.cage_bounds(dom, assign, self.k.cage_of[cell])

    def cage_bounds(self, dom, assign, cage):
        for p in self.k.cages[cage][1]:
            if not assign[p]:
                dom[p] = frozenset(w for w in dom[p] if self.consistent(assign, p, w))
                if not dom[p]:
                    raise Contradiction

    # ---- search -------------------------------------------------------------

    def select(self, assign, dom):
        free = [c for c in CELLS if not assign[c]]
        if not free:
            return None
        if self.mode in ("BT", "FC"):
            return free[0]                                 # static order
        # fewest options first, ties go to the cell with more empty neighbours
        return min(free, key=lambda c: (len(dom[c]),
                                        -sum(1 for p in self.k.nbrs[c] if not assign[p])))

    def solve(self, count_limit=1):
        dom = [DIGITS] * 81
        assign = [0] * 81
        self.solutions = []
        try:
            for c, v in self.k.givens.items():         # place the given digits first
                if self.mode == "BT" and not self.consistent(assign, c, v):
                    return []
                dom[c] = frozenset({v})
                assign[c] = v
                if self.mode in ("FC", "FC+MRV"):
                    self.forward_check(dom, assign, c, v)
            if self.mode in ("FC", "FC+MRV"):          # check the cage sums once at the start
                for i in range(len(self.k.cages)):
                    self.cage_bounds(dom, assign, i)
        except Contradiction:
            return []
        if self.mode == "MAC":
            try:
                self.propagate(dom, list(CELLS))
            except Contradiction:
                return []
            for c in CELLS:
                if len(dom[c]) == 1:
                    assign[c] = next(iter(dom[c]))
        self._search(assign, dom, count_limit)
        return self.solutions

    def _search(self, assign, dom, limit):
        if len(self.solutions) >= limit:
            return
        self.nodes += 1
        if self.nodes > self.max_nodes:
            raise TimeoutError
        cell = self.select(assign, dom)
        if cell is None:
            self.solutions.append(list(assign))
            return
        values = sorted(dom[cell])
        if self.rng:
            self.rng.shuffle(values)
        for v in values:
            if self.mode == "BT":
                if not self.consistent(assign, cell, v):
                    continue
                assign[cell] = v
                self._search(assign, dom, limit)
                assign[cell] = 0
            else:
                new_dom = list(dom)
                new_dom[cell] = frozenset({v})
                new_assign = list(assign)
                new_assign[cell] = v
                try:
                    if self.mode == "MAC":
                        self.propagate(new_dom, [cell])
                        for c in CELLS:
                            if not new_assign[c] and len(new_dom[c]) == 1:
                                new_assign[c] = next(iter(new_dom[c]))
                    else:
                        if not self.consistent(assign, cell, v):
                            raise Contradiction
                        self.forward_check(new_dom, new_assign, cell, v)
                except Contradiction:
                    self.backtracks += 1
                    continue
                self._search(new_assign, new_dom, limit)
            if len(self.solutions) >= limit:
                return
        self.backtracks += 1


# ----------------------------------------------------------------------------
# Generator: random full grid, random cages, keep it only if the solution is unique
# ----------------------------------------------------------------------------

def random_grid(rng):
    """A random full Sudoku grid."""
    grid = [0] * 81

    def fill(i):
        if i == 81:
            return True
        vals = list(DIGITS - {grid[p] for p in PEERS[i]})
        rng.shuffle(vals)
        for v in vals:
            grid[i] = v
            if fill(i + 1):
                return True
        grid[i] = 0
        return False

    fill(0)
    return grid


def generate(seed, max_cage=4):
    rng = random.Random(seed)
    while True:
        grid = random_grid(rng)
        free = set(CELLS)
        cages = []
        while free:
            start = min(free)
            cage, digits = [start], {grid[start]}
            free.discard(start)
            size = rng.choice([s for s in (1, 2, 2, 3, 3, 3, 4, 4, 5, 5, 6) if s <= max_cage])
            while len(cage) < size:
                options = [n for c in cage for n in (c - 9, c + 9, c - 1, c + 1)
                           if n in free and abs(n % 9 - c % 9) + abs(n // 9 - c // 9) == 1
                           and grid[n] not in digits]
                if not options:
                    break
                n = rng.choice(options)
                cage.append(n)
                digits.add(grid[n])
                free.discard(n)
            cages.append((sum(grid[c] for c in cage), cage))
        k = Killer(cages)
        try:
            if len(CSPSolver(k, "MAC", max_nodes=20000).solve(count_limit=2)) == 1:
                return k
        except TimeoutError:
            pass


# ----------------------------------------------------------------------------

def run(name, killer, modes, limit):
    print(f"\n=== {name}: {len(killer.cages)} cages ===")
    print(f"{'mode':<8}{'nodes':>10}{'backtracks':>12}{'time s':>9}  result")
    sol = None
    for mode in modes:
        s = CSPSolver(killer, mode, max_nodes=limit)
        t0 = time.perf_counter()
        try:
            res = s.solve()
            out = "solved" if res and killer.check(res[0]) else "no solution"
            sol = sol or (res[0] if res else None)
        except TimeoutError:
            out = f"stopped (> {limit} nodes)"
        print(f"{mode:<8}{s.nodes:>10}{s.backtracks:>12}{time.perf_counter() - t0:>9.3f}  {out}")
    if sol:
        print("\n" + show(sol))
        # unique if MAC can't find a second solution
        s2 = CSPSolver(killer, "MAC")
        print(f"\nsolutions found when asking for 2: {len(s2.solve(count_limit=2))} (1 = unique)")


def main():
    ap = argparse.ArgumentParser(description="Killer Sudoku as CSP")
    ap.add_argument("--file", help="puzzle file: 9 lines of cage letters + 'X=sum' tokens")
    ap.add_argument("--mode", help="BT, FC, FC+MRV or MAC (default: all)")
    ap.add_argument("--generate", type=int, metavar="SEED", help="generate a new puzzle")
    ap.add_argument("--limit", type=int, default=300_000, help="max search nodes")
    a = ap.parse_args()
    modes = [a.mode] if a.mode else list(CSPSolver.MODES)

    if a.generate is not None:
        k = generate(a.generate)
        print(k.to_text())
        run(f"generated (seed {a.generate})", k, modes, a.limit)
    elif a.file:
        with open(a.file) as fh:
            k, _, _ = Killer.parse(fh.read())
        run(a.file, k, modes, a.limit)
    else:
        for name, text in PUZZLES.items():
            k, grid, _ = Killer.parse(text)
            print("\n" + "\n".join(" ".join(grid[r * 9:(r + 1) * 9]) for r in range(9)))
            run(name, k, modes, a.limit)


if __name__ == "__main__":
    main()
