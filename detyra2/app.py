"""
Detyra 2 - graphical interface for the presentation (Tkinter)
=============================================================

One window, four tabs. Every tab calls the solvers in the task folders, so what
runs on screen is exactly the code of the console programs:

  1. Blocked N-Queens      -> 1_blocked_queens/blocked_queens_astar.py   (A*)
  2. SAT seating           -> 2_sat_seating/seating_sat.py               (CNF + CDCL)
  3. Killer Sudoku         -> 3_killer_sudoku/killer_sudoku_csp.py       (CSP)
  4. Torso Decompositions  -> 4_torso/torso_local_search.py              (HC, SA)

Solvers run in a background thread, so the window never freezes.

Run:  python3 detyra2/app.py
"""

import json
import math
import os
import queue
import random
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
for folder in ("1_blocked_queens", "2_sat_seating", "3_killer_sudoku", "4_torso"):
    sys.path.insert(0, os.path.join(HERE, folder))

import blocked_queens_astar as bq                              # noqa: E402
import seating_sat as sat                                      # noqa: E402
import killer_sudoku_csp as ks                                 # noqa: E402
import torso_local_search as tl                                # noqa: E402

BG = "#ffffff"
FG = "#1d1d1f"
MUTED = "#6b7280"
BLUE = "#1f5fbf"
ORANGE = "#d9622b"
GREEN = "#1d8a5b"
RED = "#c62828"
GRID = "#d5dbe3"
PAD = 8
FONT = ("Helvetica", 12)
MONO = ("Menlo", 11)


def text_widget(parent, height=10, width=40):
    frame = ttk.Frame(parent)
    t = tk.Text(frame, height=height, width=width, wrap="word", bg=BG, fg=FG,
                font=MONO, relief="solid", borderwidth=1, insertbackground=FG)
    sy = ttk.Scrollbar(frame, orient="vertical", command=t.yview)
    t.configure(yscrollcommand=sy.set)
    t.grid(row=0, column=0, sticky="nsew")
    sy.grid(row=0, column=1, sticky="ns")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    t.configure(state="disabled")
    return frame, t


def write(t, text, append=False):
    t.configure(state="normal")
    if not append:
        t.delete("1.0", "end")
    t.insert("end", text)
    t.see("end")
    t.configure(state="disabled")


def make_tree(parent, columns, widths, height=8):
    frame = ttk.Frame(parent)
    tree = ttk.Treeview(frame, columns=[c for c in columns], show="headings", height=height)
    for c, w in zip(columns, widths):
        tree.heading(c, text=c)
        tree.column(c, width=w, anchor="w" if w > 120 else "e", stretch=w > 120)
    sy = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    tree.configure(yscrollcommand=sy.set)
    tree.grid(row=0, column=0, sticky="nsew")
    sy.grid(row=0, column=1, sticky="ns")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    return frame, tree


def fmt(n):
    return f"{n:,}"


class App:
    def __init__(self, root):
        self.root = root
        root.title("Informed Search, CSP, SAT, Local Search – Detyra 2")
        root.geometry("1360x860")
        root.minsize(1100, 720)
        self.q = queue.Queue()
        root.after(40, self._poll)

        self.nb = ttk.Notebook(root)
        self.nb.pack(fill="both", expand=True, padx=PAD, pady=PAD)
        self.tabs = []
        for title, cls in (("1. Blocked N-Queens (A*)", QueensTab),
                           ("2. SAT Seating", SatTab),
                           ("3. Killer Sudoku (CSP)", KillerTab),
                           ("4. Torso (Local Search)", TorsoTab)):
            frame = ttk.Frame(self.nb, padding=PAD)
            self.nb.add(frame, text=title)
            self.tabs.append(cls(self, frame))

    # thread -> GUI messages (Tk widgets may only be touched by the main thread)
    def post(self, fn, *args):
        self.q.put((fn, args))

    def _poll(self):
        try:
            while True:
                fn, args = self.q.get_nowait()
                fn(*args)
        except queue.Empty:
            pass
        self.root.after(40, self._poll)

    def run_bg(self, fn):
        threading.Thread(target=fn, daemon=True).start()


# =========================================================== 1. N-Queens
def _h3_tiebreak(board, state, free):
    if any(len(x) == 0 for x in free):
        return bq.INF, 0
    return board.n - len(state), sum(board.n - len(x) for x in free)


def _h4_no_tiebreak(board, state, free):
    if any(len(x) == 0 for x in free) or not bq.has_rook_matching(free):
        return bq.INF, 0
    return board.n - len(state), 0


QUEEN_HEURISTICS = [
    ("h1", "h1  remaining queens  N − k", bq.h1_remaining, "yes"),
    ("h2", "h2  unusable squares in empty rows", bq.h2_blocked_squares, "NO"),
    ("h3", "h3  forward checking (∞ on empty row)", bq.h3_forward_check, "yes"),
    ("h4", "h4  rook relaxation + h2 tie-break", bq.h4_rook_relaxation, "yes"),
    ("h3+tb", "ablation: h3 + h2 tie-break", _h3_tiebreak, "yes"),
    ("h4-tb", "ablation: h4 without tie-break", _h4_no_tiebreak, "yes"),
]


