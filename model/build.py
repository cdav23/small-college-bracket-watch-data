#!/usr/bin/env python3
"""Refresh scores, then write out/<board>.json for every board: NPI, ratings,
records, projected wins, tournament odds from simulated seasons, and every
game of the season (with win chances and each final's NPI breakdown).

  python build.py              refresh data, then build
  python build.py --no-fetch   build from cached data
  python build.py --sims 500   override the sims per board (BOARD_SIMS)
  python build.py --workers 4  split the sims across 4 processes (same results)
Also keeps out/history/<board>/<date>.json: the first build of each day, for
the page's movement arrows. Stdlib only."""

import argparse
import hashlib
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timezone, timedelta

import sch_data as SD
import sch_model as M
import sch_npi as P

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "out")
ET = timezone(timedelta(hours=-5))


def finals_signature(board):
    """Changes whenever a final is added or corrected."""
    h = hashlib.sha1()
    for g in SD.load_games(board):
        if g["st"] == "final":
            h.update(f'{g["id"]}:{g["hs"]}:{g["as"]};'.encode())
    return h.hexdigest()[:16]


def schedule_signature(board):
    """Changes when the upcoming schedule or a hand-kept rules file changes
    (schedule fixes, conference formats, non-conference list)."""
    h = hashlib.sha1()
    for g in SD.load_games(board):
        if g["st"] == "pre":
            h.update(f'{g["id"]}:{g["date"]}:{g["h"]}:{g["a"]};'.encode())
    for name in ("schedule_fixes.json", "conf_formats.json", "nonconf_games.json"):
        fn = os.path.join(HERE, name)
        if os.path.exists(fn):
            h.update(open(fn, "rb").read())
    return h.hexdigest()[:16]


