#!/usr/bin/env python3
"""Division II and III basketball model: who belongs, NPI from finals, team
ratings from scores, and simulated seasons that end in each tournament field.

MEMBERS: a team belongs to the board's division when the NCAA game records
list it there (most of its games); new/provisional members the NCAA leaves
out of NPI are in EXCLUDE.

NEUTRAL SITES: a game is neutral when it is not played at the home team's
usual floor (the venue of most of its home games).

RATINGS: points above an average team in the division, from every final
between members (margin capped at CAP), pulled toward 0 by a prior worth
PRIOR games; home edge fit from the data. Game odds = normal(diff / sigma).

SIMS: each simulated season nudges every rating by an amount that shrinks
as a team plays, then plays each remaining game from a fixed random slot
(the game's place in the season's schedule), so one result never reshuffles
the draws of other games. Conference tournaments are a generic bracket from
the simulated standings (8 teams in leagues of 10+, 6 in 7-9, else 4), the
higher seed at home, each game with its own fixed slot. The champion takes
the automatic bid. Then NPI is solved for that season and the field picked:
  D-II: 8 regions of 8: the region's automatic qualifiers, then the best
        NPI teams left in the region; seeded 1-8 by NPI.
  D-III: 64 teams: every league's champion (UAA: regular-season champion),
        then the best NPI teams left nationally.
Stdlib only."""

import json
import math
import os
import random
from collections import Counter, defaultdict
from datetime import date

import sch_data as SD
import sch_npi as P

SELECTION_LAST_GAME = {"d2": "2027-03-07", "d3": "2027-02-28"}
POSTSEASON_FROM = {"d2": "2027-02-26"}      # D-II weights conference tournament games 1.0/1.0
FIELD = 64
REGION_SIZE = 8
AT_LARGE_MIN_GAMES = {"d2": 22, "d3": 10}   # at-large: D-II 22 D-II games incl. conf tourney (2026-27 manual; its 18 in-region part is not modeled); D-III our guard
TOURNEY_SLOTS = 32
FORMATS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "conf_formats.json"), encoding="utf-8")) \
    if os.path.exists(os.path.join(os.path.dirname(os.path.abspath(__file__)), "conf_formats.json")) else {}
_NC_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nonconf_games.json")
NONCONF = json.load(open(_NC_PATH, encoding="utf-8")) if os.path.exists(_NC_PATH) else {}
_FIX_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schedule_fixes.json")
FIXES = json.load(open(_FIX_PATH, encoding="utf-8")) if os.path.exists(_FIX_PATH) else {}
DOUBLEHEADER_FILL = {"d2-women": ("d2-men", {"gulf-south"})}   # women's games copied from the men's schedule
# schools in the membership process (NCAA 2026-27 provisional chart; Menlo
# advanced to active Sept 2026 on appeal): play their conference tournament
# but cannot take an NCAA bid; if one wins, the bid goes to the best-placed
# eligible team in the standings (aq_ineligible "runner-up": the runner-up)
INELIGIBLE = {"d2": {"middle-georgia-st", "ferrum", "tex-am-texarkana", "shawnee-st"},
              # NCAA 2026-27 D-III chart: reclassifying year 1, provisional years 2-3
              "d3": {"azusa-pacific", "st-francis-pa", "carlow", "penn-st-brandywine", "johnson-wales-charlotte", "regent"}}
# reclassifying schools whose league games count as non-conference this
# season (no standings place, no tournament): listed as independents
CONF_OVERRIDE = {"d2": {}, "d3": {"azusa-pacific": "diii-independent"}}
# reclassifying schools barred from their conference tournament altogether
# (they still count in the regular-season standings)
TOURNEY_OUT = {"d2": set(), "d3": {"st-francis-pa"}}
REG_SEASON_AQ = {"uaa"}      # no conference tournament: the regular-season champion takes the bid
EXCLUDE = {"d2": set(), "d3": set()}
# conference members whose games the NCAA leaves out of everyone's NPI this
# season (D-III chart: reclassifying year 1, provisional year 2); they still
# play their conference schedule and tournament
NPI_OUT = {"d2": set(), "d3": {"azusa-pacific", "st-francis-pa", "johnson-wales-charlotte", "regent"}}     # teams the NCAA leaves out of NPI (none in 2026-27)
CAP = 30
PRIOR = 3.0
SIM_SD = 5.0          # starting rating uncertainty, points
SIM_SD_GAMES = 3.0    # games at which the uncertainty has dropped by ~half (sqrt)

# D-II regions by conference (NCAA D-II basketball regions)
D2_REGIONS = {
    "Atlantic": ["ciaa", "mec", "psac"],
    "Central": ["gac", "mid-america-intercollegiate", "nsic"],
    "East": ["cacc", "ecc", "ne10"],
    "Midwest": ["gliac", "glvc", "g-mac"],
    "South": ["gulf-south", "siac", "sunshine-state"],
    "South Central": ["lone-star", "rmac"],
    "Southeast": ["conference-carolinas", "peach-belt", "sac"],
    "West": ["ccaa", "great-northwest", "pacwest"],
}
REGION_OF = {c: r for r, cs in D2_REGIONS.items() for c in cs}
# D-II independents: at-large only, placed in the region they sit in
INDEPENDENT_REGION = {"salem-intl": "Atlantic", "pr-rio-piedras": "South",
                      "pr-bayamon": "South", "pr-mayaguez": "South"}


