"""
Wedding seating as a SAT problem.

100 guests at 10 tables of 10. Some pairs can't sit together, some must,
and every table needs |men - women| <= 3.

Variable x(g, t) is true when guest g sits at table t.

Clauses:
    C1  every guest has a table          x(g,0) | ... | x(g,9)
    C2  no guest has two tables          -x(g,t) | -x(g,u)
    C3  at most 10 guests per table      sequential counter
    C4  at most 6 men and 6 women        sequential counter
        per table (= |M - W| <= 3 when the table is full)
    C5  conflict pair (a,b)              -x(a,t) | -x(b,t)
    C6  together pair (a,b)              x(a,t) <-> x(b,t)
    C7  guest 0 sits at table 0          tables are interchangeable

We solve it with our own CDCL solver below, then check the seating again.

Run:
    python seating_sat.py                           # random instance, seed 1
    python seating_sat.py --seed 7 --conflicts 600 --together 30
    python seating_sat.py --dimacs seating.cnf      # also write the CNF
    python seating_sat.py --unsat                   # 7 men forced together -> UNSAT
"""

import argparse
import heapq
import random
import time

GUESTS, TABLES, SEATS, MAX_DIFF = 100, 10, 10, 3


# ----------------------------------------------------------------------------
# Instance
# ----------------------------------------------------------------------------

def generate(seed, n_conflicts, n_together):
    """Random instance that always has a solution: we make a hidden seating first,
    take 'together' pairs from the same table and conflicts from different ones."""
    rng = random.Random(seed)
    gender = ["M"] * 50 + ["F"] * 50
    rng.shuffle(gender)
    men = [g for g in range(GUESTS) if gender[g] == "M"]
    women = [g for g in range(GUESTS) if gender[g] == "F"]
    rng.shuffle(men)
    rng.shuffle(women)

    # men per table in {4,5,6} summing to 50
    men_per = [5] * TABLES
    for _ in range(20):
        a, b = rng.sample(range(TABLES), 2)
        if men_per[a] < 6 and men_per[b] > 4:
            men_per[a] += 1
            men_per[b] -= 1
    hidden = {}
    for t in range(TABLES):
        for _ in range(men_per[t]):
            hidden[men.pop()] = t
        for _ in range(SEATS - men_per[t]):
            hidden[women.pop()] = t

    pairs = [(a, b) for a in range(GUESTS) for b in range(a + 1, GUESTS)]
    same = [p for p in pairs if hidden[p[0]] == hidden[p[1]]]
    diff = [p for p in pairs if hidden[p[0]] != hidden[p[1]]]
    together = sorted(rng.sample(same, n_together))
    conflicts = sorted(rng.sample(diff, n_conflicts))
    return gender, conflicts, together


# ----------------------------------------------------------------------------
# CNF encoding
# ----------------------------------------------------------------------------

class CNF:
    def __init__(self):
        self.n_vars = 0
        self.clauses = []
        self.groups = {}          # clause count per group, for the report

    def new_var(self):
        self.n_vars += 1
        return self.n_vars

    def add(self, clause, group):
        self.clauses.append(list(clause))
        self.groups[group] = self.groups.get(group, 0) + 1

    def at_most(self, lits, k, group):
        """At most k of lits are true (Sinz sequential counter).
        s[i][j] means at least j+1 of the first i+1 literals are true."""
        n = len(lits)
        if k >= n:
            return
        if k == 0:
            for x in lits:
                self.add([-x], group)
            return
        s = [[self.new_var() for _ in range(k)] for _ in range(n - 1)]
        self.add([-lits[0], s[0][0]], group)
        for j in range(1, k):
            self.add([-s[0][j]], group)
        for i in range(1, n - 1):
            x = lits[i]
            self.add([-x, s[i][0]], group)
            self.add([-s[i - 1][0], s[i][0]], group)
            for j in range(1, k):
                self.add([-x, -s[i - 1][j - 1], s[i][j]], group)
                self.add([-s[i - 1][j], s[i][j]], group)
            self.add([-x, -s[i - 1][k - 1]], group)
        self.add([-lits[n - 1], -s[n - 2][k - 1]], group)

    def dimacs(self, comments=()):
        out = [f"c {c}" for c in comments]
        out.append(f"p cnf {self.n_vars} {len(self.clauses)}")
        out += [" ".join(map(str, c)) + " 0" for c in self.clauses]
        return "\n".join(out) + "\n"


