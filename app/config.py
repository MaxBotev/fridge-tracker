"""Settings, all read from environment variables (see .env.example)."""
import os
from zoneinfo import ZoneInfo


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


DATA_DIR = os.environ.get("DATA_DIR", "/data")
DB_PATH = os.path.join(DATA_DIR, "fridge.db")

TZ = ZoneInfo(os.environ.get("TZ", "America/Los_Angeles"))

# Items expiring in fewer than this many days count as "soon": the blue section on
# the screen (1 to SOON_DAYS-1 days left) and the "expiring soon" counters.
SOON_DAYS = _int("SOON_DAYS", 3)

# Text size multiplier for the e-paper image (1.0 = small, 1.4 = default, 1.8 = huge).
FONT_SCALE = float(os.environ.get("FONT_SCALE", "1.4"))

# Daily update time for the display (local time). Special days add extra wakes.
WAKE_TIME = os.environ.get("WAKE_TIME", "04:00")

# Title at the top of the e-paper screen.
DISPLAY_TITLE = os.environ.get("DISPLAY_TITLE", "Fridge")

# Below this battery voltage the display shows a red "charge me" note.
BATTERY_LOW_V = float(os.environ.get("BATTERY_LOW_V", "3.5"))

# Claude vision settings
CLAUDE_MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")
CLAUDE_EFFORT = os.environ.get("CLAUDE_EFFORT", "medium")
# How to read ambiguous numeric dates like 03/04/27: MDY (US) or DMY (Europe).
DATE_ORDER = os.environ.get("DATE_ORDER", "MDY").upper()

# Display profiles. Width x height in pixels, as the panel expects them.
# Add or override one with DISPLAY_<NAME>=WIDTHxHEIGHT, e.g. DISPLAY_KITCHEN=800x480.
DISPLAY_PROFILES: dict[str, tuple[int, int]] = {
    "e1004": (1200, 1600),        # Seeed reTerminal E1004, 13.3" Spectra 6, portrait
    "e1004-landscape": (1600, 1200),
    "waveshare73": (800, 480),    # Waveshare 7.3" Spectra 6 (PhotoPainter), landscape
    "waveshare73-portrait": (480, 800),
}
for key, val in os.environ.items():
    if key.startswith("DISPLAY_") and "x" in val:
        try:
            w, h = (int(v) for v in val.lower().split("x"))
            DISPLAY_PROFILES[key[len("DISPLAY_"):].lower()] = (w, h)
        except ValueError:
            pass

_FONTS = os.path.join(os.path.dirname(__file__), "fonts")
FONTS = {
    "medium": os.path.join(_FONTS, "Montserrat-Medium.ttf"),
    "semibold": os.path.join(_FONTS, "Montserrat-SemiBold.ttf"),
    "bold": os.path.join(_FONTS, "Montserrat-Bold.ttf"),
    "extrabold": os.path.join(_FONTS, "Montserrat-ExtraBold.ttf"),
}
