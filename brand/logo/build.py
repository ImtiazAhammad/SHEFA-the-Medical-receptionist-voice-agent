"""SHEFA concept-driven wordmarks, pass 2: one letter carries the idea, the rest stay plain.

Run: uv run --with fonttools python brand/logo/build.py   (writes the SVGs next to this file)
Latin letters are DejaVu Sans Bold outlines; Bangla is Noto Sans Bengali Bold outlines.
The idea-carrying letter in each concept is drawn by hand.
"""

from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

OUT = Path(__file__).parent
LAT = TTFont("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
BN = TTFont("/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf")
CAP = 1493  # DejaVu Bold cap height; stems 385, bars 291


def glyph(font, ch, dx):
    gs, cm = font.getGlyphSet(), font.getBestCmap()
    pen = SVGPathPen(gs)
    gs[cm[ord(ch)]].draw(TransformPen(pen, (1, 0, 0, -1, dx, 0)))
    return pen.getCommands(), gs[cm[ord(ch)]].width


def rect(x0, y0, x1, y1):
    return f"M{x0} {-y1}H{x1}V{-y0}H{x0}Z"


def pill(x0, y0, x1, y1):  # bar with a round right end
    r = (y1 - y0) / 2
    return f"M{x0} {-y1}H{x1 - r}A{r} {r} 0 0 1 {x1 - r} {-y0}H{x0}Z"


def line(points):
    return "M" + " L".join(f"{x} {-y}" for x, y in points)


# --- the idea-carrying letters: (fill path, stroke path, stroke width, advance) ------------------


def voice_E(dx):
    """E: the arms leave the spine and become a voice level, loudest in the middle."""
    gap = 95
    fill = rect(dx + 188, 0, dx + 573, CAP)
    fill += pill(dx + 573 + gap, 1202, dx + 1180, CAP)
    fill += pill(dx + 573 + gap, 633, dx + 1420, 924)
    fill += pill(dx + 573 + gap, 0, dx + 1060, 291)
    return fill, "", 0, 1480


def pulse_H(dx):
    """H: the crossbar is a heartbeat."""
    fill = rect(dx + 188, 0, dx + 573, CAP) + rect(dx + 1555, 0, dx + 1940, CAP)
    y = 778
    pts = [(500, y), (790, y), (900, 1290), (1090, 200), (1210, y), (1630, y)]
    return fill, line([(dx + x, py) for x, py in pts]), 200, 2128


def word(parts, track=40):
    fills, strokes, x, sw = [], [], 0, 0
    for p in parts:
        if callable(p):
            f, s, w_, adv = p(x)
            fills.append(f)
            strokes.append(s)
            sw = w_ or sw
        else:
            f, adv = glyph(LAT, p, x)
            fills.append(f)
        x += adv + track
    return "".join(fills), "".join(strokes), sw, x - track


def write(name, fill, stroke, sw, box, size=256):
    """box = (x0, y0, x1, y1) in flipped font units; height maps to 256, width follows."""
    x0, y0, x1, y1 = box
    k = size / (y1 - y0)
    w = round((x1 - x0) * k)
    tf = f"scale({k:.5f}) translate({-x0} {-y0})"
    body = f'<path fill="#000" transform="{tf}" d="{fill}"/>'
    if stroke:
        body += (f'<path fill="none" stroke="#000" stroke-width="{sw}" stroke-linejoin="miter" stroke-miterlimit="3" '
                 f'transform="{tf}" d="{stroke}"/>')  # fmt: skip
    (OUT / name).write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {size}" '
        f'width="{w}" height="{size}">{body}</svg>\n'
    )


def square_box(x0, x1, y0, y1, margin=0.14):
    side = max(x1 - x0, y1 - y0) * (1 + 2 * margin)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    return cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2


PAD = 200
lat_box = lambda w: (-PAD, -CAP - PAD, w + PAD, PAD)  # noqa: E731

# A: Voice E
f, s, sw, w = word(["S", "H", voice_E, "F", "A"])
write("a-voice-e-wordmark.svg", f, s, sw, lat_box(w))
f, s, sw, _ = voice_E(0)
write("a-voice-e-mark.svg", f, s, sw, square_box(188, 1420, -CAP, 0))

# B: Pulse H
f, s, sw, w = word(["S", pulse_H, "E", "F", "A"])
write("b-pulse-h-wordmark.svg", f, s, sw, lat_box(w))
f, s, sw, _ = pulse_H(0)
write("b-pulse-h-mark.svg", f, s, sw, square_box(188, 1940, -CAP, 0))


# C: শেফা, the headline (matra) runs on as a heartbeat
MATRA_MID, MATRA = 567, 110  # Noto Bengali Bold headline: y 512..622


def bangla(chars):
    fills, x = [], 0
    for ch in chars:
        f, adv = glyph(BN, ch, x)
        fills.append(f)
        x += adv - 20  # headlines overlap so the matra reads as one line
    return "".join(fills), x + 10


f, end = bangla(["ে", "শ", "ফ", "া"])  # visual order: ে sits before শ
b = end + 240
y = MATRA_MID
s = line([(end - 40, y), (b, y), (b + 90, y + 360), (b + 200, y - 280), (b + 280, y), (b + 560, y)])
write("c-pulse-matra-wordmark.svg", f, s, MATRA, (-140, -1060, b + 700, 150))

f, adv = glyph(BN, "শ", 0)
b = adv + 110
s = line([(adv - 60, y), (b, y), (b + 90, y + 360), (b + 200, y - 280), (b + 280, y), (b + 420, y)])
write("c-pulse-matra-mark.svg", f, s, MATRA, square_box(-12, b + 420, -930, 0, 0.1))
if __name__ == "__main__":
    print("wrote", sorted(p.name for p in OUT.glob("*.svg")))
