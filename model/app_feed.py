"""App feed for Small College Bracket Watch (GDN, 192x32): the D-II men's and
women's boards from out/d2-*.json plus model/logos.json (tools/make_logos.py)
-> ../feed/feed_m.json and feed_w.json."""
import json, math, os, sys, datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "out", "%s.json")
FEED = os.path.join(os.path.dirname(HERE), "feed")
LOGOS = json.load(open(os.path.join(HERE, "logos.json"), encoding="utf-8"))
ET = dt.timezone(dt.timedelta(hours=-5))
KEYS = "0123456789abcdefghijklmnopqrstuvwxyz"
REGIONS = ["Atlantic", "Central", "East", "Midwest", "South", "South Central", "Southeast", "West"]
ABBR = {"g-mac": "G-MAC", "great-northwest": "GNAC", "dii-independent": "IND", "gulf-south": "GSC", "gac": "GAC", "sac": "SAC", "sunshine-state": "SSC", "mid-america-intercollegiate": "MIAA",
        "psac": "PSAC", "rmac": "RMAC", "nsic": "NSIC", "ciaa": "CIAA", "ne10": "NE10", "lone-star": "LSC", "glvc": "GLVC",
        "gliac": "GLIAC", "gmac": "G-MAC", "mec": "MEC", "peach-belt": "PBC", "siac": "SIAC", "ccaa": "CCAA", "gnac": "GNAC",
        "pacwest": "PACWEST", "cacc": "CACC", "ecc": "ECC", "conference-carolinas": "CC", "south-atlantic": "SAC",
        "great-midwest": "G-MAC", "east-coast": "ECC"}
CONF_NAME = {"g-mac": "G-MAC", "great-northwest": "GNAC", "dii-independent": "INDEPENDENT", "ciaa": "CIAA", "conference-carolinas": "CONF CAROLINAS", "mec": "MOUNTAIN EAST", "peach-belt": "PEACH BELT",
             "sac": "SOUTH ATLANTIC", "psac": "PSAC", "gulf-south": "GULF SOUTH", "sunshine-state": "SUNSHINE STATE",
             "siac": "SIAC", "lone-star": "LONE STAR", "rmac": "RMAC", "nsic": "NSIC", "gnac": "GNAC", "ccaa": "CCAA",
             "pacwest": "PACWEST", "ne10": "NE10", "ecc": "EAST COAST", "cacc": "CACC", "glvc": "GLVC", "gliac": "GLIAC",
             "gmac": "G-MAC", "gac": "GREAT AMERICAN", "mid-america-intercollegiate": "MIAA"}


