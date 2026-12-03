"""Profile photo handling. The browser sends a small square JPEG as a data URL. The server checks it and re-encodes it,
which also removes camera metadata (location, device) from the file."""
import base64
import binascii
from io import BytesIO

MAX_DATA_URL = 450_000      # characters
MAX_PIXELS = 25_000_000     # refuse decompression bombs
OUT_SIDE = 480


def clean_photo(value):
    """Return a safe data:image/jpeg;base64,... string, or '' when the value is not a usable picture."""
    if not isinstance(value, str) or not value.startswith("data:image/") or len(value) > MAX_DATA_URL or "," not in value:
        return ""
    try:
        from PIL import Image, ImageOps
        raw = base64.b64decode(value.split(",", 1)[1], validate=True)
        im = Image.open(BytesIO(raw))
        if im.width * im.height > MAX_PIXELS or im.format not in ("JPEG", "PNG", "WEBP"):
            return ""
        im = ImageOps.exif_transpose(im).convert("RGB")
        side = min(im.size)
        left, top = (im.width - side) // 2, (im.height - side) // 2
        im = im.crop((left, top, left + side, top + side)).resize((min(side, OUT_SIDE),) * 2)
        out = BytesIO()
        im.save(out, "JPEG", quality=86, optimize=True)
        return "data:image/jpeg;base64," + base64.b64encode(out.getvalue()).decode()
    except (ValueError, binascii.Error, OSError):
        return ""


def photo_bytes(value):
    return base64.b64decode(value.split(",", 1)[1]) if value else b""
