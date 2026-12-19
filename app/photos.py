"""Photo mode: phone photos turned into six-ink e-paper pictures.

Each upload is kept twice in DATA_DIR/photos:
  <id>.jpg  the photo, upright and shrunk (source for any panel size)
  <id>.png  the dithered picture for the main panel (what the phone previews)

Display state (list or photos, which photo) lives in DATA_DIR/display_state.json,
so it survives restarts.
"""
import io
import json
import os
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageOps

from . import config
from .render import PALETTE as INK_PURE

try:  # iPhone HEIC photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

PHOTO_DIR = Path(config.DATA_DIR) / "photos"
STATE_PATH = Path(config.DATA_DIR) / "display_state.json"
MAIN_SIZE = config.DISPLAY_PROFILES["e1004"]

# What the inks really look like on a Spectra 6 panel (measured values shared by
# the e-paper photo frame community). Dithering against these instead of pure
# RGB gives far more natural photos; the result is then written with the pure
# colours the panel driver expects. Order matches render.PALETTE.
INK_LOOKS = [(232, 232, 232), (25, 30, 33), (178, 19, 24), (239, 222, 68), (33, 87, 186), (18, 95, 32)]

_lock = threading.Lock()
_cache: dict[tuple, bytes] = {}


def _palette_image(colors: list[tuple]) -> Image.Image:
    pal = Image.new("P", (1, 1))
    flat = [c for rgb in colors for c in rgb]
    flat += list(colors[1]) * (256 - len(colors))  # pad with black, never a stray colour
    pal.putpalette(flat)
    return pal


