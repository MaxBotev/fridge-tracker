"""When the display wakes, and which special-day greeting (if any) it shows.

The server decides the wake schedule so the device firmware never needs changing:
  * a daily update at WAKE_TIME (default 04:00)
  * plus the start and end of every special-day greeting

Special days live in DATA_DIR/specials.json if that file exists, otherwise the
defaults below are used. Format: a list of
  {"name": "Alex's birthday", "scene": "birthday", "title": "Alex",
   "month": 6, "day": 15, "start": "04:00", "hours": 11}
"title" is the name shown by the birthday scene. See specials.example.json.
"""
import json
import logging
import os
from datetime import datetime, time, timedelta

from . import config

log = logging.getLogger(__name__)

DEFAULT_EVENTS = [
    {"name": "New Year", "scene": "new_year", "month": 1, "day": 1, "start": "00:00", "hours": 4},
]

EARLY_TOLERANCE = timedelta(minutes=10)   # a wake this close before a slot counts as that slot


def _hhmm(s: str) -> time:
    h, m = (int(x) for x in s.split(":"))
    return time(h, m)


def events() -> list[dict]:
    path = os.path.join(config.DATA_DIR, "specials.json")
    if os.path.exists(path):
        try:
            with open(path) as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            log.warning("ignoring bad %s: %s", path, e)
    return DEFAULT_EVENTS


def _windows(now: datetime):
    """(start, end, event) for every event occurrence near `now`."""
    for ev in events():
        for year in (now.year - 1, now.year, now.year + 1):
            try:
                start = datetime.combine(datetime(year, ev["month"], ev["day"]).date(),
                                         _hhmm(ev.get("start", "04:00")), tzinfo=config.TZ)
            except ValueError:  # e.g. Feb 29 in a non-leap year
                continue
            yield start, start + timedelta(hours=float(ev.get("hours", 24))), ev


def _points(now: datetime) -> list[datetime]:
    wake = _hhmm(config.WAKE_TIME)
    pts = [datetime.combine((now + timedelta(days=d)).date(), wake, tzinfo=config.TZ) for d in range(-1, 3)]
    for start, end, _ in _windows(now):
        pts += [start, end]
    return sorted(pts)


def effective_now(now: datetime) -> datetime:
    """Treat a wake a few minutes before a slot (RTC drift) as that slot."""
    for p in _points(now):
        if now < p <= now + EARLY_TOLERANCE:
            return p
    return now


def active_event(now: datetime) -> dict | None:
    for start, end, ev in _windows(now):
        if start <= now < end:
            return ev
    return None


def next_point(now: datetime) -> datetime:
    return min(p for p in _points(now) if p > now + EARLY_TOLERANCE)


def prev_point(now: datetime) -> datetime:
    return max(p for p in _points(now) if p <= now + EARLY_TOLERANCE)


def sleep_plan(now: datetime, wake_reason: str) -> tuple[bool, int]:
    """(should_draw, seconds_to_sleep) for a device that just woke up.

    Timer wakes that come far too early (the ESP32's sleep timer can drift a few
    percent) just go back to sleep without redrawing. Long sleeps are shortened
    by 3% so the device wakes a little early rather than late; it then waits out
    the remainder with a short second sleep.
    """
    nxt = next_point(now)
    prv = prev_point(now)
    early = wake_reason == "timer" and (now - prv) > timedelta(hours=2)
    secs = (nxt - now).total_seconds()
    if secs > 2 * 3600:
        secs *= 0.97
    return (not early), max(60, int(secs))
