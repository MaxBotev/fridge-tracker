"""Fridge tracker web app: phone upload page, item API, and e-paper display images."""
import logging
from datetime import date, datetime
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel, Field

from . import config, db, photos, recognize, render, scenes, schedule

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("fridge")

app = FastAPI(title="Fridge tracker")
STATIC = Path(__file__).parent / "static"

# Rendered images keyed by (profile, today, items snapshot) so repeated polls are cheap.
_render_cache: dict[str, tuple[tuple, bytes]] = {}
# Last battery voltage each display reported, so the screen can say "charge me".
_battery: dict[str, float] = {}
# Button pressed during a greeting: show the item list instead until this time.
_list_until: dict[str, datetime] = {}


@app.on_event("startup")
def _startup() -> None:
    db.init()


# ---------- pages ----------

@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")


# ---------- API ----------

CATEGORIES = ("food", "medicine", "personal care", "household", "other")


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    expiry_date: date
    category: str = Field(default="food", pattern="^(food|medicine|personal care|household|other)$")


class RemoveIn(BaseModel):
    reason: str = Field(pattern="^(used|tossed)$")


def _decorate(item: dict, today: date) -> dict:
    d = render.days_left(item["expiry_date"], today)
    return {**item, "days_left": d, "soon": d < config.SOON_DAYS}


@app.get("/api/items")
def list_items():
    today = datetime.now(config.TZ).date()
    return {"today": today.isoformat(), "soon_days": config.SOON_DAYS,
            "items": [_decorate(i, today) for i in db.active_items()]}


@app.post("/api/items", status_code=201)
def create_item(item: ItemIn):
    return db.add_item(item.name, item.expiry_date, item.category)


@app.put("/api/items/{item_id}")
def edit_item(item_id: int, item: ItemIn):
    row = db.update_item(item_id, item.name, item.expiry_date, item.category)
    if not row:
        raise HTTPException(404, "Item not found")
    return row


@app.post("/api/items/{item_id}/remove")
def remove_item(item_id: int, body: RemoveIn):
    if not db.remove_item(item_id, body.reason):
        raise HTTPException(404, "Item not found or already removed")
    return {"ok": True}


@app.post("/api/items/{item_id}/undo")
def undo_remove(item_id: int):
    if not db.undo_remove(item_id):
        raise HTTPException(404, "Item not found")
    return {"ok": True}


@app.post("/api/recognize")
async def recognize_photos(photos: list[UploadFile] = File(...)):
    if not 1 <= len(photos) <= 3:
        raise HTTPException(400, "Send 1 to 3 photos")
    blobs = [await p.read() for p in photos]
    if any(len(b) > 25 * 1024 * 1024 for b in blobs):
        raise HTTPException(413, "Photo too large")
    try:
        return recognize.recognize(blobs)
    except Exception as e:  # surface a readable message to the phone
        log.exception("recognition failed")
        raise HTTPException(502, f"Recognition failed: {e}")


# ---------- display ----------

def _display_png(profile: str, scene: str | None = None) -> bytes:
    if profile not in config.DISPLAY_PROFILES:
        raise HTTPException(404, f"Unknown display profile. Known: {', '.join(config.DISPLAY_PROFILES)}")
    w, h = config.DISPLAY_PROFILES[profile]
    now = schedule.effective_now(datetime.now(config.TZ))
    today = now.date()
    title = ""
    if scene is None:
        ev = schedule.active_event(now)
        if ev:
            scene, title = ev["scene"], ev.get("title", "")
        if scene and now < _list_until.get(profile, now):
            scene = None
    if scene and scene not in scenes.SCENES:
        raise HTTPException(404, f"Unknown scene. Known: {', '.join(scenes.SCENES)}")
    items = db.active_items()
    low = 0 < _battery.get(profile, 0) < config.BATTERY_LOW_V
    st = photos.state(profile)
    photo = st["photo"] if (st["mode"] == "photos" and not scene) else None
    soon = sum(1 for i in items if render.days_left(i["expiry_date"], today) < config.SOON_DAYS)
    key = (w, h, today, scene, title, photo, low, tuple((i["id"], i["name"], i["expiry_date"], i["category"]) for i in items))
    cached = _render_cache.get(profile)
    if cached and cached[0] == key:
        return cached[1]
    pic = photos.picture(photo, (w, h)) if photo else None
    if scene:
        png = render.to_png(scenes.render_scene(scene, w, h, today, soon, title))
    elif pic is not None:
        scale = min(w / 1086, h / 1100) * config.FONT_SCALE / 1.4
        png = render.to_png(photos.with_reminder(pic, soon, scale))
    else:
        png = render.render(items, w, h, today, battery_low=low)
    _render_cache[profile] = (key, png)
    return png


@app.get("/display/{width}x{height}.png")
def display_custom(width: int, height: int):
    if not (100 <= width <= 3000 and 100 <= height <= 3000):
        raise HTTPException(400, "Size out of range")
    today = datetime.now(config.TZ).date()
    return Response(render.render(db.active_items(), width, height, today), media_type="image/png")