def x(g, t):
    """Variable number of 'guest g sits at table t'."""
    return g * TABLES + t + 1


def build_formula(gender, conflicts, together):
    cnf = CNF()
    cnf.n_vars = GUESTS * TABLES                    # x(g,t) are 1..1000

    for g in range(GUESTS):                         # C1
        cnf.add([x(g, t) for t in range(TABLES)], "C1 guest has a table")
    for g in range(GUESTS):                         # C2
        for t in range(TABLES):
            for u in range(t + 1, TABLES):
                cnf.add([-x(g, t), -x(g, u)], "C2 at most one table")
    for t in range(TABLES):                         # C3
        cnf.at_most([x(g, t) for g in range(GUESTS)], SEATS, "C3 table capacity")

    # C4: a full table has |M - W| <= 3 exactly when M <= 6 and W <= 6
    cap = (SEATS + MAX_DIFF) // 2                   # 6
    for t in range(TABLES):
        for sex in "MF":
            cnf.at_most([x(g, t) for g in range(GUESTS) if gender[g] == sex],
                        cap, "C4 gender balance")

    for a, b in conflicts:                          # C5
        for t in range(TABLES):
            cnf.add([-x(a, t), -x(b, t)], "C5 conflicts")
    for a, b in together:                           # C6
        for t in range(TABLES):
            cnf.add([-x(a, t), x(b, t)], "C6 together")
            cnf.add([x(a, t), -x(b, t)], "C6 together")

    cnf.add([x(0, 0)], "C7 symmetry breaking")      # C7
    return cnf


# ----------------------------------------------------------------------------
# CDCL SAT solver
# ----------------------------------------------------------------------------

def luby(i):
    """Luby sequence 1,1,2,1,1,2,4,... used for restart lengths."""
    k = 1
    while (1 << k) - 1 < i:
        k += 1
    while (1 << k) - 1 != i:
        i -= (1 << (k - 1)) - 1
        k = 1
        while (1 << k) - 1 < i:
            k += 1
    return 1 << (k - 1)


