# Second semester assignment – Informed Search, CSP, SAT, Local Search

| # | Problem | Technique | File |
|---|---------|-----------|------|
| 1 | Blocked N-Queens | A* with 4 heuristics | [1_blocked_queens/blocked_queens_astar.py](1_blocked_queens/blocked_queens_astar.py) |
| 2 | Wedding seating | SAT formula (CNF) + CDCL solver | [2_sat_seating/seating_sat.py](2_sat_seating/seating_sat.py) |
| 3 | Killer Sudoku | Constraint Programming (CSP) | [3_killer_sudoku/killer_sudoku_csp.py](3_killer_sudoku/killer_sudoku_csp.py) |
| 4 | Torso Decompositions (ESA SpOC-3) | Hill Climbing, Simulated Annealing | [4_torso/torso_local_search.py](4_torso/torso_local_search.py) |

All programs are plain Python (no external libraries).

```bash
python3 detyra2/1_blocked_queens/blocked_queens_astar.py
python3 detyra2/2_sat_seating/seating_sat.py
python3 detyra2/3_killer_sudoku/killer_sudoku_csp.py
python3 detyra2/4_torso/torso_local_search.py easy
```

### Graphical interface (UI) for the presentation

```bash
python3 detyra2/app.py
```

[app.py](app.py) (Tkinter) opens a window with 4 tabs, one for each problem. Every tab calls the same algorithms as the console programs:

- **Blocked N-Queens** – the board with blocked squares, A* with h1–h4 (and the ablation), a results table
  and an **animation** of the search (every expanded state in order).
- **SAT Seating** – formula C1–C7, the number of clauses, the CDCL solution and the 10 tables.
  Clicking a guest shows their conflicts (red) and "together" pairs (green). UNSAT demo and DIMACS export.
- **Killer Sudoku** – cages with sums, the puzzle from sudoku.com, BT / FC / FC+MRV / MAC comparison,
  candidates after propagation only, and generation of new puzzles.
- **Torso** – live search (HC, SA, until convergence or with a time limit), the Pareto front as a plot, the scores
  and saving the submission JSON.

---

## 1. Blocked N-Queens – A*

### Problem

An N×N board with some blocked squares. Place N queens on free squares so that
no two share a row, column or diagonal.
The input uses the ASP competition format (`num(i).`, `block(i,j).`), the output is `queen(i,j).`

### Modelling for A*

| | |
|---|---|
| **State** | the columns of the queens in rows 0..k−1 |
| **Initial state** | empty board (k = 0) |
| **Action** | place a queen in row k, on a free square that is not attacked |
| **Cost** | 1 per queen → g(s) = k |
| **Goal** | k = N |

A* always expands the node with the smallest `f = g + h`.
Since every solution has the same cost N, the heuristic does not change *which* solution is found,
only *how fast* it is found. A heuristic is admissible when `h(s) ≤ h*(s)`, where
`h*(s) = N − k` if `s` can still be completed, or `∞` if it cannot.

### Heuristics

`R` = rows that are still empty, `free(r)` = free squares (not blocked, not attacked) in row r.

| | Heuristic | Formula | Admissible? |
|---|---|---|---|
| **h1** | Queens left to place | `N − k` | Yes (= h* when a solution exists). But f = N for every node, so it gives no guidance: A* becomes BFS. |
| **h2** | Lost squares in the empty rows | `Σ_{r∈R} (N − free(r))` | **No**. E.g. 1 row left with N−1 squares taken → h2 = N−1 > 1. But it prefers placements that leave the most room (least-constraining). |
| **h3** | Forward checking | `∞` if some `free(r) = 0`, otherwise `N − k` | Yes: `∞` only when the state really has no solution. |

### Results (expanded nodes, limit 50 000)

| Instance | h1 | h2 * | h3 | **h4** |
|---|---|---|---|---|
| ASP example 4×4 | 10 | 4 | 8 | **4** |
| N=8, 20% blocked | 688 | 41 | 284 | **16** |
| N=12, 25% | > 50 000 | 161 | 28 402 | **100** |
| N=16, 25% | > 50 000 | 2 396 | > 50 000 | **397** |
| N=20, 30% | > 50 000 | 1 858 | > 50 000 | **1 012** |
| N=24, 30% | > 50 000 | 19 310 | > 50 000 | **8 023** |
| N=10, no solution | 4 399 | 4 399 | 1 745 | **0** |

