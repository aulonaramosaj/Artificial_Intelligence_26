"""
Torso Decompositions (ESA SpOC-3) with local search.

A solution is an order of all n nodes plus a cut t. We eliminate the nodes in
that order and connect the later neighbours of each eliminated node. The torso is
the last n - t nodes, and its width is the largest number of later neighbours
any of them has. We want a big torso (small t) and a small width.

One order gives a point (t, width) for every t. ESA scores up to 20 points as
score = -hypervolume, reference (n, n); lower (more negative) is better. If any node has more than 500 later
neighbours, the width counts as 501.

The search minimises cost = sum of the widths over all t, which equals
n*n - hypervolume, so a lower cost is a better front.

    greedy  min-degree order, used as the start
    HC      hill climbing: keep a move if it is not worse; stop after 2000
            moves without a new best
    SA      simulated annealing: also keep worse moves with prob. e^(-delta/T);
            150 moves per temperature, T *= 0.95, stop when it has cooled down
            or no move is accepted

A move takes one node out of the order and puts it somewhere else: 70% of the
time it is the node with the biggest width, 30% a random node.

Run:
    python torso_local_search.py easy --out results/easy_submission.json
    python torso_local_search.py hard --time 60     # fixed time instead
"""

import argparse
import json
import math
import os
import random
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_TW = 500          # above this ESA counts the width as 501
PROBLEM_ID = {"easy": "small-graph", "medium": "medium-graph", "hard": "large-graph"}


# ----------------------------------------------------------------------------
# Graph + evaluation
# ----------------------------------------------------------------------------

def load(path):
    edges = []
    with open(path) as fh:
        for line in fh:
            p = line.split()
            if len(p) == 2:
                edges.append((int(p[0]), int(p[1])))
    n = max(max(e) for e in edges) + 1
    adj = [set() for _ in range(n)]
    for a, b in edges:
        if a != b:
            adj[a].add(b)
            adj[b].add(a)
    return n, adj, len(edges)


def evaluate(perm, adj):
    """Number of later neighbours of each position after the elimination.

    Instead of connecting all later neighbours S of u to each other, we only pass
    S to the first of them; it hands the rest on when it is eliminated. Same
    result, much less work."""
    n = len(perm)
    pos = [0] * n
    for i, u in enumerate(perm):
        pos[u] = i
    pending = [None] * n
    out = [0] * n
    for i, u in enumerate(perm):
        later = {w for w in adj[u] if pos[w] > i}
        s = pending[u]
        if s is None:
            s = later
        else:
            s |= later
        out[i] = len(s)
        if len(s) > 1:
            m = min(s, key=pos.__getitem__)
            s.discard(m)
            if pending[m] is None:
                pending[m] = s
            else:
                pending[m] |= s
        pending[u] = None
    return out


def width_curve(out):
    """W[t] = width of the torso that starts at position t (501 everywhere if
    any node is over 500, like ESA)."""
    if max(out) > MAX_TW:
        return [MAX_TW + 1] * len(out)
    w = [0] * len(out)
    best = 0
    for i in range(len(out) - 1, -1, -1):
        best = max(best, out[i])
        w[i] = best
    return w


def pareto_points(curve):
    """Smallest t for every width."""
    pts = {}
    for t, w in enumerate(curve):
        if w not in pts:
            pts[w] = t
    return pts


def hypervolume(points, n):
    """Hypervolume of (t, width) points with reference (n, n).
    ESA's leaderboard shows minus this value."""
    pts = sorted(p for p in set(points) if p[0] < n and p[1] < n)
    hv, best_w = 0, n
    for i, (t, w) in enumerate(pts):
        nxt = pts[i + 1][0] if i + 1 < len(pts) else n
        best_w = min(best_w, w)
        hv += (nxt - t) * (n - best_w)
    return hv


# ----------------------------------------------------------------------------
# Archive of the best trade-offs seen
# ----------------------------------------------------------------------------

class Archive:
    def __init__(self, n):
        self.n = n
        self.best = {}                  # width -> (smallest t, order)

    def add(self, perm, curve):
        changed = False
        for w, t in pareto_points(curve).items():
            if w not in self.best or t < self.best[w][0]:
                self.best[w] = (t, perm)
                changed = True
        return changed

    def front(self):
        """The Pareto front as (t, width, order), sorted by t."""
        out, best_t = [], self.n
        for w in sorted(self.best):
            t, perm = self.best[w]
            if t < best_t:
                out.append((t, w, perm))
                best_t = t
        return sorted(out)

    def select(self, k=20):
        """Pick up to k points, each time the one that adds the most hypervolume."""
        front = self.front()
        chosen = []
        while front and len(chosen) < k:
            base = hypervolume([(t, w) for t, w, _ in chosen], self.n)
            gain, pick = max(((hypervolume([(t, w) for t, w, _ in chosen] + [(p[0], p[1])],
                                           self.n) - base, p) for p in front),
                             key=lambda x: x[0])
            if gain <= 0:
                break
            chosen.append(pick)
            front.remove(pick)
        return sorted(chosen)