class CDCL:
    def __init__(self, n_vars, clauses):
        self.n = n_vars
        self.clauses = []
        self.watches = {}
        self.val = [0] * (n_vars + 1)      # 0 unassigned, 1 true, -1 false
        self.level = [0] * (n_vars + 1)
        self.reason = [None] * (n_vars + 1)
        self.phase = [-1] * (n_vars + 1)   # last value of each variable, False at first
        self.activity = [0.0] * (n_vars + 1)
        self.inc = 1.0
        self.trail, self.trail_lim = [], []
        self.qhead = 0
        self.heap = [(0.0, v) for v in range(1, n_vars + 1)]
        heapq.heapify(self.heap)
        self.stats = {"decisions": 0, "conflicts": 0, "propagations": 0,
                      "learned": 0, "restarts": 0}
        self.ok = True
        for c in clauses:
            self.add_clause(list(dict.fromkeys(c)))

    def value(self, lit):
        v = self.val[abs(lit)]
        return v if lit > 0 else -v

    def add_clause(self, c):
        if any(-l in c for l in c):
            return                          # tautology
        if len(c) == 0:
            self.ok = False
        elif len(c) == 1:
            if self.value(c[0]) == -1:
                self.ok = False
            elif self.value(c[0]) == 0:
                self.enqueue(c[0], None)
        else:
            idx = len(self.clauses)
            self.clauses.append(c)
            self.watches.setdefault(c[0], []).append(idx)
            self.watches.setdefault(c[1], []).append(idx)

    def enqueue(self, lit, reason):
        v = abs(lit)
        self.val[v] = 1 if lit > 0 else -1
        self.level[v] = len(self.trail_lim)
        self.reason[v] = reason
        self.trail.append(lit)

    def propagate(self):
        """Unit propagation with two watched literals.
        Returns the index of a conflicting clause, or None."""
        while self.qhead < len(self.trail):
            false_lit = -self.trail[self.qhead]
            self.qhead += 1
            self.stats["propagations"] += 1
            ws = self.watches.get(false_lit, [])
            keep = []
            i = 0
            while i < len(ws):
                ci = ws[i]
                i += 1
                c = self.clauses[ci]
                if c[0] == false_lit:
                    c[0], c[1] = c[1], c[0]
                if self.value(c[0]) == 1:
                    keep.append(ci)
                    continue
                for k in range(2, len(c)):
                    if self.value(c[k]) != -1:
                        c[1], c[k] = c[k], c[1]
                        self.watches.setdefault(c[1], []).append(ci)
                        break
                else:
                    keep.append(ci)
                    if self.value(c[0]) == -1:
                        keep.extend(ws[i:])
                        self.watches[false_lit] = keep
                        return ci
                    self.enqueue(c[0], ci)
            self.watches[false_lit] = keep
        return None

    def bump(self, v):
        self.activity[v] += self.inc
        if self.activity[v] > 1e100:
            self.activity = [a * 1e-100 for a in self.activity]
            self.inc *= 1e-100
            self.heap = [(-self.activity[u], u) for u in range(1, self.n + 1) if self.val[u] == 0]
            heapq.heapify(self.heap)
        if self.val[v] == 0:
            heapq.heappush(self.heap, (-self.activity[v], v))

    def analyze(self, ci):
        """Find the learned clause (1-UIP) and the level to jump back to."""
        seen = set()
        learnt = [None]
        counter = 0
        p = None
        idx = len(self.trail) - 1
        cur = len(self.trail_lim)
        clause = self.clauses[ci]
        while True:
            for q in clause:
                v = abs(q)
                if p is not None and v == abs(p):
                    continue
                if v not in seen and self.level[v] > 0:
                    seen.add(v)
                    self.bump(v)
                    if self.level[v] == cur:
                        counter += 1
                    else:
                        learnt.append(q)
            while abs(self.trail[idx]) not in seen:
                idx -= 1
            p = self.trail[idx]
            idx -= 1
            counter -= 1
            if counter == 0:
                break
            clause = self.clauses[self.reason[abs(p)]]
        learnt[0] = -p
        if len(learnt) == 1:
            return learnt, 0
        best = max(range(1, len(learnt)), key=lambda i: self.level[abs(learnt[i])])
        learnt[1], learnt[best] = learnt[best], learnt[1]
        return learnt, self.level[abs(learnt[1])]

    def backtrack(self, lvl):
        if len(self.trail_lim) <= lvl:
            return
        stop = self.trail_lim[lvl]
        for lit in self.trail[stop:]:
            v = abs(lit)
            self.phase[v] = self.val[v]
            self.val[v] = 0
            self.reason[v] = None
            heapq.heappush(self.heap, (-self.activity[v], v))
        del self.trail[stop:]
        del self.trail_lim[lvl:]
        self.qhead = len(self.trail)

    def pick(self):
        while self.heap:
            _, v = heapq.heappop(self.heap)
            if self.val[v] == 0:
                return v
        return None

    def solve(self, max_conflicts=2_000_000):
        if not self.ok or self.propagate() is not None:
            return False
        restart_no, budget = 1, 100 * luby(1)
        while True:
            ci = self.propagate()
            if ci is not None:
                self.stats["conflicts"] += 1
                if not self.trail_lim:
                    return False                      # conflict without decisions: UNSAT
                learnt, lvl = self.analyze(ci)
                self.backtrack(lvl)
                self.stats["learned"] += 1
                if len(learnt) == 1:
                    self.enqueue(learnt[0], None)
                else:
                    idx = len(self.clauses)
                    self.clauses.append(learnt)
                    self.watches.setdefault(learnt[0], []).append(idx)
                    self.watches.setdefault(learnt[1], []).append(idx)
                    self.enqueue(learnt[0], idx)
                self.inc /= 0.95
                budget -= 1
                if self.stats["conflicts"] >= max_conflicts:
                    return None
            else:
                if budget <= 0:                       # restart
                    restart_no += 1
                    budget = 100 * luby(restart_no)
                    self.stats["restarts"] += 1
                    self.backtrack(0)
                    continue
                v = self.pick()
                if v is None:
                    return True                       # everything assigned: SAT
                self.stats["decisions"] += 1
                self.trail_lim.append(len(self.trail))
                self.enqueue(v if self.phase[v] > 0 else -v, None)

    def model(self):
        return [v for v in range(1, self.n + 1) if self.val[v] == 1]