\* not admissible. The ASP competition instances can no longer be downloaded, so the instances
are generated with a seed: a solution is hidden first and only other squares are blocked,
so every instance is guaranteed to have a solution.

What the results show:
- **h1** can't tell nodes apart (constant f) and gets stuck already at N = 12.
- **h3** helps a little because it drops dead branches (21 797 pruned at N = 12), but the expansion order is still BFS.
- **h2** is much faster because it steers the search towards states with more room. But it is not admissible and it can't recognise a state with no solution: on the unsolvable N=10 it expands 4 399 nodes.

### h4 – the proposed admissible heuristic

From the results: **pruning (h3) is safe**, while **guidance (h2) is fast**.
h4 combines both without breaking admissibility.

**Relaxation:** drop the diagonal rule for the remaining queens, so they become *rooks*.
If not even rooks can be placed (no *matching* row → free column, checked with Kuhn's algorithm),
then the queens can't be placed either:

```
h4(s) = ∞        if some free(r) = 0 or there is no row → column matching
h4(s) = N − k    otherwise
ties (equal f) are broken with h2
```

- **Admissible:** `∞` is returned only when the relaxed problem has no solution, so the original has none either.
  In every other case `h4 = N − k = h*`. The optimal solution of a relaxed problem
  never costs more than the original problem.
- **Consistent:** for every child s', `h4(s) = 1 + h4(s')` or `h4(s') = ∞`.
- **h2 as tie-break** only orders nodes with equal f, so it does not affect admissibility.

h4 is the best or tied for best on every instance (on the 4×4 example it ties with h2: 4 nodes),
and it recognises the unsolvable board without expanding a single node.

**Where does h4's speed come from? (ablation: parts switched on and off one at a time, expanded nodes)**

| Instance | h3 | h4 without tie-break | h3 + h2 tie-break | h4 |
|---|---|---|---|---|
| Example 4×4 | 8 | 7 | 4 | 4 |
| N=8 | 284 | 232 | 18 | 16 |
| N=12 | 28 402 | 17 167 | 121 | 100 |
| N=16 | > 50 000 | > 50 000 | 533 | 397 |
| N=20 | > 50 000 | > 50 000 | 1 087 | 1 012 |
| N=24 | > 50 000 | > 50 000 | 8 432 | 8 023 |
| N=10, no solution | 1 745 | **0** | 1 745 | **0** |

- **Most of the gain comes from the h2 tie-break.** It orders nodes with equal f, and goes from
  28 402 to 121 nodes on N=12.
- **The rook matching helps less on solvable instances** (121 → 100 on N=12, 533 → 397 on N=16),
  but it is what recognises the unsolvable board immediately (1 745 → 0).
- Both parts keep admissibility: the matching returns ∞ only for states that truly have no solution,
  and the tie-break does not change f.

```bash
python3 blocked_queens_astar.py                         # all instances
python3 blocked_queens_astar.py --n 16 --block 0.25 --seed 3
python3 blocked_queens_astar.py --file instance.lp      # ASP format
```

---

## 2. SAT – Wedding seating

### Problem

100 guests, 10 tables with 10 chairs each.
- a list **K** of pairs that must *not* sit together;
- a list **B** of pairs that *must* sit together;
- at every table the difference men − women is at most ±3.

### Variables

```
x(g,t) = true  ⇔  guest g sits at table t        g = 1..100, t = 1..10
```

1 000 variables. The gender `M` (men) and `F` (women) is given, so it is not a variable.

### SAT formula

**F = C1 ∧ C2 ∧ C3 ∧ C4 ∧ C5 ∧ C6**

| | Constraint | Formula |
|---|---|---|
| C1 | every guest sits somewhere | `∧_g ( x(g,1) ∨ x(g,2) ∨ … ∨ x(g,10) )` |
| C2 | at most one table | `∧_g ∧_{t<u} ( ¬x(g,t) ∨ ¬x(g,u) )` |
| C3 | at most 10 per table | `∧_t  Σ_g x(g,t) ≤ 10` |
| C4 | gender balance | `∧_t  \| Σ_{g∈M} x(g,t) − Σ_{g∈F} x(g,t) \| ≤ 3` |
| C5 | pairs that can't sit together | `∧_{(a,b)∈K} ∧_t ( ¬x(a,t) ∨ ¬x(b,t) )` |
| C6 | pairs that sit together | `∧_{(a,b)∈B} ∧_t ( x(a,t) ↔ x(b,t) )` = `(¬x(a,t) ∨ x(b,t)) ∧ (x(a,t) ∨ ¬x(b,t))` |

**Why C3 gives exactly 10:** 100 guests, each at exactly one table (C1, C2),
10 tables with ≤ 10 → every table has exactly 10.

**C4 as CNF:** when a table has exactly 10 people, `B` men and `G` women, `B + G = 10`, so
`|B − G| ≤ 3 ⇔ |2B − 10| ≤ 3 ⇔ 4 ≤ B ≤ 6`. So it is enough to require:

```
Σ_{g∈M} x(g,t) ≤ 6    and    Σ_{g∈F} x(g,t) ≤ 6        for every t
```

(`G ≤ 6` ⇔ `B ≥ 4`.) In general the bound is `⌊(10 + 3) / 2⌋ = 6`.

**"At most k" in CNF – sequential counter (Sinz 2005).** For `x1..xn ≤ k`
we add helper variables `s(i,j)` = "among the first i, at least j are true":

```
¬x1 ∨ s(1,1)                         ¬s(1,j)                 for 1 < j ≤ k
¬xi ∨ s(i,1)                         ¬s(i−1,1) ∨ s(i,1)
¬xi ∨ ¬s(i−1,j−1) ∨ s(i,j)           ¬s(i−1,j) ∨ s(i,j)      for 1 < j ≤ k
¬xi ∨ ¬s(i−1,k)                      (if k are already true, xi can't be)
¬xn ∨ ¬s(n−1,k)
```

This gives O(n·k) clauses, instead of the `C(n, k+1)` clauses of the naive encoding
(for 100 choose 11 that would be ≈ 1.4·10¹⁴).

**C7 – symmetry breaking:** the tables are interchangeable, so we add `x(1,1)` (the first guest sits at the first table).
This does not change whether a solution exists.

### Size (400 conflicts, 25 together pairs)

| Group | Clauses |
|---|---|
| C1 | 100 |
| C2 | 4 500 |
| C3 | 20 690 |
| C4 | 12 620 |
| C5 | 4 000 |
| C6 | 500 |
| C7 | 1 |
| **Total** | **42 411 clauses, 16 780 variables** (1 000 x + 15 780 helpers) |

### Solving

The formula is solved with a **CDCL solver** written in the program (watched literals,
1-UIP clause learning, VSIDS, Luby restarts, phase saving). With `--dimacs`
the formula is saved in the standard DIMACS format, so any other solver (e.g. MiniSat) can solve it too.
The model is decoded and every constraint is checked again separately.

| Instance | Result | Time |
|---|---|---|
| seed 1: 400 conflicts, 25 together | SAT, 1 conflict | 0.06 s |
| seed 7: 1 200 conflicts, 40 together | SAT, 111 conflicts | 0.21 s |
| `--unsat`: 7 men must sit together | UNSAT (> 6 men) | 0.04 s |

The instance is generated with a seed and is guaranteed to have a solution: a valid seating is made first in secret,
the "together" pairs are taken from within its tables and the conflicts from different tables.

```bash
python3 seating_sat.py                                # seed 1
python3 seating_sat.py --seed 7 --conflicts 1200 --together 40
python3 seating_sat.py --dimacs wedding.cnf           # save the formula
python3 seating_sat.py --unsat
```

---

## 3. Killer Sudoku – Constraint Programming

### Problem

A Sudoku where the grid is split into **cages**: the digits inside a cage are all different
and add up to the given sum. Usually there are no given digits (or only a few).

### CSP model

| | |
|---|---|
| **Variables** | `X[r][c]`, 81 cells |
| **Domain** | `{1..9}` |
| **Constraints** | `AllDifferent` on 9 rows, 9 columns, 9 boxes 3×3 |
| | for every cage: `AllDifferent(cage)` and `Σ cage = S` |

### Algorithm: backtracking + propagation

Four levels are compared:

| | What is added |
|---|---|
| **BT** | plain backtracking: constraints are checked only against assigned cells (including the sum bounds) |
| **FC** | **forward checking**: after an assignment the value is removed from the neighbours' domains, and the other cells of the cage keep only values with which the sum can still be reached |
| **FC+MRV** | + **MRV**: pick the cell with the smallest domain, ties broken by *degree* (more unassigned neighbours) |
| **MAC** | + full propagation to a fixpoint after every assignment: naked singles, hidden singles (a digit has only one place in a row/column/box) and **GAC on the cage sum** (a value stays only if there is a valid way to fill the cage with it) |

### Results

Two puzzles generated by the program (`--generate`); both are checked to have a **unique solution**.

| | Easy (32 cages, ≤ 4 cells) | | Hard (29 cages, up to 6 cells) | |
|---|---|---|---|---|
| | nodes | time | nodes | time |
| BT | 15 036 | 0.07 s | > 200 000 | stopped |
| FC | 1 175 | 0.02 s | 90 720 | 1.5 s |
| FC+MRV | 443 | 0.02 s | 9 470 | 0.5 s |
| **MAC** | **1** | 0.01 s | **4** | 0.1 s |

On Easy, MAC finds the solution by propagation alone, without any branching.
On Hard the large cages (e.g. 6 cells summing to 31) give much less information than small ones,
so BT gets stuck, while GAC on the sums is enough for the search to finish in 4 nodes.

### Puzzle from sudoku.com/killer (Hard level)

The assignment links sudoku.com, so we also solved a real puzzle from the site,
level **Hard**: 34 cages and 10 given digits. The puzzle was copied from the screen into
[3_killer_sudoku/sudoku_com_hard.txt](3_killer_sudoku/sudoku_com_hard.txt): 9 lines of letters
(one letter per cage), then the sums, then the given digits as `r<row>c<column>=<digit>`:

```
ABBCDDEEF
AGGCHHIIF
...
A=11 B=4 C=13 D=13 ...
r1c2=3 r2c7=8 r3c6=6 ...
```

Checking the copy: the cage sums add up to exactly 405, the cages cover all 81 cells,
and the solver finds **exactly one solution**. A wrongly copied cage usually gives zero or several solutions.

| | nodes | backtracks | time |
|---|---|---|---|
| BT | 564 | 492 | 0.003 s |
| FC | 106 | 77 | 0.002 s |
| FC+MRV | 74 | 4 | 0.004 s |
| **MAC** | **1** | 0 | 0.003 s |

```
5 3 1 | 8 4 9 | 6 7 2
6 4 9 | 5 7 2 | 8 3 1
8 2 7 | 1 3 6 | 5 4 9
------+-------+------
4 9 6 | 3 2 8 | 1 5 7
2 1 8 | 4 5 7 | 3 9 6
7 5 3 | 9 6 1 | 2 8 4
------+-------+------
9 6 2 | 7 8 3 | 4 1 5
1 8 5 | 2 9 4 | 7 6 3
3 7 4 | 6 1 5 | 9 2 8
```

This puzzle is easier for the solver than the generated "Hard", because it has 10 given digits
and many cages with 1–2 cells (e.g. `1`, `2`, `5`, `7` in a single cell). MAC solves it by propagation alone, without branching.

```bash
python3 killer_sudoku_csp.py                 # easy + hard, all four levels
python3 killer_sudoku_csp.py --mode MAC
python3 killer_sudoku_csp.py --file sudoku_com_hard.txt
python3 killer_sudoku_csp.py --generate 5    # new puzzle with a unique solution
```

---

## 4. Torso Decompositions – Local Search

### Problem (ESA SpOC-3, GECCO 2024)

Given an undirected graph with n nodes. A solution is `x = [p1, …, pn, t]`: a **permutation** of the nodes and a threshold `t`.

1. The permutation directs the edges: `u → v` if u comes before v.
2. From left to right: the "later" neighbours of each node become a clique (new edges are added, *fill-in*).
3. **Torso** = the last n − t nodes. **Width** = the largest out-degree inside the torso.

**Two objectives:** `t` as small as possible (torso as large as possible) and the width as small as possible.
Up to 20 solutions are submitted. **Score = −hypervolume** (reference point (n, n)), lower is better.
If any node has out-degree > 500, the width counts as 501.

| Graph | n | edges |
|---|---|---|
| easy | 1 357 | 2 280 |
| medium | 1 399 | 13 799 |
| hard | 2 426 | 253 895 |

### Representation and objective function

- **Solution:** a permutation of the nodes.
- **Evaluation:** the elimination game, with a trick: the clique of `u` is given only to its earliest node `m`,
  and the rest of the clique is created when `m` is eliminated. The filled graph comes out the same,
  but the work is O(fill) instead of O(d²). Time: 4 ms (easy), 6 ms (medium), 40 ms (hard).
- **One permutation gives the whole front:** for every t, `W(t) = max outdeg[t:]`. So we don't choose t, we
  minimise the area under the curve:

```
cost(p) = Σ_t W(t)  =  n·n − Hypervolume(curve of p, reference point (n, n))
```

  This turns the two-objective problem into a single number without losing information.
- **Archive:** for every width w we keep the smallest t ever seen (from every evaluated permutation).
  At the end the 20 points with the largest hypervolume are picked (greedy selection).

**Note:** the fill-in caused by nodes outside the torso does not depend on their order. The torso of a set S
is always S plus the edges between nodes of S that are connected by a path outside S.
So what matters is **which** nodes are in the torso and the **order inside** it.

### Algorithms

| | |
|---|---|
| **Greedy (start)** | *min-degree* order: always eliminate the node with the smallest current degree (the classic heuristic for treewidth) |
| **Neighbourhood** | take one node and put it in another position. **70% targeted:** pick a random t and take the "bottleneck" node (outdeg = W(t)), then move it a bit later (lowers its outdeg) or earlier (out of the torso). **30% random.** |
| **Hill Climbing** | only accept a move that doesn't make the cost worse (sideways moves on plateaus are allowed). Stops after 2000 iterations in a row without improvement. |
| **Simulated Annealing** | a worse move is accepted with probability `e^(−Δ/T)`. `T0` is chosen so that the *median* worse move is accepted 10% of the time. 150 moves per temperature, then `T = 0.95·T`. Stops when `T < 10⁻⁴·T0` or when no move is accepted at a temperature. If the cost goes 2% above the best, it goes back to the best. |

### Results (each algorithm until convergence, seed 0)

HC stops after 2000 iterations without improvement, SA when it has cooled down.
On hard, HC was stopped by a 40-minute safety cap (`--max-time 2400`) before it converged.

Scores (−hypervolume, lower is better; in brackets: % of the n × n box):

| Graph | Greedy | Hill Climbing | Simulated Annealing | **Submitted** |
|---|---|---|---|---|
| easy | −1 811 845 (98.39%) | −1 824 319 (99.07%), 6 min | −1 812 505 (98.43%), 34 s | **−1 824 319** |
| medium | −1 602 816 (81.89%) | −1 681 757 (85.93%), 39 min | −1 603 911 (81.95%), 3 min | **−1 681 757** |
| hard | −4 793 112 (81.44%) | −5 398 087 (91.72%), 40 min (cap) | −5 398 862 (91.73%), 20 min | **−5 425 157** (92.18%) |

The submitted 20 points are picked from all runs together, which is why hard is better than HC or SA alone.
On easy only 18 points are submitted: the maximum width is 17, so there are only 18 different widths (0–17).

Interpretation:
- **HC is the strongest on all three graphs.** It runs for hundreds of thousands of moves (276 000 on easy,
  314 000 on medium) and keeps improving slowly, while SA's cooling schedule ends after ~27 000 moves.
- **SA** catches up with HC only on hard, where each move is expensive (40 ms) and HC also had a limited number of moves.
- **easy:** the maximum width drops from 22 (greedy) to 17.
- **medium:** the end of the graph is almost a clique, but HC still reduces the widths of the mid-sized torsos (e.g. a torso of 567 nodes has width 168).
- **hard:** greedy leaves width ≈ 499 for every large torso; after the search a torso of 2 032 nodes has width 275.

The fronts and the 20 submission vectors are in [4_torso/results/](4_torso/results/)
(`*_submission.json` for submission, `*_log.txt` = the full output).

```bash
python3 torso_local_search.py easy --out results/easy_submission.json   # until convergence
python3 torso_local_search.py hard --max-time 2400 --out results/hard_submission.json   # with a safety cap
python3 torso_local_search.py hard --time 60                             # or a fixed time per algorithm
```
