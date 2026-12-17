#!/usr/bin/env python3
"""NCAA Power Index (NPI), as the NCAA computes it for Division II and III.

Checked against the NCAA's published nitty-gritty reports: D-III women's
basketball 2025-26 (thru 2/22) and D-II women's volleyball 2026 (thru 11/15)
match to 0.001 from scores alone.

  * Each result counts with a weight: road win or home loss = hi, home win or
    road loss = lo, neutral = 1.0 (separate hi/lo for non-conference,
    conference and, in D-II, postseason games).
  * Win value  = W + (1 - W/100) * opponent NPI + QWB
    QWB        = max(0, opponent NPI - base) * multiplier
    Loss value = (1 - W/100) * opponent NPI
  * NPI = weighted average of the values of the results kept.
  * Wins: best first until the weighted wins reach the minimum exactly (the
    last one counts in part), then more only while they raise the average.
  * Losses: weakest first, kept only while they do not raise the average
    (a loss can never help). Nothing kept: the team's lowest loss value.
  * Every team's NPI depends on its opponents', so the whole set is solved
    by repeating until nothing changes.
Stdlib only."""

DIALS = {
    "d2-men":   dict(W=25, nc=(1.2, 0.8), cf=(1.1, 0.9), ps=(1.0, 1.0), base=52.0, mult=0.600, minw=14.0),
    "d2-women": dict(W=25, nc=(1.2, 0.8), cf=(1.1, 0.9), ps=(1.0, 1.0), base=52.5, mult=0.600, minw=14.0),
    "d3-men":   dict(W=25, nc=(1.2, 0.8), cf=(1.1, 0.9), ps=(1.1, 0.9), base=53.0, mult=2 / 3, minw=12.5),
    "d3-women": dict(W=20, nc=(1.0, 1.0), cf=(1.0, 1.0), ps=(1.0, 1.0), base=54.0, mult=2 / 3, minw=15.0),
}


def weight(dial, kind, site, won):
    """kind: 'nc', 'cf' or 'ps'; site: +1 home, -1 road, 0 neutral."""
    if site == 0:
        return 1.0
    hi, lo = dial[kind]
    if won:
        return lo if site > 0 else hi
    return hi if site > 0 else lo


def team_npi(dial, results, npi):
    """One team's NPI from its results [(opp, won, weight)] and opponents' NPI.
    Returns (npi, kept weighted wins, kept weighted losses)."""
    S = 1.0 - dial["W"] / 100.0
    W, base, mult, minw = dial["W"], dial["base"], dial["mult"], dial["minw"]
    wins = sorted(((W + S * npi[o] + max(0.0, npi[o] - base) * mult, c) for o, r, c in results if r), reverse=True)
    losses = sorted((S * npi[o], c) for o, r, c in results if not r)
    nl = len(losses)
    tot = n = kept = 0.0
    for _ in range(50):
        lt = sum(v * c for v, c in losses[:nl])
        ln = sum(c for v, c in losses[:nl])
        tot, n, kept = lt, ln, 0.0
        for v, c in wins:
            if kept < minw - 1e-9:
                use = min(c, minw - kept)
                tot += use * v
                n += use
                kept += use
                if use < c and v > tot / n:
                    tot += (c - use) * v
                    n += c - use
                    kept += c - use
            elif v > tot / n:
                tot += c * v
                n += c
                kept += c
            else:
                break
        wt, wn = tot - lt, n - ln
        k = 0
        for v, c in losses:
            if wn == 0 or v <= wt / wn + 1e-12:
                wt += v * c
                wn += c
                k += 1
            else:
                break
        if k == nl:
            break
        nl = k
    if n <= 0:
        return (min(v for v, c in losses) if losses else 0.0), 0.0, 0.0
    return tot / n, kept, n - kept


def solve(dial, results, start=None, tol=1e-6, max_iter=2000):
    """NPI for every team in results {team: [(opp, won, weight)]}."""
    npi = {t: 50.0 for t in results}
    if start:
        for t in results:
            if t in start:
                npi[t] = start[t]
    for _ in range(max_iter):
        new = {t: team_npi(dial, results[t], npi)[0] for t in results}
        diff = max((abs(new[t] - npi[t]) for t in results), default=0.0)
        npi = new
        if diff < tol:
            break
    return npi


def team_detail(dial, results, npi):
    """Per-result breakdown for one team, results [(opp, won, weight, key)]:
    returns {key: (value, weight, kept weight)} using the same selection as
    team_npi, plus the bonus part of each win."""
    S = 1.0 - dial["W"] / 100.0
    W, base, mult, minw = dial["W"], dial["base"], dial["mult"], dial["minw"]
    val = {}
    for o, r, c, k in results:
        q = max(0.0, npi[o] - base) * mult if r else 0.0
        val[k] = ((W if r else 0.0) + S * npi[o] + q, c, q)
    wins = sorted(((val[k][0], c, k) for o, r, c, k in results if r), reverse=True)
    losses = sorted((val[k][0], c, k) for o, r, c, k in results if not r)
    nl = len(losses)
    keep = {}
    for _ in range(50):
        keep = {k: c for v, c, k in losses[:nl]}
        tot = sum(v * c for v, c, k in losses[:nl])
        n = sum(c for v, c, k in losses[:nl])
        lt, ln, kept = tot, n, 0.0
        for v, c, k in wins:
            if kept < minw - 1e-9:
                use = min(c, minw - kept)
                tot += use * v
                n += use
                kept += use
                keep[k] = use
                if use < c and v > tot / n:
                    tot += (c - use) * v
                    n += c - use
                    kept += c - use
                    keep[k] = c
            elif v > tot / n:
                tot += c * v
                n += c
                kept += c
                keep[k] = c
            else:
                break
        wt, wn = tot - lt, n - ln
        j = 0
        for v, c, k in losses:
            if wn == 0 or v <= wt / wn + 1e-12:
                wt += v * c
                wn += c
                j += 1
            else:
                break
        if j == nl:
            break
        nl = j
    return {k: (val[k][0], val[k][1], keep.get(k, 0.0), val[k][2]) for k in val}


def adjusted(dial, results, npi):
    """Kept weighted wins and losses for every team (the 'Adj W/L' column)."""
    return {t: team_npi(dial, results[t], npi)[1:] for t in results}
