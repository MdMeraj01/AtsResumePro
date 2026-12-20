"""Request lifecycle middleware, security headers, caching, maintenance mode, and context processors."""
import datetime as dt
import os
import secrets
import time
from functools import wraps
from urllib.parse import urlparse
from flask import jsonify, make_response, redirect, render_template, request, session, url_for

from backend import config
from backend.database import connection as db
from backend.extensions import maintenance_cache, page_cache, templates_cache, user_ent_cache
from backend.security.auth_helpers import is_user_blocked
from backend.services.demo_sandbox import apply_demo_user_overlay, payments_sandbox_enabled
from backend.utils import asset_opt


def set_maintenance_cache(enabled: bool):
    maintenance_cache.set("enabled", bool(enabled), ttl=60)


def is_maintenance_mode() -> bool:
    cached = maintenance_cache.peek("enabled")
    if cached is not None:
        return bool(cached)
    conn = None
    cursor = None
    enabled = False
    try:
        conn = db.get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT setting_value FROM system_settings WHERE setting_key = 'maintenance_mode' LIMIT 1")
        row = cursor.fetchone()
        val = (row["setting_value"] if isinstance(row, dict) else row[0]) if row else "false"
        enabled = str(val or "").strip().lower() in ("true", "1", "yes", "on")
    except Exception:
        enabled = False
    finally:
        if cursor:
            try:
                cursor.close()
            except Exception:
                pass
        if conn:
            try:
                conn.close()
            except Exception:
                pass
    maintenance_cache.set("enabled", enabled, ttl=60)
    return enabled


