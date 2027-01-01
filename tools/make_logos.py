"""Run locally (needs Pillow + resvg_py): renders every D-II team's logo for the
LED app at 12 and 20 px into model/logos.json. Art: ncaa.com dark-background
SVGs (downloaded to tools/svg/), tools/logo_alt/<id>.png|svg replacements, BADGE
text tiles. Thin line art gets a lower lit cut-off; dim colors are lifted."""
import io, json, os, sys, urllib.request
from PIL import Image
import resvg_py

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SVG = os.path.join(HERE, "svg", "%s.svg")
ALT = os.path.join(HERE, "logo_alt", "%s.%s")
KEYS = "0123456789abcdefghijklmnopqrstuvwxyz"
BADGE = {"lane": ("LC", "FFFFFF", "C41B31"), "tex-am-kingsville": ("JAV", "FFC72C", "1F4E9C"),
         "pittsburg-st": ("PSU", "FFC72C", "B5121B"), "okla-christian": ("OC", "FFFFFF", "9E1B32"),
         "dallas-baptist": ("DBU", "FFFFFF", "1D4F91"), "colo-christian": ("CCU", "FFFFFF", "2F5DA8"),
         "cal-st-east-bay": ("EB", "FFFFFF", "C8102E"), "metro-st": ("RR", "FFFFFF", "C8102E"),
         "jamestown": ("UJ", "000000", "FF7F00"), "shawnee-st": ("SSU", "FFFFFF", "284379")}
_G = ("A .#. #.# ### #.# #.#|B ##. #.# ##. #.# ##.|C .## #.. #.. #.. .##|D ##. #.# #.# #.# ##.|E ### #.. ##. #.. ###|"
      "J ..# ..# ..# #.# .#.|K #.# #.# ##. #.# #.#|L #.. #.. #.. #.. ###|O .#. #.# #.# #.# .#.|"
      "P ##. #.# ##. #.. #..|S .## #.. .#. ..# ##.|U #.# #.# #.# #.# ###|R ##. #.# ##. #.# #.#|V #.# #.# #.# .#. .#.")
GLYPH = {e.strip()[0]: e.strip()[2:].split() for e in _G.split("|")}


def _art(tid, px):
    for ext in ("png", "svg"):
        p = ALT % (tid, ext)
        if os.path.exists(p):
            if ext == "png":
                return Image.open(p).convert("RGBA")
            return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_path=p, width=px, height=px)))).convert("RGBA")
    p = SVG % tid
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        url = "https://www.ncaa.com/sites/default/files/images/logos/schools/bgd/%s.svg" % tid
        with urllib.request.urlopen(url, timeout=30) as r:
            open(p, "wb").write(r.read())
    return Image.open(io.BytesIO(bytes(resvg_py.svg_to_bytes(svg_path=p, width=px, height=px)))).convert("RGBA")


def _badge(text, fg, bg, size):
    k = 1 if size < 16 else 2
    w = len(text) * 3 * k + len(text) - 1
    rows = [[bg] * size for _ in range(size)]
    x0, y0 = (size - w) // 2, (size - 5 * k) // 2
    for i, ch in enumerate(text):
        g = GLYPH[ch]
        for gy in range(5):
            for gx in range(3):
                if g[gy][gx] == "#":
                    for dy in range(k):
                        for dx in range(k):
                            rows[y0 + gy * k + dy][x0 + i * (3 * k + 1) + gx * k + dx] = fg
    used, d = [], []
    for row in rows:
        for c in row:
            if c not in used:
                used.append(c)
            d.append(KEYS[used.index(c)])
    return {"p": used, "d": "".join(d)}


def _lum(c):
    return .299 * c[0] + .587 * c[1] + .114 * c[2]


def logo(tid, size):
    if tid in BADGE:
        return _badge(*BADGE[tid], size)
    try:
        im = _art(tid, size * 8)
    except Exception:
        return None
    bb = im.getbbox()
    if bb:
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        s = max(w, h)
        sq = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        sq.paste(im.crop(bb), ((s - w) // 2, (s - h) // 2))
        im = sq
    im = im.resize((size, size), Image.LANCZOS)
    a = list(im.split()[3].getdata())
    thr = 110 if sum(1 for x in a if x >= 110) >= .30 * size * size else 50
    rgb = Image.new("RGB", im.size, (0, 0, 0))
    rgb.paste(im, mask=im.split()[3])
    q = rgb.quantize(colors=12, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:36]
    cols = [tuple(pal[i * 3:i * 3 + 3]) for i in range(12)]
    qd = list(q.getdata())
    lit = [cols[px] for px, al in zip(qd, a) if al >= thr]
    mean = sum(_lum(c) for c in lit) / len(lit) if lit else 0
    used, d = [], []
    for px, al in zip(qd, a):
        if al < thr:
            d.append(".")
            continue
        r, g, bl = cols[px]
        if r + g + bl < 40:
            r, g, bl = 60, 60, 60
        elif mean < 75 and _lum((r, g, bl)) < 95:
            f = 95 / max(_lum((r, g, bl)), 1)
            r, g, bl = (min(255, round(v * f)) for v in (r, g, bl))
        hx = "%02X%02X%02X" % (r, g, bl)
        if hx not in used:
            used.append(hx)
        d.append(KEYS[used.index(hx)])
    return {"p": used, "d": "".join(d)}


if __name__ == "__main__":
    ids = set()
    src = sys.argv[1:] or [os.path.join(ROOT, "model", "out", b + ".json") for b in ("d2-men", "d2-women")]
    for p in src:
        ids |= {t["id"] for t in json.load(open(p, encoding="utf-8"))["teams"]}
    out = {tid: {"lg": logo(tid, 12), "lb": logo(tid, 20)} for tid in sorted(ids)}
    json.dump(out, open(os.path.join(ROOT, "model", "logos.json"), "w"), separators=(",", ":"))
    print(len(out), "teams,", sum(1 for v in out.values() if v["lg"]), "with logos")
