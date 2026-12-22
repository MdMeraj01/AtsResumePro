"""Static asset optimization, Cloudinary responsive sizing, and Jinja template filters."""
import html as html_mod
import os
import re
from flask import Response, current_app, request, url_for
from werkzeug.security import safe_join

from backend.extensions import BOOT_VERSION
from backend.services import blog_seo
from backend.services.blog_service import blog_seo_ready, blog_url
from backend.utils import asset_opt

_IMG_TAG = re.compile(r"<img\b[^>]*>", re.I)


def static_version(static_folder, filename):
    base = os.path.join(static_folder, filename)
    for candidate in (base, base.rsplit(".", 1)[0] + ".webp"):
        try:
            return int(os.stat(candidate).st_mtime)
        except (OSError, ValueError):
            continue
    return BOOT_VERSION


def tw_built(mode):
    return os.path.isfile(os.path.join(current_app.static_folder, "css", f"tailwind.{mode}.min.css"))


def cld_optimize(url, width=800):
    url = str(url or "")
    if "res.cloudinary.com" not in url or "/image/upload/" not in url:
        return url
    head, _, tail = url.partition("/image/upload/")
    if re.fullmatch(r"v\d+", tail.split("/", 1)[0]):
        return f"{head}/image/upload/w_{int(width)},c_limit,f_auto,q_auto/{tail}"
    return url


def blog_img(image_file, width=800):
    clean_img = str(image_file or "").strip()
    if clean_img.startswith(("http://", "https://")):
        return cld_optimize(clean_img, width)
    return url_for("static", filename="images/blog/" + (clean_img or "default.jpg"))


def optimize_blog_html(html):
    html = blog_seo.sanitize_html(html)

    def fix(m):
        tag = m.group(0)
        tag = re.sub(
            r'(src=")([^"]+)(")',
            lambda s: s.group(1) + cld_optimize(s.group(2), 1000) + s.group(3),
            tag,
            count=1,
        )
        if "loading=" not in tag:
            tag = tag[:-1].rstrip("/ ") + ' loading="lazy" decoding="async">'
        return tag

    return _IMG_TAG.sub(fix, str(html or ""))


def plain_text(val):
    txt = re.sub(r"<[^>]+>", " ", str(val or ""))
    return " ".join(html_mod.unescape(txt).split())


def template_image_src(image_file, thumb=False):
    clean_img = str(image_file or "").strip()
    if clean_img.startswith(("http://", "https://")):
        return cld_optimize(clean_img, 340 if thumb else 480)
    raw_name = clean_img or "classic.webp"
    stem = raw_name.rsplit(".", 1)[0]
    if thumb:
        thumb_rel = f"images/template-previews/thumb/{stem}.webp"
        if os.path.isfile(os.path.join(current_app.static_folder, "images", "template-previews", "thumb", f"{stem}.webp")):
            return url_for("static", filename=thumb_rel)
    direct_path = os.path.join(current_app.static_folder, "images", "template-previews", raw_name)
    if not os.path.isfile(direct_path):
        webp_name = f"{stem}.webp"
        if os.path.isfile(os.path.join(current_app.static_folder, "images", "template-previews", webp_name)):
            raw_name = webp_name
    return url_for("static", filename="images/template-previews/" + raw_name)


def register_template_helpers(app):
    """Register Jinja globals, filters, static WebP/minify endpoint, and version defaults."""
    app.jinja_env.globals["tw_built"] = tw_built
    app.jinja_env.globals["blog_seo_ready"] = blog_seo_ready
    app.jinja_env.globals["blog_url"] = blog_url
    app.jinja_env.filters["cld"] = cld_optimize
    app.jinja_env.filters["blog_img"] = blog_img
    app.jinja_env.filters["optimize_html"] = optimize_blog_html
    app.jinja_env.filters["plain"] = plain_text
    app.jinja_env.filters["wordcount"] = lambda v: len(plain_text(v).split())

    @app.url_defaults
    def add_static_version(endpoint, values):
        if endpoint == "static" and values.get("filename") and "v" not in values:
            values["v"] = static_version(app.static_folder, values["filename"])

    original_static_view = app.view_functions["static"]

    def _static_with_webp(filename):
        lower = filename.lower()
        if lower.endswith((".png", ".jpg", ".jpeg")):
            orig_full = safe_join(app.static_folder, filename)
            wants_webp = "image/webp" in request.headers.get("Accept", "")
            missing_orig = not (orig_full and os.path.isfile(orig_full))
            if wants_webp or missing_orig:
                webp_name = filename.rsplit(".", 1)[0] + ".webp"
                full = safe_join(app.static_folder, webp_name)
                if full and os.path.isfile(full):
                    resp = original_static_view(filename=webp_name)
                    if wants_webp and not missing_orig:
                        resp.headers["Vary"] = "Accept"
                    return resp
        if lower.endswith(".css") and not lower.endswith(".min.css"):
            full = safe_join(app.static_folder, filename)
            if full and os.path.isfile(full):
                data = asset_opt.get_minified_asset(full, "css")
                if data is not None:
                    resp = Response(data, mimetype="text/css; charset=utf-8")
                    resp.set_etag(f"css-{int(os.stat(full).st_mtime_ns)}-{len(data)}")
                    return resp
        elif lower.endswith(".js") and not lower.endswith(".min.js"):
            full = safe_join(app.static_folder, filename)
            if full and os.path.isfile(full):
                data = asset_opt.get_minified_asset(full, "js")
                if data is not None:
                    resp = Response(data, mimetype="application/javascript; charset=utf-8")
                    resp.set_etag(f"js-{int(os.stat(full).st_mtime_ns)}-{len(data)}")
                    return resp
        return original_static_view(filename=filename)

    app.view_functions["static"] = _static_with_webp
