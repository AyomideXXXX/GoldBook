#!/usr/bin/env python3
"""Generate GoldBook's original Math questions that come with a figure.

Every question is built from numbers chosen here, and its answer is computed from
them, so the figure, the answer and the explanation always agree. The figure is a
small JSON description that public/static/js/figures.js draws in the browser.

Run:  python scripts/generate_figure_questions.py   (writes data/figure_questions.json)
"""
from __future__ import annotations

import hashlib
import json
import math
import random
from fractions import Fraction
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from greenbook.mathfmt import tidy  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "figure_questions.json"
rng = random.Random(20261228)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def frac(value: Fraction | int | float) -> str:
    v = Fraction(value).limit_denominator(1000)
    if v.denominator == 1:
        return str(v.numerator)
    return f"{v.numerator}/{v.denominator}"


def signed(n: int | Fraction, var: str = "") -> str:
    """Format '+ 3x' / '- 3x' for the middle of an expression."""
    n = Fraction(n)
    if n == 0:
        return ""
    mag = abs(n)
    coef = "" if (mag == 1 and var) else frac(mag)
    return f" {'+' if n > 0 else '-'} {coef}{var}"


def linear(m: Fraction, b: int) -> str:
    m = Fraction(m)
    if m == 0:
        return f"y = {b}"
    if m.denominator == 1:
        lead = "x" if m == 1 else "-x" if m == -1 else f"{frac(m)}x"
    else:
        lead = f"{'-' if m < 0 else ''}({frac(abs(m))})x"
    return f"y = {lead}{signed(b)}"


def choices_with(correct: str, distractors: list[str]) -> tuple[list[str], str]:
    pool = []
    for d in distractors:
        if d != correct and d not in pool:
            pool.append(d)
    # Top up with nearby values if two distractors turned out the same.
    step = 1
    while len(pool) < 3:
        base = correct
        for cand in _nearby(base, step):
            if cand != correct and cand not in pool:
                pool.append(cand)
                break
        step += 1
        if step > 50:
            raise ValueError(f"not enough distractors for {correct}: {distractors}")
    opts = [correct] + pool[:3]
    rng.shuffle(opts)
    return opts, "ABCD"[opts.index(correct)]


def _nearby(text: str, step: int) -> list[str]:
    """Plausible wrong answers next to a correct one: 4 -> 5, 3; 3/2 -> 5/2; (2, 3) -> (2, 4)."""
    import re as _re
    nums = _re.findall(r"-?\d+(?:/\d+)?(?:\.\d+)?", text)
    if not nums:
        return [f"{text} ({step})"]
    last = nums[-1]
    try:
        v = Fraction(last)
    except ValueError:
        v = Fraction(float(last)).limit_denominator(100)
    out = []
    for d in (step, -step):
        nv = v + d
        new = frac(nv) if "." not in last else f"{float(nv):g}"
        i = text.rfind(last)
        out.append(text[:i] + new + text[i + len(last):])
    return out


def axis(lo: float, hi: float, step: float, label: str) -> dict:
    return {"min": lo, "max": hi, "step": step, "label": label}


QUESTIONS: list[dict] = []


def add(domain, skill, difficulty, passage, prompt, correct, distractors, rationale, figure):
    correct = tidy(str(correct))
    opts, letter = choices_with(correct, [tidy(str(d)) for d in distractors])
    rationale = tidy(rationale)
    key = json.dumps([passage, prompt, opts, figure], sort_keys=True)
    QUESTIONS.append({
        "question_id": "gbfig_" + hashlib.sha1(key.encode()).hexdigest()[:12],
        "test": "Math",
        "domain": domain,
        "skill": skill,
        "difficulty": difficulty,
        "passage": passage,
        "prompt": prompt,
        "choice_a": opts[0], "choice_b": opts[1], "choice_c": opts[2], "choice_d": opts[3],
        "correct_answer": letter,
        "rationale": rationale,
        "figure": figure,
        "source_file": "generate_figure_questions.py",
    })


def line_points(m: Fraction, b: int, lo: int, hi: int) -> list[list[float]]:
    return [[lo, float(m * lo + b)], [hi, float(m * hi + b)]]