# ----------------------------------------------------------------------------
# Greedy start
# ----------------------------------------------------------------------------

def min_degree_order(adj, rng, limit_seconds=60):
    """Always eliminate a node with the fewest neighbours (random ties).
    If it takes too long, the rest are sorted by degree."""
    n = len(adj)
    g = [set(a) for a in adj]
    buckets = {}
    for v in range(n):
        buckets.setdefault(len(g[v]), set()).add(v)
    alive = [True] * n
    order = []
    t0 = time.perf_counter()
    while len(order) < n:
        if time.perf_counter() - t0 > limit_seconds:
            rest = [v for v in range(n) if alive[v]]
            rest.sort(key=lambda v: len(g[v]))
            return order + rest
        d = min(k for k, b in buckets.items() if b)
        v = rng.choice(tuple(buckets[d]))
        buckets[d].discard(v)
        alive[v] = False
        order.append(v)
        nb = g[v]
        touched = set(nb)
        for a in nb:
            g[a].discard(v)
        nbl = list(nb)
        for i, a in enumerate(nbl):
            for b in nbl[i + 1:]:
                if b not in g[a]:
                    g[a].add(b)
                    g[b].add(a)
        for a in touched:
            for k, b in buckets.items():
                if a in b:
                    b.discard(a)
                    break
            buckets.setdefault(len(g[a]), set()).add(a)
        g[v] = set()
    return order


# ----------------------------------------------------------------------------
# Local search
# ----------------------------------------------------------------------------

