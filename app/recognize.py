"""Read product name and expiry date from phone photos with Claude."""
import base64
import io
import json
import logging
from datetime import datetime

import anthropic
from PIL import Image, ImageOps

from . import config

try:  # iPhone HEIC photos
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

log = logging.getLogger(__name__)

_client: anthropic.Anthropic | None = None


def client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        _client = anthropic.Anthropic()  # reads ANTHROPIC_API_KEY
    return _client


SCHEMA = {
    "type": "object",
    "properties": {
        "name": {
            "type": "string",
            "description": "Short product name for a list. Start with the plain product type in one or two words (what it is, e.g. Milk, Yogurt, Cheese, Ham, Ibuprofen, Sunscreen), then a comma and the details that tell items apart (variety, size, brand), e.g. 'Yogurt, Greek Oikos', 'Milk 1.5%', 'Cheese, cheddar sliced', 'Ibuprofen 200mg', 'Sunscreen SPF 50'. Never start with the brand. Keep it short: the end may be cut off on the display.",
        },
        "category": {
            "type": "string",
            "enum": ["food", "medicine", "personal care", "household", "other"],
            "description": "food = food and drinks; medicine = medicines, vitamins, supplements, first aid; personal care = creams, cosmetics, sunscreen, toiletries; household = cleaning and similar.",
        },
        "expiry_date": {
            "type": ["string", "null"],
            "description": "Expiry / best-before / use-by date as YYYY-MM-DD, or null if no date is readable.",
        },
        "date_text": {
            "type": "string",
            "description": "The date exactly as printed on the package, or empty string.",
        },
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "note": {
            "type": "string",
            "description": "One short sentence if something is uncertain (blurry digits, ambiguous day/month), otherwise empty.",
        },
    },
    "required": ["name", "category", "expiry_date", "date_text", "confidence", "note"],
    "additionalProperties": False,
}


def _prepare(raw: bytes) -> str:
    """Fix rotation, shrink to a sensible size, return base64 JPEG."""
    img = Image.open(io.BytesIO(raw))
    img = ImageOps.exif_transpose(img).convert("RGB")
    img.thumbnail((1568, 1568))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    return base64.standard_b64encode(buf.getvalue()).decode()


def recognize(images: list[bytes]) -> dict:
    today = datetime.now(config.TZ).date()
    order = "day/month/year" if config.DATE_ORDER == "DMY" else "month/day/year"
    content: list[dict] = []
    for raw in images:
        content.append({
            "type": "image",
            "source": {"type": "base64", "media_type": "image/jpeg", "data": _prepare(raw)},
        })
    content.append({
        "type": "text",
        "text": (
            f"These photos show one product whose expiry the user wants to track: food, medicine, "
            f"a cream or cosmetic, or a household item. Today is {today.isoformat()}.\n"
            "Identify the product (name it type first, details after), its category, and read its expiry date (use-by, best-before, EXP, "
            "BB, 'consume by' or similar; ignore production/packed/MFG dates and lot numbers).\n"
            "If a cosmetic shows only a period-after-opening symbol (open jar with e.g. '12M') and "
            "no printed date, assume it is opened today, add that many months, and say so in note.\n"
            f"Read ambiguous numeric dates as {order}. If the year is missing or has two digits, "
            "pick the nearest plausible future date. If only month and year are printed, use the "
            "last day of that month."
        ),
    })

    resp = client().beta.messages.create(
        model=config.CLAUDE_MODEL,
        max_tokens=4000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": config.CLAUDE_EFFORT,
            "format": {"type": "json_schema", "schema": SCHEMA},
        },
        messages=[{"role": "user", "content": content}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError("The model declined to read this photo.")
    text = next((b.text for b in resp.content if b.type == "text"), None)
    if not text:
        raise RuntimeError(f"No answer from the model (stop_reason={resp.stop_reason}).")
    data = json.loads(text)

    # Validate the date; drop it if the model returned something unparseable.
    if data.get("expiry_date"):
        try:
            datetime.strptime(data["expiry_date"], "%Y-%m-%d")
        except ValueError:
            data["note"] = (data.get("note") or "") + f" Could not parse date '{data['expiry_date']}'."
            data["expiry_date"] = None
    log.info("recognized %s", data)
    return data