def lattice_line() -> tuple[Fraction, int, tuple[int, int], tuple[int, int]]:
    """A line through two clear grid points inside -8..8."""
    while True:
        run = rng.choice([1, 2, 3, 4])
        rise = rng.choice([-6, -4, -3, -2, -1, 1, 2, 3, 4, 6])
        m = Fraction(rise, run)
        b = rng.randint(-5, 5)
        x1 = rng.randint(-4, 1)
        x2 = x1 + run * rng.choice([1, 2])
        y1, y2 = m * x1 + b, m * x2 + b
        if y1.denominator == y2.denominator == 1 and all(-8 <= v <= 8 for v in (y1, y2)) and x2 <= 6:
            return m, b, (x1, int(y1)), (x2, int(y2))


GRID = {"x": axis(-8, 8, 1, "x"), "y": axis(-8, 8, 1, "y")}


# ---------------------------------------------------------------------------
# Algebra: lines (18) and systems (8) and tables of values (8)
# ---------------------------------------------------------------------------
for i in range(6):  # slope from graph
    m, b, p1, p2 = lattice_line()
    fig = {"type": "chart", **GRID, "series": [{"kind": "line", "points": line_points(m, b, -8, 8)}],
           "marks": [{"x": p1[0], "y": p1[1], "label": f"({p1[0]}, {p1[1]})"}, {"x": p2[0], "y": p2[1], "label": f"({p2[0]}, {p2[1]})"}]}
    wrong = [frac(-m), frac(1 / m) if m else "0", frac(m + 1), frac(Fraction(p2[0] - p1[0], p2[1] - p1[1]) * -1 if p2[1] != p1[1] else 2)]
    add("Algebra", "Linear functions", "Easy" if i < 3 else "Medium",
        "The graph of a line in the xy-plane is shown.", "What is the slope of the line?",
        frac(m), wrong,
        f"The line passes through ({p1[0]}, {p1[1]}) and ({p2[0]}, {p2[1]}). Slope = (change in y)/(change in x) = ({p2[1]} - {p1[1]})/({p2[0]} - {p1[0]}) = {frac(m)}.",
        fig)

for i in range(6):  # equation of the line
    m, b, p1, p2 = lattice_line()
    fig = {"type": "chart", **GRID, "series": [{"kind": "line", "points": line_points(m, b, -8, 8)}],
           "marks": [{"x": 0, "y": b, "label": f"(0, {b})"}] + [{"x": p[0], "y": p[1], "label": f"({p[0]}, {p[1]})"} for p in (p2, p1) if p[0] != 0][:1]}
    add("Algebra", "Linear functions", "Medium" if i < 4 else "Hard",
        "The graph of the linear function y = f(x) is shown.", "Which equation defines f?",
        linear(m, b), [linear(-m, b), linear(m, -b), linear(1 / m if m else 1, b), linear(m, b + 1)],
        f"The line crosses the y-axis at (0, {b}), so the y-intercept is {b}. From the marked points the slope is {frac(m)}. So f(x) = {linear(m, b)[4:]}.",
        fig)

for i in range(6):  # read f(k)
    m, b, p1, p2 = lattice_line()
    k = rng.choice([v for v in range(-4, 5) if (m * v + b).denominator == 1 and -8 <= m * v + b <= 8 and v not in (p1[0], p2[0])] or [p1[0]])
    val = int(m * k + b)
    fig = {"type": "chart", **GRID, "series": [{"kind": "line", "points": line_points(m, b, -8, 8)}],
           "marks": [{"x": p1[0], "y": p1[1]}, {"x": p2[0], "y": p2[1]}]}
    add("Algebra", "Linear functions", "Easy",
        "The graph of y = f(x) is shown.", f"What is the value of f({k})?",
        val, [val + 1, val - 1, -val if val else 2, k],
        f"Find x = {k} on the graph and read the y-value: the line is at y = {val}. Check with the equation y = {linear(m, b)[4:]}: {frac(m)}({k}){signed(b)} = {val}.",
        fig)