import re
HAND = {"Johnson C. Smith": "JCSU", "Virginia Union": "VA UNION", "Elizabeth City St.": "ECSU", "Middle Georgia St.": "MIDDLE GA",
        "Middle Georgia": "MIDDLE GA", "Charleston (WV)": "CHARLESTON", "Indiana (PA)": "IUP", "East Stroudsburg": "E STROUDSBRG",
        "Saint Michael's": "ST MIKE'S", "South Dakota Mines": "SD MINES", "Cal St. East Bay": "CSU E BAY", "Georgia College": "GEORGIA COL",
        "North Georgia": "N GEORGIA", "Ouachita Baptist": "OUACHITA", "Trevecca Nazarene": "TREVECCA", "Nova Southeastern": "NOVA SE",
        "Southwest Minn. St.": "SW MINN ST", "Ky. Wesleyan": "KY WESLEYAN", "Western N.M.": "W NEW MEX", "Colo. Sch. of Mines": "CO MINES",
        "Goldey-Beacom": "GOLDEY-BEACOM", "Missouri Western": "MO WESTERN", "Lubbock Christian": "LUBBOCK CHR", "Palm Beach Atl.": "PALM BEACH",
        "Shippensburg": "SHIPPENSBRG", "St. Thomas Aquinas": "STAC", "Minn. Duluth": "MINN DULUTH", "Cal Poly Pomona": "CPP",
        "Eastern N.M.": "E NEW MEX", "Black Hills St.": "BLACK HILLS", "Alas. Fairbanks": "ALASKA FBKS", "Lincoln Memorial": "LINCOLN MEM",
        "Concordia-St. Paul": "CONCORDIA", "Lake Superior St.": "LAKE SUPERIOR", "UT Permian Basin": "UTPB", "Alas. Anchorage": "ALASKA ANCH",
        "Wis.-Parkside": "PARKSIDE", "Okla. Baptist": "OKLA BAPTIST", "Purdue Northwest": "PURDUE NW", "Northwest Nazarene": "NW NAZARENE",
        "Albany St. (GA)": "ALBANY ST", "Western Wash.": "W WASHINGTON", "Hawaii Pacific": "HAWAII PAC", "Ohio Dominican": "OHIO DOMINICN",
        "Okla. Christian": "OKLA CHRISTN", "Ill. Springfield": "UIS", "Mont. St. Billings": "MSU BILLINGS", "Augustana (SD)": "AUGUSTANA",
        "Embry-Riddle (FL)": "EMBRY-RIDDLE", "Cal Poly Humboldt": "CP HUMBOLDT", "Fayetteville St.": "FAYETTEVILLE", "Ark.-Fort Smith": "UAFS",
        "Southeastern Okla.": "SE OKLA", "Wilmington (DE)": "WILMINGTON", "Grand Valley St.": "GRAND VALLEY", "Southwest Baptist": "SW BAPTIST",
        "American Int'l": "AIC", "Northwestern Okla.": "NW OKLA", "San Fran. St.": "SF STATE", "Northwest Mo. St.": "NW MISSOURI",
        "Tex. A&M-Kingsville": "A&M-KINGSVLE", "Texas A&M-Kingsville": "A&M-KINGSVLE", "St. Mary's (TX)": "ST MARY'S",
        "Midwestern St.": "MIDWESTERN", "Francis Marion": "FRANCIS MARN", "Cal St. Monterey Bay": "CSUMB", "Ga. Southwestern": "GA SW",
        "Seattle Pacific": "SEATTLE PAC", "Clark Atlanta": "CLARK ATL", "Fort Valley St.": "FORT VALLEY", "Franklin Pierce": "FRANKLN PIERCE",
        "Neb.-Kearney": "NEB KEARNEY", "Northeastern St.": "NORTHEASTERN", "Dominican (NY)": "DOMINICAN NY", "Pitt.-Johnstown": "PITT-JOHNSTN",
        "Pitt-Johnstown": "PITT-JOHNSTN", "Georgian Court": "GEORGIAN CT", "Edward Waters": "EDWARD WATERS", "Westminster (UT)": "WESTMINSTER",
        "Stanislaus St.": "STANISLAUS", "Western Colo.": "W COLORADO", "Mississippi Christian": "MISS CHRISTN", "Mo.-St. Louis": "UMSL",
        "Saginaw Valley": "SAGINAW VLY", "Emory & Henry": "EMORY & HENRY", "Western Ore.": "W OREGON", "N.M. Highlands": "NM HIGHLANDS",
        "Cal St. Dom. Hills": "CSU DOM HILLS", "Dominican (CA)": "DOMINICAN CA", "Roberts Wesleyan": "ROBERTS WES", "Southwestern Okla.": "SW OKLA",
        "North Greenville": "N GREENVILLE", "Ark.-Monticello": "UAM", "Cal St. San Marcos": "CSUSM", "Minn.-Crookston": "UM CROOKSTON",
        "Tex. A&M Int'l": "TAMIU", "Colo. Christian": "COLO CHRISTN", "West Virginia St.": "WV STATE", "Maryville (MO)": "MARYVILLE",
        "P.R.-Rio Piedras": "UPR-RP", "P.R.-Bayamon": "UPR-BAYAMON", "P.R.-Mayaguez": "UPR-MAYAGUEZ", "Christian Brothers": "CHRISTIAN BROS",
        "Dist. Columbia": "UDC", "West Va. Wesleyan": "WV WESLEYAN", "Texas Woman's": "TEXAS WOMAN'S", "Lenoir-Rhyne": "LENOIR-RHYNE",
        "Carson-Newman": "CARSON-NEWMAN", "Henderson St.": "HENDERSON ST", "Pittsburg St.": "PITTSBURG ST", "Glenville St.": "GLENVILLE ST"}