def region_of(team, conf):
    return INDEPENDENT_REGION.get(team) or REGION_OF.get(conf, "")


def phi(x):
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


class Board:
    def __init__(self, board):
        self.board = board
        self.div = board[:2]
        self.dial = P.DIALS[board]
        self.games = [g for g in SD.load_games(board) if g["date"] <= SELECTION_LAST_GAME[self.div]]
        self.games = self._schedule_fixes(self.games)
        self.games += self._doubleheader_fill()
        self.det = SD.load_details(board)
        self._members()
        self._neutral()

    def _schedule_fixes(self, games):
        """Corrections from official league schedules (schedule_fixes.json):
        "fix" {id: {swap/date/h+hn/hs+as}} rewrites a feed game that is still
        scheduled (hs + as: a final score from a school's own schedule when
        the NCAA never marks the game final) (swap trades home and away names and conferences; h + hn
        replaces the home team); "drop" lists scheduled feed games that are
        not on the league's schedule; "add" lists league games the feed lacks,
        used until the feed has that date and matchup."""
        fx = FIXES.get(self.board, {})
        drop = set(fx.get("drop", {}))
        out = []
        for g in games:
            if g["id"] in drop and g["st"] == "pre":
                continue
            f = fx.get("fix", {}).get(g["id"])
            if f and g["st"] == "pre":
                g = dict(g)
                if f.get("swap"):
                    for x, y in (("h", "a"), ("hn", "an"), ("hc", "ac")):
                        g[x], g[y] = g[y], g[x]
                if f.get("date"):
                    g["date"] = f["date"]
                if f.get("h"):
                    g["h"], g["hn"] = f["h"], f["hn"]
                if f.get("hs") is not None:
                    g["hs"], g["as"], g["st"] = f["hs"], f["as"], "final"
            out.append(g)
        have = {(g["date"], g["h"], g["a"]) for g in out}
        for a in fx.get("add", []):
            if (a["date"], a["h"], a["a"]) not in have and a["date"] <= SELECTION_LAST_GAME[self.div]:
                out.append({"id": a["id"], "date": a["date"], "st": "pre", "h": a["h"], "hn": a["hn"],
                            "hc": a["hc"], "a": a["a"], "an": a["an"], "ac": a["ac"], "hs": None, "as": None})
        return out

    def _doubleheader_fill(self):
        """Leagues that play every date as a men's + women's doubleheader
        (DOUBLEHEADER_FILL): when a pair of league teams meets fewer times on
        this board than on the other, the other board's scheduled games for the
        pair on dates this board lacks are copied in (id "fill-<id>") until the
        counts match. Once the feed lists the real game the copy is not added."""
        src = DOUBLEHEADER_FILL.get(self.board)
        if not src:
            return []
        other, confs = src
        league = lambda g: g["hc"] in confs and g["hc"] == g["ac"] and g["date"] <= SELECTION_LAST_GAME[self.div]
        pair = lambda g: frozenset((g["h"], g["a"]))
        mine = [g for g in self.games if league(g)]
        theirs = [g for g in SD.load_games(other) if league(g)]
        n_mine, n_theirs = Counter(map(pair, mine)), Counter(map(pair, theirs))
        dates = {(pair(g), g["date"]) for g in mine}
        add = []
        for g in sorted(theirs, key=lambda g: g["date"]):
            p = pair(g)
            if g["st"] == "pre" and n_mine[p] < n_theirs[p] and (p, g["date"]) not in dates:
                add.append(dict(g, id="fill-" + g["id"]))
                n_mine[p] += 1
        return add

    # ---- who belongs -------------------------------------------------
    def _members(self):
        votes, seen = Counter(), Counter()
        names, confs = {}, defaultdict(Counter)
        for g in self.games:
            for s in ("h", "a"):
                t = g[s]
                names[t] = g[s + "n"] or t
                if g[s + "c"]:
                    confs[t][g[s + "c"]] += 1
            d = self.det.get(g["id"])
            if d:
                for s, dv in (("h", d[1]), ("a", d[2])):
                    seen[g[s]] += 1
                    votes[g[s]] += dv == self.div
        members = {t for t in seen if votes[t] * 2 > seen[t]}
        # teams with no final yet: in if they share a conference with members
        member_confs = {confs[t].most_common(1)[0][0] for t in members if confs[t]}
        for t in names:
            if t not in seen and confs[t] and confs[t].most_common(1)[0][0] in member_confs:
                members.add(t)
        self.name = names
        self.conf = {t: (confs[t].most_common(1)[0][0] if confs[t] else "") for t in names}
        self.conf.update(CONF_OVERRIDE[self.div])
        # no conference listed at all (not even independent): not a full member here
        self.members = sorted(t for t in members - EXCLUDE[self.div] if self.conf.get(t))
        self.mset = set(self.members)

    # ---- neutral sites ----------------------------------------------
    def _neutral(self):
        homes = defaultdict(Counter)
        for g in self.games:
            d = self.det.get(g["id"])
            if g["st"] == "final" and d:
                homes[g["h"]][d[0]] += 1
        self.usual = {t: c.most_common(1)[0][0] for t, c in homes.items()}
        self.neutral = set()
        for g in self.games:
            d = self.det.get(g["id"])
            if g["st"] == "final" and d and d[0] and d[0] != self.usual.get(g["h"]):
                self.neutral.add(g["id"])

    def site(self, g):
        return 0 if g["id"] in self.neutral else 1

    def kind(self, g):
        if g["hc"] and g["hc"] == g["ac"] and "independent" not in g["hc"]:
            if self.div in POSTSEASON_FROM and g["date"] >= POSTSEASON_FROM[self.div]:
                return "ps"
            return "cf"
        return "nc"

    def conf_game(self, g):
        """Counts in the conference standings: a conference game the league
        has not listed as non-conference (nonconf_games.json)."""
        ov = CONF_OVERRIDE[self.div]
        return (self.kind(g) != "nc" and g["id"] not in NONCONF.get(self.board, {})
                and g["h"] not in ov and g["a"] not in ov)

    def in_div(self, g):
        return g["h"] in self.mset and g["a"] in self.mset

    def npi_game(self, h, a):
        out = NPI_OUT[self.div]
        return h not in out and a not in out

    # ---- NPI from finals ---------------------------------------------
    def results(self, extra=()):
        """{team: [(opp, won, weight)]} from finals between members, plus
        extra simulated games given as (home, away, home_won, site, kind)."""
        res = {t: [] for t in self.members}
        for g in self.games:
            if g["st"] != "final" or not self.in_div(g) or not self.npi_game(g["h"], g["a"]):
                continue
            hw = g["hs"] > g["as"]
            self._add(res, g["h"], g["a"], hw, self.site(g), self.kind(g))
        for h, a, hw, site, kind in extra:
            if self.npi_game(h, a):
                self._add(res, h, a, hw, site, kind)
        return res

    def _add(self, res, h, a, hw, site, kind):
        res[h].append((a, 1 if hw else 0, P.weight(self.dial, kind, site, hw)))
        res[a].append((h, 0 if hw else 1, P.weight(self.dial, kind, -site, not hw)))

    def records(self):
        """In-division and overall W-L from finals."""
        div, tot = defaultdict(lambda: [0, 0]), defaultdict(lambda: [0, 0])
        for g in self.games:
            if g["st"] != "final":
                continue
            hw = g["hs"] > g["as"]
            for t, won in ((g["h"], hw), (g["a"], not hw)):
                if t in self.mset:
                    tot[t][0 if won else 1] += 1
                    if self.in_div(g):
                        div[t][0 if won else 1] += 1
        return div, tot

    # ---- ratings ----------------------------------------------------
    def ratings(self):
        rows = []
        for g in self.games:
            if g["st"] == "final" and self.in_div(g):
                m = max(-CAP, min(CAP, g["hs"] - g["as"]))
                rows.append((g["h"], g["a"], m, self.site(g)))
        r = {t: 0.0 for t in self.members}
        hca = 3.0
        played = defaultdict(list)
        for i, (h, a, m, s) in enumerate(rows):
            played[h].append(i)
            played[a].append(i)
        for _ in range(300):
            for t in self.members:
                num = 0.0
                for i in played[t]:
                    h, a, m, s = rows[i]
                    num += (m - hca * s - r[a]) if t == h else (-(m - hca * s) - r[h])
                r[t] = num / (len(played[t]) + PRIOR)
            mean = sum(r.values()) / max(1, len(r))
            for t in r:
                r[t] -= mean
            hs = [m - (r[h] - r[a]) for h, a, m, s in rows if s]
            hca = sum(hs) / len(hs) if hs else 3.0
        res = [m - (r[h] - r[a] + hca * s) for h, a, m, s in rows]
        sigma = math.sqrt(sum(x * x for x in res) / max(1, len(res) - len(r))) if res else 11.0
        self.r, self.hca, self.sigma = r, hca, max(8.0, sigma)
        self.n_played = {t: len(played[t]) for t in self.members}
        return r

    # ---- one simulated season --------------------------------------
    def simulate(self, sims=1000, seed=2027, log=None, watch_days=3, workers=1):
        """Simulated seasons. Season s always draws from random.Random(seed * 1000003 + s)
        and random.Random(seed * 7919 + s), so splitting the seasons across worker
        processes (workers > 1) gives the same counts as one process."""
        today = date.today().isoformat()
        ctx = self._sim_setup(watch_days, today)
        if workers > 1 and sims >= 2 * workers:
            from concurrent.futures import ProcessPoolExecutor
            cuts = [sims * i // workers for i in range(workers + 1)]
            with ProcessPoolExecutor(max_workers=workers) as ex:
                futs = [ex.submit(_sim_chunk, self.board, cuts[i], cuts[i + 1], seed, watch_days, today)
                        for i in range(workers)]
                for fu in futs:
                    self._merge_chunk(ctx, fu.result())
            if log:
                log(f"{self.board}: {sims}/{sims} sims ({workers} workers)")
        else:
            self._sim_loop(0, sims, sims, seed, log, ctx)
        tally, wins_sum, npi_sum, seed_sum = ctx[7:11]
        self.sims = sims
        self.tally, self.wins_sum, self.npi_sum, self.seed_sum = tally, wins_sum, npi_sum, seed_sum
        return tally

    def _sim_setup(self, watch_days, today):
        self.ratings()
        base_npi = P.solve(self.dial, self.results())
        self.npi_now = base_npi
        sched = sorted((g for g in self.games if self.in_div(g) and g["st"] != "canceled"),
                       key=lambda g: (g["date"], g["id"]))
        slot = {g["id"]: i for i, g in enumerate(sched)}
        todo = [g for g in sched if g["st"] == "pre"]
        played_finals = [g for g in sched if g["st"] == "final"]
        confs = defaultdict(list)
        for t in self.members:
            c = self.conf.get(t)
            if c and "independent" not in c:     # independents: at-large only
                confs[c].append(t)
        conf_list = sorted(confs)
        nslots = len(sched)
        tally = {t: Counter() for t in self.members}
        wins_sum = Counter()
        npi_sum = Counter()
        seed_sum = Counter()
        horizon = date.fromordinal(date.fromisoformat(today).toordinal() + watch_days - 1).isoformat()
        # games in the next few days: field counts by result, for importance
        self.swing = {g["id"]: [0, 0, Counter(), Counter()] for g in todo if today <= g["date"] <= horizon}
        self.ct_seed = {t: Counter() for t in self.members}     # tournament seed label -> sims
        self.ct_reach = {t: Counter() for t in self.members}    # "in", round k alive (k >= 2), "champ"
        self.ct_pos = Counter()                                 # summed standings place
        self.ct_rounds = {}
        return (sched, slot, todo, played_finals, confs, conf_list, nslots, tally, wins_sum, npi_sum, seed_sum, base_npi)

    def _merge_chunk(self, ctx, part):
        tally, wins_sum, npi_sum, seed_sum = ctx[7:11]
        for t, c in part["tally"].items():
            tally[t].update(c)
        wins_sum.update(part["wins_sum"])
        for t, v in part["npi_sum"].items():
            npi_sum[t] += v
        seed_sum.update(part["seed_sum"])
        for gid, rec in part["swing"].items():
            mine = self.swing[gid]
            mine[0] += rec[0]
            mine[1] += rec[1]
            mine[2].update(rec[2])
            mine[3].update(rec[3])
        for t, c in part["ct_seed"].items():
            self.ct_seed[t].update(c)
        for t, c in part["ct_reach"].items():
            self.ct_reach[t].update(c)
        self.ct_pos.update(part["ct_pos"])
        for c, r in part["ct_rounds"].items():
            self.ct_rounds[c] = max(self.ct_rounds.get(c, 0), r)

    def _sim_loop(self, lo, hi, sims, seed, log, ctx):
        (sched, slot, todo, played_finals, confs, conf_list, nslots, tally, wins_sum, npi_sum, seed_sum, base_npi) = ctx
        for s in range(lo, hi):
            rng = random.Random(seed * 1000003 + s)
            u = [rng.random() for _ in range(nslots + TOURNEY_SLOTS * len(conf_list))]
            zr = random.Random(seed * 7919 + s)
            rs = {}
            for t in self.members:
                sd = SIM_SD * math.sqrt(SIM_SD_GAMES / (SIM_SD_GAMES + self.n_played.get(t, 0)))
                rs[t] = self.r[t] + zr.gauss(0.0, sd)
            extra = []
            outcome = {}
            cw, cl, wins, ng = Counter(), Counter(), Counter(), Counter()
            h2h = Counter()
            cres = []
            for g in played_finals:
                hw = g["hs"] > g["as"]
                wins[g["h"] if hw else g["a"]] += 1
                ng[g["h"]] += 1
                ng[g["a"]] += 1
                if self.conf_game(g):
                    cw[g["h"] if hw else g["a"]] += 1
                    cl[g["a"] if hw else g["h"]] += 1
                    h2h[(g["h"], g["a"]) if hw else (g["a"], g["h"])] += 1
                    cres.append((g["h"], g["a"], hw, self.site(g)))
            for g in todo:
                p = phi((rs[g["h"]] - rs[g["a"]] + self.hca) / self.sigma)
                hw = u[slot[g["id"]]] < p
                if g["id"] in self.swing:
                    outcome[g["id"]] = hw
                extra.append((g["h"], g["a"], hw, 1, self.kind(g)))
                wins[g["h"] if hw else g["a"]] += 1
                ng[g["h"]] += 1
                ng[g["a"]] += 1
                if self.conf_game(g):
                    cw[g["h"] if hw else g["a"]] += 1
                    cl[g["a"] if hw else g["h"]] += 1
                    h2h[(g["h"], g["a"]) if hw else (g["a"], g["h"])] += 1
                    cres.append((g["h"], g["a"], hw, self.site(g)))
            vals = {}
            if any("points" in (self._entry(c).get("steps") or ()) for c in conf_list):
                vals["points"] = self._point_rating(cres, cw, cl)
            if any("road_pct" in (self._entry(c).get("steps") or ()) for c in conf_list):
                rw, rl = Counter(), Counter()
                for h, a, hw, site in cres:
                    if site:
                        (rl if hw else rw)[a] += 1
                vals["road_pct"] = {t: rw[t] / max(1, rw[t] + rl[t]) for t in set(rw) | set(rl)}
            if any("overall_pct" in (self._entry(c).get("steps") or ()) for c in conf_list):
                vals["overall_pct"] = {t: wins[t] / max(1, ng[t]) for t in ng}
            if any("pi" in (self._entry(c).get("steps") or ()) for c in conf_list):
                vals["pi"] = self._performance_indicator(cres, cw, cl)
            if any(self._entry(c).get("seed") == "prs" for c in conf_list):
                vals["prs"] = self._prs(cres, cw, cl)
            aq = {}
            rs_npi = None
            if any(self._entry(c).get("npi") for c in conf_list):
                rs_npi = P.solve(self.dial, self.results(extra), start=base_npi, tol=0.05, max_iter=8)
            for ci, c in enumerate(conf_list):
                last = rs_npi if rs_npi and self._entry(c).get("npi") else rs
                prim = vals.get("prs") if self._entry(c).get("seed") == "prs" else None
                if self._entry(c).get("seed") == "division":
                    teams = self._division_standings(c, confs[c], cres, cw, cl, h2h, rs, last)
                else:
                    teams = self._standings(confs[c], cw, cl, h2h, rs, self._tb_steps(c), last, vals, prim)
                for i, t in enumerate(teams):
                    self.ct_pos[t] += i
                if c in REG_SEASON_AQ:
                    champ, games = teams[0], []
                else:
                    field_ok = [t for t in teams if t not in TOURNEY_OUT[self.div]]
                    champ, games = self._conf_tourney(c, field_ok, rs, u, nslots + TOURNEY_SLOTS * ci)
                    self._tally_tourney(c, games)
                for h, a, hw, site in games:
                    extra.append((h, a, hw, site, "ps" if self.div == "d2" else "cf"))
                    wins[h if hw else a] += 1
                    ng[h] += 1
                    ng[a] += 1
                tally[champ]["conf_title"] += 1
                bid = champ
                if champ in INELIGIBLE[self.div]:
                    bid = None
                    if self._entry(c).get("aq_ineligible") == "runner-up" and games:
                        h, a_, hw, _ = games[-1]
                        bid = a_ if hw else h
                        if bid in INELIGIBLE[self.div]:
                            bid = None
                    if bid is None:
                        bid = next((t for t in teams if t not in INELIGIBLE[self.div]), None)
                if bid:
                    tally[bid]["auto"] += 1
                    aq[c] = bid
            npi = P.solve(self.dial, self.results(extra), start=base_npi, tol=0.005, max_iter=40)
            field, seeds = self._field(npi, aq, ng)
            for t in self.members:
                wins_sum[t] += wins[t]
                npi_sum[t] += npi[t]
            for gid, hw in outcome.items():
                rec = self.swing[gid]
                rec[0 if hw else 1] += 1
                cnt = rec[2 if hw else 3]
                for t in field:
                    cnt[t] += 1
            for t in field:
                tally[t]["field"] += 1
                if t in aq.values():
                    tally[t]["aq"] += 1
            for t, sd_ in seeds.items():
                seed_sum[t] += sd_
                if sd_ == 1:
                    tally[t]["top_seed"] += 1
            if log and (s + 1) % 250 == 0:
                log(f"{self.board}: {s + 1}/{sims} sims")


    def _tally_tourney(self, c, games):
        info = self._ct
        R = info["rounds"]
        self.ct_rounds[c] = max(self.ct_rounds.get(c, 0), R)
        lost = {}
        for (a, b, aw, _), r in zip(games, info["rnd"]):
            lost[b if aw else a] = r
        for t, lab in info["seed"].items():
            self.ct_seed[t][lab] += 1
            rc = self.ct_reach[t]
            rc["in"] += 1
            lr = lost.get(t, R + 1)
            for k in range(2, lr + 1):
                rc[k] += 1
            if t not in lost:
                rc["champ"] += 1

    def mock_tourney(self, c):
        """One deterministic run of a conference tournament for the mock bracket:
        teams in order of average simulated standings place, and each game won by
        the team that gets past that round more often in the simulations (the
        likeliest champion always advances). Returns (seed labels, [(winner,
        loser, chance the winner gets past that round, round)])."""
        mem = [t for t in self.members if self.conf.get(t) == c and t not in TOURNEY_OUT[self.div]]
        if not mem or c in REG_SEASON_AQ:
            return {}, []
        order = sorted(mem, key=lambda t: (self.ct_pos[t], -self.r[t]))
        champ = max(mem, key=lambda t: (self.ct_reach[t]["champ"], self.ct_reach[t]["in"], self.r[t]))
        R = self.ct_rounds.get(c, 0)

        def past(t, r):
            return self.ct_reach[t]["champ"] if r >= R else self.ct_reach[t][r + 1]

        def pick(a, b, r):
            if champ in (a, b):
                return champ
            return max((a, b), key=lambda t: (past(t, r), self.ct_reach[t]["champ"], self.r[t]))
        _, games = self._conf_tourney(c, order, dict(self.r), [0.5] * TOURNEY_SLOTS, 0, pick)
        out = []
        for (a, b, aw, _), r in zip(games, self._ct["rnd"]):
            w, l = (a, b) if aw else (b, a)
            out.append((w, l, past(w, r) / self.sims, r))
        return dict(self._ct["seed"]), out

    def _format(self, conf):
        """(teams, host) for a conference tournament: from conf_formats.json if
        listed (key "<conf>" or "<conf>/<men|women>"), otherwise generic: D-II
        8 teams at a neutral site, D-III 6 (8 for 12+ teams) at the higher seed."""
        g = self.board.split("-")[1]
        f = FORMATS.get(self.div, {})
        x = f.get(f"{conf}/{g}") or f.get(conf)
        if x:
            return x.get("teams"), x.get("host", "higher"), x.get("final_home")
        if self.div == "d2":
            return 8, "neutral", None
        return None, "higher", None

    def _entry(self, conf):
        g = self.board.split("-")[1]
        f = FORMATS.get(self.div, {})
        return f.get(f"{conf}/{g}") or f.get(conf) or {}

    @staticmethod
    def _performance_indicator(cres, cw, cl):
        """Performance Indicator (RMAC): each conference game scores by result,
        site and the opponent's final conference win pct, averaged over the
        team's conference games. Wins 12-23, losses 0-11: +3 per opponent band
        (.250+, .500+, .750+), +1 neutral, +2 road."""
        pct = {t: cw[t] / max(1, cw[t] + cl[t]) for t in set(cw) | set(cl)}

        def band(t):
            p = pct.get(t, 0.0)
            return 3 if p >= 0.75 else 2 if p >= 0.5 else 1 if p >= 0.25 else 0
        pts, n = Counter(), Counter()
        for h, a, hw, site in cres:
            for t, o, won in ((h, a, hw), (a, h, not hw)):
                loc = 1 if site == 0 else (0 if t == h else 2)
                pts[t] += (12 if won else 0) + 3 * band(o) + loc
                n[t] += 1
        return {t: pts[t] / n[t] for t in n}

    @staticmethod
    def _point_rating(cres, cw, cl):
        """Conference point rating (NSIC): each conference game scores by
        result, site and the opponent's final conference win pct. Wins: road
        7/6/5/4, home or neutral 6/5/4/3; losses 3/2/1/0 (opponent at .750+,
        .500+, .250+, below)."""
        pct = {t: cw[t] / max(1, cw[t] + cl[t]) for t in set(cw) | set(cl)}

        def band(t):
            p = pct.get(t, 0.0)
            return 3 if p >= 0.75 else 2 if p >= 0.5 else 1 if p >= 0.25 else 0
        pts = Counter()
        for h, a, hw, site in cres:
            w, l = (h, a) if hw else (a, h)
            road = site == 1 and w == a
            pts[w] += band(l) + (4 if road else 3)
            pts[l] += band(w)
        return pts

    @staticmethod
    def _prs(cres, cw, cl):
        """GLVC Point Rating System: average points per conference game. Wins
        over .750+/.500+/.250+/under opponents: road 7/6/4.5/3.5, home or
        neutral 6.5/5/4/3; losses 2.5/2/1, and to an under-.250 team .5 on
        the road, 0 at home (opponents' final conference win pct)."""
        pct = {t: cw[t] / max(1, cw[t] + cl[t]) for t in set(cw) | set(cl)}

        def band(t):
            p = pct.get(t, 0.0)
            return 3 if p >= 0.75 else 2 if p >= 0.5 else 1 if p >= 0.25 else 0
        win_road, win_home = (3.5, 4.5, 6, 7), (3, 4, 5, 6.5)
        pts, n = Counter(), Counter()
        for h, a, hw, site in cres:
            w, l = (h, a) if hw else (a, h)
            road = site == 1 and w == a
            pts[w] += (win_road if road else win_home)[band(l)]
            bl = band(w)
            pts[l] += (0.5 if (site == 1 and l == a) else 0.0) if bl == 0 else (1, 2, 2.5)[bl - 1]
            n[w] += 1
            n[l] += 1
        return {t: pts[t] / n[t] for t in n}

    def _fixed_bracket(self, x, seeded, rs, u, base, host, pick=None):
        """Bracket given game by game: seeds are division labels (e.g. E1 =
        best East team in the standings), Gk = winner of game k (1-based).
        Neutral host: every game site 0. Otherwise the lower seed number hosts
        (ties: better overall standing); from game site_from (1-based) on, every
        game is at the gym of the best seed still alive, preferring the
        site_div division (neutral unless that team plays). Site host: every
        game at final_home's gym (neutral unless it plays). No divisions: one
        group, labels A1, A2, ..."""
        label, num = {}, {}
        divisions = x.get("divisions") or {"all": seeded}
        for name, members in divisions.items():
            ranked = [t for t in seeded if t in members]
            for i, t in enumerate(ranked):
                label[f"{name[0].upper()}{i + 1}"] = t
                num[t] = i + 1
        rank = {t: i for i, t in enumerate(seeded)}
        site_from = x.get("site_from")
        alive_host = None
        winners, games = [], []
        depth = []
        for p1, p2 in x["bracket"]:
            depth.append(1 + max([depth[int(q[1:]) - 1] for q in (p1, p2) if q[0] == "G"] or [0]))
        one = len(divisions) == 1
        used = {q for pair in x["bracket"] for q in pair if q[0] != "G"}
        self._ct = {"seed": {t: (str(num[t]) if one else q) for q, t in label.items() if q in used},
                    "rnd": [], "rounds": depth[-1] if depth else 0}
        for k, (p1, p2) in enumerate(x["bracket"]):
            if site_from and k + 1 == site_from:
                left = [w for w in winners[site_from - 1 - 4:site_from - 1] if w]
                pref = set(divisions.get(x.get("site_div"), []))
                alive_host = min(left, key=lambda t: (t not in pref, num[t], rank[t])) if left else None
            a, b = [winners[int(q[1:]) - 1] if q[0] == "G" else label.get(q) for q in (p1, p2)]
            if a is None or b is None:
                winners.append(a or b)
                continue
            if (num[b], rank[b]) < (num[a], rank[a]):
                a, b = b, a
            if (host == "neutral" or (x.get("neutral_from") and k + 1 >= x["neutral_from"])
                    or k + 1 in x.get("neutral_games", ())):
                site = 0
            elif host == "site":
                site = 0
                home = x.get("final_home")
                if home in (a, b):
                    a, b = home, (b if a == home else a)
                    site = 1
            elif alive_host is not None:
                site = 0
                if alive_host in (a, b):
                    a, b = alive_host, (b if a == alive_host else a)
                    site = 1
            else:
                site = 1
            pr = phi((rs[a] - rs[b] + (self.hca if site else 0.0)) / self.sigma)
            aw = pick(a, b, depth[k]) == a if pick else u[base + k] < pr
            games.append((a, b, aw, site))
            self._ct["rnd"].append(depth[k])
            winners.append(a if aw else b)
        return winners[-1], games

    def _division_standings(self, conf, teams, cres, cw, cl, h2h, rs, last):
        """Seeding by division (CIAA, SIAC): each division ordered on its own by
        win pct in games inside the division (div_by "conf": overall
        conference win pct instead), ties by the league's steps (conf_pct =
        overall conference win pct), then the divisions merged."""
        divs = self._entry(conf)["divisions"]
        div_of = {t: d for d, ms in divs.items() for t in ms}
        dw, dl = Counter(), Counter()
        for h, a, hw, _ in cres:
            if h in div_of and div_of.get(h) == div_of.get(a):
                dw[h if hw else a] += 1
                dl[a if hw else h] += 1
        vals = {"conf_pct": {t: cw[t] / max(1, cw[t] + cl[t]) for t in teams}}
        if self._entry(conf).get("div_by") == "conf":
            dpct = vals["conf_pct"]
        else:
            dpct = {t: dw[t] / max(1, dw[t] + dl[t]) for t in teams}
        out = []
        for d, ms in divs.items():
            group = [t for t in teams if div_of.get(t) == d]
            out += self._standings(group, cw, cl, h2h, rs, self._tb_steps(conf), last, vals, dpct)
        out += [t for t in teams if t not in div_of]
        return out

    def _tb_steps(self, conf):
        x = self._entry(conf)
        return tuple(x.get("steps") or ("h2h", "each_down"))

    def _conf_tourney(self, conf, seeded, rs, u, base, pick=None):
        """Single elimination, standard bracket, byes to the top seeds.
        host: higher = higher seed hosts every game; top = higher seed hosts the
        first round, then everything is at the #1 seed's gym; neutral = all
        games neutral; first-neutral = higher seed hosts the first round, the
        rest neutral; final-site = higher seed hosts until a final at a fixed
        site (neutral, unless final_home is playing there); site = every game
        at one site (neutral, unless final_home, the host school, plays).
        seed1 = every game at the #1 seed's gym (neutral unless #1 plays).
        top-alive = higher seed hosts the first round, then every game is at
        the gym of the best seed left (neutral unless it plays); first-site =
        higher seed hosts the first round, then every game at final_home.
        seed = rating: seeded by power rating instead of standings; host_in:
        the host school always takes the last spot if it would miss. Returns (champion, [(home, away, home_won, site)])."""
        n = len(seeded)
        size, host, final_home = self._format(conf)
        if not size:
            size = 8 if n >= 12 else 6
        size = min(size, n)
        if size < 2:
            self._ct = {"seed": {}, "rnd": [], "rounds": 0}
            return seeded[0], []
        x = self._entry(conf)
        if x.get("seed") == "rating":
            seeded = sorted(seeded, key=lambda t: -rs[t])
        if x.get("bracket"):
            return self._fixed_bracket(x, seeded, rs, u, base, host, pick)
        s = seeded[:size]
        if x.get("host_in") and final_home in seeded and final_home not in s:
            s = sorted(s[:-1] + [final_home], key=lambda t: -rs[t])
        P = 1
        while P < size:
            P *= 2
        order = [1]
        while len(order) < P:
            m = 2 * len(order) + 1
            order = [x for a in order for x in (a, m - a)]
        slots = [s[i - 1] if i <= size else None for i in order]
        self._ct = {"seed": {t: str(i + 1) for i, t in enumerate(s)}, "rnd": [], "rounds": order and len(order).bit_length() - 1}
        if host == "seed1":
            host, final_home = "site", s[0]
        first = host in ("top-alive", "first-site")
        k = [0]
        games = []
        rnd = 0
        while len(slots) > 1:
            nxt = []
            for i in range(0, len(slots), 2):
                a, b = slots[i], slots[i + 1]
                if a is None or b is None:
                    nxt.append(a or b)
                    continue
                a, b = self._order(a, b, s)
                if host == "site" or (host == "final-site" and len(slots) == 2):
                    site = 0
                    if final_home in (a, b):
                        a, b = (final_home, b if a == final_home else a)
                        site = 1
                elif host == "neutral":
                    site = 0
                elif host == "first-neutral":
                    site = 1 if rnd == 0 else 0
                elif host == "top" and rnd > 0 and k[0] > 0 and s[0] not in (a, b):
                    site = 0
                else:
                    site = 1
                p = phi((rs[a] - rs[b] + (self.hca if site else 0.0)) / self.sigma)
                aw = pick(a, b, rnd + 1) == a if pick else u[base + k[0]] < p
                k[0] += 1
                games.append((a, b, aw, site))
                self._ct["rnd"].append(rnd + 1)
                nxt.append(a if aw else b)
            slots = nxt
            rnd += 1
            if first and rnd == 1:
                if host == "top-alive":
                    alive = [t for t in slots if t]
                    final_home = min(alive, key=s.index) if alive else None
                host, first = "site", False
        return slots[0], games

    @staticmethod
    def _standings(teams, cw, cl, h2h, rs, steps=("h2h", "each_down"), last=None, vals=None, primary=None):
        """Conference order: win percentage, ties broken by the league's steps
        (default: record among the tied teams, then record against each other
        team from the top of the standings down), then rating as a stand-in
        for later steps (or end-of-regular-season NPI, passed as last, for
        leagues whose next step is NPI). Steps: h2h, above_combined (combined record against
        every team above the tie), each_down, h2h_if2 (head-to-head only when the
        tied teams all met twice), or a per-team value passed in vals (e.g.
        points, the NSIC point rating). When a step separates the
        leaders of a tie, both the leaders and the teams left restart at the
        first step among themselves."""
        pct = {t: cw[t] / max(1, cw[t] + cl[t]) for t in teams}
        if primary is not None:
            pct = {t: primary.get(t, 0.0) for t in teams}
        prelim = sorted(teams, key=lambda t: (-pct[t], -rs[t]))

        def vs(t, opps):
            w = sum(h2h[(t, o)] for o in opps if o != t)
            l = sum(h2h[(o, t)] for o in opps if o != t)
            return w / (w + l) if w + l else 0.5

        def order(g):
            if len(g) <= 1:
                return g
            above = prelim[:min(prelim.index(t) for t in g)]
            fns = []
            for st in steps:
                if st == "h2h":
                    fns.append(lambda t: vs(t, g))
                elif st == "h2h_if2":
                    if all(h2h[(a, b)] + h2h[(b, a)] >= 2 for a in g for b in g if a < b):
                        fns.append(lambda t: vs(t, g))
                elif st in (vals or {}):
                    fns.append(lambda t, v=vals[st]: v.get(t, 0))
                elif st == "above_combined" and above:
                    fns.append(lambda t: vs(t, above))
                elif st == "each_down":
                    fns += [lambda t, o=o: vs(t, [o]) for o in prelim if o not in g]
            fns.append(lambda t: (last or rs)[t])
            for step in fns:
                val = {t: step(t) for t in g}
                best = max(val.values())
                top = [t for t in g if val[t] == best]
                if len(top) < len(g):
                    return order(top) + order([t for t in g if t not in top])
            return sorted(g)

        out = []
        for key in sorted({round(pct[t], 9) for t in teams}, reverse=True):
            out += order([t for t in prelim if round(pct[t], 9) == key])
        return out

    @staticmethod
    def _order(a, b, seeded):
        return (a, b) if seeded.index(a) < seeded.index(b) else (b, a)

    def _field(self, npi, aq, ng):
        champs = set(aq.values())
        order = sorted((t for t in self.members if (t in champs or ng[t] >= AT_LARGE_MIN_GAMES[self.div])
                        and t not in INELIGIBLE[self.div]), key=lambda t: -npi[t])
        if self.div == "d3":
            field = list(dict.fromkeys(aq.values()))
            for t in order:
                if len(field) >= FIELD:
                    break
                if t not in field:
                    field.append(t)
            return set(field), {}
        field, seeds = set(), {}
        for region, cs in D2_REGIONS.items():
            mine = [t for t in order if region_of(t, self.conf.get(t)) == region]
            picks = [aq[c] for c in cs if c in aq]
            for t in mine:
                if len(picks) >= REGION_SIZE:
                    break
                if t not in picks:
                    picks.append(t)
            for i, t in enumerate(sorted(picks, key=lambda t: -npi[t])):
                seeds[t] = i + 1
            field.update(picks)
        return field, seeds


def _sim_chunk(board, lo, hi, seed, watch_days, today):
    """Worker process: seasons lo..hi-1 of a board, returned as plain counts."""
    b = Board(board)
    ctx = b._sim_setup(watch_days, today)
    b._sim_loop(lo, hi, hi, seed, None, ctx)
    tally, wins_sum, npi_sum, seed_sum = ctx[7:11]
    return {"tally": tally, "wins_sum": wins_sum, "npi_sum": dict(npi_sum), "seed_sum": seed_sum,
            "swing": b.swing, "ct_seed": b.ct_seed, "ct_reach": b.ct_reach, "ct_pos": b.ct_pos,
            "ct_rounds": b.ct_rounds}