for i in range(8):  # systems: intersection
    while True:
        xi, yi = rng.randint(-4, 4), rng.randint(-4, 4)
        m1, m2 = rng.sample([Fraction(v) for v in (-3, -2, -1, 1, 2, 3)] + [Fraction(1, 2), Fraction(-1, 2)], 2)
        b1, b2 = yi - m1 * xi, yi - m2 * xi
        if b1.denominator == b2.denominator == 1 and m1 != m2 and abs(b1) <= 8 and abs(b2) <= 8:
            break
    fig = {"type": "chart", **GRID, "series": [
        {"kind": "line", "points": line_points(m1, int(b1), -8, 8), "label": linear(m1, int(b1))},
        {"kind": "line", "points": line_points(m2, int(b2), -8, 8), "label": linear(m2, int(b2)), "dash": True}]}
    add("Algebra", "Systems of linear equations", "Medium" if i < 5 else "Hard",
        f"The graphs of the equations {linear(m1, int(b1))} and {linear(m2, int(b2))} are shown.",
        "What is the solution (x, y) to the system of the two equations?",
        f"({xi}, {yi})", [f"({yi}, {xi})", f"({-xi}, {yi})", f"({xi}, {-yi})" if yi else f"({xi}, 1)", f"(0, {int(b1)})"],
        f"The solution is where the lines cross, ({xi}, {yi}). Check: {frac(m1)}({xi}){signed(b1)} = {yi} and {frac(m2)}({xi}){signed(b2)} = {yi}.",
        fig)

for i in range(8):  # table of values -> equation
    m = rng.choice([2, 3, 4, 5, -2, -3]); b = rng.randint(-6, 9)
    xs = sorted(rng.sample(range(0, 7), 4))
    fig = {"type": "table", "title": "Values of x and y", "columns": ["x", "y"], "rows": [[str(x), str(m * x + b)] for x in xs]}
    add("Algebra", "Linear functions", "Easy" if i < 4 else "Medium",
        "The table shows four values of x and their corresponding values of y for a linear relationship.",
        "Which equation represents this relationship?",
        linear(Fraction(m), b), [linear(Fraction(b if b else 1), m), linear(Fraction(m), -b), linear(Fraction(-m), b), linear(Fraction(m + 1), b - xs[0])],
        f"Each time x goes up by 1, y changes by {m}, so the slope is {m}. When x = {xs[0]}, y = {m * xs[0] + b}, so the y-intercept is {m * xs[0] + b} - {m}({xs[0]}) = {b}.",
        fig)

# ---------------------------------------------------------------------------
# Advanced Math: parabolas (14) and exponentials (6)
# ---------------------------------------------------------------------------
def parabola(a, h, k, lo=-8, hi=8):
    pts = []
    x = lo
    while x <= hi + 1e-9:
        y = a * (x - h) ** 2 + k
        if -12 <= y <= 12:
            pts.append([round(x, 2), round(y, 3)])
        x += 0.25
    return pts

for i in range(5):  # vertex
    a = rng.choice([1, -1, 2, -2, Fraction(1, 2)]); h = rng.randint(-4, 4); k = rng.randint(-5, 5)
    fig = {"type": "chart", **GRID, "series": [{"kind": "curve", "points": parabola(float(a), h, k)}], "marks": [{"x": h, "y": k}]}
    add("Advanced Math", "Nonlinear functions", "Easy" if i < 3 else "Medium",
        "The graph of the quadratic function y = f(x) is shown.", "What are the coordinates of the vertex of the graph?",
        f"({h}, {k})", [f"({k}, {h})", f"({-h}, {k})", f"({h}, {-k})" if k else f"({h}, 1)", f"(0, {int(a * h * h + k)})"],
        f"The vertex is the {'lowest' if a > 0 else 'highest'} point of the parabola, at ({h}, {k}).",
        fig)

for i in range(5):  # zeros
    r1, r2 = sorted(rng.sample(range(-6, 7), 2))
    a = rng.choice([1, -1])
    h = Fraction(r1 + r2, 2); k = -a * Fraction(r2 - r1, 2) ** 2
    if abs(k) > 10:
        a = Fraction(a, 2); k = -a * Fraction(r2 - r1, 2) ** 2
    pts = []
    x = -8.0
    while x <= 8:
        y = float(a) * (x - r1) * (x - r2)
        if -12 <= y <= 12:
            pts.append([round(x, 2), round(y, 3)])
        x += 0.25
    fig = {"type": "chart", **GRID, "series": [{"kind": "curve", "points": pts}], "marks": [{"x": r1, "y": 0}, {"x": r2, "y": 0}]}
    add("Advanced Math", "Nonlinear functions", "Medium",
        "The graph of y = g(x) is shown in the xy-plane.", "What is the sum of the x-coordinates of the x-intercepts of the graph?",
        r1 + r2, [r1 * r2, r2 - r1, -(r1 + r2) if r1 + r2 else 1, r1],
        f"The graph crosses the x-axis at x = {r1} and x = {r2}. Their sum is {r1} + {r2} = {r1 + r2}.",
        fig)