HAND.update({"Arkansas Tech": "ARK TECH", "Belmont Abbey": "BELMONT ABBY", "Cal St. Dom. Hills": "DOM HILLS", "Carson-Newman": "C-NEWMAN", "Chestnut Hill": "CHESTNUT HL", "Christian Brothers": "CHRISTIAN BR", "Colorado Mesa": "COLO MESA", "Davis & Elkins": "DAVIS&ELKINS", "Edward Waters": "EDW WATERS", "Embry-Riddle (FL)": "E-RIDDLE", "Emory & Henry": "EMORY&HENRY", "Franklin Pierce": "F PIERCE", "Fresno Pacific": "FRESNO PAC", "Goldey-Beacom": "GOLDEY-BCM", "Lake Superior St.": "LAKE SUP ST", "LeMoyne-Owen": "LEMOYNE-OWN", "MSU Moorhead": "MOORHEAD", "Michigan Tech": "MICH TECH", "Millersville": "MILLERSVLLE", "Ohio Dominican": "OHIO DOMIN", "Slippery Rock": "SLIPPERY RK", "Staten Island": "STATEN ISLND", "Texas A&M-Kingsville": "A&M-KINGSVL", "Texas Woman's": "TX WOMAN'S", "UNC Pembroke": "UNC PEMBRKE", "William Jewell": "WM JEWELL", "Winston-Salem": "WINSTON-SAL"})
HAND["Embry-Riddle (AZ)"] = "E-RIDDLE AZ"
HAND["Tex. A&M-Kingsville"] = HAND["Texas A&M-Kingsville"]
SUBS = [(r"\bSaint\b", "St"), (r"\bState\b", "St"), (r"\bSt\.", "St"), (r"\bUniversity\b", "U"), (r"\(([A-Z]{2,4})\)", r"\1"),
        (r"\bNorth\b", "N"), (r"\bSouth\b", "S"), (r"\bEast\b", "E"), (r"\bWest\b", "W"), (r"\bSouthern\b", "So"),
        (r"\bNorthern\b", "N"), (r"\bCentral\b", "C"), (r"\bCollege\b", "Col"), (r"\bCalifornia\b", "Cal"), (r"\bChristian\b", "Chr"), (r"\bChris\.", "Chr"), (r"\bBaptist\b", "Bapt"),
        (r"\bWesleyan\b", "Wes"), (r"\bAdventist\b", "Adv"), (r"\bS'western\b", "SW"), (r"\bFort\b", "Ft")]
def short_name(n):
    if n in HAND:
        return HAND[n]
    s = n
    for a, b in SUBS:
        s = re.sub(a, b, s)
    return s.replace(".", "").replace("  ", " ").upper()


TINY = {"P.R.-Mayaguez": "MAYAGUEZ", "P.R.-Bayamon": "BAYAMON", "P.R.-Rio Piedras": "RIO PIEDRAS", "Grand Valley St.": "GVSU", "Young Harris": "YHC", "Winston-Salem": "WSSU", "West Va. Wesleyan": "WVWC",
        "East Stroudsburg": "ESU", "Shippensburg": "SHIP", "Francis Marion": "FMU", "Franklin Pierce": "FPU", "Lenoir-Rhyne": "L-R",
        "Carson-Newman": "C-N", "Goldey-Beacom": "GBC", "Edward Waters": "EWU", "Emory & Henry": "E&H", "Christian Brothers": "CBU",
        "Northwest Mo. St.": "NW MO ST", "Lubbock Christian": "LCU", "Texas Woman's": "TWU", "Southern Nazarene": "SNU",
        "Ouachita Baptist": "OBU", "Ohio Dominican": "ODU", "Olka. Christian": "OC", "Okla. Christian": "OC", "Trevecca Nazarene": "TNU"}


def at_large(t):
    return max(0.0, t["field"] - t["auto"])


