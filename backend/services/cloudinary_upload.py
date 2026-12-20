"""Fast WebP image compression and signed Cloudinary REST upload service (ported from EduManage)."""
import hashlib
import io
import os
import threading
import time
import uuid
from urllib.parse import urlparse

import requests
from PIL import Image, ImageOps

MAX_RAW_IMAGE_BYTES = 25 * 1024 * 1024  # 25 MB safety limit per image

UPLOAD_PRESETS = {
    "templates": {"folder": "templates", "max_px": 1100, "target_kb": 140},
    "blog": {"folder": "blog", "max_px": 1400, "target_kb": 180},
    "newsletter": {"folder": "newsletter", "max_px": 1200, "target_kb": 160},
    "general": {"folder": "uploads", "max_px": 1200, "target_kb": 160},
}

_thread_local = threading.local()
_ORIG_POST = requests.post


def _session():
    """Reuse keep-alive HTTP connections across fast Cloudinary uploads (monkeypatch-friendly)."""
    if requests.post is not _ORIG_POST:
        return requests
    sess = getattr(_thread_local, "session", None)
    if sess is None:
        sess = requests.Session()
        _thread_local.session = sess
    return sess


def _cloudinary_creds():
    """Resolve (cloud_name, api_key, api_secret, root_folder) from environment variables."""
    cloud = (os.getenv("CLOUDINARY_CLOUD_NAME") or "").strip()
    key = (os.getenv("CLOUDINARY_API_KEY") or "").strip()
    secret = (os.getenv("CLOUDINARY_API_SECRET") or "").strip()
    raw_url = (os.getenv("CLOUDINARY_URL") or "").strip()
    if raw_url and not (cloud and key and secret):
        parsed = urlparse(raw_url)
        if parsed.scheme == "cloudinary" and parsed.username and parsed.password and parsed.hostname:
            key = key or parsed.username
            secret = secret or parsed.password
            cloud = cloud or parsed.hostname
    if not (cloud and key and secret):
        return None
    root = (os.getenv("CLOUDINARY_FOLDER") or "atsresumepro").strip("/")
    return cloud, key, secret, root


def _signature(params, secret):
    parts = [f"{k}={v}" for k, v in sorted(params.items()) if v is not None and v != ""]
    payload = "&".join(parts) + secret
    return hashlib.sha1(payload.encode("utf-8")).hexdigest()


def _has_real_transparency(img):
    if img.mode == "P" and "transparency" in img.info:
        img = img.convert("RGBA")
    if img.mode in ("RGBA", "LA"):
        alpha = img.getchannel("A")
        lo, _ = alpha.getextrema()
        return lo < 255
    return False


def compress_to_webp_bytes(raw_bytes, max_px=1200, target_kb=160):
    """Validate any image format and rapidly compress/convert it to WebP bytes in KB.

    Returns (webp_bytes, width, height). Raises ValueError on invalid or empty input.
    """
    if not raw_bytes:
        raise ValueError("The selected image file is empty.")
    if len(raw_bytes) > MAX_RAW_IMAGE_BYTES:
        raise ValueError(f"Image is too large (max {MAX_RAW_IMAGE_BYTES // (1024 * 1024)} MB).")

    try:
        probe = Image.open(io.BytesIO(raw_bytes))
        probe_fmt = (probe.format or "").upper()
        probe.verify()
    except Exception:
        raise ValueError("Invalid or unsupported image file. Please choose a valid photo.")

    try:
        with Image.open(io.BytesIO(raw_bytes)) as src:
            src.load()
            # Keep already-compressed small WebP intact to avoid redundant double-encoding loss
            if probe_fmt == "WEBP" and max(src.size) <= max_px and len(raw_bytes) <= target_kb * 1024:
                w, h = src.size
                return raw_bytes, w, h

            img = ImageOps.exif_transpose(src)
            resample = getattr(Image, "Resampling", Image).LANCZOS
            img.thumbnail((max_px, max_px), resample)
            out_img = img.convert("RGBA") if _has_real_transparency(img) else img.convert("RGB")
            w, h = out_img.size

            best = b""
            for quality in (82, 68, 56):
                buf = io.BytesIO()
                out_img.save(buf, "WEBP", quality=quality, method=4)
                best = buf.getvalue()
                if len(best) <= target_kb * 1024:
                    break
            return best, w, h
    except ValueError:
        raise
    except Exception:
        raise ValueError("Could not process this image file.")


def upload_webp_to_cloudinary(raw_bytes, preset_key="general"):
    """Compress raw image bytes to WebP and upload directly to Cloudinary.

    Returns dict with url, public_id, width, height, original_bytes, final_bytes.
    """
    creds = _cloudinary_creds()
    if not creds:
        raise RuntimeError("Cloudinary API credentials are missing in environment variables.")

    cfg = UPLOAD_PRESETS.get(str(preset_key or "").strip().lower(), UPLOAD_PRESETS["general"])
    webp_bytes, width, height = compress_to_webp_bytes(
        raw_bytes, max_px=cfg["max_px"], target_kb=cfg["target_kb"]
    )

    cloud, key, secret, root = creds
    stem = uuid.uuid4().hex
    public_id = f"{root}/{cfg['folder']}/{stem}" if root else f"{cfg['folder']}/{stem}"
    ts = int(time.time())
    sign_params = {
        "invalidate": "true",
        "overwrite": "true",
        "public_id": public_id,
        "timestamp": ts,
    }
    signature = _signature(sign_params, secret)

    resp = _session().post(
        f"https://api.cloudinary.com/v1_1/{cloud}/image/upload",
        data={**sign_params, "api_key": key, "signature": signature},
        files={"file": (f"{stem}.webp", webp_bytes, "image/webp")},
        timeout=20,
    )
    if not resp.ok:
        detail = ""
        try:
            detail = (resp.json().get("error") or {}).get("message") or ""
        except Exception:
            pass
        raise RuntimeError(f"Cloudinary upload failed ({resp.status_code}){': ' + detail if detail else ''}.")

    payload = resp.json() or {}
    secure_url = (payload.get("secure_url") or "").strip()
    if not secure_url:
        raise RuntimeError("Cloudinary did not return an image URL.")

    return {
        "url": secure_url,
        "public_id": payload.get("public_id") or public_id,
        "format": "webp",
        "width": width,
        "height": height,
        "original_bytes": len(raw_bytes),
        "final_bytes": len(webp_bytes),
    }