# ----------------------------------------------------------------------------
# Decode + verify
# ----------------------------------------------------------------------------

def decode(true_vars):
    seat = {}
    for v in true_vars:
        if v <= GUESTS * TABLES:
            g, t = divmod(v - 1, TABLES)
            seat.setdefault(g, []).append(t)
    return seat


def verify(seat, gender, conflicts, together):
    errors = []
    for g in range(GUESTS):
        if len(seat.get(g, [])) != 1:
            errors.append(f"guest {g + 1} has tables {seat.get(g)}")
    table = {g: ts[0] for g, ts in seat.items() if len(ts) == 1}
    for t in range(TABLES):
        people = [g for g in table if table[g] == t]
        m = sum(gender[g] == "M" for g in people)
        if len(people) != SEATS:
            errors.append(f"table {t + 1} has {len(people)} guests")
        if abs(m - (len(people) - m)) > MAX_DIFF:
            errors.append(f"table {t + 1}: {m} men, {len(people) - m} women")
    for a, b in conflicts:
        if table.get(a) == table.get(b):
            errors.append(f"conflict M{a + 1}-M{b + 1} at the same table")
    for a, b in together:
        if table.get(a) != table.get(b):
            errors.append(f"M{a + 1} and M{b + 1} must sit together")
    return table, errors


def main():
    ap = argparse.ArgumentParser(description="Wedding seating as SAT")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--conflicts", type=int, default=400)
    ap.add_argument("--together", type=int, default=25)
    ap.add_argument("--dimacs", help="write the CNF to this file")
    ap.add_argument("--unsat", action="store_true",
                    help="add 7 men who must sit together (violates the gender rule)")
    a = ap.parse_args()

    gender, conflicts, together = generate(a.seed, a.conflicts, a.together)
    if a.unsat:
        men = [g for g in range(GUESTS) if gender[g] == "M"][:7]
        together = together + [(men[0], m) for m in men[1:]]

    print(f"Guests: {GUESTS} ({gender.count('M')} men, {gender.count('F')} women), "
          f"tables: {TABLES} x {SEATS}")
    print(f"Conflict pairs: {len(conflicts)}   e.g. "
          + ", ".join(f"(M{a + 1},M{b + 1})" for a, b in conflicts[:5]))
    print(f"Together pairs: {len(together)}   e.g. "
          + ", ".join(f"(M{a + 1},M{b + 1})" for a, b in together[:5]))

    t0 = time.perf_counter()
    cnf = build_formula(gender, conflicts, together)
    print(f"\nCNF: {cnf.n_vars} variables ({GUESTS * TABLES} x(g,t) + "
          f"{cnf.n_vars - GUESTS * TABLES} counter), {len(cnf.clauses)} clauses "
          f"({time.perf_counter() - t0:.2f} s)")
    for name, cnt in cnf.groups.items():
        print(f"   {name:<24}{cnt:>7}")
    if a.dimacs:
        with open(a.dimacs, "w") as fh:
            fh.write(cnf.dimacs([f"wedding seating, seed {a.seed}",
                                 "x(g,t) = g*10 + t + 1  (g, t 0-based)"]))
        print(f"DIMACS written to {a.dimacs}")

    t0 = time.perf_counter()
    solver = CDCL(cnf.n_vars, cnf.clauses)
    res = solver.solve()
    dt = time.perf_counter() - t0
    st = solver.stats
    print(f"\nCDCL: {'SAT' if res else 'UNSAT' if res is False else 'UNKNOWN'} in {dt:.2f} s  "
          f"(decisions {st['decisions']}, conflicts {st['conflicts']}, "
          f"learned {st['learned']}, restarts {st['restarts']})")
    if not res:
        return

    table, errors = verify(decode(solver.model()), gender, conflicts, together)
    for t in range(TABLES):
        people = sorted(g for g in table if table[g] == t)
        m = sum(gender[g] == "M" for g in people)
        names = " ".join(f"M{g + 1}{gender[g].lower()}" for g in people)
        print(f"Table {t + 1:>2} [{m}m/{len(people) - m}f]: {names}")
    print("\nCheck:", "all constraints satisfied" if not errors else errors)


if __name__ == "__main__":
    main()