def _write(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


MIN_SWING = 0.5


def _swing(b, g, ph):
    """How far the result moves make-field chances, for teams in either
    team's conference (and the two teams): rows (team, now, if home wins, if
    away wins, solid), solid = clears two standard errors of sampling noise;
    leverage = solid swings x 4p(1-p), the Hoops '27 importance input."""
    rec = b.swing.get(g["id"])
    if not rec:
        return None
    nh, na, ch, ca = rec
    if min(nh, na) < 25:
        return {"lev": 0.0, "rare": True, "d": []}
    reach = {g["h"], g["a"]}
    for c in {b.conf.get(g["h"]), b.conf.get(g["a"])}:
        if c and "independent" not in c:
            reach |= {t for t in b.members if b.conf.get(t) == c}
    rows = []
    for t in reach:
        ih, ia = 100.0 * ch[t] / nh, 100.0 * ca[t] / na
        d = ih - ia
        if abs(d) < MIN_SWING:
            continue
        a1, a2 = ih / 100.0, ia / 100.0
        se = 100.0 * ((a1 * (1 - a1) / nh + a2 * (1 - a2) / na) ** 0.5)
        rows.append((t, round(100 * b.tally[t]["field"] / b.sims, 1), round(ih, 1), round(ia, 1), abs(d) >= 2.0 * max(se, 0.25)))
    rows.sort(key=lambda r: -abs(r[2] - r[3]))
    solid = sum(abs(r[2] - r[3]) for r in rows if r[4])
    return {"lev": round(solid * 4.0 * ph * (1.0 - ph), 2), "rare": False, "d": [list(r) for r in rows[:6]]}


def _ct_team(b, t):
    """A team's conference tournament odds: in, alive at rounds 2..R, champion
    (percent), average seed and most common seed label."""
    rc, sd = b.ct_reach[t], b.ct_seed[t]
    if not rc["in"]:
        return None
    R = b.ct_rounds.get(b.conf.get(t), 0)
    nums = sum(int("".join(ch for ch in lab if ch.isdigit())) * n for lab, n in sd.items())
    return {"in": round(100 * rc["in"] / b.sims, 1), "reach": [round(100 * rc[k] / b.sims, 1) for k in range(2, R + 1)],
            "champ": round(100 * rc["champ"] / b.sims, 1), "seed": round(nums / rc["in"], 1),
            "sl": sd.most_common(1)[0][0], "pos": round(b.ct_pos[t] / b.sims + 1, 1)}


def _ct_confs(b):
    out = {}
    for c in sorted(b.ct_rounds):
        seeds, games = b.mock_tourney(c)
        out[c] = {"rounds": b.ct_rounds[c], "seed": seeds,
                  "games": [[w, l, round(p, 3), r] for w, l, p, r in games]}
    return out


def build_board(board, sims, log=print, workers=1):
    t0 = time.time()
    b = M.Board(board)
    b.simulate(sims=sims, log=log, workers=workers)
    npi = b.npi_now
    d2 = board.startswith("d2")

    # results keyed by game id, for each final's NPI breakdown
    res_k = {t: [] for t in b.members}
    for g in b.games:
        if g["st"] == "final" and b.in_div(g) and b.npi_game(g["h"], g["a"]):
            hw = g["hs"] > g["as"]
            s, k = b.site(g), b.kind(g)
            res_k[g["h"]].append((g["a"], 1 if hw else 0, P.weight(b.dial, k, s, hw), g["id"]))
            res_k[g["a"]].append((g["h"], 0 if hw else 1, P.weight(b.dial, k, -s, not hw), g["id"]))
    detail = {t: P.team_detail(b.dial, res_k[t], npi) for t in b.members}
    adj = {}
    for t in b.members:
        won = {k: r for o, r, c, k in res_k[t]}
        aw = sum(v[2] for k, v in detail[t].items() if won[k])
        al = sum(v[2] for k, v in detail[t].items() if not won[k])
        adj[t] = (aw, al)

    order = sorted(b.members, key=lambda t: -npi[t])
    rank = {t: i + 1 for i, t in enumerate(order)}
    rrank = {t: i + 1 for i, t in enumerate(sorted(b.members, key=lambda t: -b.r[t]))}
    div_rec, all_rec = b.records()

    conf_rec = defaultdict(lambda: [0, 0])
    sos_sum, sos_n = defaultdict(float), defaultdict(int)
    tiers = defaultdict(lambda: {25: [0, 0], 50: [0, 0], 100: [0, 0]})
    left = defaultdict(int)
    games_out = []
    for g in sorted(b.games, key=lambda g: (g["date"], g["id"])):
        hm, am = g["h"] in b.mset, g["a"] in b.mset
        if not (hm or am) or g["st"] == "canceled":
            continue
        ind = hm and am
        row = {"id": g["id"], "d": g["date"], "h": g["h"], "a": g["a"], "st": g["st"],
               "ind": ind, "k": b.kind(g) if ind else "nc"}
        if not hm:
            row["hn"] = g["hn"]
        if not am:
            row["an"] = g["an"]
        if g["st"] == "final":
            row["hs"], row["as"] = g["hs"], g["as"]
            row["site"] = b.site(g)
            if ind:
                hw = g["hs"] > g["as"]
                npi_ok = b.npi_game(g["h"], g["a"])
                for side, t, o, won in (("hv", g["h"], g["a"], hw), ("av", g["a"], g["h"], not hw)):
                    v = detail[t].get(g["id"])
                    if v:
                        row[side] = [round(v[0], 3), v[1], round(v[2], 2), round(v[3], 3)]
                    if npi_ok:
                        sos_sum[t] += npi[o]
                        sos_n[t] += 1
                        for n in (25, 50, 100):
                            if rank[o] <= n:
                                tiers[t][n][0 if won else 1] += 1
                    if b.conf_game(g):
                        conf_rec[t][0 if won else 1] += 1
        else:
            if g.get("tt"):
                row["tt"] = g["tt"]
            if g.get("te"):
                row["te"] = g["te"]
        if g["st"] != "final" and ind:
            row["ph"] = round(M.phi((b.r[g["h"]] - b.r[g["a"]] + b.hca) / b.sigma), 3)
            sw = _swing(b, g, row["ph"])
            if sw:
                row["sw"] = sw
            left[g["h"]] += 1
            left[g["a"]] += 1
        games_out.append(row)

    teams = []
    for t in order:
        ta = b.tally[t]
        seeded = ta["field"] if d2 else 0
        qwb = sum(v[3] * v[2] for v in detail[t].values())
        kept = adj[t][0] + adj[t][1]
        teams.append({
            "id": t, "name": b.name.get(t, t), "conf": b.conf.get(t, ""),
            "region": M.region_of(t, b.conf.get(t, "")) if d2 else "",
            "npi": round(npi[t], 3), "npi_rank": rank[t],
            "adj": [round(adj[t][0], 1), round(adj[t][1], 1)],
            "w": div_rec[t][0], "l": div_rec[t][1], "ow": all_rec[t][0], "ol": all_rec[t][1],
            "cw": conf_rec[t][0], "cl": conf_rec[t][1],
            "sos": round(sos_sum[t] / sos_n[t], 3) if sos_n[t] else None,
            "qwb": round(qwb / kept, 3) if kept else 0.0,
            "t25": tiers[t][25], "t50": tiers[t][50], "t100": tiers[t][100],
            "rating": round(b.r[t], 2), "rating_rank": rrank[t],
            "left": left.get(t, 0),
            "proj_w": round(b.wins_sum[t] / b.sims, 1),
            "proj_npi": round(b.npi_sum[t] / b.sims, 2),
            "field": round(100 * ta["field"] / b.sims, 1),
            "aq": round(100 * ta["aq"] / b.sims, 1),
            "conf_title": round(100 * ta["conf_title"] / b.sims, 1),
            "auto": round(100 * ta["auto"] / b.sims, 1),
            "inelig": t in M.INELIGIBLE[b.div],
            "top_seed": round(100 * ta["top_seed"] / b.sims, 1) if d2 else None,
            "avg_seed": round(b.seed_sum[t] / seeded, 2) if seeded else None,
            "ct": _ct_team(b, t),
        })
    played = sum(1 for g in b.games if g["st"] == "final" and b.in_div(g))
    remaining = sum(1 for g in b.games if g["st"] == "pre" and b.in_div(g))
    finals = [g["date"] for g in b.games if g["st"] == "final"]
    out = {
        "board": board, "updated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sig": finals_signature(board), "ssig": schedule_signature(board), "sims": b.sims, "teams_count": len(b.members),
        "games_played": played, "games_left": remaining,
        "hca": round(b.hca, 2), "sigma": round(b.sigma, 2), "neutral_games": len(b.neutral),
        "last_game": max(finals) if finals else None,
        "aq_confs": sorted({b.conf[t] for t in b.members if b.conf.get(t) and "independent" not in b.conf[t]}),
        "dial": b.dial, "teams": teams, "games": games_out,
        "ct": _ct_confs(b),
    }
    _write(os.path.join(OUT, board + ".json"), out)
    day = datetime.now(ET).date().isoformat()
    hist = os.path.join(OUT, "history", board, day + ".json")
    if not os.path.exists(hist):
        _write(hist, {t["id"]: [t["npi_rank"], t["field"]] for t in teams})
    log(f"{board}: {len(b.members)} teams, {played} played, {remaining} left, {time.time() - t0:.0f}s")
    return out


def needs_build(board):
    """New or corrected finals, a schedule or rules-file change, or the first
    run after 6 AM ET on a new day (dates and next games roll over)."""
    fn = os.path.join(OUT, board + ".json")
    if not os.path.exists(fn):
        return True
    try:
        old = json.load(open(fn, encoding="utf-8"))
    except Exception:
        return True
    if "games" not in old or old.get("sig") != finals_signature(board) or old.get("ssig") != schedule_signature(board):
        return True
    now = datetime.now(ET)
    built = datetime.fromisoformat(old["updated"]).astimezone(ET)
    # only a build from 6 AM on counts as the morning build
    return now.hour >= 6 and built < now.replace(hour=6, minute=0, second=0, microsecond=0)


# simulated seasons per division (D-II feeds the GDN app)
BOARD_SIMS = {"d2": 10000, "d3": 0}   # 0 = paused: the board keeps its last build


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-fetch", action="store_true")
    ap.add_argument("--sims", type=int, default=None, help="override BOARD_SIMS for every board")
    ap.add_argument("--boards", default=",".join(SD.BOARDS))
    ap.add_argument("--if-changed", action="store_true", help="only boards with new finals, schedule changes or a new day")
    ap.add_argument("--workers", type=int, default=int(os.environ.get("SCH_WORKERS", "1")), help="processes for the sims")
    a = ap.parse_args()
    t0 = time.time()
    boards = a.boards.split(",")
    if not a.no_fetch:
        SD.refresh_all(boards=boards)
    built = 0
    for board in boards:
        if a.if_changed and not needs_build(board):
            print(f"{board}: no new finals, skipped")
            continue
        sims = a.sims or BOARD_SIMS.get(board[:2], 1000)
        if not sims:
            print(f"{board}: paused, skipped")
            continue
        build_board(board, sims, workers=a.workers)
        built += 1
    print(f"build done in {time.time() - t0:.0f}s")
    print(f"BUILD={1 if built else 0}")


if __name__ == "__main__":
    main()
