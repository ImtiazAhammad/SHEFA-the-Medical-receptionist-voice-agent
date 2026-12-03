"""SHEFA pass 4: six variants of the Front-desk A (the A is the receptionist with a headset).

Run: uv run --no-project --with fonttools python brand/logo/build4.py
"""

from math import cos, radians, sin

from build import CAP, LAT, OUT, glyph, rect, square_box
from build3 import circle, rrect

TRACK = 40
A_W = 1585  # DejaVu Bold A advance


def ring_arc(cx, cy, ro, ri, t0=200, t1=-20):
    """A filled band over the head from angle t0 round the top to t1 (degrees)."""
    o0 = (cx + ro * cos(radians(t0)), cy + ro * sin(radians(t0)))
    o1 = (cx + ro * cos(radians(t1)), cy + ro * sin(radians(t1)))
    i1 = (cx + ri * cos(radians(t1)), cy + ri * sin(radians(t1)))
    i0 = (cx + ri * cos(radians(t0)), cy + ri * sin(radians(t0)))
    return (f"M{o0[0]:.1f} {-o0[1]:.1f}A{ro} {ro} 0 1 1 {o1[0]:.1f} {-o1[1]:.1f}"
            f"L{i1[0]:.1f} {-i1[1]:.1f}A{ri} {ri} 0 1 0 {i0[0]:.1f} {-i0[1]:.1f}Z")  # fmt: skip


def boom(x0, y0, x1, y1, w=70):
    """A straight mic boom of width w from (x0,y0) to (x1,y1) ending in a capsule."""
    dx, dy = x1 - x0, y1 - y0
    n = (dx * dx + dy * dy) ** 0.5
    ox, oy = -dy / n * w / 2, dx / n * w / 2
    pts = [(x0 + ox, y0 + oy), (x1 + ox, y1 + oy), (x1 - ox, y1 - oy), (x0 - ox, y0 - oy)]
    return "M" + "L".join(f"{x:.1f} {-y:.1f}" for x, y in pts) + "Z" + circle(x1, y1, w * 0.95)


def headset(cx, cy, r, *, band=True, cups=2, mic=True, bun=False):
    parts = [circle(cx, cy, r)]
    ro, ri = r + 130, r + 45
    if bun:
        parts.append(circle(cx + ro * 0.62, cy + ro * 0.86, r * 0.5))
    if band:
        parts.append(ring_arc(cx, cy, ro, ri))
    cup_h, cup_w = r * 0.95, r * 0.6
    if cups >= 1:
        parts.append(rrect(cx - ro - 25, cy - cup_h * 0.6, cx - ro - 25 + cup_w, cy + cup_h * 0.4, 65))
    if cups == 2:
        parts.append(rrect(cx + ro + 25 - cup_w, cy - cup_h * 0.6, cx + ro + 25, cy + cup_h * 0.4, 65))
    if mic:
        parts.append(boom(cx - ro + 60, cy - cup_h * 0.5, cx - r * 0.42, cy - r * 1.18))
    return parts


# --- the six A's: each returns (list of path d, advance) -----------------------------------------


def a_float(dx):  # 1: head above the apex
    a, _ = glyph(LAT, "A", dx)
    return [a, *headset(dx + 792, CAP + 330, 250)], A_W


def a_apex(dx):  # 2: the apex is the neck; head sits on the letter
    a, _ = glyph(LAT, "A", dx)
    return [a, *headset(dx + 792, CAP + 215, 250)], A_W


def a_bun(dx):  # 3: SHEFA is a woman's voice: a bun behind the headset
    a, _ = glyph(LAT, "A", dx)
    return [a, *headset(dx + 792, CAP + 215, 250, bun=True)], A_W


def a_desk(dx):  # 4: the crossbar runs on as the front desk
    a, _ = glyph(LAT, "A", dx)
    return [a, rect(dx + 1000, 272, dx + 2400, 549), *headset(dx + 792, CAP + 215, 250)], 2400


def a_one_ear(dx):  # 5: no band: one earpiece and its mic, the lightest headset
    a, _ = glyph(LAT, "A", dx)
    return [a, *headset(dx + 792, CAP + 215, 250, band=False, cups=1)], A_W


def a_counter(dx):  # 6: the head sits inside the A; the counter's arch is the headband,
    # the ear cups join the head to the legs and stand in for the crossbar
    L, W, top = 290, 1800, 200
    s = (W / 2 - top / 2) / CAP
    R, r = 265, 205
    y0 = (W - 2 * L - 2 * R) / (2 * s)
    cx = dx + W / 2
    xl, xr = dx + L + s * y0, dx + W - L - s * y0
    outer = (f"M{dx} 0L{dx + W / 2 - top / 2} {-CAP}H{dx + W / 2 + top / 2}L{dx + W} 0"
             f"H{dx + W - L}L{xr} {-y0}A{R} {R} 0 0 0 {xl} {-y0}L{dx + L} 0Z")
    head = circle(cx, y0, r)
    cup_h = 190
    cups = rrect(xl - 40, y0 - cup_h / 2, cx - r + 50, y0 + cup_h / 2, 60)
    cups += rrect(cx + r - 50, y0 - cup_h / 2, xr + 40, y0 + cup_h / 2, 60)
    mic = boom(xl + 30, y0 - 70, cx - 60, y0 - r - 20, 60)
    return [outer, head, cups, mic], W


VARIANTS = [
    ("c1-float", "Float", "The head rests above the A", a_float),
    ("c2-apex", "Apex", "The A's apex is the neck", a_apex),
    ("c3-bun", "Her", "SHEFA's own voice: a bun behind the headset", a_bun),
    ("c4-desk", "Desk", "The crossbar runs on as the front desk", a_desk),
    ("c5-one-ear", "One ear", "A single earpiece and mic, nothing more", a_one_ear),
    ("c6-counter", "Inside", "The A's arch is the headband; the head is the crossbar", a_counter),
]


def write(name, parts, box, size=256):
    x0, y0, x1, y1 = box
    k = size / (y1 - y0)
    w = round((x1 - x0) * k)
    tf = f"scale({k:.5f}) translate({-x0} {-y0})"
    body = "".join(f'<path fill="#000" transform="{tf}" d="{d}"/>' for d in parts)
    (OUT / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {size}" '
        f'width="{w}" height="{size}">{body}</svg>\n'
    )


for slug, _, _, make in VARIANTS:
    parts, adv = make(0)
    top = CAP + 720
    write(f"{slug}-mark.svg", parts, square_box(-60, adv + 60, -top, 0, 0.06))
    word, x = [], 0
    for ch in "SHEF":
        d, a = glyph(LAT, ch, x)
        word.append(d)
        x += a + TRACK
    p, adv = make(x)
    write(f"{slug}-wordmark.svg", word + p, (-200, -top - 120, x + adv + 200, 200))
print("wrote", len(VARIANTS), "variants")
