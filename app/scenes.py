"""Full-screen greeting scenes for special days, drawn with the panel's six inks.

Each scene is plain vector drawing (no photos), so it stays crisp on e-paper.
Scenes are laid out for portrait (E1004) and adapt to landscape panels.
"""
import math
import random
from datetime import date

from PIL import Image, ImageDraw

from .render import BLACK, BLUE, GREEN, RED, WHITE, YELLOW, _font

INKS = [RED, YELLOW, BLUE, GREEN, WHITE]


def _text_fit(draw, text, weight, max_w, max_size):
    size = max_size
    f = _font(weight, size)
    while draw.textlength(text, font=f) > max_w and size > 10:
        size -= 2
        f = _font(weight, size)
    return f


def _status_bar(draw, w, h, soon_count, u):
    """Small strip so the fridge list is not forgotten on a greeting day."""
    if not soon_count:
        return
    bh = int(70 * u)
    draw.rectangle([0, h - bh, w, h], fill=BLACK)
    txt = f"{soon_count} item{'s' if soon_count != 1 else ''} to use soon · press the button for the list"
    f = _text_fit(draw, txt, "bold", w - 40 * u, int(32 * u))
    draw.text((w // 2, h - bh // 2), txt, font=f, fill=YELLOW, anchor="mm")


# ---------------------------------------------------------------- New Year

def _firework(draw, cx, cy, r, color, rays, u, rng):
    for i in range(rays):
        a = 2 * math.pi * i / rays + rng.random() * 0.1
        r0 = r * 0.25
        x0, y0 = cx + math.cos(a) * r0, cy + math.sin(a) * r0
        x1, y1 = cx + math.cos(a) * r, cy + math.sin(a) * r
        draw.line([(x0, y0), (x1, y1)], fill=color, width=max(2, int(6 * u)))
        d = max(3, int(9 * u))
        draw.ellipse([x1 - d, y1 - d, x1 + d, y1 + d], fill=color)
    # inner sparkle ring
    for i in range(rays):
        a = 2 * math.pi * (i + 0.5) / rays
        x, y = cx + math.cos(a) * r * 0.55, cy + math.sin(a) * r * 0.55
        d = max(2, int(5 * u))
        draw.ellipse([x - d, y - d, x + d, y + d], fill=WHITE)


def _star(draw, x, y, s, color):
    draw.line([(x - s, y), (x + s, y)], fill=color, width=max(1, s // 3))
    draw.line([(x, y - s), (x, y + s)], fill=color, width=max(1, s // 3))


def new_year(w, h, year, soon_count=0):
    img = Image.new("RGB", (w, h), BLACK)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    u = min(w / 1200, h / 1600) if h >= w else min(w / 1600, h / 1200)
    rng = random.Random(year)

    # stars
    for _ in range(int(90 * (w * h) / (1200 * 1600))):
        _star(draw, rng.randrange(w), rng.randrange(int(h * 0.75)), max(3, int(rng.choice([5, 7, 9]) * u)),
              rng.choice([WHITE, WHITE, YELLOW]))

    # fireworks
    spots = ([(0.22, 0.15, 160, RED), (0.78, 0.13, 150, YELLOW), (0.52, 0.30, 100, GREEN),
              (0.13, 0.36, 90, BLUE), (0.86, 0.36, 100, RED), (0.60, 0.05, 75, BLUE)]
             if h >= w else
             [(0.12, 0.25, 150, RED), (0.88, 0.22, 140, YELLOW), (0.30, 0.70, 90, GREEN),
              (0.75, 0.72, 100, BLUE)])
    for fx, fy, r, c in spots:
        _firework(draw, fx * w, fy * h, r * u * 1.4, c, 16, u, rng)

    # skyline
    base = h - int(40 * u)
    x = 0
    while x < w:
        bw = int(rng.randint(60, 140) * u)
        bh = int(rng.randint(120, 330) * u)
        draw.rectangle([x, base - bh, x + bw, h], fill=BLUE)
        for wy in range(base - bh + int(20 * u), base - int(20 * u), int(36 * u)):
            for wx in range(x + int(14 * u), x + bw - int(20 * u), int(30 * u)):
                if rng.random() < 0.45:
                    draw.rectangle([wx, wy, wx + int(12 * u), wy + int(16 * u)], fill=YELLOW)
        x += bw + int(rng.randint(4, 16) * u)
    draw.rectangle([0, base, w, h], fill=BLUE)

    # text
    cy = h * (0.60 if h >= w else 0.45)
    f1 = _text_fit(draw, "HAPPY NEW YEAR", "extrabold", w * 0.88, int(120 * u))
    draw.text((w // 2, cy - 150 * u), "HAPPY NEW YEAR", font=f1, fill=WHITE, anchor="mm",
              stroke_width=int(10 * u), stroke_fill=BLACK)
    fy = _font("extrabold", int(330 * u))
    off = int(12 * u)
    draw.text((w // 2 + off, cy + 110 * u + off), str(year), font=fy, fill=RED, anchor="mm")
    draw.text((w // 2, cy + 110 * u), str(year), font=fy, fill=YELLOW, anchor="mm")
    _status_bar(draw, w, h, soon_count, u)
    return img


# ---------------------------------------------------------------- Party decorations

def _bunting(draw, w, y, u, rng):
    n = max(6, int(w / (110 * u)))
    pts = [(i * w / n, y + math.sin(i / n * math.pi) * 40 * u) for i in range(n + 1)]
    draw.line(pts, fill=BLACK, width=max(2, int(4 * u)))
    colors = [RED, YELLOW, BLUE, GREEN]
    for i in range(n):
        (x0, y0), (x1, y1) = pts[i], pts[i + 1]
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2
        inset = (x1 - x0) * 0.1
        draw.polygon([(x0 + inset, y0 + 2), (x1 - inset, y1 + 2), (mx, my + 95 * u)],
                     fill=colors[i % 4], outline=BLACK)


def _confetti(draw, w, top, bottom, u, rng, count):
    for _ in range(count):
        x, y = rng.randrange(w), rng.randrange(int(top), int(bottom))
        c = rng.choice([RED, YELLOW, BLUE, GREEN])
        s = int(rng.randint(8, 16) * u)
        if rng.random() < 0.5:
            draw.ellipse([x - s // 2, y - s // 2, x + s // 2, y + s // 2], fill=c)
        else:
            a = rng.random() * math.pi
            dx, dy = math.cos(a) * s, math.sin(a) * s
            draw.line([(x - dx, y - dy), (x + dx, y + dy)], fill=c, width=max(3, int(7 * u)))


# ---------------------------------------------------------------- Birthday

def _cake(draw, cx, base, cw, u):
    """Two-tier cake with candles, standing on `base` and centred on `cx`."""
    ow = max(2, int(5 * u))
    th = cw * 0.24                                   # height of one tier
    plate = cw * 0.62
    draw.ellipse([cx - plate, base - 22 * u, cx + plate, base + 22 * u], fill=BLUE, outline=BLACK, width=ow)
    tiers = ((cw, base - th, RED), (cw * 0.66, base - 2 * th, YELLOW))
    for tw, top, color in tiers:
        x0, x1 = cx - tw / 2, cx + tw / 2
        draw.rectangle([x0, top, x1, top + th], fill=color, outline=BLACK, width=ow)
        # icing: a white band with drips of alternating length
        n = max(5, int(tw / (70 * u)))
        step = tw / n
        draw.rectangle([x0, top, x1, top + th * 0.22], fill=WHITE, outline=BLACK, width=ow)
        for k in range(n):
            dx = x0 + k * step
            drip = th * (0.50 if k % 2 else 0.36)
            draw.rounded_rectangle([dx, top + th * 0.05, dx + step, top + drip], step * 0.45,
                                   fill=WHITE, outline=BLACK, width=ow)
        draw.rectangle([x0 + ow, top + ow, x1 - ow, top + th * 0.22], fill=WHITE)
        draw.line([(x0, top), (x1, top)], fill=BLACK, width=ow)
    # candles
    top = base - 2 * th
    ch, half = cw * 0.17, cw * 0.016
    for k, color in enumerate((BLUE, GREEN, RED, BLUE, GREEN)):
        x = cx + (k - 2) * cw * 0.125
        draw.rectangle([x - half, top - ch, x + half, top], fill=color, outline=BLACK, width=max(1, ow // 2))
        fy, fr = top - ch - cw * 0.045, cw * 0.024
        draw.polygon([(x, fy - fr * 2.4), (x + fr, fy), (x - fr, fy)], fill=RED)
        draw.ellipse([x - fr, fy - fr, x + fr, fy + fr], fill=RED)
        draw.ellipse([x - fr * 0.5, fy - fr * 0.3, x + fr * 0.5, fy + fr * 0.7], fill=YELLOW)


def birthday(w, h, title="", soon_count=0):
    """Bunting, confetti and a cake. `title` is the name to greet (may be empty)."""
    img = Image.new("RGB", (w, h), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"
    portrait = h >= w
    u = min(w / 1200, h / 1600) if portrait else min(w / 1600, h / 1200)
    rng = random.Random(7)

    _bunting(draw, w, int(20 * u), u, rng)
    _confetti(draw, w, 150 * u, h * 0.52, u, rng, 70)

    ty = h * (0.22 if portrait else 0.19)
    f1 = _text_fit(draw, "HAPPY BIRTHDAY", "extrabold", w * 0.9, int(128 * u))
    draw.text((w // 2, ty), "HAPPY BIRTHDAY", font=f1, fill=RED, anchor="mm")
    if title:
        name = f"{title}!"
        f2 = _text_fit(draw, name, "extrabold", w * 0.9, int((280 if portrait else 210) * u))
        off = int(10 * u)
        ny = ty + (230 if portrait else 180) * u
        draw.text((w // 2 + off, ny + off), name, font=f2, fill=YELLOW, anchor="mm")
        draw.text((w // 2, ny), name, font=f2, fill=BLACK, anchor="mm")

    base = h * 0.93 - (70 * u if soon_count else 0)
    _cake(draw, w / 2, base, w * 0.62 if portrait else w * 0.36, u)
    _status_bar(draw, w, h, soon_count, u)
    return img


# Scene name -> function(width, height, today, soon_count, title). Add your own here.
SCENES = {
    "new_year": lambda w, h, d, n, t: new_year(w, h, d.year if d.month == 1 else d.year + 1, n),
    "birthday": lambda w, h, d, n, t: birthday(w, h, t, n),
}


def render_scene(name: str, w: int, h: int, today: date, soon_count: int = 0, title: str = "") -> Image.Image:
    return SCENES[name](w, h, today, soon_count, title)