for i in range(4):  # y-intercept / value at 0
    a = rng.choice([1, -1, 2]); h = rng.randint(-3, 3); k = rng.randint(-4, 4)
    y0 = a * h * h + k
    if abs(y0) > 8:
        h = rng.choice([-1, 1]); y0 = a * h * h + k
    fig = {"type": "chart", **GRID, "series": [{"kind": "curve", "points": parabola(a, h, k)}], "marks": [{"x": 0, "y": y0}]}
    add("Advanced Math", "Nonlinear functions", "Easy",
        "The graph of y = f(x), where f is a quadratic function, is shown.", "What is the value of f(0)?",
        y0, [k, h, y0 + 1, -y0 if y0 else 3],
        f"f(0) is the y-value where the graph crosses the y-axis. The parabola crosses at (0, {y0}), so f(0) = {y0}.",
        fig)

for i in range(6):  # exponential from graph
    a0 = rng.choice([1, 2, 3, 4]); base = rng.choice([2, 3])
    xs = [x for x in range(0, 4) if a0 * base ** x <= 60]
    ymax = max(a0 * base ** x for x in xs)
    step = 5 if ymax <= 30 else 10
    fig = {"type": "chart", "x": axis(0, max(xs) + 1, 1, "x"), "y": axis(0, math.ceil(ymax / step) * step + step, step, "y"),
           "series": [{"kind": "curve", "points": [[round(x / 8, 3), round(a0 * base ** (x / 8), 3)] for x in range(0, 8 * (max(xs) + 1) + 1) if a0 * base ** (x / 8) <= ymax + step]}],
           "marks": [{"x": x, "y": a0 * base ** x, "label": f"({x}, {a0 * base ** x})"} for x in xs[:3]]}
    eq = f"y = {a0}({base})ˣ" if a0 != 1 else f"y = {base}ˣ"
    add("Advanced Math", "Exponential functions", "Medium" if i < 3 else "Hard",
        "The graph shows an exponential relationship between x and y. Three points on the graph are labelled.",
        "Which equation could define this relationship?",
        eq, [f"y = {base}({a0})ˣ" if a0 != base and a0 != 1 else f"y = {base + 1}ˣ", f"y = {base}x + {a0}", f"y = {a0 * base}x", f"y = {a0}({base + 1})ˣ"],
        f"At x = 0, y = {a0}, so the starting value is {a0}. Each time x increases by 1, y is multiplied by {base} ({a0} → {a0 * base}). So {eq}.",
        fig)