def move(perm, out, curve, rng):
    """New order with one node moved."""
    n = len(perm)
    p = list(perm)
    if rng.random() < 0.7:
        t = rng.randrange(n)
        w = curve[t]
        if w == 0:
            return None
        cands = [i for i in range(t, n) if out[i] == w]
        i = rng.choice(cands)
        if rng.random() < 0.5 and i + 1 < n:
            j = rng.randrange(i + 1, min(n, i + 1 + max(5, n // 20)))  # a bit later
        else:
            j = rng.randrange(0, i + 1)                              # earlier
    else:
        i, j = rng.randrange(n), rng.randrange(n)
    if i == j:
        return None
    v = p.pop(i)
    p.insert(j, v)
    return p


def local_search(adj, start, algo, seconds, rng, archive, log_every=5.0, sa_accept=0.1,
                 progress=None, should_stop=None, patience=2000, sa_alpha=0.95,
                 sa_level=150, sa_tmin=1e-4, max_seconds=None):
    """Run HC or SA until it converges, or for `seconds` if given.
    max_seconds is an optional safety cap on a convergence run.
    progress and should_stop are only used by the GUI."""
    perm = list(start)
    out = evaluate(perm, adj)
    curve = width_curve(out)
    cost = sum(curve)
    archive.add(perm, curve)
    best_cost, best_perm = cost, perm

    # SA start temperature: a typical (median) worse move is accepted 10% of the time
    T = None
    if algo == "SA":
        deltas = []
        for _ in range(100):
            q = move(perm, out, curve, rng)
            if q:
                d = sum(width_curve(evaluate(q, adj))) - cost
                if d > 0:
                    deltas.append(d)
        deltas.sort()
        T0 = deltas[len(deltas) // 2] if deltas else 1.0
        T0 = -T0 / math.log(sa_accept)
        T = T0

    t0 = time.perf_counter()
    last_log = t0
    it = accepted = 0
    last_improve = 0                 # when HC last found a new best
    level_acc = 0                    # SA moves accepted at this temperature
    stop_reason = None
    history = []
    while True:
        now = time.perf_counter()
        frac = (now - t0) / seconds if seconds else 0.0
        if should_stop and should_stop():
            stop_reason = "stopped by user"
            break
        if seconds and frac >= 1:
            stop_reason = f"time budget ({seconds:.0f} s) used"
            break
        if not seconds:
            if max_seconds and now - t0 >= max_seconds:
                stop_reason = f"safety cap ({max_seconds:.0f} s) reached before convergence"
                break
            if algo == "HC" and it - last_improve >= patience:
                stop_reason = f"converged: no improvement in {patience} iterations"
                break
            if algo == "SA" and it and it % sa_level == 0:
                if T < sa_tmin * T0:
                    stop_reason = "converged: temperature cooled to the minimum"
                    break
                if level_acc == 0:
                    stop_reason = "converged: frozen (no move accepted at this temperature)"
                    break
                T *= sa_alpha                         # cool down
                level_acc = 0
        it += 1
        q = move(perm, out, curve, rng)
        if q is None:
            continue
        q_out = evaluate(q, adj)
        q_curve = width_curve(q_out)
        q_cost = sum(q_curve)
        archive.add(q, q_curve)
        delta = q_cost - cost
        if algo == "SA":
            if seconds:
                T = T0 * (sa_tmin ** frac)    # with a time limit, cool over that time
            ok = delta <= 0 or rng.random() < math.exp(-delta / T)
        else:
            ok = delta <= 0
        if ok:
            perm, out, curve, cost = q, q_out, q_curve, q_cost
            accepted += 1
            level_acc += 1
            if cost < best_cost:
                best_cost, best_perm = cost, perm
                last_improve = it
        if algo == "SA" and cost > best_cost * 1.02:      # too far from the best: go back
            perm = best_perm
            out = evaluate(perm, adj)
            curve = width_curve(out)
            cost = best_cost
        if now - last_log >= log_every:
            last_log = now
            history.append((round(now - t0, 1), it, cost, best_cost))
            if progress:
                progress(now - t0, it, cost, best_cost, max(out), T)
                continue
            print(f"   {algo} {now - t0:6.1f}s  it={it:<7} cost={cost:<9} best={best_cost:<9} "
                  f"max width={max(out)}" + (f"  T={T:.1f}" if T else ""))
    return best_perm, best_cost, {"iterations": it, "accepted": accepted, "history": history,
                                  "seconds": time.perf_counter() - t0, "stop": stop_reason}


# ----------------------------------------------------------------------------

def report(name, archive, n):
    sel = archive.select(20)
    hv = hypervolume([(t, w) for t, w, _ in sel], n)
    print(f"   {name}: {len(archive.front())} Pareto points, score = {-hv} "
          f"(HV {hv}, {hv / (n * n) * 100:.2f}% of the n x n box)")
    return sel, hv


def main():
    ap = argparse.ArgumentParser(description="Torso decompositions with local search")
    ap.add_argument("graph", choices=["easy", "medium", "hard"])
    ap.add_argument("--time", type=float, default=None,
                    help="optional time budget per algorithm (default: run until convergence)")
    ap.add_argument("--max-time", type=float, default=None,
                    help="optional safety cap in seconds for a convergence run")
    ap.add_argument("--patience", type=int, default=2000,
                    help="HC stops after this many iterations without a new best")
    ap.add_argument("--algo", default="HC,SA", help="HC, SA or HC,SA")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", help="write the submission JSON here")
    a = ap.parse_args()

    n, adj, m = load(os.path.join(HERE, "data", f"{a.graph}.gr"))
    print(f"Graph {a.graph}: n={n}, edges={m}")

    rng = random.Random(a.seed)
    t0 = time.perf_counter()
    start = min_degree_order(adj, rng)
    out = evaluate(start, adj)
    print(f"\nGreedy min-degree order: {time.perf_counter() - t0:.1f} s, "
          f"max width {max(out)}, cost {sum(width_curve(out))}")
    greedy = Archive(n)
    greedy.add(start, width_curve(out))
    results = {"greedy": report("greedy", greedy, n)}

    total = Archive(n)
    total.add(start, width_curve(out))
    for algo in a.algo.split(","):
        print(f"\n{algo} " + (f"({a.time:.0f} s budget)" if a.time else "(until convergence)"))
        arch = Archive(n)
        _, cost, info = local_search(adj, start, algo, a.time, random.Random(a.seed + 1),
                                     arch, log_every=15.0, patience=a.patience,
                                     max_seconds=a.max_time)
        print(f"   {info['stop']}")
        print(f"   {info['iterations']} iterations, {info['accepted']} accepted, "
              f"{info['seconds']:.0f} s, best cost {cost}")
        results[algo] = report(algo, arch, n)
        for w, (t, p) in arch.best.items():
            if w not in total.best or t < total.best[w][0]:
                total.best[w] = (t, p)

    print("\nSummary (score = -HV, lower is better)")
    for k, (_, hv) in results.items():
        print(f"   {k:<8} score = {-hv}")
    sel, hv = report("all runs combined", total, n)
    # the greedy pick isn't always optimal, so submit whichever selection scores best
    best_name, (sel, hv) = max([("combined", (sel, hv))] + list(results.items()),
                               key=lambda kv: kv[1][1])
    print(f"   submitted: {best_name} selection, score = {-hv}")
    print("\n   t (torso size = n - t) -> width")
    for t, w, _ in sel:
        print(f"   t={t:<5} size={n - t:<5} width={w}")

    if a.out:
        vectors = [list(p) + [t] for t, w, p in sel]
        for x in vectors:                                  # each one must be a full order
            assert sorted(x[:-1]) == list(range(n))
        sub = [{"decisionVector": vectors, "problem": PROBLEM_ID[a.graph],
                "challenge": "spoc-3-torso-decompositions"}]
        with open(a.out, "w") as fh:
            json.dump(sub, fh)
        print(f"\nSubmission with {len(vectors)} vectors written to {a.out}")


if __name__ == "__main__":
    main()