def build(board, today):
    v = json.load(open(SRC % board, encoding="utf-8"))
    teams = v["teams"]
    by = {t["id"]: t for t in teams}
    # projected field, same rules as the web Mock Bracket
    confs = {}
    for t in teams:
        if "independent" not in t["conf"]:
            confs.setdefault(t["conf"], []).append(t)
    aq = {max(ts, key=lambda t: (t["auto"], -t["npi_rank"]))["id"] for ts in confs.values()}
    regions = {}
    all_in, all_out = [], []
    for r in REGIONS:
        mine = [t for t in teams if t["region"] == r]
        sel = [t for t in mine if t["id"] in aq]
        rest = sorted((t for t in mine if t["id"] not in aq), key=lambda t: (-at_large(t), t["npi_rank"]))
        need = max(0, 8 - len(sel))
        ats = rest[:need]
        sel += ats
        sel.sort(key=lambda t: (t["avg_seed"] or 9, -t["proj_npi"]))
        all_in += ats
        all_out += rest[need:need + 8]
        regions[r] = {"seeds": [t["id"] for t in sel], "last_in": [t["id"] for t in sorted(ats, key=at_large)[:2]],
                      "first_out": [t["id"] for t in rest[need:need + 2]]}
    # next game per team (and today's in-division games ranked by importance)
    nx, big = {}, []
    for g in sorted(v["games"], key=lambda g: (g["d"], g.get("te", 0))):
        if g["st"] == "final":
            for me, op, site, ms, os in ((g["h"], g["a"], "H", g["hs"], g["as"]), (g["a"], g["h"], "A", g["as"], g["hs"])):
                if g["d"] == today and me in by:
                    nx[me] = {"opp": op, "on": short_name(g.get("an" if op == g["a"] else "hn") or by.get(op, {}).get("name", op)),
                              "site": site if g.get("site") != 0 else "N", "date": g["d"], "today": True,
                              "won": ms > os, "score": [ms, os]}
            continue
        if g["d"] < today:
            continue
        for me, op, site, key in ((g["h"], g["a"], "H", "an"), (g["a"], g["h"], "A", "hn")):
            if me in by and me not in nx:
                nx[me] = {"opp": op, "on": by[op]["name"] if op in by else short_name(g.get(key, op)), "site": site if g.get("site") != 0 else "N",
                          "date": g["d"], "today": g["d"] == today, "tt": g.get("tt", "")}
        sw = g.get("sw")
        if g["ind"] and sw and not sw["rare"] and g["d"] <= (dt.date.fromisoformat(today) + dt.timedelta(days=1)).isoformat():
            imp = max(1, min(100, round(100 * (1 - math.exp(-sw["lev"] / 40)))))
            mine = [r for r in sw["d"] if r[0] in (g["h"], g["a"])]
            top = max(mine, key=lambda r: abs(r[2] - r[3])) if mine else None
            big.append({"h": g["h"], "a": g["a"], "d": g["d"], "tt": g.get("tt", ""), "ph": round(g.get("ph", .5) * 100),
                        "imp": imp, "k": g["k"],
                        "sw": [top[0], round(top[1], 1), round(top[2], 1), round(top[3], 1)] if top else None})
    first_day = min((b["d"] for b in big), default=today)
    big = sorted((b for b in big if b["d"] == first_day), key=lambda b: -b["imp"])[:2]
    keep = set(by)
    out = {}
    for t in teams:
        ct = t.get("ct") or {}
        e = {"n": t["name"].replace(".", "").replace(" (", " ").replace(")", "").upper(), "s": short_name(t["name"]), "fn": t["name"], "x": TINY.get(t["name"], short_name(t["name"])), "c": ABBR.get(t["conf"], t["conf"][:5].upper()), "cn": CONF_NAME.get(t["conf"], t["conf"].upper()),
             "r": t["region"], "w": t["w"], "l": t["l"], "nr": t["npi_rank"], "npi": round(t["npi"], 2),
             "mk": round(t["field"], 1), "au": round(t["auto"], 1), "sd": t["avg_seed"], "one": round(t["top_seed"], 1),
             "ch": round(ct.get("champ", 0), 1), "in": t.get("inelig", False),
             "lg": LOGOS.get(t["id"], {}).get("lg"), "lb": LOGOS.get(t["id"], {}).get("lb")}
        if t["id"] in nx:
            e["nx"] = nx[t["id"]]
        out[t["id"]] = e
    ctc = {}
    for c, ts in confs.items():
        ctc[c] = sorted((t["id"] for t in ts if (t.get("ct") or {}).get("champ", 0) > 0), key=lambda i: -by[i]["ct"]["champ"])[:4]
    seeds1 = [regions[r]["seeds"][0] for r in REGIONS]
    ins = [t["id"] for t in sorted(all_in, key=at_large)]
    outs = [t["id"] for t in sorted(all_out, key=lambda t: -at_large(t))]
    above, last_in = ins[4:8], ins[:4]
    first_out, next_out = outs[:4], outs[4:8]
    npi_top = [t["id"] for t in sorted(teams, key=lambda t: t["npi_rank"])[:8]]
    return {"v": 1, "g": "m" if board.endswith("men") and not board.endswith("women") else "w", "updated": v["updated"],
            "sims": v["sims"], "regions": regions, "one": seeds1, "above": above[::-1], "last_in": last_in[::-1], "first_out": first_out, "next_out": next_out, "npi_top": npi_top, "aq": sorted(aq), "ct": ctc, "big": big,
            "big_day": first_day, "teams": out}


if __name__ == "__main__":
    today = sys.argv[1] if len(sys.argv) > 1 else dt.datetime.now(ET).date().isoformat()
    os.makedirs(FEED, exist_ok=True)
    for b, g in (("d2-men", "m"), ("d2-women", "w")):
        f = build(b, today)
        f["g"] = g
        s = json.dumps(f, separators=(",", ":"))
        with open(os.path.join(FEED, "feed_%s.json" % g), "w", encoding="utf-8") as fh:
            fh.write(s)
        print(b, len(s) // 1024, "KB")