def guest_cached(view):
    """Cache rendered HTML for logged-out GET requests without query parameters."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if request.method != "GET" or request.query_string or session.get("user_id") or session.get("admin_id"):
            return view(*args, **kwargs)
        key = f"page:{request.host}{request.path}"
        html = page_cache.peek(key)
        if html is None:
            html = view(*args, **kwargs)
            if not isinstance(html, str):
                return html
            page_cache.set(key, html)
        resp = make_response(html)
        resp.headers["X-Page-Cache"] = "guest"
        return resp
    return wrapper


def warm_page_cache(app):
    """Pre-warm public pages after cold startup."""
    time.sleep(4)
    hosts = {urlparse(config.SITE_URL).netloc, os.getenv("RENDER_EXTERNAL_HOSTNAME", "")}
    paths = ["/", "/pricing", "/templates", "/builder", "/cover-letter", "/interview-prep", "/blog", "/about", "/login"]
    for host in [h for h in hosts if h]:
        client = app.test_client()
        for path in paths:
            try:
                client.get(path, base_url=f"https://{host}")
            except Exception as e:
                print(f"cache warm-up {path}: {type(e).__name__}")
    print("✅ page cache warmed")


def register_middleware(app):
    """Attach before_request, after_request, context_processor, and errorhandler hooks."""

    @app.before_request
    def enforce_maintenance_mode():
        path = request.path or "/"
        if path == "/healthz" or path.startswith(config.MAINT_ALLOWED_PREFIXES):
            return None
        if not is_maintenance_mode():
            return None
        if path.startswith("/api/"):
            return jsonify({
                "success": False,
                "maintenance": True,
                "error": "maintenance_mode",
                "message": "Site is currently under scheduled maintenance. Please check back shortly.",
            }), 503
        resp = make_response(render_template("maintenance.html"), 503)
        resp.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        resp.headers["Retry-After"] = "300"
        return resp

    @app.before_request
    def enforce_same_origin_csrf():
        if request.method not in ("POST", "PUT", "PATCH", "DELETE"):
            return None
        if request.path == "/api/razorpay-webhook":
            return None
        sec_fetch_site = (request.headers.get("Sec-Fetch-Site") or "").strip().lower()
        if sec_fetch_site == "cross-site":
            return jsonify({"success": False, "error": "csrf_blocked", "message": "Cross-site request blocked."}), 403
        origin = (request.headers.get("Origin") or "").strip()
        if origin and origin != "null":
            origin_host = urlparse(origin).netloc.lower()
            req_host = (request.host or "").lower()
            if origin_host and origin_host != req_host and origin_host not in config.ALLOWED_ORIGIN_HOSTS:
                return jsonify({"success": False, "error": "csrf_blocked", "message": "Invalid request origin."}), 403
        return None

    @app.before_request
    def update_user_last_active():
        if request.path.startswith(("/static", "/furqan", "/api/admin", "/favicon", "/sw.js")):
            return
        user_id = session.get("user_id")
        if not user_id:
            return
        now_ts = time.time()
        last_tracked = session.get("last_activity_tracked", 0)
        if now_ts - last_tracked < 300:
            return

        conn = None
        cursor = None
        blocked = False
        try:
            session["last_activity_tracked"] = now_ts
            conn = db.get_db_connection()
            cursor = db.get_safe_cursor(conn)
            cursor.execute("SELECT status FROM users WHERE id = %s", (user_id,))
            row = cursor.fetchone()
            if row:
                status = row.get("status") if isinstance(row, dict) else row[0]
                blocked = is_user_blocked(status)
            cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (user_id,))
            cursor.execute(
                """
                INSERT IGNORE INTO user_login_history (user_id, activity_date)
                VALUES (%s, DATE(DATE_ADD(NOW(), INTERVAL 330 MINUTE)))
                """,
                (user_id,),
            )
            conn.commit()
        except Exception as e:
            print(f"Tracking error: {e}")
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()

        if blocked:
            session.clear()
            if request.path.startswith("/api/"):
                return jsonify({
                    "success": False,
                    "message": "Your account has been suspended. Please contact support.",
                }), 403
            return redirect(url_for("login_page", error="Your account has been suspended. Please contact support."))

    @app.after_request
    def add_security_headers(response):
        csp = config.SITE_CSP
        if request.path == "/furqan":
            csp = csp.replace("connect-src 'self' ", "connect-src 'self' https://cdn.jsdelivr.net ")
        response.headers.setdefault("Content-Security-Policy", csp)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.is_secure or request.headers.get("X-Forwarded-Proto", "").lower() == "https":
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if response.mimetype == "text/html" and (
            request.path.startswith(config.SENSITIVE_HTML_PREFIXES)
            or session.get("user_id")
            or session.get("admin_id")
            or "resume_id" in request.args
            or "letter_id" in request.args
            or "id" in request.args
        ):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        elif request.path.startswith(("/api/get-resume", "/api/cover-letter/load")):
            response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, private"
        return response

    @app.after_request
    def add_cache_headers(response):
        path = request.path
        if request.method == "GET" and response.status_code == 200:
            if path.startswith("/static/"):
                if "v" in request.args:
                    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
                elif path.startswith("/static/images/"):
                    response.headers["Cache-Control"] = "public, max-age=604800"
                else:
                    response.headers["Cache-Control"] = "public, max-age=3600"
            elif path.startswith("/resume_templates/"):
                response.headers["Cache-Control"] = "public, max-age=300"
            elif path == "/sw.js":
                response.headers["Cache-Control"] = "no-cache"
        if path.startswith(config.NOINDEX_PREFIXES):
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        if request.method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith("/api/admin/"):
            templates_cache.clear()
            user_ent_cache.clear()
            page_cache.clear()
        if (
            response.status_code == 200
            and "Content-Encoding" not in response.headers
            and "Range" not in request.headers
            and "gzip" in (request.headers.get("Accept-Encoding") or "").lower()
            and response.mimetype
            in (
                "text/html",
                "text/css",
                "application/javascript",
                "text/javascript",
                "application/json",
                "image/svg+xml",
                "application/xml",
                "text/plain",
            )
        ):
            try:
                raw = response.get_data()
                if raw and len(raw) >= 400:
                    cache_key = f"{path}:{response.headers.get('ETag', '')}" if path.startswith("/static/") else None
                    gz = asset_opt.gzip_cached(cache_key, raw)
                    if len(gz) < len(raw):
                        response.set_data(gz)
                        response.headers["Content-Encoding"] = "gzip"
                        response.headers["Content-Length"] = str(len(gz))
                        existing_vary = response.headers.get("Vary")
                        if existing_vary:
                            if "Accept-Encoding" not in existing_vary:
                                response.headers["Vary"] = f"{existing_vary}, Accept-Encoding"
                        else:
                            response.headers["Vary"] = "Accept-Encoding"
            except Exception:
                pass
        return response

    @app.context_processor
    def inject_site_urls():
        return {
            "site_url": config.SITE_URL,
            "canonical_url": config.SITE_URL + request.path,
            "current_year": dt.date.today().year,
        }

    @app.context_processor
    def inject_user():
        if "user_id" not in session:
            return dict(current_user=None)
        cached_user = session.get("cached_user_info")
        if cached_user and (time.time() - cached_user.get("cached_at", 0) < 600):
            u_cached = dict(cached_user["data"])
            if payments_sandbox_enabled():
                u_cached["plan_type"], _, _ = apply_demo_user_overlay(session["user_id"], u_cached.get("plan_type"))
            return dict(current_user=u_cached)

        conn = None
        try:
            conn = db.get_db_connection()
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, full_name, email, plan_type, profile_pic, referral_code FROM users WHERE id = %s",
                (session["user_id"],),
            )
            user = cursor.fetchone()
            if user and not user.get("referral_code"):
                new_code = secrets.token_hex(4).upper()
                cursor.execute("UPDATE users SET referral_code = %s WHERE id = %s", (new_code, session["user_id"]))
                conn.commit()
                user["referral_code"] = new_code
            cursor.close()
            if user:
                session["cached_user_info"] = {"data": dict(user), "cached_at": time.time()}
                if payments_sandbox_enabled():
                    user = dict(user)
                    user["plan_type"], _, _ = apply_demo_user_overlay(session["user_id"], user.get("plan_type"))
            return dict(current_user=user)
        except Exception as e:
            print(f"Context Processor Error: {e}")
            return dict(current_user=None)
        finally:
            if conn:
                conn.close()

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"success": False, "message": "Not found"}), 404
        return render_template("404.html"), 404