class QueensTab:
    SIZE = 500

    def __init__(self, app, f):
        self.app = app
        self.instances = {name: (n, blocked) for name, n, blocked in bq.builtin_instances()}
        self.solutions = {}
        self.anim_job = None
        self.n, self.blocked = 8, set()

        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.cv = tk.Canvas(left, width=self.SIZE + 2, height=self.SIZE + 2, bg=BG, highlightthickness=0)
        self.cv.pack()
        self.status = ttk.Label(left, text="", font=FONT, wraplength=self.SIZE)
        self.status.pack(anchor="w", pady=(6, 0))
        ttk.Label(left, text="Q = queen   grey hatched = blocked square", foreground=MUTED).pack(anchor="w")

        ctl = ttk.Frame(f)
        ctl.pack(side="left", fill="both", expand=True, padx=(PAD * 2, 0))

        inst = ttk.LabelFrame(ctl, text="Instance", padding=PAD)
        inst.pack(fill="x")
        self.inst = tk.StringVar(value=list(self.instances)[1])
        cb = ttk.Combobox(inst, textvariable=self.inst, state="readonly", width=34,
                          values=list(self.instances) + ["random board (settings →)"])
        cb.grid(row=0, column=0, columnspan=2, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.load())
        rnd = ttk.Frame(inst)
        rnd.grid(row=0, column=2, sticky="w", padx=PAD)
        self.rn = tk.IntVar(value=14)
        self.rblock = tk.DoubleVar(value=0.25)
        self.rseed = tk.IntVar(value=1)
        for i, (lbl, var, a, b, inc) in enumerate((("N", self.rn, 4, 30, 1),
                                                    ("blocked", self.rblock, 0, 0.6, 0.05),
                                                    ("seed", self.rseed, 0, 999, 1))):
            ttk.Label(rnd, text=lbl).grid(row=0, column=2 * i, padx=(6, 2))
            ttk.Spinbox(rnd, textvariable=var, from_=a, to=b, increment=inc, width=5).grid(row=0, column=2 * i + 1)
        ttk.Button(inst, text="Load ASP file…", command=self.load_file).grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Button(inst, text="Apply", command=self.load).grid(row=1, column=1, sticky="w", pady=(6, 0))

        hs = ttk.LabelFrame(ctl, text="Heuristics to run", padding=PAD)
        hs.pack(fill="x", pady=PAD)
        self.use = {}
        for i, (key, label, _, adm) in enumerate(QUEEN_HEURISTICS):
            v = tk.BooleanVar(value=key in ("h1", "h2", "h3", "h4"))
            self.use[key] = v
            ttk.Checkbutton(hs, text=label + ("" if adm == "yes" else "   (not admissible)"),
                            variable=v).grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 18))
        lim = ttk.Frame(hs)
        lim.grid(row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))
        ttk.Label(lim, text="Stop after").pack(side="left")
        self.limit = tk.IntVar(value=50000)
        ttk.Spinbox(lim, textvariable=self.limit, from_=1000, to=500000, increment=10000,
                    width=8).pack(side="left", padx=4)
        ttk.Label(lim, text="expansions").pack(side="left")
        self.run_btn = ttk.Button(hs, text="▶  Run A*", command=self.run)
        self.run_btn.grid(row=4, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        tf, self.tree = make_tree(ctl, ("heuristic", "admissible", "expanded", "generated", "pruned",
                                        "max frontier", "time s", "result"),
                                  (250, 80, 80, 80, 70, 90, 70, 150), height=7)
        tf.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", self.select_row)
        ttk.Label(ctl, text="Click a row to show that heuristic's solution on the board.",
                  foreground=MUTED).pack(anchor="w")

        an = ttk.LabelFrame(ctl, text="Animate the search (shows each expanded state in order)", padding=PAD)
        an.pack(fill="x", pady=(PAD, 0))
        self.anim_h = tk.StringVar(value="h4")
        ttk.Combobox(an, textvariable=self.anim_h, values=[k for k, *_ in QUEEN_HEURISTICS],
                     state="readonly", width=7).pack(side="left")
        ttk.Label(an, text="  speed").pack(side="left")
        self.speed = tk.IntVar(value=60)
        ttk.Scale(an, from_=5, to=400, variable=self.speed, orient="horizontal", length=140).pack(side="left")
        ttk.Label(an, text="ms/step  ").pack(side="left")
        self.anim_btn = ttk.Button(an, text="▶  Animate", command=self.animate)
        self.anim_btn.pack(side="left")
        ttk.Button(an, text="Stop", command=self.stop_anim).pack(side="left", padx=4)

        self.explain = ttk.Label(
            ctl, foreground=FG, justify="left", wraplength=640,
            text="State = queens in rows 0..k−1, one per row.  f = g + h with g = k.  Every solution costs N,"
                 " so h decides how fast, not which solution.  h4: if the empty rows cannot even be matched to"
                 " distinct free columns (queens relaxed to rooks), the state is dead (h = ∞); otherwise"
                 " h = N − k, ties broken by h2. Admissible because the relaxation never overestimates.")
        self.explain.pack(anchor="w", pady=(PAD, 0))
        self.load()

    # ---- board ----
    def load(self):
        self.stop_anim()
        name = self.inst.get()
        if name in self.instances:
            self.n, self.blocked = self.instances[name]
        else:
            n = max(4, min(30, int(self.rn.get())))
            self.n, self.blocked = n, bq.generate(n, float(self.rblock.get()), int(self.rseed.get()))
        self.solutions = {}
        self.tree.delete(*self.tree.get_children())
        self.draw(())
        self.status.config(text=f"N = {self.n}, blocked squares = {len(self.blocked)}")

    def load_file(self):
        path = filedialog.askopenfilename(title="ASP instance (num/block facts)")
        if not path:
            return
        with open(path) as fh:
            n, blocked = bq.parse_asp(fh.read())
        name = os.path.basename(path)
        self.instances[name] = (n, blocked)
        self.inst.set(name)
        self.load()

    def draw(self, state, f=None):
        cv, n = self.cv, self.n
        cs = self.SIZE // n
        cv.delete("all")
        for r in range(n):
            for c in range(n):
                x, y = 1 + c * cs, 1 + r * cs
                light = (r + c) % 2 == 0
                cv.create_rectangle(x, y, x + cs, y + cs, outline=GRID,
                                    fill="#f7f8fa" if light else "#e9edf3")
                if (r, c) in self.blocked:
                    cv.create_rectangle(x, y, x + cs, y + cs, fill="#7b8494", stipple="gray50", outline=GRID)
        for r, c in enumerate(state):
            x, y = 1 + c * cs + cs / 2, 1 + r * cs + cs / 2
            cv.create_oval(x - cs * .38, y - cs * .38, x + cs * .38, y + cs * .38, fill=BLUE, outline="")
            cv.create_text(x, y, text="Q", fill="white", font=("Helvetica", max(8, int(cs * .42)), "bold"))
        if f is not None and len(state) < n:
            y = 1 + len(state) * cs
            cv.create_rectangle(1, y, 1 + n * cs, y + cs, outline=ORANGE, width=2)

    # ---- run ----
    def run(self):
        self.stop_anim()
        board = bq.Board(self.n, self.blocked)
        keys = [k for k, *_ in QUEEN_HEURISTICS if self.use[k].get()]
        if not keys:
            return
        self.tree.delete(*self.tree.get_children())
        self.solutions = {}
        self.run_btn.config(state="disabled")
        limit = int(self.limit.get())

        def work():
            for key, label, fn, adm in QUEEN_HEURISTICS:
                if key not in keys:
                    continue
                self.app.post(self.status.config, {"text": f"running {key} …"})
                t0 = time.perf_counter()
                sol, st = bq.astar(board, fn, limit)
                dt = time.perf_counter() - t0
                if sol is not None:
                    res = "solved"
                elif st.get("cutoff"):
                    res = f"stopped (> {fmt(limit)})"
                else:
                    res = "no solution"
                self.app.post(self.add_row, key, label, adm, st, dt, res, sol)
            self.app.post(self.done)

        self.app.run_bg(work)

    def add_row(self, key, label, adm, st, dt, res, sol):
        self.solutions[key] = sol
        self.tree.insert("", "end", iid=key, values=(label, adm, fmt(st["expanded"]), fmt(st["generated"]),
                                                     fmt(st["pruned"]), fmt(st["max_frontier"]),
                                                     f"{dt:.3f}", res))
        if sol is not None:
            self.draw(sol)

    def done(self):
        self.run_btn.config(state="normal")
        solved = [k for k, s in self.solutions.items() if s is not None]
        if solved:
            sol = self.solutions[solved[-1]]
            self.draw(sol)
            self.status.config(text="Solution: " + " ".join(f"queen({r + 1},{c + 1})." for r, c in enumerate(sol)))
        else:
            self.status.config(text="No heuristic found a solution (see the result column).")

    def select_row(self, _e):
        sel = self.tree.selection()
        if sel and self.solutions.get(sel[0]) is not None:
            self.draw(self.solutions[sel[0]])

    # ---- animation ----
    def animate(self):
        self.stop_anim()
        key = self.anim_h.get()
        fn = next(f for k, _, f, _ in QUEEN_HEURISTICS if k == key)
        frames = []
        board = bq.Board(self.n, self.blocked)

        def rec(state, f):
            if len(frames) < 3000:
                frames.append((state, f))

        self.anim_btn.config(state="disabled")
        limit = min(int(self.limit.get()), 20000)       # read Tk variables in the main thread

        def work():
            sol, st = bq.astar(board, fn, limit, on_expand=rec)
            if sol is not None:
                frames.append((sol, None))
            self.app.post(self.play, frames, 0, key, st)

        self.app.run_bg(work)

    def play(self, frames, i, key, st):
        self.anim_btn.config(state="normal")
        if i >= len(frames):
            more = " (only the first 3,000 are shown)" if st["expanded"] > 3000 else ""
            self.status.config(text=f"{key}: {fmt(st['expanded'])} expansions{more}.")
            return
        state, f = frames[i]
        self.draw(state, f)
        if f is None:
            self.status.config(text=f"{key}: goal reached after {fmt(st['expanded'])} expansions.")
            return
        self.status.config(text=f"{key}: expansion {i + 1}   depth k = {len(state)}   f = {f:g}")
        self.anim_job = self.app.root.after(int(self.speed.get()), self.play, frames, i + 1, key, st)

    def stop_anim(self):
        if self.anim_job:
            self.app.root.after_cancel(self.anim_job)
            self.anim_job = None


# =========================================================== 2. SAT
FORMULA = """x(g,t) = guest g sits at table t      (100 x 10 = 1,000 variables)

C1  every guest has a table      x(g,1) ∨ … ∨ x(g,10)
C2  at most one table            ¬x(g,t) ∨ ¬x(g,u)          t < u
C3  at most 10 per table         Σg x(g,t) ≤ 10             (sequential counter)
C4  gender balance               men(t) ≤ 6 and women(t) ≤ 6
                                 (10 per table, so |M − W| ≤ 3 ⇔ 4 ≤ M ≤ 6)
C5  conflict pair (a,b)          ¬x(a,t) ∨ ¬x(b,t)          every t
C6  together pair (a,b)          (¬x(a,t) ∨ x(b,t)) ∧ (x(a,t) ∨ ¬x(b,t))
C7  symmetry breaking            x(1,1)
"""


class SatTab:
    W, H = 760, 470

    def __init__(self, app, f):
        self.app = app
        self.table = {}
        self.gender = []
        self.conflicts, self.together = [], []

        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.cv = tk.Canvas(left, width=self.W, height=self.H, bg=BG, highlightthickness=0)
        self.cv.pack()
        self.cv.bind("<Button-1>", self.click)
        ttk.Label(left, text="Blue = man, pink = woman. Click a guest: red rings = must NOT sit with them,"
                             " green rings = must sit with them.", foreground=MUTED,
                  wraplength=self.W).pack(anchor="w")
        lf, self.formula = text_widget(left, height=11, width=90)
        lf.pack(fill="x", pady=(PAD, 0))
        write(self.formula, FORMULA)

        ctl = ttk.Frame(f)
        ctl.pack(side="left", fill="both", expand=True, padx=(PAD * 2, 0))
        p = ttk.LabelFrame(ctl, text="Instance", padding=PAD)
        p.pack(fill="x")
        self.seed = tk.IntVar(value=1)
        self.nconf = tk.IntVar(value=400)
        self.ntog = tk.IntVar(value=25)
        for i, (lbl, var, a, b, inc) in enumerate((("seed", self.seed, 0, 999, 1),
                                                    ("conflict pairs", self.nconf, 0, 2000, 50),
                                                    ("together pairs", self.ntog, 0, 60, 5))):
            ttk.Label(p, text=lbl).grid(row=i, column=0, sticky="w")
            ttk.Spinbox(p, textvariable=var, from_=a, to=b, increment=inc, width=7).grid(row=i, column=1, sticky="w")
        self.unsat = tk.BooleanVar(value=False)
        ttk.Checkbutton(p, text="UNSAT demo: 7 men must sit together", variable=self.unsat).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        b = ttk.Frame(p)
        b.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.solve_btn = ttk.Button(b, text="▶  Build formula and solve", command=self.solve)
        self.solve_btn.pack(side="left")
        ttk.Button(b, text="Save DIMACS…", command=self.save_dimacs).pack(side="left", padx=6)

        tf, self.tree = make_tree(ctl, ("clause group", "clauses"), (230, 90), height=8)
        tf.pack(fill="x", pady=PAD)
        lf2, self.log = text_widget(ctl, height=14, width=48)
        lf2.pack(fill="both", expand=True)
        self.draw()

    def build(self):
        gender, conflicts, together = sat.generate(int(self.seed.get()), int(self.nconf.get()), int(self.ntog.get()))
        if self.unsat.get():
            men = [g for g in range(sat.GUESTS) if gender[g] == "M"][:7]
            together = together + [(men[0], m) for m in men[1:]]
        return gender, conflicts, together

    def solve(self):
        self.solve_btn.config(state="disabled")
        write(self.log, "building the CNF …\n")
        self.table = {}
        self.draw()
        gender, conflicts, together = self.build()       # read Tk variables in the main thread
        unsat_demo = self.unsat.get()

        def work():
            cnf = sat.build_formula(gender, conflicts, together)
            t0 = time.perf_counter()
            solver = sat.CDCL(cnf.n_vars, cnf.clauses)
            res = solver.solve()
            dt = time.perf_counter() - t0
            table, errors = ({}, None)
            if res:
                table, errors = sat.verify(sat.decode(solver.model()), gender, conflicts, together)
            self.app.post(self.show, gender, conflicts, together, cnf, res, dt, solver.stats, table, errors,
                          unsat_demo)

        self.app.run_bg(work)

    def show(self, gender, conflicts, together, cnf, res, dt, st, table, errors, unsat_demo):
        self.solve_btn.config(state="normal")
        self.gender, self.conflicts, self.together, self.table = gender, conflicts, together, table
        self.tree.delete(*self.tree.get_children())
        for name, cnt in cnf.groups.items():
            self.tree.insert("", "end", values=(name, fmt(cnt)))
        self.tree.insert("", "end", values=("TOTAL", fmt(len(cnf.clauses))))
        verdict = "SAT" if res else ("UNSAT" if res is False else "UNKNOWN")
        txt = (f"Guests: 100 ({gender.count('M')} men, {gender.count('F')} women)\n"
               f"Conflict pairs: {len(conflicts)}   together pairs: {len(together)}\n\n"
               f"Variables: {fmt(cnf.n_vars)}  (1,000 x(g,t) + {fmt(cnf.n_vars - 1000)} counter)\n"
               f"Clauses:   {fmt(len(cnf.clauses))}\n\n"
               f"CDCL result: {verdict} in {dt:.2f} s\n"
               f"decisions {fmt(st['decisions'])}, conflicts {fmt(st['conflicts'])}, "
               f"learned clauses {fmt(st['learned'])}, restarts {st['restarts']}\n\n")
        if res:
            txt += ("Independent check: " + ("all constraints satisfied ✓" if not errors else str(errors)) + "\n")
        elif res is False:
            txt += ("The solver PROVED that no seating exists.\n"
                    "Reason: a table can hold at most 6 men, but 7 men must sit together.\n"
                    if unsat_demo else "The solver proved that no seating exists.\n")
        write(self.log, txt)
        self.draw()

    def centers(self):
        out = []
        for t in range(10):
            cx = 80 + (t % 5) * 150
            cy = 120 + (t // 5) * 225
            out.append((cx, cy))
        return out

    def draw(self, focus=None):
        cv = self.cv
        cv.delete("all")
        friends = set()
        enemies = set()
        if focus is not None:
            friends = {b if a == focus else a for a, b in self.together if focus in (a, b)}
            enemies = {b if a == focus else a for a, b in self.conflicts if focus in (a, b)}
        for t, (cx, cy) in enumerate(self.centers()):
            people = sorted(g for g in self.table if self.table[g] == t)
            m = sum(self.gender[g] == "M" for g in people) if people else 0
            cv.create_oval(cx - 38, cy - 38, cx + 38, cy + 38, fill="#f1f3f6", outline=GRID, width=2)
            cv.create_text(cx, cy - 8, text=f"Table {t + 1}", font=("Helvetica", 11, "bold"), fill=FG)
            if people:
                cv.create_text(cx, cy + 10, text=f"{m}m / {len(people) - m}f", font=("Helvetica", 10), fill=MUTED)
            for i in range(10):
                ang = -1.5708 + i * 6.2832 / 10
                x, y = cx + 62 * math.cos(ang), cy + 62 * math.sin(ang)
                if i < len(people):
                    g = people[i]
                    fill = "#4a7bd0" if self.gender[g] == "M" else "#e07a9a"
                    ring, w = ("", 0)
                    if g == focus:
                        ring, w = (FG, 3)
                    elif g in enemies:
                        ring, w = (RED, 3)
                    elif g in friends:
                        ring, w = (GREEN, 3)
                    cv.create_oval(x - 14, y - 14, x + 14, y + 14, fill=fill, outline=ring, width=w,
                                   tags=(f"g{g}",))
                    cv.create_text(x, y, text=str(g + 1), fill="white", font=("Helvetica", 9, "bold"),
                                   tags=(f"g{g}",))
                else:
                    cv.create_oval(x - 14, y - 14, x + 14, y + 14, fill=BG, outline=GRID)
        if not self.table:
            cv.create_text(self.W / 2, self.H - 12, text="Press 'Build formula and solve' to seat the guests.",
                           fill=MUTED, font=FONT)
        elif focus is not None:
            bad = [e for e in enemies if self.table.get(e) == self.table.get(focus)]
            apart = [e for e in friends if self.table.get(e) != self.table.get(focus)]
            msg = (f"Guest {focus + 1} ({'man' if self.gender[focus] == 'M' else 'woman'}), table "
                   f"{self.table[focus] + 1}: {len(enemies)} conflicts (all at other tables: "
                   f"{'yes' if not bad else 'NO'}), {len(friends)} 'together' "
                   f"(all at the same table: {'yes' if not apart else 'NO'})")
            cv.create_text(self.W / 2, self.H - 12, text=msg, fill=FG, font=("Helvetica", 11))

    def click(self, e):
        for item in self.cv.find_overlapping(e.x - 1, e.y - 1, e.x + 1, e.y + 1):
            for tag in self.cv.gettags(item):
                if tag.startswith("g") and tag[1:].isdigit():
                    self.draw(int(tag[1:]))
                    return
        if self.table:
            self.draw()

    def save_dimacs(self):
        path = filedialog.asksaveasfilename(defaultextension=".cnf", initialfile="seating.cnf")
        if not path:
            return
        gender, conflicts, together = self.build()
        cnf = sat.build_formula(gender, conflicts, together)
        with open(path, "w") as fh:
            fh.write(cnf.dimacs([f"wedding seating, seed {self.seed.get()}",
                                 "x(g,t) = g*10 + t + 1  (g, t 0-based)"]))
        messagebox.showinfo("DIMACS", f"Saved {fmt(len(cnf.clauses))} clauses to\n{path}")


# =========================================================== 3. Killer Sudoku
class KillerTab:
    CS = 54
    M = 14

    def __init__(self, app, f):
        self.app = app
        self.killer = None
        self.cage_letter = None
        self.sol = None
        self.cands = None
        self.puzzles = {"generated easy": ks.PUZZLES["easy"], "generated hard": ks.PUZZLES["hard"]}
        sc = os.path.join(HERE, "3_killer_sudoku", "sudoku_com_hard.txt")
        if os.path.exists(sc):
            with open(sc) as fh:
                self.puzzles["sudoku.com Hard"] = fh.read()

        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        size = 9 * self.CS + 2 * self.M
        self.cv = tk.Canvas(left, width=size, height=size, bg=BG, highlightthickness=0)
        self.cv.pack()
        self.status = ttk.Label(left, text="", font=FONT, wraplength=size)
        self.status.pack(anchor="w", pady=(6, 0))
        ttk.Label(left, text="Dashed outlines = cages (small number = cage sum). Bold black = given digit,"
                             " blue = found by the solver, small grey = remaining candidates.",
                  foreground=MUTED, wraplength=size).pack(anchor="w")

        ctl = ttk.Frame(f)
        ctl.pack(side="left", fill="both", expand=True, padx=(PAD * 2, 0))
        p = ttk.LabelFrame(ctl, text="Puzzle", padding=PAD)
        p.pack(fill="x")
        self.pz = tk.StringVar(value="sudoku.com Hard" if "sudoku.com Hard" in self.puzzles else "generated easy")
        cb = ttk.Combobox(p, textvariable=self.pz, values=list(self.puzzles), state="readonly", width=20)
        cb.grid(row=0, column=0, sticky="w")
        cb.bind("<<ComboboxSelected>>", lambda e: self.load())
        ttk.Button(p, text="Load file…", command=self.load_file).grid(row=0, column=1, padx=6)
        g = ttk.Frame(p)
        g.grid(row=1, column=0, columnspan=3, sticky="w", pady=(6, 0))
        ttk.Label(g, text="New random puzzle, seed").pack(side="left")
        self.gseed = tk.IntVar(value=5)
        ttk.Spinbox(g, textvariable=self.gseed, from_=0, to=9999, width=6).pack(side="left", padx=4)
        ttk.Button(g, text="Generate (unique solution)", command=self.generate).pack(side="left")

        m = ttk.LabelFrame(ctl, text="Solver levels", padding=PAD)
        m.pack(fill="x", pady=PAD)
        self.use = {}
        desc = {"BT": "plain backtracking",
                "FC": "+ forward checking (peers and cage sums)",
                "FC+MRV": "+ smallest domain first (fail-first)",
                "MAC": "+ full propagation: singles + cage-sum GAC"}
        for i, mode in enumerate(ks.CSPSolver.MODES):
            v = tk.BooleanVar(value=True)
            self.use[mode] = v
            ttk.Checkbutton(m, text=f"{mode:<7} {desc[mode]}", variable=v).grid(row=i, column=0, sticky="w")
        b = ttk.Frame(m)
        b.grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.solve_btn = ttk.Button(b, text="▶  Solve", command=self.solve)
        self.solve_btn.pack(side="left")
        ttk.Button(b, text="Show candidates after propagation only", command=self.propagate_only).pack(
            side="left", padx=6)
        ttk.Button(b, text="Clear", command=lambda: (setattr(self, "sol", None), setattr(self, "cands", None),
                                                     self.draw())).pack(side="left")

        tf, self.tree = make_tree(ctl, ("level", "nodes", "backtracks", "time s", "result"),
                                  (90, 90, 90, 80, 180), height=5)
        tf.pack(fill="x")
        self.unique = ttk.Label(ctl, text="", font=FONT)
        self.unique.pack(anchor="w", pady=(6, 0))
        ttk.Label(ctl, foreground=FG, justify="left", wraplength=560,
                  text="CSP model: 81 variables (cells), domains {1..9}. Constraints: AllDifferent on 27 units;"
                       " per cage AllDifferent + Sum = S. Cage sums must total 405 (9 rows × 45)."
                  ).pack(anchor="w", pady=(PAD, 0))
        self.load()

    def load(self):
        self.killer, grid, _ = ks.Killer.parse(self.puzzles[self.pz.get()])
        self.cage_letter = grid
        self.sol, self.cands = None, None
        self.tree.delete(*self.tree.get_children())
        self.unique.config(text="")
        self.draw()
        self.status.config(text=f"{self.pz.get()}: {len(self.killer.cages)} cages, "
                                f"{len(self.killer.givens)} given digits")

    def load_file(self):
        path = filedialog.askopenfilename(title="Killer Sudoku file")
        if not path:
            return
        with open(path) as fh:
            text = fh.read()
        try:
            ks.Killer.parse(text)
        except Exception as e:                      # show the parser's explanation
            messagebox.showerror("Could not read the puzzle", str(e))
            return
        name = os.path.basename(path)
        self.puzzles[name] = text
        self.pz.set(name)
        self.load()

    def generate(self):
        seed = int(self.gseed.get())
        self.status.config(text="generating …")

        def work():
            k = ks.generate(seed)
            self.app.post(self.add_generated, seed, k.to_text())

        self.app.run_bg(work)

    def add_generated(self, seed, text):
        name = f"random seed {seed}"
        self.puzzles[name] = text
        self.pz.set(name)
        self.load()

    def draw(self):
        cv, cs, m = self.cv, self.CS, self.M
        cv.delete("all")
        k = self.killer
        cage = [k.cage_of[i] for i in range(81)]
        for i in range(81):
            r, c = divmod(i, 9)
            x, y = m + c * cs, m + r * cs
            cv.create_rectangle(x, y, x + cs, y + cs, outline=GRID, fill=BG)
        inset = 5
        for i in range(81):
            r, c = divmod(i, 9)
            x0, y0 = m + c * cs, m + r * cs
            x1, y1 = x0 + cs, y0 + cs
            top = r == 0 or cage[i - 9] != cage[i]
            bot = r == 8 or cage[i + 9] != cage[i]
            lef = c == 0 or cage[i - 1] != cage[i]
            rig = c == 8 or cage[i + 1] != cage[i]
            kw = dict(fill="#56606e", dash=(3, 3))
            if top:
                cv.create_line(x0 + (inset if lef else 0), y0 + inset, x1 - (inset if rig else 0), y0 + inset, **kw)
            if bot:
                cv.create_line(x0 + (inset if lef else 0), y1 - inset, x1 - (inset if rig else 0), y1 - inset, **kw)
            if lef:
                cv.create_line(x0 + inset, y0 + (inset if top else 0), x0 + inset, y1 - (inset if bot else 0), **kw)
            if rig:
                cv.create_line(x1 - inset, y0 + (inset if top else 0), x1 - inset, y1 - (inset if bot else 0), **kw)
        for s, cells in k.cages:
            first = min(cells)
            r, c = divmod(first, 9)
            cv.create_text(m + c * cs + 8, m + r * cs + 8, text=str(s), anchor="nw",
                           font=("Helvetica", 9, "bold"), fill=FG)
        for b in range(4):
            cv.create_line(m, m + b * 3 * cs, m + 9 * cs, m + b * 3 * cs, width=2.5, fill=FG)
            cv.create_line(m + b * 3 * cs, m, m + b * 3 * cs, m + 9 * cs, width=2.5, fill=FG)
        for i in range(81):
            r, c = divmod(i, 9)
            cx, cy = m + c * cs + cs / 2, m + r * cs + cs / 2 + 3
            if i in k.givens:
                cv.create_text(cx, cy, text=str(k.givens[i]), font=("Helvetica", 22, "bold"), fill=FG)
            elif self.sol:
                cv.create_text(cx, cy, text=str(self.sol[i]), font=("Helvetica", 22), fill=BLUE)
            elif self.cands:
                d = self.cands[i]
                if len(d) == 1:
                    cv.create_text(cx, cy, text=str(next(iter(d))), font=("Helvetica", 22), fill=BLUE)
                else:
                    for v in d:
                        dx, dy = (v - 1) % 3, (v - 1) // 3
                        cv.create_text(m + c * cs + 15 + dx * 13, m + r * cs + 19 + dy * 12, text=str(v),
                                       font=("Helvetica", 8), fill=MUTED)

    def propagate_only(self):
        s = ks.CSPSolver(self.killer, "MAC")
        dom = [ks.DIGITS] * 81
        for c, v in self.killer.givens.items():
            dom[c] = frozenset({v})
        try:
            s.propagate(dom, list(ks.CELLS))
        except ks.Contradiction:
            messagebox.showerror("Propagation", "Propagation found a contradiction: the puzzle has no solution.")
            return
        self.sol, self.cands = None, dom
        self.draw()
        fixed = sum(len(d) == 1 for d in dom)
        left = sum(len(d) for d in dom if len(d) > 1)
        self.status.config(text=f"MAC propagation alone, no search: {fixed}/81 cells fixed, "
                                f"{left} candidates left in the other cells.")

    def solve(self):
        modes = [m for m in ks.CSPSolver.MODES if self.use[m].get()]
        if not modes:
            return
        self.solve_btn.config(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.unique.config(text="")
        k = self.killer

        def work():
            sol = None
            for mode in modes:
                self.app.post(self.status.config, {"text": f"solving with {mode} …"})
                s = ks.CSPSolver(k, mode, max_nodes=300_000)
                t0 = time.perf_counter()
                try:
                    res = s.solve()
                    out = "solved" if res and k.check(res[0]) else "no solution"
                    sol = sol or (res[0] if res else None)
                except TimeoutError:
                    out = "stopped (> 300,000 nodes)"
                row = (mode, fmt(s.nodes), fmt(s.backtracks), f"{time.perf_counter() - t0:.3f}", out)
                self.app.post(lambda r=row: self.tree.insert("", "end", values=r))
            n_sol = len(ks.CSPSolver(k, "MAC").solve(count_limit=2)) if sol else 0
            self.app.post(self.solved, sol, n_sol)

        self.app.run_bg(work)

    def solved(self, sol, n_sol):
        self.solve_btn.config(state="normal")
        self.sol, self.cands = sol, None
        self.draw()
        self.status.config(text="Solved ✓ (all cages and units checked)" if sol else "No solution found.")
        if sol:
            self.unique.config(text="Unique solution ✓  (asked MAC for 2 solutions, it found 1)" if n_sol == 1
                               else f"Solutions found when asking for 2: {n_sol}")


# =========================================================== 4. Torso
class TorsoTab:
    W, H = 700, 430
    COLORS = {"greedy": "#8a93a3", "HC": BLUE, "SA": ORANGE}

    def __init__(self, app, f):
        self.app = app
        self.stop = threading.Event()
        self.fronts = {}
        self.submission = None
        self.n = None

        left = ttk.Frame(f)
        left.pack(side="left", fill="y")
        self.cv = tk.Canvas(left, width=self.W, height=self.H, bg=BG, highlightthickness=0)
        self.cv.pack()
        ttk.Label(left, text="Each curve = best width found for every torso size (lower and further right is"
                             " better). Dots = the 20 submitted solutions.", foreground=MUTED,
                  wraplength=self.W).pack(anchor="w")
        tf, self.tree = make_tree(left, ("method", "Pareto points", "ESA score (−HV)", "% of n×n box"),
                                  (200, 110, 150, 110), height=5)
        tf.pack(fill="x", pady=(PAD, 0))

        ctl = ttk.Frame(f)
        ctl.pack(side="left", fill="both", expand=True, padx=(PAD * 2, 0))
        p = ttk.LabelFrame(ctl, text="Run", padding=PAD)
        p.pack(fill="x")
        ttk.Label(p, text="graph").grid(row=0, column=0, sticky="w")
        self.graph = tk.StringVar(value="easy")
        ttk.Combobox(p, textvariable=self.graph, values=["easy", "medium", "hard"], state="readonly",
                     width=8).grid(row=0, column=1, sticky="w")
        self.converge = tk.BooleanVar(value=True)
        ttk.Checkbutton(p, text="run until convergence (HC: 2000 its without a new best; "
                                "SA: cooled down / frozen)", variable=self.converge
                        ).grid(row=1, column=0, columnspan=2, sticky="w")
        ttk.Label(p, text="…or time budget, seconds per algorithm").grid(row=2, column=0, sticky="w")
        self.secs = tk.IntVar(value=15)
        ttk.Spinbox(p, textvariable=self.secs, from_=3, to=300, increment=5, width=6).grid(row=2, column=1, sticky="w")
        self.hc = tk.BooleanVar(value=True)
        self.sa = tk.BooleanVar(value=True)
        ttk.Checkbutton(p, text="Hill Climbing", variable=self.hc).grid(row=3, column=0, sticky="w")
        ttk.Checkbutton(p, text="Simulated Annealing", variable=self.sa).grid(row=3, column=1, sticky="w")
        b = ttk.Frame(p)
        b.grid(row=4, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.run_btn = ttk.Button(b, text="▶  Start", command=self.run)
        self.run_btn.pack(side="left")
        ttk.Button(b, text="Stop", command=self.stop.set).pack(side="left", padx=6)
        ttk.Button(b, text="Save submission JSON…", command=self.save).pack(side="left")
        ttk.Label(p, text="Tip: 'easy' shows results in seconds; 'hard' needs ~10 s just to load and build the"
                          " greedy start.", foreground=MUTED, wraplength=420).grid(row=5, column=0, columnspan=2,
                                                                                  sticky="w", pady=(6, 0))
        lf, self.log = text_widget(ctl, height=24, width=56)
        lf.pack(fill="both", expand=True, pady=(PAD, 0))
        write(self.log, "Objective minimised by the local search:\n"
                        "  cost(p) = Σ_t W(t),  W(t) = max out-degree from position t\n"
                        "  = n·n − hypervolume(curve, reference (n, n))\n\n"
                        "Move: take one node out, insert it elsewhere\n"
                        "  70% targeted at the bottleneck node, 30% random.\n"
                        "HC: accept if not worse.  SA: accept worse with e^(−Δ/T).\n\n"
                        "Press Start.\n")
        self.draw()

    def logline(self, s):
        write(self.log, s + "\n", append=True)

    def run(self):
        algos = [a for a, v in (("HC", self.hc), ("SA", self.sa)) if v.get()]
        graph = self.graph.get()
        secs = None if self.converge.get() else int(self.secs.get())
        self.stop.clear()
        self.run_btn.config(state="disabled")
        self.fronts, self.submission = {}, None
        self.tree.delete(*self.tree.get_children())
        write(self.log, "")
        post = self.app.post

        def work():
            t0 = time.perf_counter()
            post(self.logline, f"loading {graph} graph …")
            n, adj, m = tl.load(os.path.join(HERE, "4_torso", "data", f"{graph}.gr"))
            post(self.logline, f"n = {fmt(n)} nodes, {fmt(m)} edges ({time.perf_counter() - t0:.1f} s)")
            post(self.logline, "greedy min-degree order …")
            start = tl.min_degree_order(adj, random.Random(0))
            out = tl.evaluate(start, adj)
            arch = tl.Archive(n)
            arch.add(start, tl.width_curve(out))
            total = tl.Archive(n)
            total.add(start, tl.width_curve(out))
            results = {}
            sel = arch.select(20)
            results["greedy"] = (sel, tl.hypervolume([(t, w) for t, w, _ in sel], n))
            post(self.add_front, "greedy", n, arch.front(), *results["greedy"])
            post(self.logline, f"greedy: max width {max(out)}, score = {fmt(-results['greedy'][1])}")
            for algo in algos:
                if self.stop.is_set():
                    break
                post(self.logline, f"\n{algo} " + (f"for {secs} s …" if secs else "until convergence …"))
                a = tl.Archive(n)

                def prog(el, it, cost, best, mw, T, algo=algo):
                    post(self.logline, f"  {algo} {el:5.1f}s  it={it:<6} cost={cost:<8} best={best:<8}"
                                       + (f" T={T:.1f}" if T else ""))

                _, cost, info = tl.local_search(adj, start, algo, secs, random.Random(1), a, log_every=1.0,
                                                progress=prog, should_stop=self.stop.is_set)
                s = a.select(20)
                results[algo] = (s, tl.hypervolume([(t, w) for t, w, _ in s], n))
                for w, (t, pm) in a.best.items():
                    if w not in total.best or t < total.best[w][0]:
                        total.best[w] = (t, pm)
                post(self.logline, f"{algo}: {info['stop']}")
                post(self.logline, f"{algo}: {fmt(info['iterations'])} iterations in {info['seconds']:.0f} s, "
                                   f"best cost {fmt(cost)}, score = {fmt(-results[algo][1])}")
                post(self.add_front, algo, n, a.front(), *results[algo])
            s = total.select(20)
            best_name, (s, hv) = max([("combined", (s, tl.hypervolume([(t, w) for t, w, _ in s], n)))]
                                     + list(results.items()), key=lambda kv: kv[1][1])
            post(self.finish, graph, n, best_name, s, hv)

        self.app.run_bg(work)

    def add_front(self, name, n, front, sel, hv):
        self.n = n
        self.fronts[name] = (front, sel)
        self.tree.insert("", "end", values=(name, len(front), fmt(-hv), f"{hv / (n * n) * 100:.2f}%"))
        self.draw()

    def finish(self, graph, n, best_name, sel, hv):
        self.run_btn.config(state="normal")
        self.submission = (graph, n, sel)
        self.tree.insert("", "end", values=(f"SUBMITTED ({best_name})", len(sel), fmt(-hv),
                                            f"{hv / (n * n) * 100:.2f}%"))
        self.logline(f"\nsubmission: {len(sel)} vectors from '{best_name}', "
                     f"score = {fmt(-hv)}  (lower is better)")

    def draw(self):
        cv, W, H = self.cv, self.W, self.H
        cv.delete("all")
        L, R, T, B = 62, 20, 20, 46
        cv.create_text(W / 2, H - 10, text="torso size  n − t  (bigger is better)", fill=FG, font=FONT)
        cv.create_text(16, H / 2, text="width (smaller is better)", angle=90, fill=FG, font=FONT)
        if not self.fronts:
            cv.create_rectangle(L, T, W - R, H - B, outline=GRID)
            cv.create_text(W / 2, H / 2, text="Press Start to compute the Pareto fronts", fill=MUTED, font=FONT)
            return
        n = self.n
        maxw = max(w for front, _ in self.fronts.values() for _, w, _ in front) or 1
        maxw = maxw * 1.05

        def X(size):
            return L + (W - L - R) * size / n

        def Y(w):
            return H - B - (H - T - B) * w / maxw

        for i in range(6):
            w = maxw * i / 5
            cv.create_line(L, Y(w), W - R, Y(w), fill="#eef1f5")
            cv.create_text(L - 6, Y(w), text=f"{w:.0f}", anchor="e", fill=MUTED, font=("Helvetica", 10))
            s = n * i / 5
            cv.create_text(X(s), H - B + 12, text=f"{s:.0f}", fill=MUTED, font=("Helvetica", 10))
        cv.create_rectangle(L, T, W - R, H - B, outline=GRID)
        for k, (name, (front, sel)) in enumerate(self.fronts.items()):
            col = self.COLORS.get(name, FG)
            pts = sorted((n - t, w) for t, w, _ in front)          # by size ascending
            line = []
            prev_size = 0
            for size, w in pts:
                line += [X(prev_size), Y(w), X(size), Y(w)]
                prev_size = size
            if len(line) >= 4:
                cv.create_line(*line, fill=col, width=2)
            for t, w, _ in sel:
                x, y = X(n - t), Y(w)
                cv.create_oval(x - 3.5, y - 3.5, x + 3.5, y + 3.5, fill=col, outline="")
            cv.create_line(L + 14, T + 14 + 18 * k, L + 40, T + 14 + 18 * k, fill=col, width=3)
            cv.create_text(L + 46, T + 14 + 18 * k, text=name, anchor="w", fill=FG, font=FONT)

    def save(self):
        if not self.submission:
            messagebox.showinfo("Submission", "Run the search first.")
            return
        graph, n, sel = self.submission
        path = filedialog.asksaveasfilename(defaultextension=".json", initialfile=f"{graph}_submission.json")
        if not path:
            return
        vectors = [list(p) + [t] for t, w, p in sel]
        with open(path, "w") as fh:
            json.dump([{"decisionVector": vectors, "problem": tl.PROBLEM_ID[graph],
                        "challenge": "spoc-3-torso-decompositions"}], fh)
        messagebox.showinfo("Submission", f"Saved {len(vectors)} vectors to\n{path}")


def main():
    root = tk.Tk()
    try:
        ttk.Style().theme_use("aqua" if sys.platform == "darwin" else "clam")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
