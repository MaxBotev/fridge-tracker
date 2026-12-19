"""Render the fridge list as a PNG for 6-color e-paper (Spectra 6).

Layout (top to bottom):
  header          "Fridge" + date
  red bands       one per expired item, with a warning sign
  yellow bands    one per item due today, with a "0 TODAY" square
  NEXT TWO DAYS   blue heading; rows with a blue days-left square
  LATER           green heading; rows with a green days-left square
  footer          "11 of 12 items shown"

Colors are ink-like shades rather than pure RGB so previews look like the real
panel. Each still has exactly the right RGB channels above 128, which is how
ESPHome picks the ink (e.g. green = only G > 128), so the panel shows the
intended ink. Text is drawn without anti-aliasing for crisp edges.
"""
import hashlib
import io
from datetime import date, datetime

from PIL import Image, ImageDraw, ImageFont

from . import config

WHITE = (255, 255, 255)
BLACK = (17, 17, 17)
RED = (208, 0, 0)
YELLOW = (255, 221, 0)
BLUE = (20, 82, 210)
GREEN = (0, 145, 40)
PALETTE = [WHITE, BLACK, RED, YELLOW, BLUE, GREEN]

_font_cache: dict[tuple[str, int], ImageFont.FreeTypeFont] = {}


def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    key = (weight, size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(config.FONTS[weight], size)
        except OSError:
            _font_cache[key] = ImageFont.load_default(size)
    return _font_cache[key]


def days_left(expiry: str, today: date) -> int:
    return (date.fromisoformat(expiry) - today).days


def _md(iso: str) -> str:
    e = date.fromisoformat(iso)
    return f"{e:%b} {e.day}"


def _fit(draw: ImageDraw.ImageDraw, text: str, font, max_w: float) -> str:
    if draw.textlength(text, font=font) <= max_w:
        return text
    while text and draw.textlength(text + "…", font=font) > max_w:
        text = text[:-1]
    return text.rstrip(" ,") + "…"


def _warning_sign(draw: ImageDraw.ImageDraw, cx: int, cy: int, w: int, fg, bg) -> None:
    """Rounded triangle with an exclamation mark."""
    h = int(w * 0.88)
    top, bot = cy - h // 2, cy + h // 2
    r = max(2, w // 14)
    draw.polygon([(cx, top), (cx + w // 2, bot), (cx - w // 2, bot)], fill=fg)
    for px, py in ((cx, top + r), (cx + w // 2 - r, bot - r // 2), (cx - w // 2 + r, bot - r // 2)):
        draw.ellipse([px - r, py - r, px + r, py + r], fill=fg)
    bar_w = max(3, w // 11)
    draw.rounded_rectangle([cx - bar_w // 2, top + h * 0.32, cx + bar_w // 2, top + h * 0.68],
                           bar_w // 2, fill=bg)
    dot = int(bar_w * 0.65)
    dy = top + h * 0.82
    draw.ellipse([cx - dot, dy - dot, cx + dot, dy + dot], fill=bg)


TAGS = {"medicine": "MED", "personal care": "CARE", "household": "HOME", "other": "OTHER"}


def _name_with_tag(draw: ImageDraw.ImageDraw, x: int, cy: int, item: dict, font, max_w: float,
                   fg, tag_color, anchor: str = "lm") -> None:
    """Item name, followed by a small outlined tag (MED, CARE...) for non-food items."""
    tag = TAGS.get(item.get("category") or "food")
    f_tag = _font("extrabold", max(8, int(font.size * 0.42)))
    tag_w = int(draw.textlength(tag, font=f_tag) + font.size * 0.45) if tag else 0
    gap = int(font.size * 0.3) if tag else 0
    name = _fit(draw, item["name"], font, max_w - tag_w - gap)
    draw.text((x, cy), name, font=font, fill=fg, anchor=anchor)
    if not tag:
        return
    nw = draw.textlength(name, font=font)
    # vertical center of the name's capitals
    if anchor == "ls":
        mid = cy - int(font.size * 0.36)
    else:
        mid = cy
    th = int(font.size * 0.62)
    tx0 = int(x + nw + gap)
    draw.rounded_rectangle([tx0, mid - th // 2, tx0 + tag_w, mid + th // 2], max(2, th // 4),
                           outline=tag_color, width=max(2, font.size // 22))
    draw.text((tx0 + tag_w // 2, mid), tag, font=f_tag, fill=tag_color, anchor="mm")


def _badge(draw: ImageDraw.ImageDraw, x: int, cy: int, size: int, d: int, bg, fg) -> None:
    """Rounded square: big number of days left, small unit underneath."""
    y0 = cy - size // 2
    draw.rounded_rectangle([x, y0, x + size, y0 + size], max(2, size // 7), fill=bg)
    num, unit = ("0", "TODAY") if d == 0 else (str(d), "DAY" if d == 1 else "DAYS")
    f_num = _font("extrabold", int(size * (0.56 if len(num) < 3 else 0.44)))
    f_unit = _font("extrabold", int(size * 0.2))
    while draw.textlength(unit, font=f_unit) > size * 0.86 and f_unit.size > 6:
        f_unit = _font("extrabold", f_unit.size - 1)
    draw.text((x + size // 2, y0 + size * 0.42), num, font=f_num, fill=fg, anchor="mm")
    draw.text((x + size // 2, y0 + size * 0.81), unit, font=f_unit, fill=fg, anchor="mm")


def render(items: list[dict], width: int, height: int, today: date | None = None,
           battery_low: bool = False) -> bytes:
    today = today or datetime.now(config.TZ).date()
    img = Image.new("RGB", (width, height), WHITE)
    draw = ImageDraw.Draw(img)
    draw.fontmode = "1"  # no anti-aliasing: crisp on e-paper

    # One design unit = 1 px of the 1086x1440 mockup, scaled to this panel.
    u = min(width / 1086, height / 1100) * config.FONT_SCALE / 1.4
    S = lambda v: max(1, int(round(v * u)))  # noqa: E731
    mx = S(44)                 # left/right margin
    right = width - mx

    expired = [i for i in items if days_left(i["expiry_date"], today) < 0]
    due_today = [i for i in items if days_left(i["expiry_date"], today) == 0]
    next_days = [i for i in items if 0 < days_left(i["expiry_date"], today) < config.SOON_DAYS]
    later = [i for i in items if days_left(i["expiry_date"], today) >= max(1, config.SOON_DAYS)]

    footer_h = S(80)
    bottom = height - footer_h
    shown = 0

    # ---- header ----
    head_h = S(100)
    draw.text((mx, head_h // 2), config.DISPLAY_TITLE, font=_font("extrabold", S(58)), fill=BLACK, anchor="lm")
    draw.text((right, head_h // 2), f"{today:%a, %b} {today.day}", font=_font("semibold", S(50)),
              fill=BLACK, anchor="rm")
    y = head_h + S(4)

    # ---- urgent rows: expired (red) and due today (yellow) ----
    # Same layout as the list rows, just a bit larger; the colour carries the urgency.
    urgent_name, urgent_row = 50, 94
    f_urgent = _font("extrabold", S(urgent_name))
    f_urgent_when = _font("bold", S(urgent_name - 6))

    def urgent_row_draw(item, bg, fg, when, lead) -> bool:
        nonlocal y, shown
        row_h = S(urgent_row)
        if y + row_h > bottom:
            return False
        draw.rectangle([0, y, width, y + row_h - S(6)], fill=bg)
        mid = y + (row_h - S(6)) // 2
        lsize = S(urgent_row - 26)
        lead(mid, lsize)
        nx = mx + lsize + S(24)
        ww = draw.textlength(when, font=f_urgent_when)
        draw.text((right, mid), when, font=f_urgent_when, fill=fg, anchor="rm")
        _name_with_tag(draw, nx, mid, item, f_urgent, right - nx - ww - S(30), fg, fg)
        y += row_h
        shown += 1
        return True

    if expired or due_today:
        y += S(16)
    for item in expired:
        d = -days_left(item["expiry_date"], today)
        when = "Yesterday" if d == 1 else f"{d} days ago"
        lead = lambda mid, ls: _warning_sign(draw, mx + ls // 2, mid + S(2), ls, WHITE, RED)  # noqa: E731
        if not urgent_row_draw(item, RED, WHITE, when, lead):
            break
    for item in due_today:
        lead = lambda mid, ls: _badge(draw, mx, mid, ls, 0, BLACK, YELLOW)  # noqa: E731
        if not urgent_row_draw(item, YELLOW, BLACK, "Today", lead):
            break

    # ---- list sections ----
    def section(title: str, color, rows: list[dict], name_size: int, row_h: int, label) -> None:
        nonlocal y, shown
        if not rows:
            return
        y += S(30)
        head = S(60)
        if y + head + S(row_h) > bottom:
            return
        draw.text((mx, y + head // 2), title, font=_font("extrabold", S(44)), fill=color, anchor="lm")
        y += head
        draw.rectangle([mx, y, right, y + S(8)], fill=color)
        y += S(16)
        f_name = _font("bold", S(name_size))
        f_when = _font("medium", S(name_size))
        bsize = S(row_h - 12)
        for item in rows:
            if y + S(row_h) > bottom:
                break
            mid = y + S(row_h) // 2
            d = days_left(item["expiry_date"], today)
            _badge(draw, mx, mid, bsize, d, color, WHITE)
            nx = mx + bsize + S(24)
            when = label(item)
            ww = draw.textlength(when, font=f_when)
            draw.text((right, mid), when, font=f_when, fill=BLACK, anchor="rm")
            _name_with_tag(draw, nx, mid, item, f_name, right - nx - ww - S(30), BLACK, color)
            y += S(row_h)
            shown += 1

    def next_label(item):
        d = days_left(item["expiry_date"], today)
        e = date.fromisoformat(item["expiry_date"])
        return "Tomorrow" if d == 1 else f"{e:%a, %b} {e.day}"

    section("NEXT TWO DAYS" if config.SOON_DAYS == 3 else "COMING UP", BLUE, next_days, 46, 88, next_label)
    section("LATER", GREEN, later, 43, 80, lambda i: _md(i["expiry_date"]))

    # ---- empty state ----
    if not items:
        cy = (y + bottom) // 2
        s = S(110)
        draw.line([(width // 2 - s, cy - S(40)), (width // 2 - s // 3, cy + s // 2 - S(40)),
                   (width // 2 + s, cy - s - S(40))], fill=GREEN, width=S(26), joint="curve")
        draw.text((width // 2, cy + S(120)), "Nothing to track", font=_font("extrabold", S(64)),
                  fill=BLACK, anchor="mm")

    # ---- footer ----
    fy = height - footer_h // 2
    if items:
        foot = f"{len(items)} items" if shown == len(items) else f"{shown} of {len(items)} items shown"
        draw.text((mx, fy), foot, font=_font("medium", S(34)), fill=BLACK, anchor="lm")
    if battery_low:
        draw.text((right, fy), "Battery low · please charge", font=_font("bold", S(34)),
                  fill=RED, anchor="rm")

    return to_png(img)


def to_png(img: Image.Image) -> bytes:
    """Snap every pixel to one of the six ink colors (no dithering) and encode."""
    pal = Image.new("P", (1, 1))
    flat = [c for rgb in PALETTE for c in rgb]
    pal.putpalette(flat + [0] * (768 - len(flat)))
    out = img.convert("RGB").quantize(palette=pal, dither=Image.Dither.NONE)
    buf = io.BytesIO()
    out.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def png_hash(png: bytes) -> str:
    return hashlib.sha1(png).hexdigest()[:16]
