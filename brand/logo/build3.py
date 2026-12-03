"""SHEFA wordmarks, pass 3: a letter (or the word) becomes a hospital bed, an ambulance, a receptionist.

Run: uv run --no-project --with fonttools python brand/logo/build3.py
"""

from math import cos, radians, sin

from build import CAP, LAT, OUT, glyph, rect, square_box

TRACK = 40


def circle(cx, cy, r):  # font coords (y up)
    return f"M{cx - r} {-cy}A{r} {r} 0 1 0 {cx + r} {-cy}A{r} {r} 0 1 0 {cx - r} {-cy}Z"


def rrect(x0, y0, x1, y1, r):
    return (f"M{x0 + r} {-y1}H{x1 - r}A{r} {r} 0 0 1 {x1} {-y1 + r}V{-y0 - r}"
            f"A{r} {r} 0 0 1 {x1 - r} {-y0}H{x0 + r}A{r} {r} 0 0 1 {x0} {-y0 - r}"
            f"V{-y1 + r}A{r} {r} 0 0 1 {x0 + r} {-y1}Z")  # fmt: skip


def svg(name, layers, box, size=256):
    """layers: list of (fill colour, path d). box in flipped font units."""
    x0, y0, x1, y1 = box
    k = size / (y1 - y0)
    w = round((x1 - x0) * k)
    tf = f"scale({k:.5f}) translate({-x0} {-y0})"
    body = "".join(f'<path fill="{c}" transform="{tf}" d="{d.replace('TF', tf)}"/>' for c, d in layers)
    (OUT / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {size}" '
        f'width="{w}" height="{size}">{body}</svg>\n'
    )


def word(parts):
    d, x = [], 0
    for p in parts:
        f, adv = p(x) if callable(p) else glyph(LAT, p, x)
        d.append(f)
        x += adv + TRACK
    return "".join(d), x - TRACK


# --- A: the H is a hospital bed ------------------------------------------------------------------


def bed_H(dx):
    """Headboard = left stem (full height), footboard = right stem (lower), mattress = crossbar,
    a pillow against the headboard, a castor under each post."""
    lift, r = 170, 85
    d = rect(dx + 188, lift, dx + 573, CAP)  # headboard
    d += rect(dx + 1141, lift, dx + 1526, 1000)  # footboard
    d += rect(dx + 573, 560, dx + 1141, 850)  # mattress
    d += rrect(dx + 610, 890, dx + 930, 1080, 90)  # pillow
    d += circle(dx + 380, r, r) + circle(dx + 1333, r, r)  # castors
    return d, 1714


d, w = word(["S", bed_H, "E", "F", "A"])
svg("a-bed-h-wordmark.svg", [("#000", d)], (-200, -CAP - 200, w + 200, 200))
d, _ = bed_H(0)
svg("a-bed-h-mark.svg", [("#000", d)], square_box(188, 1526, -CAP, 0))


# --- B: the word is an ambulance -----------------------------------------------------------------

letters, w = word(["S", "H", "E", "F", "A"])
top, bottom = 2050, -820
nose = w + 1500
body = (f"M-650 {-top}H{w + 550}L{nose} {-(top - 950)}V{-bottom}"
        f"H-650Z")  # box with a slanted cab front
window = f"M{w + 380} {-(top - 260)}H{w + 640}L{nose - 200} {-(top - 1020)}H{w + 380}Z"
beacon = rrect(700, top - 10, 1300, top + 260, 110)
wheels_white = circle(900, bottom, 560) + circle(w + 300, bottom, 560)
wheels = circle(900, bottom, 400) + circle(w + 300, bottom, 400)
hubs = circle(900, bottom, 140) + circle(w + 300, bottom, 140)
layers = [("#000", body + beacon), ("#fff", letters + window), ("#fff", wheels_white),
          ("#000", wheels), ("#fff", hubs)]  # fmt: skip
svg("b-ambulance-wordmark.svg", layers, (-850, -(top + 460), nose + 200, -bottom + 600))
svg("b-ambulance-mark.svg", layers, square_box(-850, nose + 200, -(top + 460), -bottom + 600, 0.04))


# --- C: the A is the front-desk officer with a headset -------------------------------------------


def officer_A(dx):
    """The A is the body; a head above the apex wears a headset with a mic towards the mouth."""
    a, adv = glyph(LAT, "A", dx)
    cx, cy, r = dx + 792, CAP + 330, 250
    d = a
    head = circle(cx, cy, r)
    band_r, band_w = 380, 85
    # headband: an arc over the head, as a filled ring segment from 200° to -20°
    pts_o = [(cx + band_r * cos(radians(t)), cy + band_r * sin(radians(t))) for t in (200, -20)]
    ri = band_r - band_w
    pts_i = [(cx + ri * cos(radians(t)), cy + ri * sin(radians(t))) for t in (-20, 200)]
    d += (f"M{pts_o[0][0]} {-pts_o[0][1]}A{band_r} {band_r} 0 1 1 {pts_o[1][0]} {-pts_o[1][1]}"
          f"L{pts_i[0][0]} {-pts_i[0][1]}A{ri} {ri} 0 1 0 {pts_i[1][0]} {-pts_i[1][1]}Z")  # fmt: skip
    # ear cups
    d += rrect(cx - band_r - 40, cy - 170, cx - band_r + 120, cy + 90, 70)
    d += rrect(cx + band_r - 120, cy - 170, cx + band_r + 40, cy + 90, 70)
    # mic boom from the left cup towards the mouth, ending in a capsule
    bw = 70
    x0, y0, x1, y1 = cx - band_r + 40, cy - 150, cx - 120, cy - 300
    d += f"M{x0} {-y0}L{x1} {-(y1 + bw)}L{x1} {-y1}L{x0 - 10} {-(y0 - bw)}Z"
    d += circle(x1 + 10, y1 + 30, 65)
    return d + '"/><path fill="#000" transform="TF" d="' + head, adv


d, w = word(["S", "H", "E", "F", officer_A])
svg("c-officer-a-wordmark.svg", [("#000", d)], (-200, -CAP - 900, w + 200, 200))
d, _ = officer_A(0)
svg("c-officer-a-mark.svg", [("#000", d)], square_box(10, 1575, -CAP - 700, 0, 0.08))
print("wrote pass 3")