def dither(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Crop to fill `size`, lift contrast and colour for the inks, and dither."""
    img = ImageOps.fit(img.convert("RGB"), size, Image.Resampling.LANCZOS, centering=(0.5, 0.4))
    img = ImageOps.autocontrast(img, cutoff=1)
    img = ImageEnhance.Color(img).enhance(1.25)
    img = ImageEnhance.Contrast(img).enhance(1.1)
    out = img.quantize(palette=_palette_image(INK_LOOKS), dither=Image.Dither.FLOYDSTEINBERG)
    out.putpalette(_palette_image(INK_PURE).getpalette())
    return out


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


# ---------- storage ----------

def list_ids() -> list[str]:
    if not PHOTO_DIR.exists():
        return []
    return sorted(p.stem for p in PHOTO_DIR.glob("*.jpg"))


def add(raw: bytes) -> str:
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((2400, 2400))
    PHOTO_DIR.mkdir(parents=True, exist_ok=True)
    pid = time.strftime("%Y%m%d-%H%M%S") + f"-{int(time.time() * 1000) % 1000:03d}"
    img.save(PHOTO_DIR / f"{pid}.jpg", "JPEG", quality=90)
    (PHOTO_DIR / f"{pid}.png").write_bytes(_png(dither(img, MAIN_SIZE)))
    return pid


def delete(pid: str) -> bool:
    found = False
    for ext in ("jpg", "png"):
        p = PHOTO_DIR / f"{pid}.{ext}"
        if p.exists():
            p.unlink()
            found = True
    with _lock:
        for k in [k for k in _cache if k[0] == pid]:
            del _cache[k]
    return found


def preview_png(pid: str) -> bytes | None:
    p = PHOTO_DIR / f"{pid}.png"
    return p.read_bytes() if p.exists() else None


def picture(pid: str, size: tuple[int, int]) -> Image.Image | None:
    """The dithered picture for a panel size (pure ink colours, palette image)."""
    if size == MAIN_SIZE:
        data = preview_png(pid)
        return Image.open(io.BytesIO(data)) if data else None
    src = PHOTO_DIR / f"{pid}.jpg"
    if not src.exists():
        return None
    key = (pid, size)
    with _lock:
        if key not in _cache:
            _cache.clear()  # keep at most one other size in memory
            _cache[key] = _png(dither(Image.open(src), size))
        return Image.open(io.BytesIO(_cache[key]))


def with_reminder(pic: Image.Image, soon: int, scale: float) -> Image.Image:
    """Thin red strip at the bottom when food is about to expire."""
    if not soon:
        return pic
    from . import render
    img = pic.convert("RGB")
    w, h = img.size
    bar = max(40, int(76 * scale))
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    d.rectangle([0, h - bar, w, h], fill=render.RED)
    text = f"{soon} item{'s' if soon != 1 else ''} expiring soon  ·  green button shows the list"
    f = render._font("bold", int(bar * 0.42))
    d.text((w // 2, h - bar // 2), text, font=f, fill=render.WHITE, anchor="mm")
    return img


# ---------- display state ----------

def _load_state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except (OSError, ValueError):
        return {}


def _save_state(st: dict) -> None:
    os.makedirs(config.DATA_DIR, exist_ok=True)
    tmp = STATE_PATH.with_suffix(".tmp")
    tmp.write_text(json.dumps(st))
    tmp.replace(STATE_PATH)


def state(profile: str) -> dict:
    """{'mode': 'list'|'photos', 'photo': id or None} for a display, always valid."""
    with _lock:
        st = _load_state().get(profile, {})
    ids = list_ids()
    mode = st.get("mode", "list")
    pid = st.get("photo")
    if pid not in ids:
        pid = ids[0] if ids else None
    if mode == "photos" and not pid:
        mode = "list"
    return {"mode": mode, "photo": pid}


def set_state(profile: str, mode: str | None = None, photo: str | None = None, fresh: bool = False) -> dict:
    """fresh=True (a choice made on the phone): the next button press shows it
    instead of skipping past it to the next photo."""
    with _lock:
        all_st = _load_state()
        st = all_st.get(profile, {})
        if mode:
            st["mode"] = mode
        if photo:
            st["photo"] = photo
        st["fresh"] = fresh
        all_st[profile] = st
        _save_state(all_st)
    return state(profile)


def take_fresh(profile: str) -> bool:
    """True once after a choice made on the phone."""
    with _lock:
        all_st = _load_state()
        st = all_st.get(profile, {})
        if not st.get("fresh"):
            return False
        st["fresh"] = False
        all_st[profile] = st
        _save_state(all_st)
        return True


def step(profile: str, delta: int) -> dict:
    """Move to the next (+1) or previous (-1) photo."""
    ids = list_ids()
    cur = state(profile)
    if not ids:
        return cur
    i = ids.index(cur["photo"]) if cur["photo"] in ids else -1
    return set_state(profile, photo=ids[(i + delta) % len(ids)])


def toggle(profile: str) -> dict:
    cur = state(profile)
    if cur["mode"] == "photos" or not list_ids():
        return set_state(profile, mode="list")
    return set_state(profile, mode="photos")


# ---------- buttons ----------

BUTTONS_PATH = Path(config.DATA_DIR) / "buttons.json"
WAKES_LOG = Path(config.DATA_DIR) / "wakes.log"
# GPIO number -> action. Edit DATA_DIR/buttons.json to remap without reflashing.
DEFAULT_BUTTONS = {"5": "mode", "4": "button", "3": "prev"}  # E1004: O=GPIO5, right=GPIO4


def button_action(pins: int) -> str:
    """Map the ext1 wake-up pin mask the device reports to mode / button / prev."""
    try:
        mapping = json.loads(BUTTONS_PATH.read_text())
    except (OSError, ValueError):
        mapping = DEFAULT_BUTTONS
    for gpio, action in sorted(mapping.items(), key=lambda kv: int(kv[0])):
        if pins & (1 << int(gpio)) and action in ("mode", "button", "prev"):
            return action
    return "button"


def log_wake(now, wake: str, pins: int, battery) -> None:
    """Keep the last 200 wakes in DATA_DIR/wakes.log (handy for checking buttons)."""
    try:
        lines = WAKES_LOG.read_text().splitlines()[-199:] if WAKES_LOG.exists() else []
        gp = ",".join(str(b) for b in range(40) if pins >> b & 1) or "-"
        lines.append(f"{now:%Y-%m-%d %H:%M:%S} wake={wake} gpio={gp} battery={battery}")
        WAKES_LOG.write_text("\n".join(lines) + "\n")
    except OSError:
        pass