# ---------------------------------------------------------------------------
# Problem-Solving and Data Analysis: scatterplots (12) and bar charts (12)
# ---------------------------------------------------------------------------
contexts = [
    ("Hours studied", "Test score", 0, 10, 1, 40, 100, 10),
    ("Temperature (°C)", "Drinks sold", 20, 40, 2, 0, 120, 20),
    ("Distance from school (km)", "Travel time (minutes)", 0, 20, 2, 0, 80, 10),
    ("Age of car (years)", "Value (thousands of naira)", 0, 10, 1, 0, 5000, 500),
]
for i in range(12):
    xl, yl, x0, x1, xs_, y0, y1, ys_ = contexts[i % 4]
    span_x, span_y = x1 - x0, y1 - y0
    # A line that rises (or falls) through about 60-70% of the y-range across the graph.
    sign = -1 if ("Value" in yl or rng.random() < 0.35) else 1
    nice = [v * ys_ / xs_ for v in (0.25, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5)]
    target = 0.65 * span_y / span_x
    slope = Fraction(min(nice, key=lambda v: abs(v - target))).limit_denominator(100) * sign
    mid_y = y0 + span_y / 2
    intercept = mid_y - float(slope) * (x0 + span_x / 2)
    pts = []
    while len(pts) < 14:
        x = round(rng.uniform(x0 + 0.05 * span_x, x1 - 0.05 * span_x), 1)
        y = float(slope) * x + intercept + rng.uniform(-0.07, 0.07) * span_y
        if y0 + 0.02 * span_y <= y <= y1 - 0.02 * span_y:
            pts.append([x, round(y, 1)])
    fit = [[x0, float(slope) * x0 + intercept], [x1, float(slope) * x1 + intercept]]
    fig = {"type": "chart", "title": f"{yl} and {xl.split(' (')[0].lower()}", "x": axis(x0, x1, xs_, xl), "y": axis(y0, y1, ys_, yl),
           "series": [{"kind": "points", "points": pts}, {"kind": "line", "points": fit, "label": "line of best fit"}]}
    if i % 2 == 0:
        xq = x0 + span_x * rng.choice([0.3, 0.4, 0.6, 0.7])
        xq = round(xq / xs_) * xs_
        pred = float(slope) * xq + intercept
        unit = max(1, ys_ // 2)
        correct = round(pred / unit) * unit
        cands = [correct + k * unit for k in (2, -2, 4, -4, 6, -6)]
        cands = [c for c in cands if y0 <= c <= y1]
        add("Problem-Solving and Data Analysis", "Data analysis", "Easy" if i < 6 else "Medium",
            f"The scatterplot shows {yl.lower()} against {xl.lower()} for 14 cases, with a line of best fit.",
            f"Based on the line of best fit, which value is closest to the predicted {yl.split(' (')[0].lower()} when {xl.split(' (')[0].lower()} is {xq}?",
            correct, cands,
            f"Go up from {xq} on the x-axis to the line of best fit, then across to the y-axis: the line is at about {pred:.0f}, so the closest choice is {correct}.",
            fig)
    else:
        direction = "increases" if slope > 0 else "decreases"
        per = abs(float(slope))
        per_s = f"{per:g}"
        assert per > 0
        add("Problem-Solving and Data Analysis", "Data analysis", "Medium" if i < 8 else "Hard",
            f"The scatterplot shows {yl.lower()} against {xl.lower()}, with a line of best fit.",
            "Which statement best describes the line of best fit?",
            f"For each increase of 1 in {xl.split(' (')[0].lower()}, the predicted {yl.split(' (')[0].lower()} {direction} by about {per_s}.",
            [f"For each increase of 1 in {xl.split(' (')[0].lower()}, the predicted {yl.split(' (')[0].lower()} {'decreases' if slope > 0 else 'increases'} by about {per_s}.",
             f"For each increase of 1 in {xl.split(' (')[0].lower()}, the predicted {yl.split(' (')[0].lower()} {direction} by about {per * 2:g}.",
             f"For each increase of 1 in {yl.split(' (')[0].lower()}, the predicted {xl.split(' (')[0].lower()} {direction} by about {per_s}.",
             f"The {yl.split(' (')[0].lower()} stays the same as {xl.split(' (')[0].lower()} increases."],
            f"The line goes {'up' if slope > 0 else 'down'} from left to right. Over {xs_ * 2} units of x it changes by about {per * xs_ * 2:g}, so the slope is about {per_s}: the prediction {direction} by {per_s} per unit.",
            fig)

bar_sets = [
    ("Students in each club", "Club", ["Debate", "Chess", "Coding", "Drama", "Press"], "Number of students", "students", "the {} club"),
    ("Rainfall in Lagos by month", "Month", ["Mar", "Apr", "May", "Jun", "Jul"], "Rainfall (mm)", "millimetres of rain", "{}"),
    ("Books borrowed in one week", "Day", ["Mon", "Tue", "Wed", "Thu", "Fri"], "Books", "books", "{}"),
    ("Bags of rice sold", "Shop", ["A", "B", "C", "D"], "Bags", "bags", "shop {}"),
]


def pct(v: Fraction) -> str:
    v = Fraction(v)
    return f"{int(v)}%" if v.denominator == 1 else f"{float(v):.1f}%"

for i in range(12):
    title, xl, cats, yl, noun, place = bar_sets[i % 4]
    name = lambda j: place.format(cats[j])
    step = 10 if "Rainfall" not in title else 50
    vals = [rng.randint(2, 9) * step for _ in cats]
    top = (max(vals) // step + 2) * step
    fig = {"type": "bar", "title": title, "categories": cats, "values": vals, "y": axis(0, top, step, yl), "x_label": xl}
    kind = i % 3
    if kind == 0:
        a, b = rng.sample(range(len(cats)), 2)
        if vals[a] == vals[b]:
            vals[a] += step
            fig["values"] = vals
            fig["y"] = axis(0, (max(vals) // step + 2) * step, step, yl)
        diff = abs(vals[a] - vals[b])
        add("Problem-Solving and Data Analysis", "Data analysis", "Easy",
            f"The bar graph shows {title[0].lower() + title[1:]}.", f"How many more {noun} are shown for {name(a) if vals[a] > vals[b] else name(b)} than for {name(b) if vals[a] > vals[b] else name(a)}?",
            diff, [diff + step, max(diff - step, step // 2), vals[a] + vals[b], max(vals[a], vals[b])],
            f"The bar for {name(a)} shows {vals[a]} and the bar for {name(b)} shows {vals[b]}. The difference is {max(vals[a], vals[b])} - {min(vals[a], vals[b])} = {diff}.",
            fig)
    elif kind == 1:
        total = sum(vals)
        mean = Fraction(total, len(vals))
        add("Problem-Solving and Data Analysis", "Measures of center and spread", "Medium",
            f"The bar graph shows {title[0].lower() + title[1:]}.", f"What is the mean (average) of the values shown?",
            frac(mean), [frac(mean + step), frac(sorted(vals)[len(vals) // 2]) if sorted(vals)[len(vals) // 2] != mean else frac(mean - step), str(total), frac(Fraction(max(vals) + min(vals), 2) + step)],
            f"Add the bars: {' + '.join(map(str, vals))} = {total}. Divide by {len(vals)}: {total}/{len(vals)} = {frac(mean)}.",
            fig)
    else:
        a, b = sorted(rng.sample(range(len(cats)), 2), key=lambda j: vals[j])
        lo_v, hi_v = vals[a], vals[b]
        if lo_v == hi_v:
            hi_v += step; vals[b] = hi_v; fig["values"] = vals
        up = Fraction(hi_v - lo_v, lo_v) * 100
        correct = pct(up)
        add("Problem-Solving and Data Analysis", "Percentages", "Hard",
            f"The bar graph shows {title[0].lower() + title[1:]}.", f"The value for {name(b)} is what percent greater than the value for {name(a)}?",
            correct, [pct(Fraction(hi_v - lo_v, hi_v) * 100), pct(Fraction(hi_v, lo_v) * 100), pct(Fraction(hi_v - lo_v)), pct(up / 2)],
            f"Percent greater = (difference ÷ smaller value) × 100 = ({hi_v} - {lo_v}) ÷ {lo_v} × 100 = {correct}{' (rounded)' if up.denominator != 1 else ''}.",
            fig)

# ---------------------------------------------------------------------------
# Geometry: right triangles (8), circles (6), composite areas (8)
# ---------------------------------------------------------------------------
triples = [(3, 4, 5), (5, 12, 13), (6, 8, 10), (8, 15, 17), (9, 12, 15), (7, 24, 25), (12, 16, 20), (20, 21, 29)]
for i in range(8):
    a, b, c = triples[i]
    scale = 6 / max(a, b)
    shape = {"type": "shape", "polygon": [[0, 0], [b * scale, 0], [b * scale, a * scale]], "right_angle": [b * scale, 0],
             "labels": [{"at": [b * scale / 2, -0.45], "text": str(b)}, {"at": [b * scale + 0.5, a * scale / 2], "text": str(a)}]}
    if i < 4:
        shape["labels"].append({"at": [b * scale / 2 - 0.5, a * scale / 2 + 0.4], "text": "x"})
        add("Geometry and Trigonometry", "Right triangles", "Easy" if i < 2 else "Medium",
            "The figure shows a right triangle with legs of the lengths given.", "What is the value of x?",
            c, [a + b, c + 1, abs(b - a) if b != a else 2, a * b // 2],
            f"x is the hypotenuse. By the Pythagorean theorem, x² = {a}² + {b}² = {a * a + b * b}, so x = {c}.",
            shape)
    else:
        shape["labels"] = [{"at": [b * scale / 2, -0.45], "text": str(b)}, {"at": [b * scale + 0.5, a * scale / 2], "text": str(a)},
                           {"at": [b * scale / 2 - 0.5, a * scale / 2 + 0.4], "text": str(c)}, {"at": [0.9, 0.3], "text": "θ"}]
        fn, val = rng.choice([("sin", Fraction(a, c)), ("cos", Fraction(b, c)), ("tan", Fraction(a, b))])
        add("Geometry and Trigonometry", "Right triangles", "Medium" if i < 6 else "Hard",
            "In the right triangle shown, θ is the angle at the bottom left vertex.", f"What is the value of {fn} θ?",
            frac(val), [frac(Fraction(b, c)) if fn != "cos" else frac(Fraction(a, c)), frac(Fraction(c, a)), frac(Fraction(b, a)), frac(Fraction(a, b)) if fn != "tan" else frac(Fraction(c, b))],
            f"For angle θ, the opposite side is {a}, the adjacent side is {b} and the hypotenuse is {c}. {fn} θ = {'opposite/hypotenuse' if fn == 'sin' else 'adjacent/hypotenuse' if fn == 'cos' else 'opposite/adjacent'} = {frac(val)}.",
            shape)

for i in range(6):
    r = rng.choice([3, 4, 5, 6, 7, 9, 10])
    use_d = i % 2 == 1
    shape = {"type": "shape", "circle": {"cx": 0, "cy": 0, "r": 3}, "segment": [[-3, 0], [3, 0]] if use_d else [[0, 0], [3, 0]],
             "labels": [{"at": [0 if use_d else 1.5, 0.4], "text": str(2 * r if use_d else r)}], "dot": [0, 0]}
    if i < 3:
        add("Geometry and Trigonometry", "Circles", "Easy",
            f"The figure shows a circle with center O. The {'diameter' if use_d else 'radius'} shown has length {2 * r if use_d else r}.", "What is the area of the circle?",
            f"{r * r}π", [f"{2 * r}π", f"{4 * r * r}π", f"{r}π", f"{(2 * r) ** 2 // 2}π"],
            f"The radius is {r}{' (half the diameter)' if use_d else ''}. Area = πr² = π({r})² = {r * r}π.",
            shape)
    else:
        add("Geometry and Trigonometry", "Circles", "Medium",
            f"The figure shows a circle with center O. The {'diameter' if use_d else 'radius'} shown has length {2 * r if use_d else r}.", "What is the circumference of the circle?",
            f"{2 * r}π", [f"{r * r}π", f"{r}π", f"{4 * r}π", f"{r * r * 2}π"],
            f"Circumference = 2πr = 2π({r}) = {2 * r}π.",
            shape)

for i in range(8):
    W, H = rng.randint(8, 14), rng.randint(6, 10)
    w, h = rng.randint(3, W - 4), rng.randint(2, H - 3)
    s = 6 / max(W, H)
    poly = [[0, 0], [W, 0], [W, H - h], [W - w, H - h], [W - w, H], [0, H]]
    shape = {"type": "shape", "polygon": [[x * s, y * s] for x, y in poly],
             "labels": [{"at": [W * s / 2, -0.45], "text": str(W)}, {"at": [-0.55, H * s / 2], "text": str(H)},
                        {"at": [(W - w / 2) * s, (H - h) * s + 0.35], "text": str(w)}, {"at": [(W - w) * s + 0.45, (H - h / 2) * s], "text": str(h)}]}
    area = W * H - w * h
    perim = 2 * (W + H)
    if i < 5:
        add("Geometry and Trigonometry", "Area and perimeter", "Medium",
            f"The figure is a {W}-by-{H} rectangle with a {w}-by-{h} rectangle cut from one corner. All angles are right angles.", "What is the area of the figure?",
            area, [W * H, area + w * h // 2 if w * h > 2 else area + 4, perim, W * H - w - h],
            f"Area of the full rectangle: {W} × {H} = {W * H}. Subtract the cut-out corner: {w} × {h} = {w * h}. Area = {W * H} - {w * h} = {area}.",
            shape)
    else:
        add("Geometry and Trigonometry", "Area and perimeter", "Hard",
            f"The figure is a {W}-by-{H} rectangle with a {w}-by-{h} rectangle cut from one corner. All angles are right angles.", "What is the perimeter of the figure?",
            perim, [perim - w - h, perim + w + h, area, perim - 2 * w],
            f"Cutting a rectangular corner moves two edges inward without changing their total length, so the perimeter equals the full rectangle's: 2({W} + {H}) = {perim}.",
            shape)


def main() -> None:
    assert len(QUESTIONS) == 100, len(QUESTIONS)
    assert len({q["question_id"] for q in QUESTIONS}) == 100
    OUT.write_text(json.dumps(QUESTIONS, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {len(QUESTIONS)} questions to {OUT}")


if __name__ == "__main__":
    main()