@app.get("/display/{profile}.png")
def display_png(profile: str, scene: str | None = None, title: str = ""):
    """The image for a panel. ?scene=new_year or ?scene=birthday&title=Alex previews a greeting."""
    if scene:
        w, h = config.DISPLAY_PROFILES.get(profile, (0, 0))
        if not w or scene not in scenes.SCENES:
            raise HTTPException(404, "Unknown profile or scene")
        today = datetime.now(config.TZ).date()
        return Response(render.to_png(scenes.render_scene(scene, w, h, today, 0, title[:40])), media_type="image/png")
    png = _display_png(profile)
    return Response(png, media_type="image/png",
                    headers={"Cache-Control": "no-cache", "ETag": render.png_hash(png)})


@app.get("/display/{profile}.hash")
def display_hash(profile: str, battery: float | None = None, wake: str = "timer", pins: int = 0):
    """What the device asks on every wake.

    Answers "<hash> <seconds>": redraw if the hash differs from what is on the
    panel, then sleep that many seconds. Or "WAIT <seconds>": the device woke too
    early, go back to sleep without drawing.
    """
    if battery:
        _battery[profile] = battery
        log.info("display %s battery %.2f V (wake: %s)", profile, battery, wake)
    now = datetime.now(config.TZ)
    if wake == "button" and pins:
        wake = photos.button_action(pins)
    photos.log_wake(now, wake, pins, battery)
    draw, secs = schedule.sleep_plan(now, wake)
    if wake == "button" and schedule.active_event(schedule.effective_now(now)):
        # a press during a greeting flips to the list until the next scheduled wake
        showing_list = now < _list_until.get(profile, now)
        _list_until[profile] = now if showing_list else schedule.next_point(now)
    # Photo mode: green button (wake=mode) switches list <-> photos; in photo mode
    # the right button shows the next photo, the left one the previous, and every
    # scheduled morning update moves on to the next photo.
    showing_photos = photos.state(profile)["mode"] == "photos"
    picked_on_phone = photos.take_fresh(profile) if wake != "timer" else False
    if wake == "mode":
        photos.toggle(profile)
    elif picked_on_phone:
        pass  # just show what was picked on the phone
    elif showing_photos and wake == "button":
        photos.step(profile, +1)
    elif showing_photos and wake == "prev":
        photos.step(profile, -1)
    elif showing_photos and wake == "timer" and draw:
        photos.step(profile, +1)
    if not draw:
        return PlainTextResponse(f"WAIT {secs}")
    return PlainTextResponse(f"{render.png_hash(_display_png(profile))} {secs}")


# ---------- photos ----------

class DisplayIn(BaseModel):
    mode: str | None = Field(default=None, pattern="^(list|photos)$")
    photo: str | None = None


@app.get("/api/photos")
def list_photos(profile: str = "e1004"):
    return {**photos.state(profile), "photos": photos.list_ids()}


@app.post("/api/photos", status_code=201)
async def upload_photos(files: list[UploadFile] = File(...)):
    if not 1 <= len(files) <= 20:
        raise HTTPException(400, "Send 1 to 20 photos")
    added = []
    for f in files:
        raw = await f.read()
        if len(raw) > 40 * 1024 * 1024:
            raise HTTPException(413, "Photo too large")
        try:
            added.append(await run_in_threadpool(photos.add, raw))
        except Exception as e:
            log.exception("photo processing failed")
            raise HTTPException(400, f"Could not read {f.filename}: {e}")
    return {"added": added}


@app.get("/api/photos/{pid}.png")
def photo_preview(pid: str):
    data = photos.preview_png(pid) if pid.replace("-", "").isdigit() else None
    if not data:
        raise HTTPException(404, "Photo not found")
    return Response(data, media_type="image/png", headers={"Cache-Control": "max-age=86400"})


@app.delete("/api/photos/{pid}")
def delete_photo(pid: str):
    if not pid.replace("-", "").isdigit() or not photos.delete(pid):
        raise HTTPException(404, "Photo not found")
    return {"ok": True}


@app.put("/api/display/{profile}")
def set_display(profile: str, body: DisplayIn):
    """Pick list or photos (and which photo) from the phone; shown at the next wake or button press."""
    if profile not in config.DISPLAY_PROFILES:
        raise HTTPException(404, "Unknown display profile")
    if body.photo and body.photo not in photos.list_ids():
        raise HTTPException(404, "Photo not found")
    return photos.set_state(profile, body.mode, body.photo, fresh=True)


@app.get("/api/specials")
def specials():
    now = datetime.now(config.TZ)
    return {"wake_time": config.WAKE_TIME, "events": schedule.events(),
            "active": schedule.active_event(now), "next_wake": schedule.next_point(now).isoformat()}


@app.get("/healthz", include_in_schema=False)
def health():
    return {"ok": True}
