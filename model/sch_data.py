#!/usr/bin/env python3
"""Scores for Division II and III basketball from the NCAA scoreboard mirror
(ncaa-api.henrygd.me), cached under data/.

  data/scores/<board>/<YYYYMMDD>.json   one day's games, compact
  data/games/<board>.json               per final game: venue key and both
                                        teams' divisions (from /game/<id>)

A board is a division and gender: d2-men, d2-women, d3-men, d3-women.
Finals only: live and upcoming games are kept as scheduled games.
Stdlib only."""

import json
import os
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
API = "https://ncaa-api.henrygd.me"
UA = "small-college-hoops/1.0"
BOARDS = ("d2-men", "d2-women", "d3-men", "d3-women")
SEASON_START = date(2026, 11, 1)
SEASON_END = date(2027, 3, 7)        # last regular-season / conference tournament day fetched
RECHECK_DAYS = 3                      # past days fetched again each run (late finals, fixes)
FUTURE_MAX_AGE = 12 * 3600            # schedule days refreshed at most twice a day

_lock = threading.Lock()
_last = [0.0]


def _get(path, tries=3):
    """GET json, at most ~4 requests a second across threads."""
    for k in range(tries):
        with _lock:
            wait = _last[0] + 0.25 - time.time()
            if wait > 0:
                time.sleep(wait)
            _last[0] = time.time()
        try:
            req = urllib.request.Request(API + path, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
        except Exception:
            pass
        time.sleep(1.5 * (k + 1))
    return None


def _board_path(board):
    div, g = board.split("-")
    return f"basketball-{g}", div


def _conf(t):
    c = t.get("conferences") or []
    return (c[0].get("conferenceSeo") or "") if c else ""


def _epoch(x):
    try:
        return int(x) or None
    except (TypeError, ValueError):
        return None


def _compact(raw, day):
    out = []
    for x in (raw or {}).get("games", []):
        G = x.get("game", {})
        h, a = G.get("home", {}), G.get("away", {})
        st = G.get("gameState", "")
        fin = st == "final" and str(G.get("finalMessage", "")).upper().startswith("FINAL")
        try:
            hs, as_ = int(h.get("score")), int(a.get("score"))
        except (TypeError, ValueError):
            hs = as_ = None
        if fin and (hs is None or hs == as_):
            fin = False
        out.append({
            "id": str(G.get("gameID")), "date": day.isoformat(),
            "st": "final" if fin else ("canceled" if st in ("canceled", "cancelled", "postponed") else "pre"),
            "h": h.get("names", {}).get("seo"), "hn": h.get("names", {}).get("short"), "hc": _conf(h),
            "a": a.get("names", {}).get("seo"), "an": a.get("names", {}).get("short"), "ac": _conf(a),
            "hs": hs if fin else None, "as": as_ if fin else None,
            "tt": str(G.get("startTime") or "").replace(" ET", ""), "te": _epoch(G.get("startTimeEpoch")),
        })
    return out


def _day_file(board, day):
    return os.path.join(DATA, "scores", board, day.strftime("%Y%m%d") + ".json")


def refresh_scores(board, today=None, log=print):
    """Fetch days that are new, recent, or (for the future) stale."""
    today = today or date.today()
    sport, div = _board_path(board)
    os.makedirs(os.path.join(DATA, "scores", board), exist_ok=True)
    todo = []
    d = SEASON_START
    while d <= SEASON_END:
        fn = _day_file(board, d)
        if not os.path.exists(fn):
            todo.append(d)
        elif d >= today - timedelta(days=RECHECK_DAYS) and d <= today:
            todo.append(d)
        elif d > today and time.time() - os.path.getmtime(fn) > FUTURE_MAX_AGE:
            todo.append(d)
        d += timedelta(days=1)

    def one(day):
        raw = _get(f"/scoreboard/{sport}/{div}/{day:%Y/%m/%d}")
        fn = _day_file(board, day)
        if raw is None:
            # a failed fetch never replaces saved games; a missing future day is retried next run
            return day, day > today and os.path.exists(fn)
        games = _compact(raw, day)
        if not games and os.path.exists(fn):
            try:
                with open(fn, encoding="utf-8") as f:
                    if json.load(f):
                        return day, False      # an empty answer for a day that had games: keep them
            except (OSError, ValueError):
                pass
        tmp = fn + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(games, f, separators=(",", ":"))
        os.replace(tmp, fn)
        return day, True

    with ThreadPoolExecutor(4) as ex:
        res = list(ex.map(one, todo))
    bad = [d for d, ok in res if not ok]
    log(f"{board}: {len(todo)} days fetched" + (f", {len(bad)} failed" if bad else ""))
    return bad


# teams the feed lists with a blank id
NAME_IDS = {"shawnee state": "shawnee-st", "texas a&m university-texarkana": "tex-am-texarkana", "tamu-texarkana": "tex-am-texarkana"}


def _fill_ids(g):
    for s in ("h", "a"):
        if not g[s]:
            g[s] = NAME_IDS.get(str(g.get(s + "n") or "").strip().lower(), "")
    return g


def load_games(board):
    """Every game of the season so far and scheduled, oldest first, one copy each."""
    seen, out = set(), []
    folder = os.path.join(DATA, "scores", board)
    if not os.path.isdir(folder):
        return []
    for fn in sorted(os.listdir(folder)):
        if not fn.endswith(".json"):
            continue
        for g in json.load(open(os.path.join(folder, fn), encoding="utf-8")):
            _fill_ids(g)
            if g["id"] in seen or not g["h"] or not g["a"]:
                continue
            seen.add(g["id"])
            out.append(g)
    # the feed sometimes lists one game under two ids: keep one per date and
    # matchup, the final if there is one
    best = {}
    for g in out:
        k = (g["date"], g["h"], g["a"])
        if k not in best or (g["st"] == "final" and best[k]["st"] != "final"):
            best[k] = g
    keep = {id(g) for g in best.values()}
    return [g for g in out if id(g) in keep]


def _details_file(board):
    return os.path.join(DATA, "games", board + ".json")


def load_details(board):
    fn = _details_file(board)
    return json.load(open(fn, encoding="utf-8")) if os.path.exists(fn) else {}


def refresh_details(board, games, log=print):
    """Venue key and divisions for every final game not yet looked up."""
    det = load_details(board)
    todo = [g["id"] for g in games if g["st"] == "final" and g["id"] not in det]

    def one(gid):
        raw = _get(f"/game/{gid}")
        try:
            c = raw["contests"][0]
        except (TypeError, KeyError, IndexError):
            return gid, None
        loc = c.get("location") or {}
        venue = (loc.get("venue") or "").strip().lower()
        city = ((loc.get("city") or "").strip() + "," + (loc.get("stateUsps") or "").strip()).lower()
        divs = {}
        for t in c.get("teams", []):
            divs["h" if t.get("isHome") else "a"] = t.get("divisionName") or ""
        return gid, [venue or city, divs.get("h", ""), divs.get("a", "")]

    def save():
        os.makedirs(os.path.join(DATA, "games"), exist_ok=True)
        tmp = _details_file(board) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(det, f, separators=(",", ":"), sort_keys=True)
        os.replace(tmp, _details_file(board))

    with ThreadPoolExecutor(4) as ex:
        for i, (gid, v) in enumerate(ex.map(one, todo)):
            if v is not None:
                det[gid] = v
            if (i + 1) % 200 == 0:
                save()
    save()
    log(f"{board}: {len(todo)} game details looked up, {sum(1 for g in todo if g in det)} saved")
    return det


def refresh_all(today=None, log=print, boards=BOARDS):
    for b in boards:
        refresh_scores(b, today, log)
        refresh_details(b, load_games(b), log)


if __name__ == "__main__":
    t0 = time.time()
    refresh_all()
    print(f"done in {time.time() - t0:.0f}s at {datetime.now():%H:%M}")
