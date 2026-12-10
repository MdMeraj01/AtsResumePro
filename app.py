from flask import Flask, render_template, request, jsonify, send_file, send_from_directory, redirect, url_for, session, Response, make_response, flash
from werkzeug.utils import secure_filename
from werkzeug.security import safe_join
from urllib.parse import urlparse
from backend.pdf.pdf_service import render_resume_pdf
from backend.pdf.pdf_renderer import render_pdf
from backend.pdf.cover_renderer import render_cover_pdf
from backend.services.export_service import render_docx, render_txt
from backend.services.cover_export_service import render_cover_docx, render_cover_txt
from backend.services.resume_service import clean_resume
from backend.services.cover_letter_service import clean_letter
from backend.services.template_service import all_specs, browser_specs, get_spec, list_templates as resume_list_templates
from backend.services.cover_template_service import (
    all_specs as cover_all_specs,
    browser_specs as cover_browser_specs,
    list_templates as cover_list_templates,
)
from backend.services.razorpay_security import (
    FREE_ALLOWANCE,
    PLAN_CATALOG,
    PLAN_PRICES,
    TOPUP_PACKS,
    canonical_plan_name,
    expected_plan_amount_rupees,
    fulfill_pack_payment,
    fulfill_subscription_payment,
    fulfill_template_payment,
    is_pro_plan,
    validate_payment_entity,
    verify_payment_signature_strict,
    verify_webhook_signature_strict,
)
from backend.pdf.fonts import public_list as font_list
from backend.services.demo_sandbox import (
    apply_demo_user_overlay,
    consume_demo_ai_credit,
    consume_demo_download,
    demo_orders_for_user,
    demo_purchased_template_rows,
    demo_unlocked_template_names,
    dispatch_demo_receipt_email,
    find_demo_order,
    payments_sandbox_enabled,
    record_demo_pack,
    record_demo_subscription,
    record_demo_template,
)
from backend.services.receipt_service import receipt_number, receipt_pdf_for_tx
from backend.ai import ai_service
from backend.ai.prompt_templates import TASKS as AI_TASKS
from security import (
    validate_full_name, validate_real_email, check_user_template_access,
    validate_password, generate_secure_otp, rate_limit
)
import os
import asset_opt
from flask_cors import CORS  
import json
import time 
import requests
from datetime import datetime
from dotenv import load_dotenv
import io
import random
from fpdf import FPDF
from docx import Document
from flask_bcrypt import Bcrypt
import pymysql  
from authlib.integrations.flask_client import OAuth
import secrets
import csv
import razorpay
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import hashlib
import hmac
import re
from html import escape as html_escape
from functools import wraps
import otp_guard
import perf_utils
import blog_seo
import threading
from security import get_client_ip, user_or_ip_key
import base64
import string
import cloudinary
import cloudinary.uploader
from flask import abort


pymysql.install_as_MySQLdb()
# ✅ IMPORT CONFIG HERE
# Load environment variables
load_dotenv()

app = Flask(__name__)

# app.py

def generate_unique_referral_code():
    chars = string.ascii_uppercase + string.digits
    return ''.join(random.choices(chars, k=7))

def is_pro_reward_active(user_data):
    if user_data.get('pro_reward_until'):
        return datetime.now() <= user_data['pro_reward_until']
    return False

def _new_db_connection():
    # .env se variables load karo
    host = os.getenv("DB_HOST")
    user = os.getenv("DB_USER")
    passwd = os.getenv("DB_PASSWORD")
    db_name = os.getenv("DB_NAME")
    
    # Port env me string hota hai, use integer banana padta hai
    port = int(os.getenv("DB_PORT", 3306)) 

    # Connection Config
    config = {
        'host': host,
        'user': user,
        'password': passwd,
        'database': db_name,
        'port': port,
        'cursorclass': pymysql.cursors.DictCursor,
        'connect_timeout': 10,   # never hang forever if the DB is unreachable
        'read_timeout': 60,
        'write_timeout': 60,
    }

    # 🔒 SSL LOGIC: Agar Host Localhost nahi hai (yani Cloud hai), to SSL on karo
    if host != '127.0.0.1' and host != 'localhost':
        config['ssl'] = {'ssl': {}} # Empty dict SSL trigger karne ke liye kaafi hai Aiven par

    return pymysql.connect(**config)


# Re-use connections instead of opening a new SSL connection on every request.
# Emergency switch: set env DB_POOL=0 to go back to one-connection-per-request.
# Public address of the site. Today: the onrender.com URL. When you buy a domain, set the env
# variable SITE_URL=https://yourdomain.com on Render and every canonical/OG/sitemap/email link follows.
SITE_URL = os.getenv("SITE_URL", "https://atsresumepro.onrender.com").rstrip("/")

page_cache = perf_utils.TTLCache(ttl=1800)
blog_cache = perf_utils.TTLCache(ttl=60)    # which blog columns/tables exist, slug back-fill checks   # rendered HTML of public pages for logged-out visitors

# Template list changes only when an admin edits it: cache it for a minute (cleared on admin writes).
templates_cache = perf_utils.TTLCache(ttl=60)
_user_ent_cache = perf_utils.TTLCache(ttl=20)

def _invalidate_user_ent_cache(user_id=None):
    if user_id is None:
        _user_ent_cache.clear()
    else:
        _user_ent_cache.delete(f"u:{user_id}")

_default_template_ensured = False
_default_template_lock = threading.Lock()
_CLEAN_ACTIVITY_FILTER = "COALESCE(details, '') != 'Resume PDF' AND LEFT(COALESCE(details, ''), 2) != '? '"

def normalize_template_name(name, default='default'):
    val = str(name or '').strip().lower()
    if not val or val in ('none', 'undefined', 'null'):
        return default
    return val

def ensure_default_template_row(cursor, conn=None):
    """Ensure the built-in 'default' template has its own row in the templates table."""
    global _default_template_ensured
    if _default_template_ensured:
        return
    with _default_template_lock:
        if _default_template_ensured:
            return
        try:
            cursor.execute("SELECT id FROM templates WHERE LOWER(name) = 'default' LIMIT 1")
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT IGNORE INTO templates
                    (name, display_name, category, description, image_file, badge, is_premium, downloads, sort_order, price, plan_level)
                    VALUES ('default', 'Default Classic ATS', 'professional', 'Built-in clean ATS-friendly default resume layout', 'classic.png', 'Default', 0, 0, 0, 0, 'Basic')
                """)
                if conn:
                    conn.commit()
                templates_cache.clear()
            _default_template_ensured = True
        except Exception as e:
            print(f"ensure_default_template_row warning: {e}")

def _cached_template_rows(cursor):
    def load():
        cursor.execute("SELECT * FROM templates ORDER BY sort_order DESC, is_premium DESC")
        return list(cursor.fetchall())
    return [dict(r) for r in templates_cache.get('templates_all', load)]   # copies: callers modify rows

def _cached_premium_names(cursor):
    def load():
        cursor.execute("SELECT LOWER(name) as name FROM templates WHERE is_premium = 1")
        rows = cursor.fetchall()
        return [r['name'] if isinstance(r, dict) else r[0].lower() for r in rows]
    return list(templates_cache.get('premium_names', load))

_db_pool = perf_utils.ConnectionPool(_new_db_connection, max_idle=int(os.getenv("DB_POOL_SIZE", "6")))

def get_db_connection():
    if os.getenv("DB_POOL", "1") == "0":
        return _new_db_connection()
    return _db_pool.acquire()

def get_safe_cursor(conn):
    try:
        import pymysql.cursors
        return conn.cursor(pymysql.cursors.DictCursor)
    except Exception:
        try:
            return conn.cursor(dictionary=True)
        except Exception:
            return conn.cursor()

CORS(app, resources={r'/api/*': {'origins': [o.strip() for o in os.getenv('CORS_ORIGINS', 'http://localhost:5000,http://127.0.0.1:5000,https://atsresumepro.onrender.com').split(',') if o.strip()]}})

# ==========================================
# CONFIGURATION (Updated from your Screenshot)
# ==========================================

# 1. Security
app.config['SECRET_KEY'] = os.getenv("FLASK_SECRET_KEY")
if not app.config['SECRET_KEY']:
    raise RuntimeError("FLASK_SECRET_KEY is required in production")

# Harden browser session cookies and request size.
app.config['SESSION_COOKIE_NAME'] = 'ats_session'
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SECURE'] = os.getenv('FLASK_ENV', '').lower() == 'production' or os.getenv('RENDER') == 'true'
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['PERMANENT_SESSION_LIFETIME'] = 60 * 60 * 24 * 7
app.config['MAX_CONTENT_LENGTH'] = 8 * 1024 * 1024

# Behind Render's proxy the app would think every request is http://. Trust only the
# forwarded PROTO header (x_for=0 on purpose: X-Forwarded-For can be spoofed).
if os.getenv('RENDER') == 'true':
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_prefix=0)

_ALLOWED_ORIGIN_HOSTS = {
    urlparse(o.strip()).netloc.lower()
    for o in (os.getenv('CORS_ORIGINS', '') + ',' + SITE_URL).split(',')
    if o.strip() and urlparse(o.strip()).netloc
}

SITE_CSP = (
    "default-src 'self'; "
    "img-src 'self' data: blob: https:; "
    "style-src 'self' 'unsafe-inline' https://cdnjs.cloudflare.com https://fonts.googleapis.com https://cdn.tailwindcss.com; "
    "script-src 'self' 'unsafe-inline' https://cdn.tailwindcss.com https://cdnjs.cloudflare.com https://checkout.razorpay.com https://cdn.jsdelivr.net https://unpkg.com; "
    "font-src 'self' data: https://cdnjs.cloudflare.com https://fonts.gstatic.com; "
    "connect-src 'self' https://api.razorpay.com https://lumberjack.razorpay.com https://checkout.razorpay.com https://generativelanguage.googleapis.com; "
    "frame-src https://api.razorpay.com https://checkout.razorpay.com; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self' https://api.razorpay.com https://accounts.google.com https://github.com; "
    "frame-ancestors 'self'"
)

_SENSITIVE_HTML_PREFIXES = ('/dashboard', '/checkout', '/login', '/furqan', '/admin', '/interview-prep')
_maintenance_cache = perf_utils.TTLCache(ttl=60)
_MAINT_ALLOWED_PREFIXES = ('/static/', '/furqan', '/admin', '/api/admin/')


def _set_maintenance_cache(enabled: bool):
    _maintenance_cache.set('enabled', bool(enabled), ttl=60)


def _is_maintenance_mode() -> bool:
    cached = _maintenance_cache.peek('enabled')
    if cached is not None:
        return bool(cached)
    conn = None
    cursor = None
    enabled = False
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT setting_value FROM system_settings WHERE setting_key = 'maintenance_mode' LIMIT 1")
        row = cursor.fetchone()
        val = (row['setting_value'] if isinstance(row, dict) else row[0]) if row else 'false'
        enabled = str(val or '').strip().lower() in ('true', '1', 'yes', 'on')
    except Exception:
        enabled = False
    finally:
        if cursor:
            try: cursor.close()
            except Exception: pass
        if conn:
            try: conn.close()
            except Exception: pass
    _maintenance_cache.set('enabled', enabled, ttl=60)
    return enabled


@app.before_request
def enforce_maintenance_mode():
    """When Maintenance Mode is active, allow only Admin panel routes + static assets + /healthz."""
    path = request.path or '/'
    if path == '/healthz' or path.startswith(_MAINT_ALLOWED_PREFIXES):
        return None
    if not _is_maintenance_mode():
        return None
    if path.startswith('/api/'):
        return jsonify({
            'success': False,
            'maintenance': True,
            'error': 'maintenance_mode',
            'message': 'Site is currently under scheduled maintenance. Please check back shortly.',
        }), 503
    resp = make_response(render_template('maintenance.html'), 503)
    resp.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
    resp.headers['Retry-After'] = '300'
    return resp


@app.before_request
def enforce_same_origin_csrf():
    """Block cross-site state-changing requests (POST/PUT/PATCH/DELETE), except signed webhooks."""
    if request.method not in ('POST', 'PUT', 'PATCH', 'DELETE'):
        return None
    if request.path == '/api/razorpay-webhook':
        return None
    sec_fetch_site = (request.headers.get('Sec-Fetch-Site') or '').strip().lower()
    if sec_fetch_site == 'cross-site':
        return jsonify({'success': False, 'error': 'csrf_blocked', 'message': 'Cross-site request blocked.'}), 403
    origin = (request.headers.get('Origin') or '').strip()
    if origin and origin != 'null':
        origin_host = urlparse(origin).netloc.lower()
        req_host = (request.host or '').lower()
        if origin_host and origin_host != req_host and origin_host not in _ALLOWED_ORIGIN_HOSTS:
            return jsonify({'success': False, 'error': 'csrf_blocked', 'message': 'Invalid request origin.'}), 403
    return None


@app.after_request
def add_security_headers(response):
    csp = SITE_CSP
    if request.path == '/furqan':
        csp = csp.replace(
            "connect-src 'self' ",
            "connect-src 'self' https://cdn.jsdelivr.net ",
        )
    response.headers.setdefault('Content-Security-Policy', csp)
    response.headers.setdefault('X-Content-Type-Options', 'nosniff')
    response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
    response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
    response.headers.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=()')
    if request.is_secure or request.headers.get('X-Forwarded-Proto', '').lower() == 'https':
        response.headers.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains')
    if response.mimetype == 'text/html' and request.path.startswith(_SENSITIVE_HTML_PREFIXES):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, private'
    return response


# ==========================================
# ⚡ STATIC FILES: versioning, caching, WebP  (Step 3)
# ==========================================
_BOOT_VERSION = int(time.time())

def _static_version(filename):
    """File modified time; if the file itself is missing but its .webp twin exists (we serve that), use the twin's time;
    otherwise the server start time. So every static URL always gets a ?v= and can be cached for a year."""
    base = os.path.join(app.static_folder, filename)
    for candidate in (base, base.rsplit('.', 1)[0] + '.webp'):
        try:
            return int(os.stat(candidate).st_mtime)
        except (OSError, ValueError):
            continue
    return _BOOT_VERSION


@app.url_defaults
def add_static_version(endpoint, values):
    """url_for('static', ...) automatically gets ?v=<file modified time>, so browsers can cache
    CSS/JS for a year and still pick up a new file the moment it changes."""
    if endpoint == 'static' and values.get('filename') and 'v' not in values:
        values['v'] = _static_version(values['filename'])


NOINDEX_PREFIXES = ('/login', '/logout', '/auth/', '/callback/', '/dashboard', '/checkout', '/api/',
                    '/furqan', '/admin', '/careers', '/press')


@app.after_request
def add_cache_headers(response):
    path = request.path
    if request.method == 'GET' and response.status_code == 200:
        if path.startswith('/static/'):
            if 'v' in request.args:
                response.headers['Cache-Control'] = 'public, max-age=31536000, immutable'
            elif path.startswith('/static/images/'):
                response.headers['Cache-Control'] = 'public, max-age=604800'      # unversioned images: 7 days
            else:
                response.headers['Cache-Control'] = 'public, max-age=3600'
        elif path.startswith('/resume_templates/'):
            response.headers['Cache-Control'] = 'public, max-age=300'
        elif path == '/sw.js':
            response.headers['Cache-Control'] = 'no-cache'
    # keep private, transactional and placeholder pages out of Google (the page must stay crawlable
    # for Google to see this header, so these paths are NOT blocked in robots.txt)
    if path.startswith(NOINDEX_PREFIXES):
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    # any admin write may change templates -> drop the cached template/user lists
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE') and path.startswith('/api/admin/'):
        templates_cache.clear()
        _user_ent_cache.clear()
        page_cache.clear()
    # Gzip compressible payloads when client supports it
    if (
        response.status_code == 200
        and 'Content-Encoding' not in response.headers
        and 'Range' not in request.headers
        and 'gzip' in (request.headers.get('Accept-Encoding') or '').lower()
        and response.mimetype in (
            'text/html', 'text/css', 'application/javascript', 'text/javascript',
            'application/json', 'image/svg+xml', 'application/xml', 'text/plain'
        )
    ):
        try:
            raw = response.get_data()
            if raw and len(raw) >= 400:
                cache_key = f"{path}:{response.headers.get('ETag', '')}" if path.startswith('/static/') else None
                gz = asset_opt.gzip_cached(cache_key, raw)
                if len(gz) < len(raw):
                    response.set_data(gz)
                    response.headers['Content-Encoding'] = 'gzip'
                    response.headers['Content-Length'] = str(len(gz))
                    existing_vary = response.headers.get('Vary')
                    if existing_vary:
                        if 'Accept-Encoding' not in existing_vary:
                            response.headers['Vary'] = f"{existing_vary}, Accept-Encoding"
                    else:
                        response.headers['Vary'] = 'Accept-Encoding'
        except Exception:
            pass
    return response


# Serve a .webp twin instead of a big .png/.jpg when the browser supports it and the twin exists
# (no template/JS changes needed), and minify unminified .css/.js assets on the fly with mtime cache.
_original_static_view = app.view_functions['static']

def _static_with_webp(filename):
    lower = filename.lower()
    if lower.endswith(('.png', '.jpg', '.jpeg')):
        orig_full = safe_join(app.static_folder, filename)
        wants_webp = 'image/webp' in request.headers.get('Accept', '')
        missing_orig = not (orig_full and os.path.isfile(orig_full))
        if wants_webp or missing_orig:
            webp_name = filename.rsplit('.', 1)[0] + '.webp'
            full = safe_join(app.static_folder, webp_name)
            if full and os.path.isfile(full):
                resp = _original_static_view(filename=webp_name)
                if wants_webp and not missing_orig:
                    resp.headers['Vary'] = 'Accept'
                return resp
    if lower.endswith('.css') and not lower.endswith('.min.css'):
        full = safe_join(app.static_folder, filename)
        if full and os.path.isfile(full):
            data = asset_opt.get_minified_asset(full, 'css')
            if data is not None:
                resp = Response(data, mimetype='text/css; charset=utf-8')
                resp.set_etag(f"css-{int(os.stat(full).st_mtime_ns)}-{len(data)}")
                return resp
    elif lower.endswith('.js') and not lower.endswith('.min.js'):
        full = safe_join(app.static_folder, filename)
        if full and os.path.isfile(full):
            data = asset_opt.get_minified_asset(full, 'js')
            if data is not None:
                resp = Response(data, mimetype='application/javascript; charset=utf-8')
                resp.set_etag(f"js-{int(os.stat(full).st_mtime_ns)}-{len(data)}")
                return resp
    return _original_static_view(filename=filename)

app.view_functions['static'] = _static_with_webp


def _warm_page_cache():
    """After a (cold) start, render the public pages once so the first real visitor gets a cached copy."""
    import urllib.parse
    time.sleep(4)
    hosts = {urllib.parse.urlparse(SITE_URL).netloc, os.getenv('RENDER_EXTERNAL_HOSTNAME', '')}
    paths = ['/', '/pricing', '/templates', '/builder', '/cover-letter', '/interview-prep', '/blog', '/about', '/login']
    for host in [h for h in hosts if h]:
        client = app.test_client()
        for path in paths:
            try:
                client.get(path, base_url=f"https://{host}")
            except Exception as e:
                print(f"cache warm-up {path}: {type(e).__name__}")
    print("✅ page cache warmed")

if os.getenv('RENDER') == 'true' or os.getenv('WARM_PAGE_CACHE') == '1':
    threading.Thread(target=_warm_page_cache, name="page-cache-warmup", daemon=True).start()


def tw_built(mode):
    """True once you have run the Tailwind build (static/css/tailwind.<mode>.min.css exists)."""
    return os.path.isfile(os.path.join(app.static_folder, 'css', f'tailwind.{mode}.min.css'))

app.jinja_env.globals['tw_built'] = tw_built


import datetime as _dt

@app.context_processor
def inject_site_urls():
    return {'site_url': SITE_URL, 'canonical_url': SITE_URL + request.path, 'current_year': _dt.date.today().year}


# ---- Cloudinary: never send a 2-8 MB original to a phone -------------------------------------------
# https://res.cloudinary.com/<cloud>/image/upload/v123/x.png  ->  .../upload/w_640,c_limit,f_auto,q_auto/v123/x.png
def cld_optimize(url, width=800):
    url = str(url or '')
    if 'res.cloudinary.com' not in url or '/image/upload/' not in url:
        return url
    head, _, tail = url.partition('/image/upload/')
    if re.fullmatch(r'v\d+', tail.split('/', 1)[0]):          # only when there is no transformation yet
        return f"{head}/image/upload/w_{int(width)},c_limit,f_auto,q_auto/{tail}"
    return url


def blog_img(image_file, width=800):
    """Blog cover: Cloudinary URL (resized) or a file in static/images/blog."""
    clean_img = str(image_file or '').strip()
    if clean_img.startswith(('http://', 'https://')):
        return cld_optimize(clean_img, width)
    return url_for('static', filename='images/blog/' + (clean_img or 'default.jpg'))


_IMG_TAG = re.compile(r'<img\b[^>]*>', re.I)

def optimize_blog_html(html):
    """Blog bodies are written in the admin editor: shrink their Cloudinary images and lazy-load every image."""
    html = blog_seo.sanitize_html(html)      # remove anything that can run code (scripts, on* handlers, javascript: links ...)
    def fix(m):
        tag = m.group(0)
        tag = re.sub(r'(src=")([^"]+)(")', lambda s: s.group(1) + cld_optimize(s.group(2), 1000) + s.group(3), tag, count=1)
        if 'loading=' not in tag:
            tag = tag[:-1].rstrip('/ ') + ' loading="lazy" decoding="async">'
        return tag
    return _IMG_TAG.sub(fix, str(html or ''))

def _plain_text(val):
    import html as _html_mod
    txt = re.sub(r'<[^>]+>', ' ', str(val or ''))
    return ' '.join(_html_mod.unescape(txt).split())

app.jinja_env.filters['cld'] = cld_optimize
app.jinja_env.filters['blog_img'] = blog_img
app.jinja_env.filters['optimize_html'] = optimize_blog_html
app.jinja_env.filters['plain'] = _plain_text
app.jinja_env.filters['wordcount'] = lambda v: len(_plain_text(v).split())


def template_image_src(image_file, thumb=False):
    """Final URL for a template preview: resized Cloudinary copy, or a versioned local file/thumb."""
    clean_img = str(image_file or '').strip()
    if clean_img.startswith(('http://', 'https://')):
        return cld_optimize(clean_img, 340 if thumb else 480)
    raw_name = clean_img or 'default.png'
    if thumb:
        stem = raw_name.rsplit('.', 1)[0]
        thumb_rel = f"images/template-previews/thumb/{stem}.webp"
        if os.path.isfile(os.path.join(app.static_folder, 'images', 'template-previews', 'thumb', f"{stem}.webp")):
            return url_for('static', filename=thumb_rel)
    return url_for('static', filename='images/template-previews/' + raw_name)


def _cached_user_snapshot(user_id, existing_cursor=None):
    """Return cached raw DB (plan_type, reward_active, purchased_list_lowercase) for user_id."""
    if not user_id:
        return 'Free', False, []
    key = f"u:{user_id}"
    cached = _user_ent_cache.peek(key)
    if cached is not None:
        return cached[0], cached[1], list(cached[2])

    conn = None
    cur = existing_cursor
    raw_plan = 'Free'
    reward_active = False
    purchased = []
    try:
        if cur is None:
            conn = get_db_connection()
            cur = get_safe_cursor(conn)
        cur.execute("SELECT plan_type, pro_reward_until FROM users WHERE id = %s", (user_id,))
        u = cur.fetchone()
        if u:
            raw_plan = (u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free'
            reward_active = bool(is_pro_reward_active(u))
        cur.execute(
            "SELECT LOWER(template_name) as tpl_key FROM user_purchases WHERE user_id = %s ORDER BY purchase_date DESC",
            (user_id,),
        )
        seen = set()
        for r in (cur.fetchall() or []):
            k = ((r.get('tpl_key') if isinstance(r, dict) else r[0]) or '').strip().lower()
            if k and k not in seen:
                seen.add(k)
                purchased.append(k)
        _user_ent_cache.set(key, (raw_plan, reward_active, tuple(purchased)), ttl=20)
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass
    return raw_plan, reward_active, purchased


def _effective_user_entitlements(user_id, existing_cursor=None):
    """Return (effective_plan, is_pro_effective, ordered_purchased_keys) including sandbox demo overlay."""
    if not user_id:
        return 'Free', False, []
    raw_plan, reward_active, db_keys = _cached_user_snapshot(user_id, existing_cursor=existing_cursor)
    if payments_sandbox_enabled():
        raw_plan, _, _ = apply_demo_user_overlay(user_id, raw_plan)
        for dk in sorted(demo_unlocked_template_names(user_id)):
            if dk and dk not in db_keys:
                db_keys.append(dk)
    eff_plan = str(raw_plan or 'Free').strip().capitalize()
    return eff_plan, bool(is_pro_plan(eff_plan) or reward_active), db_keys


def _cached_community_purchases(existing_cursor=None):
    """Aggregate site-wide premium template purchase counts, cached for 25s."""
    cached = templates_cache.peek('community_purchases')
    if cached is not None:
        return list(cached)
    conn = None
    cur = existing_cursor
    out = []
    try:
        if cur is None:
            conn = get_db_connection()
            cur = get_safe_cursor(conn)
        cur.execute("""
            SELECT LOWER(template_name) as tpl_key, COUNT(*) as sold_count
            FROM user_purchases
            GROUP BY LOWER(template_name)
            ORDER BY sold_count DESC, MAX(purchase_date) DESC
            LIMIT 24
        """)
        for r in (cur.fetchall() or []):
            tkey = ((r.get('tpl_key') if isinstance(r, dict) else r[0]) or '').strip()
            cnt = int((r.get('sold_count') if isinstance(r, dict) else r[1]) or 0)
            if tkey and cnt > 0:
                out.append((tkey, cnt))
        templates_cache.set('community_purchases', tuple(out), ttl=25)
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass
    return out


def _load_enriched_templates(user_id=None, existing_cursor=None):
    """Return (enriched_templates_list, user_plan) using cached metadata + zero duplicate DB hits."""
    need_tpl_db = (not _default_template_ensured) or (templates_cache.peek('templates_all') is None)
    need_user_db = bool(user_id) and (_user_ent_cache.peek(f"u:{user_id}") is None)

    conn = None
    cursor = existing_cursor
    try:
        if cursor is None and (need_tpl_db or need_user_db):
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
        if need_tpl_db and cursor is not None:
            ensure_default_template_row(cursor, conn)
        templates = _cached_template_rows(cursor) if (cursor is not None or not need_tpl_db) else []
        user_plan, pro, purchased_list = _effective_user_entitlements(user_id, existing_cursor=cursor)
        purchased_templates = set(purchased_list)
    finally:
        if conn is not None:
            if cursor is not None:
                try: cursor.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass

    for t in templates:
        img = t.get('image_file')
        t['image_src'] = template_image_src(img, thumb=False)
        t['thumb_src'] = template_image_src(img, thumb=True)
        t['user_has_access'] = bool(
            not t['is_premium']
            or str(t['name'] or '').strip().lower() in purchased_templates
            or t['name'] in purchased_templates
            or pro
            or (user_plan == 'Basic' and t.get('plan_level') == 'Basic')
        )
    return templates, user_plan


def guest_cached(view):
    """Logged-out visitors (and Google) get the same HTML, so render it once per 5 minutes.
    Never used for logged-in users, never for URLs with a query string, never for POST."""
    @wraps(view)
    def wrapper(*args, **kwargs):
        if request.method != 'GET' or request.query_string or session.get('user_id') or session.get('admin_id'):
            return view(*args, **kwargs)
        key = f"page:{request.host}{request.path}"
        html = page_cache.peek(key)
        if html is None:
            html = view(*args, **kwargs)
            if not isinstance(html, str):
                return html
            page_cache.set(key, html)
        resp = make_response(html)
        resp.headers['X-Page-Cache'] = 'guest'
        return resp
    return wrapper


@app.route('/healthz')
def healthz():
    """Cheap keep-alive/uptime endpoint: no database, no session, no template."""
    return 'ok', 200, {'Cache-Control': 'no-store'}


# 2. Database Configuration (Matched with Workbench)
app.config['MYSQL_HOST'] = '127.0.0.1'  # Localhost ki jagah IP use karo
app.config['MYSQL_PORT'] = 3306         # Port explicit batao
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''       # Workbench me password nahi tha to blank rakho
app.config['MYSQL_DB'] = 'ats_resume_db'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

# Initialize Extensions
# try:
#     mysql = MySQL(app)
#     
# except Exception as e:  
#     print(f"❌ Extension Initialization Error: {e}")

bcrypt = Bcrypt(app)

# ==========================================
# 🔐 ADMIN PASSWORD HELPERS (bcrypt + auto-migration of old plain-text rows)
# ==========================================
ADMIN_PW_MIN_LEN = 8
ADMIN_PW_MAX_LEN = 72  # bcrypt limit

def _is_bcrypt_hash(value):
    return isinstance(value, str) and len(value) == 60 and value.startswith(('$2a$', '$2b$', '$2y$'))

def hash_admin_password(plain):
    return bcrypt.generate_password_hash(plain).decode('utf-8')

def verify_admin_password(stored, entered):
    """Returns (is_ok, needs_upgrade). Old plain-text rows still work once,
    then get upgraded to a bcrypt hash right after a successful login."""
    stored = '' if stored is None else str(stored)
    entered = '' if entered is None else str(entered)
    if _is_bcrypt_hash(stored):
        try:
            return bcrypt.check_password_hash(stored, entered), False
        except ValueError:
            return False, False
    ok = hmac.compare_digest(stored.strip().encode('utf-8'), entered.strip().encode('utf-8'))
    return ok, ok

# ==========================================
# 🚫 BLOCKED USERS + 🛡️ ADMIN PERMISSIONS (Step 2)
# ==========================================
BLOCKED_USER_STATUSES = {'banned', 'suspended'}

def clean_display_name(name, default='User'):
    """Names from Google/GitHub are not validated by us. Drop < and > so a profile name can never
    turn into an HTML tag when it is shown in the admin panel or in e-mails."""
    cleaned = re.sub(r'[<>]', '', str(name or '')).strip()[:100]
    return cleaned or default

def is_user_blocked(status):
    """Admin panel writes 'Suspended', older code only knew 'Banned'. Treat both as blocked."""
    return str(status or '').strip().lower() in BLOCKED_USER_STATUSES


def admin_required(super_only=False):
    """Protects /api/admin/* routes.
    - must be logged in as admin
    - admin must still exist and not be suspended (re-checked in DB every 60 s,
      so a suspended/deleted admin loses access quickly)
    - super_only=True -> only role 'Super Admin'"""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            admin_id = session.get('admin_id')
            if not admin_id:
                return jsonify({'success': False, 'error': 'Unauthorized', 'message': 'Unauthorized'}), 401

            now = time.time()
            if now - session.get('admin_verified_at', 0) > 60:
                conn = None
                try:
                    conn = get_db_connection()
                    cur = conn.cursor()
                    cur.execute("SELECT role, status FROM admins WHERE id = %s", (admin_id,))
                    row = cur.fetchone()
                except Exception as e:
                    print(f"Admin verify error: {type(e).__name__}")
                    return jsonify({'success': False, 'error': 'Unavailable',
                                    'message': 'Could not verify admin session. Try again.'}), 503
                finally:
                    if conn:
                        conn.close()
                if not row or str(row.get('status') or '').strip().lower() == 'suspended':
                    for k in ('admin_id', 'admin_name', 'admin_role', 'admin_verified_at'):
                        session.pop(k, None)
                    return jsonify({'success': False, 'error': 'Unauthorized',
                                    'message': 'Admin session expired. Please login again.'}), 401
                session['admin_role'] = row.get('role') or 'Admin'
                session['admin_verified_at'] = now

            if super_only and session.get('admin_role') != 'Super Admin':
                return jsonify({'success': False, 'error': 'Forbidden',
                                'message': 'Super Admin permission required.'}), 403
            return view(*args, **kwargs)
        return wrapped
    return decorator
oauth = OAuth(app)

google = oauth.register(
    name='google',
    client_id=os.getenv("GOOGLE_CLIENT_ID"),
    client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
    server_metadata_url='https://accounts.google.com/.well-known/openid-configuration',
    client_kwargs={'scope': 'openid email profile'}
)


# ==========================================
# GOOGLE API CONFIGURATION
# ==========================================

API_KEY = os.getenv('GOOGLE_API_KEY')

# Debugging
if API_KEY:
    print(f"✅ GOOGLE_API_KEY Found! (Length: {len(API_KEY)})")
else:
    print("❌ GOOGLE_API_KEY NOT Found! Please check your .env file.")
    API_KEY = "your-google-api-key-here"

# List of all available JSON resume templates
RESUME_TEMPLATES = [
    'default', 'modern', 'classic', 'minimal', 'creative',
    'professional', 'elegant', 'emerald', 'executive', 'bold', 'compact',
    'stylish', 'infographic', 'luxury', 'clean', 'simple'
]

# --- CHANGED: Default max_tokens increased to 4096 ---
def call_gemini_ai(prompt, max_tokens=4096, max_retries=3):
    """Call Gemini AI API using requests (REST API)."""
    
    if not API_KEY or API_KEY == "your-google-api-key-here" or len(API_KEY) < 10:
        print("❌ AI Error: GOOGLE_API_KEY missing or invalid.")
        return get_fallback_response(prompt)

    # url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-09-2025:generateContent?key={API_KEY}"
    # url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={API_KEY}"
    # ✅ EK DUM SAHI URL (Latest Gemini 2.5 Flash)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={API_KEY}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generation_config": {
            "temperature": 0.7,
            "top_p": 0.8,
            "max_output_tokens": max_tokens  # Uses the increased limit
        },
        "safety_settings": [
            {
                "category": "HARM_CATEGORY_HARASSMENT",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_HATE_SPEECH",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                "threshold": "BLOCK_ONLY_HIGH"
            }
        ]
    }
    
    for attempt in range(max_retries):
        try:
            response = requests.post(url, json=payload, timeout=30)
            
            if response.status_code != 200:
                print(f"AI Error (Status {response.status_code}): {response.text}")
                if attempt == max_retries - 1:
                    return get_fallback_response(prompt)
                continue

            result = response.json()
            
            candidates = result.get('candidates', [])
            if not candidates:
                feedback = result.get('promptFeedback', {})
                if feedback:
                    print(f"⚠️ Prompt Feedback: {feedback}")
                raise Exception('No response candidates received from API.')
            
            candidate = candidates[0]
            content = candidate.get('content', {})
            parts = content.get('parts', [])
            
            if not parts:
                finish_reason = candidate.get('finishReason', 'UNKNOWN')
                print(f"⚠️ Empty Response. Finish Reason: {finish_reason}")
                
                if finish_reason == 'SAFETY':
                    return get_fallback_response(prompt)
                
                # If finish reason is MAX_TOKENS, it might still have content in some API versions, 
                # but usually it's better to just error out or handle partial. 
                # Increasing limit solves this.
                raise Exception(f'No content parts. Finish Reason: {finish_reason}')
                
            response_text = parts[0].get('text', '').strip()
            
            if response_text:
                return response_text
            else:
                raise Exception('Empty text response.')

        except Exception as e:
            print(f"AI Error on attempt {attempt + 1}: {e}")
            if attempt < max_retries - 1:
                time.sleep(1)
                continue
            return get_fallback_response(prompt)
            
    return get_fallback_response(prompt)

def get_fallback_response(prompt):
    """Fallback responses when AI fails or Key is missing"""
    prompt_lower = prompt.lower()
    
    if 'summary' in prompt_lower or 'professional' in prompt_lower:
        return "Experienced professional with strong technical skills and proven track record of delivering high-quality solutions. Excellent problem-solving abilities and effective communication skills."
    
    elif 'education' in prompt_lower or 'school' in prompt_lower:
        return "Comprehensive academic background with focus on practical application of theoretical concepts. Developed strong foundation through rigorous coursework and hands-on projects."
    
    elif 'experience' in prompt_lower or 'work' in prompt_lower:
        return "Responsible for key deliverables and contributed significantly to team success. Demonstrated technical expertise and achieved project objectives through effective collaboration."
    
    elif 'project' in prompt_lower:
        return "Successfully planned and executed project deliverables using industry best practices. Collaborated with team members to achieve project goals and deliver valuable solutions."
    
    elif 'keyword' in prompt_lower or 'analyze' in prompt_lower or 'ats' in prompt_lower:
        return json.dumps({
            "matching_keywords": ["JavaScript", "Python", "React", "Node.js", "Git"],
            "missing_keywords": ["TypeScript", "AWS", "Docker", "MongoDB"],
            "score": 78,
            "suggestions": [
                "Add cloud platform experience",
                "Include database management skills",
                "Highlight project leadership experience"
            ],
            "overall_score": 78,
            "breakdown": {'content': 75, 'keywords': 80, 'format': 85, 'completeness': 70},
            "strengths": ["Clear sections", "Quantified achievements", "Strong summary"],
            "improvements": ["Need more action verbs", "Expand technical skills", "Tailor to job description"],
            "keyword_analysis": {'matched': ["Python", "React"], 'missing': ["AWS", "Kubernetes"]}
        })
    
    elif 'interview' in prompt_lower or 'question' in prompt_lower:
        # Fallback for interview questions
        return json.dumps([
            {
                "id": 1,
                "question": "Tell me about yourself and your professional background.",
                "type": "behavioral",
                "difficulty": "easy",
                "category": "Introduction"
            },
            {
                "id": 2,
                "question": "What are your greatest strengths and weaknesses?",
                "type": "behavioral", 
                "difficulty": "medium",
                "category": "Self-Assessment"
            },
            {
                "id": 3,
                "question": "Why do you want to work for our company?",
                "type": "hr",
                "difficulty": "easy",
                "category": "Motivation"
            },
            {
                "id": 4,
                "question": "Describe a challenging project and how you overcame obstacles.",
                "type": "behavioral",
                "difficulty": "hard",
                "category": "Problem Solving"
            },
            {
                "id": 5,
                "question": "Where do you see yourself in 5 years?",
                "type": "hr",
                "difficulty": "easy",
                "category": "Career Goals"
            }
        ])
    
    else:
        return "Professional experience and contributions demonstrating strong capabilities and commitment to delivering quality results."

# ==========================================
# 🟢 HELPER: Check & Deduct Credits (LIFETIME FIX)
# ==========================================
def check_and_deduct_credits(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Check Current Credits & Plan
    cursor.execute("SELECT ai_credits, plan_type FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    
    if user:
        if payments_sandbox_enabled():
            handled, demo_ok, demo_left = consume_demo_ai_credit(user_id, user['plan_type'], user['ai_credits'])
            if handled:
                conn.close()
                return demo_ok, demo_left
        # 🟢 THE FIX: Agar plan Lifetime hai, toh credits kabhi kam nahi honge!
        if user['plan_type'] == 'Lifetime':
            conn.close()
            return True, "Unlimited"
            
        if user['ai_credits'] > 0:
            new_credits = user['ai_credits'] - 1
            
            # 2. Update Credits
            cursor.execute("UPDATE users SET ai_credits = %s WHERE id = %s", (new_credits, user_id))
            
            # 3. Activity Log
            cursor.execute(
                "INSERT INTO resume_activity (user_id, activity_type, details) VALUES (%s, %s, %s)",
                (user_id, 'ai_usage', 'Credit Used')
            )
            
            conn.commit()
            conn.close()
            return True, new_credits  # Success
    
    conn.close()
    return False, 0  # Fail

# ==========================================
# ⚡ ULTRA-FAST CONTEXT PROCESSOR (Session First)
# ==========================================
@app.context_processor
def inject_user():
    if 'user_id' not in session:
        return dict(current_user=None)

    # 🟢 Pehle Session me cached user check karo taaki har page par DB connection na kholna pade
    cached_user = session.get('cached_user_info')
    if cached_user and (time.time() - cached_user.get('cached_at', 0) < 600):
        u_cached = dict(cached_user['data'])
        if payments_sandbox_enabled():
            u_cached['plan_type'], _, _ = apply_demo_user_overlay(session['user_id'], u_cached.get('plan_type'))
        return dict(current_user=u_cached)

    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id, full_name, email, plan_type, profile_pic, referral_code FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
        
        if user and not user.get('referral_code'):
            new_code = secrets.token_hex(4).upper()
            cursor.execute("UPDATE users SET referral_code = %s WHERE id = %s", (new_code, session['user_id']))
            conn.commit()
            user['referral_code'] = new_code
            
        cursor.close()
        
        # 10 minute ke liye session me cache karo
        if user:
            session['cached_user_info'] = {
                'data': dict(user),
                'cached_at': time.time()
            }
            if payments_sandbox_enabled():
                user = dict(user)
                user['plan_type'], _, _ = apply_demo_user_overlay(session['user_id'], user.get('plan_type'))
        return dict(current_user=user)
    except Exception as e:
        print(f"Context Processor Error: {e}")
        return dict(current_user=None)
    finally:
        if conn:
            conn.close()

# ==========================================
# 📊 USER DASHBOARD ROUTES (ATSResumePro UX, Preserving Admin Links)
# ==========================================
def _fmt_dt_label(dt_val):
    if not dt_val:
        return 'Recently'
    try:
        return dt_val.strftime('%d %b %Y')
    except AttributeError:
        return str(dt_val)[:16]


def _build_dashboard_context(user_id):
    """Fetch complete user dashboard data cleanly from all shared user/admin tables."""
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("""
            SELECT *,
            COALESCE(ai_credits, 5) as ai_credits,
            COALESCE(resume_limit, 3) as resume_limit,
            COALESCE(plan_type, 'Free') as plan_type
            FROM users WHERE id = %s
        """, (user_id,))
        raw_user = cursor.fetchone()
        if not raw_user:
            return None

        user_data = dict(raw_user) if isinstance(raw_user, dict) else dict(zip([d[0] for d in cursor.description], raw_user))
        user_pic = user_data.get('profile_pic')
        u_name = user_data.get('full_name') or 'User'
        if not user_pic or not str(user_pic).strip().startswith('http'):
            user_data['profile_pic'] = f"https://ui-avatars.com/api/?name={str(u_name).replace(' ', '+')}&background=0F766E&color=fff&bold=true"

        if not user_data.get('referral_code'):
            new_code = secrets.token_hex(4).upper()
            cursor.execute("UPDATE users SET referral_code = %s WHERE id = %s", (new_code, user_id))
            conn.commit()
            user_data['referral_code'] = new_code

        raw_plan = user_data.get('plan_type')
        plan_type = 'Free' if (not raw_plan or str(raw_plan).strip().lower() in ('', 'none')) else str(raw_plan).strip().capitalize()
        ai_credits = int(user_data.get('ai_credits') or 0)
        resume_limit = int(user_data.get('resume_limit') if user_data.get('resume_limit') is not None else 3)
        if payments_sandbox_enabled():
            plan_type, ai_credits, resume_limit = apply_demo_user_overlay(user_id, plan_type, ai_credits, resume_limit)
        pro = is_pro_plan(plan_type) or is_pro_reward_active(user_data)
        user_data['plan_type'] = plan_type
        user_data['resume_limit'] = resume_limit
        user_data['ai_credits'] = ai_credits

        # Resumes (saved_resumes)
        r_specs = all_specs()
        db_tpl_thumbs = {}
        try:
            for tr in _cached_template_rows(cursor):
                tkey = normalize_template_name(tr.get('name'), default='')
                if tkey and tr.get('image_file'):
                    db_tpl_thumbs[tkey] = template_image_src(tr.get('image_file'), thumb=True)
        except Exception:
            pass
        cursor.execute("SELECT id, title, template_name, updated_at FROM saved_resumes WHERE user_id = %s ORDER BY updated_at DESC", (user_id,))
        resumes_out = []
        for r in (cursor.fetchall() or []):
            tpl = normalize_template_name(r.get('template_name'), default='default')
            spec = r_specs.get(tpl) or {}
            prev_slug = 'classic' if tpl == 'default' else tpl
            prev_url = db_tpl_thumbs.get(tpl) or db_tpl_thumbs.get(prev_slug) or url_for('static', filename=f"images/template-previews/{prev_slug}.webp")
            resumes_out.append({
                'id': r['id'],
                'title': r.get('title') or 'Untitled Resume',
                'template': tpl,
                'template_display': spec.get('name') or tpl.title(),
                'preview_url': prev_url,
                'updated_label': _fmt_dt_label(r.get('updated_at')),
            })

        # Cover Letters (saved_cover_letters)
        c_specs = cover_all_specs()
        letters_out = []
        try:
            ensure_cover_letters_table(cursor, conn)
            cursor.execute("SELECT id, title, template_name, updated_at FROM saved_cover_letters WHERE user_id = %s ORDER BY updated_at DESC", (user_id,))
            for c in (cursor.fetchall() or []):
                tpl = normalize_template_name(c.get('template_name'), default='classic')
                spec = c_specs.get(tpl) or {}
                letters_out.append({
                    'id': c['id'],
                    'title': c.get('title') or 'Untitled Cover Letter',
                    'template': tpl,
                    'template_display': spec.get('name') or tpl.title(),
                    'preview_url': url_for('static', filename=f"images/cover-previews/{tpl}.webp"),
                    'updated_label': _fmt_dt_label(c.get('updated_at')),
                })
        except Exception as cl_err:
            print(f"Dashboard cover letters warning: {cl_err}")

        # Activity & format usage (resume_activity)
        usage = {
            'ai_total': 0,
            'ai': {'resume': 0, 'cover': 0},
            'download': {'resume': {'pdf': 0, 'docx': 0, 'txt': 0}, 'cover': {'pdf': 0, 'docx': 0, 'txt': 0}},
            'download_total': {'resume': 0, 'cover': 0},
        }
        cursor.execute(f"""
            SELECT activity_type, COUNT(*) as count
            FROM resume_activity
            WHERE user_id = %s AND {_CLEAN_ACTIVITY_FILTER}
            GROUP BY activity_type
        """, (user_id,))
        for row in (cursor.fetchall() or []):
            at = row.get('activity_type') if isinstance(row, dict) else row[0]
            cnt = int((row.get('count') if isinstance(row, dict) else row[1]) or 0)
            if at == 'ai_usage':
                usage['ai']['resume'] += cnt
                usage['ai_total'] += cnt
            elif at == 'downloaded_pdf':
                usage['download']['resume']['pdf'] += cnt
            elif at == 'downloaded_docx':
                usage['download']['resume']['docx'] += cnt
            elif at == 'downloaded_txt':
                usage['download']['resume']['txt'] += cnt
            elif at == 'downloaded_cover_pdf':
                usage['download']['cover']['pdf'] += cnt
            elif at == 'downloaded_cover_docx':
                usage['download']['cover']['docx'] += cnt
            elif at == 'downloaded_cover_txt':
                usage['download']['cover']['txt'] += cnt
        usage['download_total']['resume'] = sum(usage['download']['resume'].values())
        usage['download_total']['cover'] = sum(usage['download']['cover'].values())

        recent = []
        cursor.execute(f"""
            SELECT activity_type, details,
                   DATE_FORMAT(DATE_ADD(created_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as when_str
            FROM resume_activity
            WHERE user_id = %s AND {_CLEAN_ACTIVITY_FILTER}
            ORDER BY created_at DESC LIMIT 8
        """, (user_id,))
        act_labels = {
            'created': 'Saved a resume',
            'created_cover_letter': 'Saved a cover letter',
            'ai_usage': 'Used AI writing assistance',
            'downloaded_pdf': 'Downloaded resume as PDF',
            'downloaded_docx': 'Downloaded resume as Word',
            'downloaded_txt': 'Downloaded resume as Text',
            'downloaded_cover_pdf': 'Downloaded cover letter as PDF',
            'downloaded_cover_docx': 'Downloaded cover letter as Word',
            'downloaded_cover_txt': 'Downloaded cover letter as Text',
        }
        for r in (cursor.fetchall() or []):
            at = r.get('activity_type') or ''
            recent.append({
                'kind': 'ai' if 'ai' in at else 'download',
                'label': act_labels.get(at, at.replace('_', ' ').title()),
                'details': r.get('details') or '',
                'when': r.get('when_str') or 'Recently',
            })

        # Purchased templates
        purchased_templates, owned_resume, owned_cover = [], [], []
        try:
            cursor.execute("SELECT template_name, COALESCE(access_type, 'single') as access_type, DATE_FORMAT(purchase_date, '%%d %%b %%Y') as purchase_date FROM user_purchases WHERE user_id = %s ORDER BY purchase_date DESC", (user_id,))
            purchased_templates = list(cursor.fetchall() or [])
            if payments_sandbox_enabled():
                purchased_templates = demo_purchased_template_rows(user_id) + purchased_templates
            for p in purchased_templates:
                tname = str(p.get('template_name') or '').strip().lower()
                if tname.startswith('cover:'):
                    cid = tname.split(':', 1)[1]
                    if cid not in owned_cover:
                        owned_cover.append(cid)
                elif tname and tname not in owned_resume:
                    owned_resume.append(tname)
        except Exception as pe:
            print(f"Purchases fetch error: {pe}")

        # Downloaded Cloudinary PDFs
        downloaded_pdfs = []
        try:
            cursor.execute("""
                SELECT id, resume_title, template_name, pdf_url,
                       DATE_FORMAT(DATE_ADD(downloaded_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as downloaded_at
                FROM user_downloaded_resumes
                WHERE user_id = %s
                ORDER BY downloaded_at DESC LIMIT 12
            """, (user_id,))
            downloaded_pdfs = cursor.fetchall() or []
        except Exception as dl_err:
            print(f"Downloaded PDFs fetch warning: {dl_err}")

        # Billing orders / transactions
        orders = []
        try:
            cursor.execute("""
                SELECT id, plan_name, amount, transaction_id, payment_method, status,
                       created_at as raw_created_at,
                       DATE_FORMAT(DATE_ADD(created_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as created_at
                FROM transactions
                WHERE user_id = %s
                ORDER BY created_at DESC LIMIT 30
            """, (user_id,))
            raw_orders = cursor.fetchall() or []
            orders = []
            for o in raw_orders:
                row = dict(o) if isinstance(o, dict) else o
                if isinstance(row, dict):
                    st_low = str(row.get('status') or '').strip().lower()
                    row['receipt_no'] = receipt_number(row) if st_low in ('success', 'paid') else None
                orders.append(row)
        except Exception as tx_err:
            print(f"Transactions fetch warning: {tx_err}")
        if payments_sandbox_enabled():
            orders = demo_orders_for_user(user_id) + list(orders)

        referral_count = 0
        try:
            cursor.execute("SELECT COUNT(*) as total_ref FROM referrals WHERE referrer_id = %s", (user_id,))
            rd = cursor.fetchone()
            referral_count = int((rd['total_ref'] if isinstance(rd, dict) else rd[0]) or 0) if rd else 0
        except Exception as ref_err:
            print(f"Referral fetch warning: {ref_err}")

        is_lifetime = plan_type.lower() == 'lifetime'
        ai_max = max(5, ai_credits) if ai_credits > 5 else 5
        if plan_type.lower() == 'monthly':
            ai_max = max(150, ai_credits)
        elif plan_type.lower() == 'yearly':
            ai_max = max(1500, ai_credits)

        limits = [
            {
                'key': 'ai',
                'icon': 'zap',
                'label': 'AI credits',
                'left': ai_credits,
                'total': ai_max,
                'unlimited': is_lifetime,
                'low': (not is_lifetime) and ai_credits <= 1,
                'sub': 'Unlimited priority AI access' if is_lifetime else f'{ai_credits} credits available for AI writing',
                'cta_url': None if is_lifetime else f"{url_for('pricing')}#topups",
                'cta_label': 'Get AI credits',
            },
            {
                'key': 'dl',
                'icon': 'download',
                'label': 'Document downloads',
                'left': resume_limit,
                'total': max(3, resume_limit),
                'unlimited': pro,
                'low': (not pro) and resume_limit <= 1,
                'sub': 'Unlimited PDF, Word & Text downloads while active' if pro else f'{resume_limit} downloads remaining (free + top-ups)',
                'cta_url': None if pro else f"{url_for('pricing')}#topups",
                'cta_label': 'Get more downloads',
            },
            {
                'key': 'interview',
                'icon': 'sparkles',
                'label': 'AI Interview Prep',
                'left': 1 if pro else 0,
                'total': 1,
                'unlimited': pro,
                'low': False,
                'unit': 'locked',
                'sub': 'Full mock interview & STAR coaching unlocked' if pro else 'Included with Monthly, Yearly & Lifetime plans',
                'cta_url': url_for('interview_prep') if pro else f"{url_for('pricing')}#plans",
                'cta_label': 'Open Interview Prep' if pro else 'Unlock with Plan',
            },
        ]

        return {
            'user': user_data,
            'plan_type': plan_type,
            'pro': pro,
            'limits': limits,
            'usage': usage,
            'resumes': resumes_out,
            'letters': letters_out,
            'n_resumes': len(resumes_out),
            'n_letters': len(letters_out),
            'recent': recent,
            'owned': {'resume': owned_resume, 'cover': owned_cover},
            'rnames': {k: v['name'] for k, v in r_specs.items()},
            'cnames': {k: v['name'] for k, v in c_specs.items()},
            'downloaded_pdfs': downloaded_pdfs,
            'orders': orders,
            'referral_count': referral_count,
        }
    finally:
        cursor.close()
        conn.close()


@app.route('/dashboard')
def user_dashboard():
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    ctx = _build_dashboard_context(session['user_id'])
    if not ctx:
        session.clear()
        return redirect(url_for('login_page'))
    return render_template('dashboard.html', **ctx)


@app.route('/dashboard/my-resumes')
def dashboard_my_resumes():
    if 'user_id' not in session:
        return redirect(url_for('login_page', next='/dashboard/my-resumes'))
    ctx = _build_dashboard_context(session['user_id'])
    if not ctx:
        session.clear()
        return redirect(url_for('login_page'))
    return render_template('dashboard_my_resumes.html', **ctx)


def _user_doc_entitlements(cursor, user_id):
    pro = False
    resume_ids, cover_ids = [], []
    cursor.execute("SELECT plan_type, pro_reward_until FROM users WHERE id = %s", (user_id,))
    u = cursor.fetchone()
    raw_plan = u.get('plan_type') if u else 'Free'
    if payments_sandbox_enabled():
        raw_plan, _, _ = apply_demo_user_overlay(user_id, raw_plan)
    if u:
        pro = is_pro_plan(raw_plan) or is_pro_reward_active(u)
    cursor.execute("SELECT LOWER(template_name) as t_name FROM user_purchases WHERE user_id = %s", (user_id,))
    rows = list(cursor.fetchall() or [])
    if payments_sandbox_enabled():
        for name in demo_unlocked_template_names(user_id):
            rows.append({'t_name': name})
    for p in rows:
        name = (p.get('t_name') if isinstance(p, dict) else p[0]) or ''
        if name.startswith('cover:'):
            cover_ids.append(name.split(':', 1)[1])
        else:
            resume_ids.append(name)
            cover_ids.append(name)
    return {'pro': bool(pro), 'resume': resume_ids, 'cover': cover_ids}


@app.route('/dashboard/resume/<int:rid>')
def dashboard_resume_view(rid):
    if 'user_id' not in session:
        return redirect(url_for('login_page', next=f'/dashboard/resume/{rid}'))
    uid = session['user_id']
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute(
            "SELECT id, user_id, title, template_name, resume_data, updated_at FROM saved_resumes WHERE id = %s AND user_id = %s LIMIT 1",
            (rid, uid),
        )
        row = cursor.fetchone()
        if not row:
            return "Resume not found", 404
        ent = _user_doc_entitlements(cursor, uid)
    finally:
        cursor.close()
        conn.close()

    try:
        raw_obj = json.loads(row.get('resume_data') or '{}')
    except (ValueError, TypeError):
        raw_obj = {}
    data = clean_resume(raw_obj)
    tpl_id = normalize_template_name(
        (data.get('design') or {}).get('template') or row.get('template_name'),
        default='classic',
    )
    if tpl_id == 'default':
        tpl_id = 'classic'
    data['design']['template'] = tpl_id
    spec = all_specs().get(tpl_id) or {'id': tpl_id, 'name': tpl_id.title(), 'premium': False, 'price': 0}
    return render_template(
        'dashboard_resume_view.html',
        row=row,
        data=data,
        specs=browser_specs(),
        fonts=font_list(),
        ent=ent,
        tpl=spec,
        updated_label=_fmt_dt_label(row.get('updated_at')),
    )


@app.route('/dashboard/cover-letter/<int:lid>')
@app.route('/dashboard/letter/<int:lid>')
def dashboard_letter_view(lid):
    if 'user_id' not in session:
        return redirect(url_for('login_page', next=f'/dashboard/letter/{lid}'))
    uid = session['user_id']
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        ensure_cover_letters_table(cursor, conn)
        cursor.execute(
            "SELECT id, user_id, title, template_name, data, updated_at FROM saved_cover_letters WHERE id = %s AND user_id = %s LIMIT 1",
            (lid, uid),
        )
        row = cursor.fetchone()
        if not row:
            return "Cover letter not found", 404
        ent = _user_doc_entitlements(cursor, uid)
    finally:
        cursor.close()
        conn.close()

    try:
        raw_obj = json.loads(row.get('data') or '{}')
    except (ValueError, TypeError):
        raw_obj = {}
    data = clean_letter(raw_obj)
    tpl_id = normalize_template_name(
        (data.get('design') or {}).get('template') or row.get('template_name'),
        default='classic',
    )
    data['design']['template'] = tpl_id
    spec = cover_all_specs().get(tpl_id) or {'id': tpl_id, 'name': tpl_id.title(), 'premium': False, 'price': 0}
    return render_template(
        'dashboard_letter_view.html',
        row=row,
        data=data,
        specs=cover_browser_specs(),
        fonts=font_list(),
        ent=ent,
        tpl=spec,
        updated_label=_fmt_dt_label(row.get('updated_at')),
    )


@app.route('/dashboard/billing')
def dashboard_billing():
    if 'user_id' not in session:
        return redirect(url_for('login_page', next='/dashboard/billing'))
    ctx = _build_dashboard_context(session['user_id'])
    if not ctx:
        session.clear()
        return redirect(url_for('login_page'))
    return render_template('dashboard_billing.html', **ctx)


@app.route('/dashboard/receipt/<int:tx_id>')
def dashboard_receipt(tx_id):
    """Download the PDF receipt for one of the logged-in user's paid transactions."""
    if 'user_id' not in session:
        return redirect(url_for('login_page', next=f'/dashboard/receipt/{tx_id}'))
    uid = session['user_id']
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        tx = find_demo_order(uid, tx_id) if payments_sandbox_enabled() else None
        if not tx:
            cursor.execute(
                """
                SELECT id, user_id, plan_name, amount, transaction_id, payment_method, status,
                       created_at as raw_created_at
                FROM transactions
                WHERE id = %s AND user_id = %s
                LIMIT 1
                """,
                (tx_id, uid),
            )
            tx = cursor.fetchone()
        if not tx or str(tx.get('status') or '').strip().lower() not in ('success', 'paid'):
            return "Receipt not found", 404
        cursor.execute("SELECT full_name, email FROM users WHERE id = %s", (uid,))
        buyer = cursor.fetchone() or {'full_name': 'Customer', 'email': ''}
    finally:
        cursor.close()
        conn.close()

    rno = receipt_number(tx)
    pdf_bytes = receipt_pdf_for_tx(tx, buyer)
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype='application/pdf',
        as_attachment=True,
        download_name=f"Receipt_{rno}.pdf",
    )


@app.route('/dashboard/settings')
def dashboard_settings():
    if 'user_id' not in session:
        return redirect(url_for('login_page', next='/dashboard/settings'))
    ctx = _build_dashboard_context(session['user_id'])
    if not ctx:
        session.clear()
        return redirect(url_for('login_page'))
    return render_template('dashboard_settings.html', **ctx)


@app.route('/dashboard/resume/<int:rid>/duplicate', methods=['POST'])
def dashboard_resume_duplicate(rid):
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("SELECT title, template_name, resume_data FROM saved_resumes WHERE id = %s AND user_id = %s", (rid, session['user_id']))
        row = cursor.fetchone()
        if row:
            new_title = f"{(row.get('title') or 'Untitled')[:130]} (copy)"
            cursor.execute("INSERT INTO saved_resumes (user_id, template_name, title, resume_data) VALUES (%s, %s, %s, %s)",
                           (session['user_id'], row.get('template_name') or 'default', new_title, row.get('resume_data') or '{}'))
            conn.commit()
            flash("Resume duplicated.", "success")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for('dashboard_my_resumes'))


@app.route('/dashboard/resume/<int:rid>/delete', methods=['POST'])
def dashboard_resume_delete(rid):
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("DELETE FROM saved_resumes WHERE id = %s AND user_id = %s", (rid, session['user_id']))
        conn.commit()
        flash("Resume deleted.", "success")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for('dashboard_my_resumes'))


@app.route('/dashboard/letter/<int:lid>/duplicate', methods=['POST'])
def dashboard_letter_duplicate(lid):
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        ensure_cover_letters_table(cursor, conn)
        cursor.execute("SELECT title, template_name, data FROM saved_cover_letters WHERE id = %s AND user_id = %s", (lid, session['user_id']))
        row = cursor.fetchone()
        if row:
            new_title = f"{(row.get('title') or 'Untitled')[:130]} (copy)"
            cursor.execute("INSERT INTO saved_cover_letters (user_id, title, template_name, data) VALUES (%s, %s, %s, %s)",
                           (session['user_id'], new_title, row.get('template_name') or 'classic', row.get('data') or '{}'))
            conn.commit()
            flash("Cover letter duplicated.", "success")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for('dashboard_my_resumes') + '#letters')


@app.route('/dashboard/letter/<int:lid>/delete', methods=['POST'])
def dashboard_letter_delete(lid):
    if 'user_id' not in session:
        return redirect(url_for('login_page'))
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        ensure_cover_letters_table(cursor, conn)
        cursor.execute("DELETE FROM saved_cover_letters WHERE id = %s AND user_id = %s", (lid, session['user_id']))
        conn.commit()
        flash("Cover letter deleted.", "success")
    finally:
        cursor.close()
        conn.close()
    return redirect(url_for('dashboard_my_resumes') + '#letters')
                    
# ==========================================
# UPDATE PROFILE ROUTE
# ==========================================
@app.route('/api/user/update-profile', methods=['POST'])
def update_profile():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    try:
        data = request.json
        new_name = data.get('full_name')

        if not new_name:
            return jsonify({'success': False, 'message': 'Name cannot be empty'}), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        # Update Query
        cursor.execute("UPDATE users SET full_name = %s WHERE id = %s", (new_name, session['user_id']))
        conn.commit()
        conn.close()

        # Update Session Data immediately
        session['user_name'] = new_name

        return jsonify({'success': True, 'message': 'Profile updated successfully'})

    except Exception as e:
        print(f"Update Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


# ==========================================
# CHANGE PASSWORD ROUTE
# ==========================================
@app.route('/api/user/change-password', methods=['POST'])
@rate_limit(5, 600)
def change_password():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    try:
        data = request.json
        current_password = data.get('current_password')
        new_password = data.get('new_password')

        if not current_password or not new_password:
            return jsonify({'success': False, 'message': 'Both fields are required'}), 400

        valid_pw, pw_err = validate_password(str(new_password))
        if not valid_pw:
            return jsonify({'success': False, 'message': pw_err}), 400

        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Get User's Current Password Hash
        cursor.execute("SELECT password_hash FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
        
        if not user:
            conn.close()
            return jsonify({'success': False, 'message': 'User not found'}), 404

        # 2. Verify Current Password
        if not bcrypt.check_password_hash(user['password_hash'], current_password):
            conn.close()
            return jsonify({'success': False, 'message': 'Incorrect current password!'}), 401

        # 3. Update with New Password
        new_hashed_password = bcrypt.generate_password_hash(new_password).decode('utf-8')
        cursor.execute("UPDATE users SET password_hash = %s WHERE id = %s", (new_hashed_password, session['user_id']))
        conn.commit()
        conn.close()

        return jsonify({'success': True, 'message': 'Password changed successfully!'})

    except Exception as e:
        print(f"Change Password Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    
# ==========================================
# TRACK ACTIVITY ROUTE (Exact Template Count Increment)
# ==========================================
@app.route('/api/track-activity', methods=['POST'])
def track_activity():
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Login required'}), 401
        
    data = request.get_json(silent=True) or {}
    act_type = str(data.get('activity_type', 'downloaded_pdf')).strip()
    default_tpl = 'default' if act_type in ('downloaded_pdf', 'downloaded_docx') else ''
    template_name = normalize_template_name(data.get('template_name') or data.get('details'), default=default_tpl)
    
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        # 1. Prevent double-counting: /api/export/pdf already records downloaded_pdf
        if act_type == 'downloaded_pdf':
            cursor.execute("""
                SELECT id FROM resume_activity
                WHERE user_id = %s AND activity_type = 'downloaded_pdf'
                  AND created_at >= DATE_SUB(NOW(), INTERVAL 15 SECOND)
                LIMIT 1
            """, (session['user_id'],))
            if cursor.fetchone():
                return jsonify({'success': True, 'deduplicated': True})

        if act_type in ('downloaded_pdf', 'downloaded_docx'):
            ensure_default_template_row(cursor, conn)

        # 2. Premium check (Safety net)
        cursor.execute("SELECT is_premium FROM templates WHERE LOWER(name) = %s", (template_name,))
        t_row = cursor.fetchone()

        # /api/track-activity route ke try block me:
        cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))

        is_prem = 0
        if t_row:
            is_prem = t_row.get('is_premium') if isinstance(t_row, dict) else t_row[0]
            
        if is_prem:
            cursor.execute("SELECT plan_type FROM users WHERE id = %s", (session['user_id'],))
            u_row = cursor.fetchone()
            u_plan = (u_row.get('plan_type') if isinstance(u_row, dict) else u_row[0]) if u_row else 'Free'
            if payments_sandbox_enabled():
                u_plan, _, _ = apply_demo_user_overlay(session['user_id'], u_plan)
            
            cursor.execute("SELECT id FROM user_purchases WHERE user_id = %s AND LOWER(template_name) = %s", 
                           (session['user_id'], template_name))
            purchased = cursor.fetchone()
            if not purchased and payments_sandbox_enabled():
                purchased = template_name in demo_unlocked_template_names(session['user_id'])
            
            if not is_pro_plan(u_plan) and not purchased:
                return jsonify({'success': False, 'message': 'Strictly Restricted: Premium Template!'}), 403

        # 3. Activity Table me log
        cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details, created_at) VALUES (%s, %s, %s, NOW())", 
                       (session['user_id'], act_type, template_name))

        # 4. templates table ka download count sirf download events par increment karo
        if template_name and act_type in ('downloaded_pdf', 'downloaded_docx'):
            cursor.execute("""
                UPDATE templates 
                SET downloads = COALESCE(downloads, 0) + 1 
                WHERE LOWER(name) = %s
            """, (template_name,))
            print(f"📈 Template Download Count Incremented: {template_name}")

        conn.commit()
        return jsonify({'success': True})
        
    except Exception as e:
        print(f"❌ Track Activity Error: {e}")
        return jsonify({'success': False, 'message': 'Tracking failed'}), 500
    finally:
        cursor.close()
        conn.close()
        
def _format_live_template_entry(raw_key, count=0):
    key = str(raw_key or '').strip().lower()
    is_cover = key.startswith('cover:')
    slug = key.split(':', 1)[1] if is_cover else key
    if is_cover:
        spec = cover_all_specs().get(slug) or {}
        disp = spec.get('name') or slug.replace('_', ' ').replace('-', ' ').title()
        url = f"/cover-letter?template={slug}"
        kind = 'cover'
    else:
        spec = all_specs().get(slug) or {}
        disp = spec.get('name') or slug.replace('_', ' ').replace('-', ' ').title()
        url = f"/builder?template={slug}"
        kind = 'resume'
    return {
        'key': key,
        'id': slug,
        'name': disp,
        'kind': kind,
        'count': int(count or 0),
        'url': url,
    }


def _get_live_template_purchases(user_id=None, existing_cursor=None):
    """Aggregate real premium template purchases + logged-in viewer's unlocked list (cached fast path)."""
    items = []
    total_sold = 0
    viewer = {
        'logged_in': bool(user_id),
        'pro': False,
        'plan_type': 'Free',
        'unlocked_count': 0,
        'unlocked_keys': [],
        'unlocked': [],
    }
    need_names_db = templates_cache.peek('templates_all') is None
    need_comm_db = templates_cache.peek('community_purchases') is None
    need_user_db = bool(user_id) and (_user_ent_cache.peek(f"u:{user_id}") is None)

    conn = None
    cur = existing_cursor
    try:
        if cur is None and (need_names_db or need_comm_db or need_user_db):
            conn = get_db_connection()
            cur = get_safe_cursor(conn)

        db_names = {}
        try:
            for row in _cached_template_rows(cur):
                k = str(row.get('name') or '').strip().lower()
                if k and row.get('display_name'):
                    db_names[k] = row['display_name']
        except Exception:
            pass

        for tkey, cnt in _cached_community_purchases(existing_cursor=cur):
            entry = _format_live_template_entry(tkey, cnt)
            if tkey in db_names:
                entry['name'] = db_names[tkey]
            items.append(entry)
            total_sold += cnt

        if user_id:
            eff_plan, is_pro, unlocked_keys = _effective_user_entitlements(user_id, existing_cursor=cur)
            viewer['plan_type'] = eff_plan
            viewer['pro'] = is_pro
            for k in unlocked_keys:
                e = _format_live_template_entry(k, 1)
                if k in db_names:
                    e['name'] = db_names[k]
                viewer['unlocked'].append(e)
                viewer['unlocked_keys'].append(k)
            viewer['unlocked_count'] = len(viewer['unlocked'])
    except Exception as exc:
        print(f"Live template purchases warning: {exc}")
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass

    return {
        'total_sold': total_sold,
        'unique_count': len(items),
        'items': items,
        'viewer': viewer,
    }


@app.route('/api/live-template-purchases')
def api_live_template_purchases():
    data = _get_live_template_purchases(session.get('user_id'))
    resp = jsonify({'success': True, **data})
    resp.headers['Cache-Control'] = 'no-store'
    return resp


# ========== MAIN ROUTES ==========
@app.route('/')
def index():
    # Logged-in visitors get a personal page; everyone else (and Google) gets the same HTML,
    # so it is rendered once per 5 minutes instead of on every request (lower server response time).
    uid = session.get('user_id')
    if uid or session.get('admin_id'):
        return render_template('home.html', live_purchases=_get_live_template_purchases(uid))
    html = page_cache.get(
        f"home:{request.host}",
        lambda: render_template('home.html', live_purchases=_get_live_template_purchases(None)),
    )
    resp = make_response(html)
    resp.headers['X-Page-Cache'] = 'guest'
    return resp

# 1. Builder Route (Template load hote waqt hi dynamic list inject hogi)
# ==========================================
# ⚡ OPTIMIZED FAST BUILDER ROUTE
# ==========================================
@app.route('/builder')
@guest_cached
def builder():
    user_id = session.get('user_id')
    user_unlocked = []
    is_pro_user = False
    premium_templates = []
    live_purchases = {}
    rid = request.args.get('id', type=int) or request.args.get('resume_id', type=int)
    tpl = normalize_template_name(request.args.get('template'), default='')

    need_prem_db = templates_cache.peek('premium_names') is None
    need_comm_db = templates_cache.peek('community_purchases') is None
    need_user_db = bool(user_id) and (_user_ent_cache.peek(f"u:{user_id}") is None)

    conn = None
    cursor = None
    try:
        if need_prem_db or need_comm_db or need_user_db:
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)

        premium_templates = _cached_premium_names(cursor)
        if user_id:
            _plan, is_pro_user, user_unlocked = _effective_user_entitlements(user_id, existing_cursor=cursor)

        live_purchases = _get_live_template_purchases(user_id, existing_cursor=cursor)

    except Exception as e:
        print(f"Builder route warning: {e}")
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

    specs_map = all_specs()
    initial_template = tpl if tpl in specs_map else ''
    ent = {'pro': bool(is_pro_user), 'resume': list(user_unlocked)}

    return render_template(
        'builder.html',
        resume_id=rid,
        initial_template=initial_template,
        ent=ent,
        dynamic_premium_templates=premium_templates,
        user_unlocked_templates=user_unlocked,
        is_pro_user=is_pro_user,
        template_specs=browser_specs(),
        resume_fonts=font_list(),
        live_purchases=live_purchases,
    )

@app.route('/templates')
@guest_cached
def templates_section():
    uid = session.get('user_id')
    need_tpl_db = (not _default_template_ensured) or (templates_cache.peek('templates_all') is None)
    need_comm_db = templates_cache.peek('community_purchases') is None
    need_user_db = bool(uid) and (_user_ent_cache.peek(f"u:{uid}") is None)

    conn = None
    cursor = None
    initial_templates, user_plan, live_purchases = [], 'Free', {}
    try:
        if need_tpl_db or need_comm_db or need_user_db:
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
        initial_templates, user_plan = _load_enriched_templates(uid, existing_cursor=cursor)
        live_purchases = _get_live_template_purchases(uid, existing_cursor=cursor)
    except Exception as exc:
        print(f"SSR templates preload skipped: {exc}")
        live_purchases = _get_live_template_purchases(uid, existing_cursor=cursor)
    finally:
        if cursor:
            try: cursor.close()
            except Exception: pass
        if conn:
            try: conn.close()
            except Exception: pass

    return render_template(
        'templates.html',
        initial_templates=initial_templates,
        initial_user_plan=user_plan,
        live_purchases=live_purchases,
    )

def _user_has_subscription(user_id):
    """Return True only when user has an active paid subscription plan (Monthly, Yearly, Lifetime, or active reward)."""
    if not user_id:
        return False
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute("SELECT plan_type, pro_reward_until FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        if not u:
            return False
        plan = u.get('plan_type') if isinstance(u, dict) else u[0]
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        reward_until = u.get('pro_reward_until') if isinstance(u, dict) else u[1]
        return is_pro_plan(plan) or bool(reward_until and datetime.now() <= reward_until)
    except Exception as exc:
        print(f"Subscription check warning: {exc}")
        return False
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route('/interview-prep')
def interview_prep():
    uid = session.get('user_id')
    has_access = _user_has_subscription(uid) if uid else False
    return render_template('interview.html', has_interview_access=has_access, is_logged_in=bool(uid))

def _pricing_catalog_data():
    """Build dynamic plans, top-ups, and premium resume/cover letter templates for /pricing."""
    resume_items = {t['id']: dict(t) for t in resume_list_templates()}
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        for row in _cached_template_rows(cursor):
            tid = normalize_template_name(row.get('name'), default='')
            if tid in resume_items:
                resume_items[tid]['premium'] = bool(row.get('is_premium'))
                if row.get('price') is not None:
                    resume_items[tid]['price'] = int(float(row['price']))
                if row.get('image_file'):
                    resume_items[tid]['image_file'] = row['image_file']
                if row.get('display_name'):
                    resume_items[tid]['name'] = row['display_name']
    except Exception as exc:
        print(f"Pricing catalog DB warning: {exc}")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    resume_tpls = []
    for t in resume_items.values():
        if t.get('premium') and int(t.get('price') or 0) > 0:
            img_url = template_image_src(t.get('image_file')) if t.get('image_file') else url_for('static', filename=t.get('preview') or f"images/template-previews/{t['id']}.webp")
            t['preview_url'] = img_url
            resume_tpls.append(t)

    cover_tpls = []
    for t in cover_list_templates():
        if t.get('premium') and int(t.get('price') or 0) > 0:
            t['preview_url'] = url_for('static', filename=t['preview']) if t.get('preview') else ''
            cover_tpls.append(t)

    fan_previews = [t['preview_url'] for t in resume_tpls[:3]]
    return resume_tpls, cover_tpls, fan_previews


def _pricing_overview():
    """Return user's current plan, credits, downloads, and unlocked templates for /pricing."""
    uid = session.get('user_id')
    if not uid:
        return None
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute(
            "SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(ai_credits, 5) as ai_credits, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s",
            (uid,),
        )
        u = cursor.fetchone()
        if not u:
            return None
        plan_type = str(u.get('plan_type') or 'Free').strip()
        ai_credits = int(u.get('ai_credits') or 0)
        downloads = int(u.get('resume_limit') or 0)
        if payments_sandbox_enabled():
            plan_type, ai_credits, downloads = apply_demo_user_overlay(uid, plan_type, ai_credits, downloads)
        pro = is_pro_plan(plan_type)
        cursor.execute("SELECT LOWER(template_name) as t_name FROM user_purchases WHERE user_id = %s", (uid,))
        owned_resume, owned_cover = [], []
        purchase_rows = list(cursor.fetchall() or [])
        if payments_sandbox_enabled():
            for name in demo_unlocked_template_names(uid):
                purchase_rows.append({'t_name': name})
        for r in purchase_rows:
            name = (r['t_name'] if isinstance(r, dict) else r[0]) or ''
            if name.startswith('cover:'):
                owned_cover.append(name.split(':', 1)[1])
            else:
                owned_resume.append(name)
        return {
            'plan_type': plan_type,
            'pro': pro,
            'ai_credits': ai_credits,
            'downloads': downloads,
            'owned': {'resume': owned_resume, 'cover': owned_cover},
        }
    except Exception as exc:
        print(f"Pricing overview warning: {exc}")
        return None
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route('/pricing')
@guest_cached
def pricing():
    resume_tpls, cover_tpls, fan_previews = _pricing_catalog_data()
    saving = PLAN_CATALOG['monthly']['price'] * 12 - PLAN_CATALOG['yearly']['price']
    return render_template(
        'pricing.html',
        plans=PLAN_CATALOG,
        packs=TOPUP_PACKS,
        free=FREE_ALLOWANCE,
        saving=saving,
        resume_tpls=resume_tpls,
        cover_tpls=cover_tpls,
        fan_previews=fan_previews,
        ov=_pricing_overview(),
    )

# --- GOOGLE LOGIN ROUTES ---
@app.route('/login/google')
def login_google():
    # URL parameter se referral code pakdo aur session me save karo
    ref_code = request.args.get('ref')
    if ref_code:
        session['pending_ref_code'] = ref_code.strip()
        
    redirect_uri = url_for('google_auth', _external=True)
    return google.authorize_redirect(redirect_uri)

# ==========================================
# 🌐 GOOGLE AUTH CALLBACK ROUTE
# ==========================================
@app.route('/auth/google/callback')
def google_auth():
    try:
        token = google.authorize_access_token()
        user_info = token.get('userinfo')
        
        if not user_info:
            return "Failed to fetch user info from Google", 400
            
        if user_info.get('email_verified') is False:
            return redirect(url_for('login_page', error="Your Google email is not verified."))
        email = user_info['email']
        name = clean_display_name(user_info.get('name'), 'Google User')
        picture = user_info.get('picture', '')

        conn = get_db_connection()
        cursor = conn.cursor()

        # Check existing user
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if user and is_user_blocked(user.get('status')):
            conn.close()
            return redirect(url_for('login_page', error="Your account has been suspended. Please contact support."))

        if user:
            # 🟢 EXISTING USER LOGIN
            session.clear()
            session['user_id'] = user['id']
            session.permanent = True
            session['user_name'] = user['full_name']
            session['logged_in'] = True
            conn.close()
            return redirect(url_for('index'))
        else:
            # 🎁 NEW USER SIGNUP VIA GOOGLE
            user_ref_code = secrets.token_hex(4).upper()
            pending_ref = session.get('pending_ref_code')
            referrer_id = None

            if pending_ref:
                cursor.execute("SELECT id FROM users WHERE referral_code = %s", (pending_ref,))
                ref_user = cursor.fetchone()
                if ref_user:
                    referrer_id = ref_user['id'] if isinstance(ref_user, dict) else ref_user[0]

            random_password = secrets.token_urlsafe(16)
            hashed_password = bcrypt.generate_password_hash(random_password).decode('utf-8')

            cursor.execute(
                """INSERT INTO users (full_name, email, password_hash, profile_pic, auth_provider, plan_type, resume_limit, ai_credits, referral_code, referred_by, created_at) 
                   VALUES (%s, %s, %s, %s, 'google', 'Free', 3, 5, %s, %s, NOW())""",
                (name, email, hashed_password, picture, user_ref_code, referrer_id)
            )
            conn.commit()
            new_user_id = cursor.lastrowid

            # 📧 SEND WELCOME EMAIL
            try:
                send_welcome_email(name, email)
            except Exception as wel_err:
                print(f"Google Welcome email warning: {wel_err}")

            # 🏆 3-REFERRAL CHECK & REWARD
            if referrer_id:
                try:
                    cursor.execute("INSERT INTO referrals (referrer_id, referee_id) VALUES (%s, %s)", (referrer_id, new_user_id))
                    cursor.execute("SELECT COUNT(*) as total FROM referrals WHERE referrer_id = %s", (referrer_id,))
                    ref_res = cursor.fetchone()
                    total_referrals = ref_res['total'] if isinstance(ref_res, dict) else ref_res[0]

                    if total_referrals == 3:
                        cursor.execute("""
                            INSERT IGNORE INTO user_purchases (user_id, template_name, amount, access_type, purchase_date) 
                            VALUES (%s, 'luxury', 0, 'single', NOW())
                        """, (referrer_id,))
                    conn.commit()
                except Exception as ref_err:
                    print(f"⚠️ Google Referral Reward Error: {ref_err}")

            session.clear()
            session['user_id'] = new_user_id
            session.permanent = True
            session['user_name'] = name
            session['logged_in'] = True
            
            conn.close()
            return redirect(url_for('user_dashboard'))

    except Exception as e:
        print(f"OAuth Error: {e}")
        return f"Login Failed: {e}", 500    
        
# ==========================================
# 🐙 GITHUB LOGIN CONFIGURATION
# ==========================================

# 1. Register GitHub
oauth.register(
    name='github',
    client_id=os.getenv('GITHUB_CLIENT_ID'),
    client_secret=os.getenv('GITHUB_CLIENT_SECRET'),
    access_token_url='https://github.com/login/oauth/access_token',
    access_token_params=None,
    authorize_url='https://github.com/login/oauth/authorize',
    authorize_params=None,
    api_base_url='https://api.github.com/',
    client_kwargs={'scope': 'user:email'},
)

# 2. Login Route
@app.route('/login/github')
def login_github():
    ref_code = request.args.get('ref')
    if ref_code:
        session['pending_ref_code'] = ref_code.strip()
    redirect_uri = url_for('callback_github', _external=True)
    return oauth.github.authorize_redirect(redirect_uri)

# 3. Callback Route
# ==========================================
# 🐙 GITHUB AUTH CALLBACK ROUTE
# ==========================================
@app.route('/callback/github')
def callback_github():
    try:
        token = oauth.github.authorize_access_token()
        resp = oauth.github.get('user', token=token)
        user_info = resp.json()
        
        email = user_info.get('email')
        if not email:
            resp_emails = oauth.github.get('user/emails', token=token)
            for e in resp_emails.json():
                if e.get('primary') and e.get('verified'):
                    email = e['email']
                    break
        
        if not email:
            return redirect(url_for('login_page', error="GitHub Account Email is Private or Not Verified"))

        name = clean_display_name(user_info.get('name') or user_info.get('login'), 'GitHub User')
        picture = user_info.get('avatar_url', '')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM users WHERE email = %s", (email,))
        existing_user = cursor.fetchone()

        if existing_user and is_user_blocked(existing_user.get('status')):
            conn.close()
            return redirect(url_for('login_page', error="Your account has been suspended. Please contact support."))

        if existing_user:
            # 🟢 EXISTING USER LOGIN
            session.clear()
            session['user_id'] = existing_user['id']
            session.permanent = True
            session['user_name'] = existing_user['full_name']
            session['user_email'] = existing_user['email']
            session['logged_in'] = True
            conn.close()
            return redirect(url_for('index'))
        else:
            # 🎁 NEW USER SIGNUP VIA GITHUB
            user_ref_code = secrets.token_hex(4).upper()
            pending_ref = session.get('pending_ref_code')
            referrer_id = None

            if pending_ref:
                cursor.execute("SELECT id FROM users WHERE referral_code = %s", (pending_ref,))
                ref_user = cursor.fetchone()
                if ref_user:
                    referrer_id = ref_user['id'] if isinstance(ref_user, dict) else ref_user[0]

            cursor.execute("""
                INSERT INTO users (full_name, email, password_hash, profile_pic, auth_provider, plan_type, resume_limit, ai_credits, referral_code, referred_by, created_at)
                VALUES (%s, %s, '', %s, 'github', 'Free', 3, 5, %s, %s, NOW())
            """, (name, email, picture, user_ref_code, referrer_id))
            conn.commit()
            
            user_id = cursor.lastrowid
            
            # 📧 SEND WELCOME EMAIL
            try:
                send_welcome_email(name, email)
            except Exception as wel_err:
                print(f"GitHub Welcome email warning: {wel_err}")

            # 🏆 3-REFERRAL CHECK & REWARD
            if referrer_id:
                try:
                    cursor.execute("INSERT INTO referrals (referrer_id, referee_id) VALUES (%s, %s)", (referrer_id, user_id))
                    cursor.execute("SELECT COUNT(*) as total FROM referrals WHERE referrer_id = %s", (referrer_id,))
                    ref_res = cursor.fetchone()
                    total_referrals = ref_res['total'] if isinstance(ref_res, dict) else ref_res[0]

                    if total_referrals == 3:
                        cursor.execute("""
                            INSERT IGNORE INTO user_purchases (user_id, template_name, amount, access_type, purchase_date) 
                            VALUES (%s, 'luxury', 0, 'single', NOW())
                        """, (referrer_id,))
                    conn.commit()
                except Exception as ref_err:
                    print(f"⚠️ GitHub Referral Reward Error: {ref_err}")

            session.clear()
            session['user_id'] = user_id
            session.permanent = True
            session['user_name'] = name
            session['user_email'] = email
            session['logged_in'] = True
            
            conn.close()
            return redirect(url_for('user_dashboard'))

    except Exception as e:
        print(f"GitHub Error: {e}")
        return redirect(url_for('login_page', error="GitHub Login Failed"))
        
# ==========================================
# AUTHENTICATION ROUTES (LOGIC VERIFIED)
# ==========================================

@app.route('/login')
@guest_cached
def login_page():
    if 'user_id' in session:
        return redirect(url_for('index'))
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login_page'))

# ==========================================
# 📧 OTP SENDER HELPER FOR SIGNUP (Using Brevo API - Render Safe)
# ==========================================
def send_signup_otp_email(user_email, otp):

    BREVO_API_KEY = os.getenv("BREVO_API_KEY") 
    
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px; text-align: center;">
        <h2 style="color: #4F46E5;">Email Verification</h2>
        <p>Welcome to ATS Resume Pro! Your email verification code is:</p>
        <h1 style="background-color: #f3f4f6; padding: 15px; display: inline-block; letter-spacing: 8px; border-radius: 8px; color: #111827;">{otp}</h1>
        <p>Please enter this code on the signup page to complete your registration.</p>
    </div>
    """
    
    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email}],
        "subject": "Verify Your Email - ATS Resume Pro",
        "htmlContent": html_content
    }
    
    try:
        # API ko request bhejo (Ye render par block nahi hoga)
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        # Agar status code 200, 201 ya 202 hai matlab email chala gaya
        if response.status_code in [200, 201, 202]:
            return True
        else:
            print(f"🔥 Brevo API Error (Signup): {response.text}")
            return False
            
    except Exception as e:
        print(f"🔥 Network Error (Signup): {e}")
        return False

import re
import random
import dns.resolver

# 🚫 Common Disposable Email Domains Blocklist
DISPOSABLE_DOMAINS = {
    'tempmail.com', '10minutemail.com', 'guerrillamail.com', 'mailinator.com',
    'trashmail.com', 'yopmail.com', 'sharklasers.com', 'dispostable.com',
    'getnada.com', 'crazymailing.com', 'fakemailgenerator.com', 'dropmail.me'
}

# ==========================================
# 🟢 ROUTE 1: SEND OTP (Strict Validations Added)
# ==========================================
@app.route('/api/user/send-signup-otp', methods=['POST'])
@rate_limit(3, 600)
def send_signup_otp():
    data = request.json or {}
    full_name = str(data.get('full_name', '')).strip()
    email = str(data.get('email', '')).strip().lower()
    
    # 🔒 Security.py se validation check
    is_name_valid, name_err = validate_full_name(full_name)
    if not is_name_valid:
        return jsonify({'success': False, 'message': name_err}), 400

    is_email_valid, email_err = validate_real_email(email)
    if not is_email_valid:
        return jsonify({'success': False, 'message': email_err}), 400

    # 1. Basic Empty Check
    if not email:
        return jsonify({'success': False, 'message': 'Email address is required.'}), 400

    # 2. Full Name Validation (No emojis, numbers, or special characters)
    if full_name:
        if len(full_name) < 2:
            return jsonify({'success': False, 'message': 'Name must be at least 2 characters long.'}), 400
        if not re.match(r'^[a-zA-Z\s]{2,50}$', full_name):
            return jsonify({'success': False, 'message': 'Name cannot contain emojis, numbers, or special characters.'}), 400

    # 3. Email Regex Format Validation
    email_regex = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    if not re.match(email_regex, email):
        return jsonify({'success': False, 'message': 'Invalid email format. Please check your email.'}), 400

    # 4. Disposable/Temp Email Provider Block
    domain = email.split('@')[1]
    if domain in DISPOSABLE_DOMAINS:
        return jsonify({'success': False, 'message': 'Temporary/Disposable emails are not allowed.'}), 400

    # 5. Live DNS MX Record Validation (Domain exists & can receive emails)
    try:
        mx_records = dns.resolver.resolve(domain, 'MX')
        if not mx_records:
            return jsonify({'success': False, 'message': f'Domain "@{domain}" cannot receive emails.'}), 400
    except (dns.resolver.NoAnswer, dns.resolver.NXDOMAIN, dns.resolver.LifetimeTimeout, Exception):
        return jsonify({'success': False, 'message': f'Invalid email domain "@{domain}". Mail server not found.'}), 400

    # 6. Database Check (Duplicate Email Check)
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
        if cursor.fetchone():
            return jsonify({'success': False, 'message': 'Email is already registered. Please login.'}), 409
    except Exception as e:
        print(f"DB Error: {e}")
        return jsonify({'success': False, 'message': 'Database connection error.'}), 500
    finally:
        if conn:
            conn.close()

    # 7. Anti-bombing: one OTP e-mail per address per minute
    if not otp_guard.cooldown_ok('signup', email):
        return jsonify({'success': False, 'message': 'Please wait a minute before requesting another OTP.'}), 429

    # 7b. Generate 6-digit Secure OTP
    otp = generate_secure_otp()

    # 8. Save Data to Session
    # The cookie only keeps an HMAC of the OTP (never the OTP itself), so it cannot be read from the cookie.
    session.pop('signup_otp', None)
    session['signup_otp_hash'] = otp_guard.digest(app.config['SECRET_KEY'], email, otp)
    session['signup_otp_expires_at'] = time.time() + 600
    session['signup_email'] = email
    otp_guard.start('signup', email, ttl=600)
    if full_name:
        session['signup_name'] = full_name

    # 9. Send OTP Email
    if send_signup_otp_email(email, otp):
        return jsonify({'success': True, 'message': 'OTP sent! Please check your email inbox.'})
    else:
        return jsonify({'success': False, 'message': 'Failed to send OTP. Please check your email address and try again.'}), 500

# ==========================================
# 🟢 ROUTE: VERIFY OTP & CREATE ACCOUNT (Clean & Single Insert)
# ==========================================
@app.route('/api/user/signup', methods=['POST'])
@rate_limit(10, 600)
def signup():
    try:
        data = request.get_json(silent=True) or {}
        full_name = str(data.get('full_name') or '').strip()
        email = str(data.get('email') or '').strip().lower()
        password = data.get('password')
        user_otp = str(data.get('otp') or '').strip()
        ref_code = data.get('ref_code') or session.get('pending_ref_code')

        if not all([full_name, email, password, user_otp]):
            return jsonify({'success': False, 'message': 'All fields and OTP are required'}), 400

        is_name_valid, name_err = validate_full_name(full_name)
        if not is_name_valid:
            return jsonify({'success': False, 'message': name_err}), 400

        valid_pw, pw_err = validate_password(str(password))
        if not valid_pw:
            return jsonify({'success': False, 'message': pw_err}), 400

        # 1. 🛡️ VERIFY OTP
        otp_ok = (
            session.get('signup_email') == email
            and time.time() <= session.get('signup_otp_expires_at', 0)
            and otp_guard.is_active('signup', email)
            and otp_guard.same(session.get('signup_otp_hash'),
                               otp_guard.digest(app.config['SECRET_KEY'], email, user_otp))
        )
        if not otp_ok:
            otp_guard.register_failure('signup', email)
            return jsonify({'success': False, 'message': 'Invalid or Expired OTP!'}), 400

        # 2. Database Connection
        conn = get_db_connection()
        cursor = conn.cursor()

        cursor.execute("SELECT id FROM users WHERE LOWER(email) = %s", (email,))
        if cursor.fetchone():
            conn.close()
            return jsonify({'success': False, 'message': 'Email is already registered. Please login.'}), 409

        hashed_password = bcrypt.generate_password_hash(password).decode('utf-8')
        user_referral_code = secrets.token_hex(4).upper()

        # 3. Referrer Verification
        referrer_id = None
        if ref_code:
            cursor.execute("SELECT id FROM users WHERE referral_code = %s", (str(ref_code).strip(),))
            ref_user = cursor.fetchone()
            if ref_user:
                referrer_id = ref_user['id'] if isinstance(ref_user, dict) else ref_user[0]

        # 4. SINGLE USER INSERT
        cursor.execute(
            """INSERT INTO users (full_name, email, password_hash, plan_type, resume_limit, ai_credits, referral_code, referred_by, created_at) 
               VALUES (%s, %s, %s, 'Free', 3, 5, %s, %s, NOW())""",
            (full_name, email, hashed_password, user_referral_code, referrer_id)
        )
        conn.commit()
        user_id = cursor.lastrowid

        # 5. 📧 SEND WELCOME EMAIL
        try:
            send_welcome_email(full_name, email)
        except Exception as wel_err:
            print(f"Welcome email trigger warning: {wel_err}")

        # 6. 🏆 REFERRAL TRACKING & 3-FRIEND REWARD CHECK
        if referrer_id:
            try:
                cursor.execute("INSERT INTO referrals (referrer_id, referee_id) VALUES (%s, %s)", (referrer_id, user_id))
                cursor.execute("SELECT COUNT(*) as total FROM referrals WHERE referrer_id = %s", (referrer_id,))
                ref_res = cursor.fetchone()
                total_referrals = ref_res['total'] if isinstance(ref_res, dict) else ref_res[0]

                if total_referrals == 3:
                    cursor.execute("""
                        INSERT IGNORE INTO user_purchases (user_id, template_name, amount, access_type, purchase_date) 
                        VALUES (%s, 'luxury', 0, 'single', NOW())
                    """, (referrer_id,))
                conn.commit()
            except Exception as ref_err:
                print(f"⚠️ Referral reward error: {ref_err}")

        cursor.close()
        conn.close()

        # Cleanup & Auto-login
        session.pop('signup_otp', None)
        session.pop('signup_otp_hash', None)
        otp_guard.finish('signup', email)
        session.pop('signup_email', None)
        session.pop('signup_otp_expires_at', None)
        session.pop('pending_ref_code', None)

        session.clear()
        session['user_id'] = user_id
        session.permanent = True
        session['user_name'] = full_name
        session['logged_in'] = True

        return jsonify({
            'success': True,
            'message': 'Account created successfully',
            'redirect_url': url_for('index')
        })

    except Exception as e:
        print("SIGNUP ERROR:", e)
        return jsonify({'success': False, 'message': 'Server error'}), 500

@app.route('/api/user/login', methods=['POST'])
@rate_limit(10, 600)
def login():
    try:
        data = request.json or {}
        email = str(data.get('email', '')).strip().lower()
        password = str(data.get('password', '')).strip()

        if not email or not password:
            return jsonify({
                'success': False,
                'message': 'Email and password required'
            }), 400

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)

        try:
            cursor.execute(
                "SELECT id, full_name, email, password_hash, plan_type, status FROM users WHERE LOWER(email) = %s",
                (email,)
            )
            user = cursor.fetchone()

            # USER NOT FOUND
            if not user:
                return jsonify({
                    'success': False,
                    'error_type': 'not_found',
                    'message': 'Account not found. Please sign up.'
                }), 404

            # ACCOUNT BANNED CHECK
            if is_user_blocked(user.get('status')):
                return jsonify({
                    'success': False,
                    'message': 'Your account has been suspended. Please contact support.'
                }), 403

            # PASSWORD CHECK
            pw_hash = user.get('password_hash') or ''
            if pw_hash.startswith('$2') and bcrypt.check_password_hash(pw_hash, password):
                session.clear()
                session['user_id'] = user['id']
                session.permanent = True
                session['user_name'] = user['full_name']
                session['email'] = user['email']
                session['plan_type'] = user.get('plan_type', 'Free')

                # 🟢 UPDATE LAST ACTIVE & CALENDAR HISTORY IN SAME TRANSACTION
                cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (user['id'],))
                cursor.execute("""
                    INSERT IGNORE INTO user_login_history (user_id, activity_date) 
                    VALUES (%s, DATE(DATE_ADD(NOW(), INTERVAL 330 MINUTE)))
                """, (user['id'],))
                conn.commit()

                return jsonify({
                    'success': True,
                    'redirect_url': url_for('index'),
                    'user': {
                        'name': user['full_name'],
                        'email': user['email']
                    }
                })
            else:
                return jsonify({
                    'success': False,
                    'message': 'Incorrect password'
                }), 401

        finally:
            cursor.close()
            conn.close()

    except Exception as e:
        print("LOGIN ERROR:", e)
        return jsonify({
            'success': False,
            'message': 'Server error'
        }), 500

# ==========================================
# 🏢 COMPANY PAGES ROUTES
# ==========================================
@app.route('/about')
@guest_cached
def about():
    # File location: templates/company/about.html
    return render_template('company/about.html')

@app.route('/careers')
def careers():
    # File location: templates/company/careers.html
    return render_template('company/careers.html')

# Refund Policy Route
@app.route('/refund-policy')
@guest_cached
def refund_policy():
    return render_template('support/refund_policy.html')

@app.route('/press')
def press():
    # File location: templates/company/press.html
    return render_template('company/press.html')


# ==========================================
# 🤝 SUPPORT PAGES ROUTES
# ==========================================
@app.route('/help-center')
@guest_cached
def help_center():
    # File location: templates/support/help_center.html
    return render_template('support/help_center.html')


@app.route('/privacy-policy')
@guest_cached
def privacy_policy():
    # File location: templates/support/privacy_policy.html
    return render_template('support/privacy_policy.html')

@app.route('/terms-of-service')
@guest_cached
def terms_of_service():
    # File location: templates/support/terms_of_service.html
    return render_template('support/terms_of_service.html')

# Terms alias (permanent 301 redirect to canonical /terms-of-service)
@app.route('/terms')
def terms():
    return redirect(url_for('terms_of_service'), code=301)


@app.route('/resume_templates/<path:filename>')
def serve_resume_template(filename):
    if not filename.endswith('.json'):
        return "Template not found", 404
    return send_from_directory('templates/resume_templates', filename)


@app.route('/template/<template_name>')
def get_template(template_name):
    tid = (template_name or '').strip().lower()
    spec = get_spec(tid)
    if tid not in RESUME_TEMPLATES and spec.get('id') != tid:
        return "Template not found", 404
    if request.args.get('format') == 'json':
        return jsonify(spec)
    return redirect(url_for('builder', template=spec.get('id', tid)))
    
    
# ==========================================
# 📝 BLOG MANAGEMENT (slugs, SEO fields, drafts)
# ==========================================
# New columns (slug, meta_title, meta_description, category, status, updated_at) come from
# migrations/2026_10_blog_seo.sql. Until that SQL is run the blog keeps working the old way
# (/blog/post-<id>), so deploying the code first is safe.

def blog_columns():
    def load():
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SHOW COLUMNS FROM blog_posts")
            return {(r['Field'] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
        except Exception as e:
            print(f"blog_columns: {type(e).__name__}")
            return set()
        finally:
            conn.close()
    return blog_cache.get('cols', load)


def blog_seo_ready():
    return {'slug', 'status'} <= blog_columns()


def blog_redirects_ready():
    def load():
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SHOW TABLES LIKE 'blog_redirects'")
            return bool(cur.fetchall())
        except Exception:
            return False
        finally:
            conn.close()
    return blog_cache.get('redirects_table', load)


def blog_url(post):
    """Public path of a post: /blog/<slug>, or the old /blog/post-<id> while it has no slug yet."""
    slug = post.get('slug') if hasattr(post, 'get') else None
    return f"/blog/{slug}" if slug else f"/blog/post-{post['id']}"

app.jinja_env.globals['blog_url'] = blog_url
app.jinja_env.globals['blog_seo_ready'] = blog_seo_ready


def unique_blog_slug(cursor, base, exclude_id=None):
    slug, n = base, 2
    while True:
        if exclude_id is None:
            cursor.execute("SELECT id FROM blog_posts WHERE slug = %s", (slug,))
        else:
            cursor.execute("SELECT id FROM blog_posts WHERE slug = %s AND id <> %s", (slug, exclude_id))
        if not cursor.fetchone():
            return slug
        slug = f"{base[:110]}-{n}"
        n += 1


def ensure_blog_slugs():
    """Give every old post a slug made from its title (runs at most every 2 minutes, only when needed)."""
    if not blog_seo_ready():
        return
    def run():
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, title FROM blog_posts WHERE slug IS NULL OR slug = ''")
            rows = cur.fetchall()
            for r in rows:
                slug = unique_blog_slug(cur, blog_seo.slugify(r['title']), exclude_id=r['id'])
                cur.execute("UPDATE blog_posts SET slug = %s WHERE id = %s", (slug, r['id']))
            if rows:
                conn.commit()
                page_cache.clear()
                print(f"✅ blog slugs created for {len(rows)} post(s)")
        finally:
            conn.close()
        return True
    try:
        blog_cache.get('slugs_ok', run, ttl=120)
    except Exception as e:
        print(f"ensure_blog_slugs: {type(e).__name__}: {e}")


_BOT_WORDS = ('bot', 'crawl', 'spider', 'slurp', 'lighthouse', 'headless', 'preview', 'facebookexternalhit', 'whatsapp',
              'curl', 'wget', 'python', 'httpx', 'requests', 'werkzeug', 'scrapy', 'monitor', 'uptime', 'pingdom')

def _looks_like_bot():
    ua = (request.headers.get('User-Agent') or '').lower()
    return (not ua) or any(w in ua for w in _BOT_WORDS)


# 1. Public blog list
@app.route('/blog')
@guest_cached
def blog():
    ensure_blog_slugs()
    where = " WHERE status = 'published'" if blog_seo_ready() else ""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM blog_posts" + where + " ORDER BY created_at DESC")
        posts = cursor.fetchall()
    finally:
        conn.close()
    return render_template('company/blog.html', posts=posts)


# 2. One article: /blog/<slug>   (the old /blog/post-12 addresses redirect here with a 301)
@app.route('/blog/<slug>')
def blog_post(slug):
    ensure_blog_slugs()
    ready = blog_seo_ready()
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        post = None
        legacy = blog_seo.LEGACY_SLUG.fullmatch(slug)
        if legacy:
            cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (int(legacy.group(1)),))
            post = cursor.fetchone()
            if post and ready and post.get('slug'):
                return redirect(f"/blog/{post['slug']}", code=301)
        elif ready:
            cursor.execute("SELECT * FROM blog_posts WHERE slug = %s", (slug,))
            post = cursor.fetchone()
            if not post and blog_redirects_ready():
                cursor.execute("SELECT post_id FROM blog_redirects WHERE old_slug = %s", (slug,))
                moved = cursor.fetchone()
                if moved:
                    cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (moved['post_id'],))
                    target = cursor.fetchone()
                    if target and target.get('slug'):
                        return redirect(f"/blog/{target['slug']}", code=301)
        is_admin = bool(session.get('admin_id'))
        is_draft = bool(post) and ready and str(post.get('status') or 'published') != 'published'
        if not post or (is_draft and not is_admin):
            return render_template('404.html'), 404

        # count a view once per visitor session, never for bots / admin previews / drafts
        viewed = session.get('viewed_posts', [])
        if not is_draft and not is_admin and not _looks_like_bot() and post['id'] not in viewed:
            cursor.execute("UPDATE blog_posts SET views = views + 1 WHERE id = %s", (post['id'],))
            conn.commit()
            post['views'] = (post.get('views') or 0) + 1
            session['viewed_posts'] = (viewed + [post['id']])[-30:]

        cursor.execute("SELECT * FROM blog_posts WHERE id <> %s" + (" AND status = 'published'" if ready else "") + " ORDER BY created_at DESC LIMIT 12", (post['id'],))
        others = cursor.fetchall()
    finally:
        conn.close()

    cat = post.get('category')
    others.sort(key=lambda p: 0 if (cat and p.get('category') == cat) else 1)     # same category first (stable: newest first)
    related = others[:3]

    page_url = SITE_URL + blog_url(post)
    img = blog_img(post.get('image_file'), 1200)
    og_image = img if img.startswith('http') else SITE_URL + img
    desc = blog_seo.seo_description(post)
    return render_template('company/blog_post.html', post=post, related=related, is_draft=is_draft,
                           page_url=page_url, og_image=og_image, seo_desc=desc,
                           seo_title_text=blog_seo.seo_title(post), reading_minutes=blog_seo.reading_time(post.get('content')),
                           jsonld=blog_seo.build_jsonld(post, page_url, SITE_URL, og_image, desc))


# 3. Admin API: read one post (for the edit form)
@app.route('/api/admin/blog/<int:id>', methods=['GET'])
@admin_required(super_only=False)
def get_blog_for_edit(id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (id,))
        post = cursor.fetchone()
    finally:
        conn.close()
    if not post:
        return jsonify({'success': False, 'message': 'Post not found'}), 404
    out = {k: (v.isoformat() if hasattr(v, 'isoformat') else v) for k, v in post.items()}
    out['seo_ready'] = blog_seo_ready()
    return jsonify({'success': True, 'post': out})


def _blog_payload():
    """Read + validate the blog form (JSON or multipart). Returns (fields, error_message)."""
    d = (request.get_json(silent=True) or {}) if request.is_json else request.form
    g = lambda k, n: str(d.get(k) or '').strip()[:n]
    f = {'title': g('title', 200), 'summary': g('summary', 500), 'content': str(d.get('content') or '').strip(),
         'image_url': g('image_url', 500), 'slug': g('slug', 120).lower(), 'meta_title': g('meta_title', 120),
         'meta_description': g('meta_description', 320), 'category': g('category', 60),
         'status': g('status', 12).lower() or 'published'}
    if not f['title'] or not f['content']:
        return None, 'Title and content are required!'
    if len(f['content']) > 500_000:
        return None, 'Content is too long (max 500 KB).'
    if f['status'] not in ('published', 'draft'):
        return None, 'Status must be published or draft.'
    if f['slug'] and not blog_seo.valid_slug(f['slug']):
        return None, 'Slug may contain only a-z, 0-9 and single hyphens (and cannot look like post-12).'
    if f['image_url'] and not re.match(r'^(https?://|/)', f['image_url']) and not re.fullmatch(r'[\w .-]+\.(jpg|jpeg|png|webp|gif|svg)', f['image_url'], re.I):
        return None, 'Cover image must be a full http(s) URL.'
    return f, None


# 4. Admin API: add a post
@app.route('/api/admin/blog/add', methods=['POST'])
@admin_required(super_only=False)
def add_blog():
    fields, err = _blog_payload()
    if err:
        return jsonify({'success': False, 'message': err}), 400
    ready = blog_seo_ready()
    conn = get_db_connection()
    try:
        cursor = get_safe_cursor(conn)
        now = datetime.now()
        cols = ['title', 'summary', 'content', 'image_file', 'author', 'views', 'created_at']
        vals = [fields['title'], fields['summary'], fields['content'], fields['image_url'] or 'default.jpg',
                session.get('admin_name', 'ATS Pro Admin'), 0, now]
        slug = None
        if ready:
            slug = unique_blog_slug(cursor, fields['slug'] or blog_seo.slugify(fields['title']))
            cols += ['slug', 'meta_title', 'meta_description', 'category', 'status', 'updated_at']
            vals += [slug, fields['meta_title'] or None, fields['meta_description'] or None, fields['category'] or None, fields['status'], now]
        cursor.execute(f"INSERT INTO blog_posts ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", vals)
        new_id = cursor.lastrowid
        conn.commit()
        msg = 'Saved as draft.' if (ready and fields['status'] == 'draft') else 'Blog published successfully!'
        return jsonify({'success': True, 'message': msg, 'id': new_id, 'url': f"/blog/{slug}" if slug else f"/blog/post-{new_id}"})
    except Exception as e:
        conn.rollback()
        print(f"❌ Blog add error: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'message': 'Could not save the post. Check the server log.'}), 500
    finally:
        conn.close()


# 5. Admin API: edit a post
@app.route('/api/admin/blog/update/<int:id>', methods=['POST'])
@admin_required(super_only=False)
def update_blog(id):
    fields, err = _blog_payload()
    if err:
        return jsonify({'success': False, 'message': err}), 400
    ready = blog_seo_ready()
    conn = get_db_connection()
    try:
        cursor = get_safe_cursor(conn)
        cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (id,))
        old = cursor.fetchone()
        if not old:
            return jsonify({'success': False, 'message': 'Post not found'}), 404
        sets = ['title = %s', 'summary = %s', 'content = %s']
        vals = [fields['title'], fields['summary'], fields['content']]
        if fields['image_url']:
            sets.append('image_file = %s'); vals.append(fields['image_url'])
        slug = old.get('slug')
        if ready:
            wanted = fields['slug'] or old.get('slug') or blog_seo.slugify(fields['title'])
            if wanted != old.get('slug'):
                slug = unique_blog_slug(cursor, wanted, exclude_id=id)
                if old.get('slug') and slug != old['slug'] and blog_redirects_ready():
                    cursor.execute("INSERT IGNORE INTO blog_redirects (old_slug, post_id) VALUES (%s, %s)", (old['slug'], id))
            sets += ['slug = %s', 'meta_title = %s', 'meta_description = %s', 'category = %s', 'status = %s', 'updated_at = %s']
            vals += [slug, fields['meta_title'] or None, fields['meta_description'] or None, fields['category'] or None, fields['status'], datetime.now()]
        vals.append(id)
        cursor.execute(f"UPDATE blog_posts SET {', '.join(sets)} WHERE id = %s", vals)
        conn.commit()
        return jsonify({'success': True, 'message': 'Post updated.', 'id': id, 'url': f"/blog/{slug}" if slug else f"/blog/post-{id}"})
    except Exception as e:
        conn.rollback()
        print(f"❌ Blog update error: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'message': 'Could not update the post. Check the server log.'}), 500
    finally:
        conn.close()


# 6. Admin API: delete a post
@app.route('/api/admin/delete-blog/<int:id>', methods=['DELETE'])
@admin_required(super_only=False)
def delete_blog(id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("DELETE FROM blog_posts WHERE id = %s", (id,))
        if blog_redirects_ready():
            cursor.execute("DELETE FROM blog_redirects WHERE post_id = %s", (id,))
        conn.commit()
    finally:
        conn.close()
    return jsonify({'success': True})


# Friendly 404 page for everything (JSON for /api/ calls)
@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/'):
        return jsonify({'success': False, 'message': 'Not found'}), 404
    return render_template('404.html'), 404

# ========== API ROUTES =========

# ==========================================
# 🟢 AI ROUTE: Summary Generator (Short 4-5 Lines)
# ==========================================
@app.route('/api/ai/summary', methods=['POST'])
def generate_ai_summary():
    """Generate professional summary or interview questions using AI"""
    
    # 1. Login Check
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    data = request.get_json(silent=True) or {}
    full_name = str(data.get('full_name') or '')
    custom_prompt = str(data.get('custom_prompt') or '')
    is_interview_req = (
        str(data.get('source') or '').strip().lower() == 'interview_prep'
        or full_name.strip().lower() in ('interview questions', 'interview answer')
        or 'interview question' in custom_prompt.lower()
    )
    if is_interview_req and not _user_has_subscription(session['user_id']):
        return jsonify({
            'success': False,
            'error': 'SUBSCRIPTION_REQUIRED',
            'message': 'AI Interview Prep is available exclusively for paid plan subscribers. Upgrade to unlock!',
            'url': '/pricing#plans',
            'label': 'View Plans',
        }), 403

    # 2. Credits Check & Deduct (-1)
    has_credits, remaining_credits = check_and_deduct_credits(session['user_id'])
    
    if not has_credits:
        return jsonify({
            'success': False, 
            'error': 'NO_CREDITS', 
            'message': 'No credits left! Please upgrade.'
        }), 403

    try:
        job_title = data.get('job_title', '')
        technical_skills = data.get('technical_skills', '')
        experience_count = data.get('experience_count', 0)
        
        # If custom prompt is provided, use it
        if custom_prompt:
            prompt = custom_prompt
        else:
            # 🟢 UPDATED PROMPT FOR STRICT 4-5 LINES
            prompt = f"""Generate a compelling professional resume summary for {full_name} who is a {job_title}. 
            
            Technical Skills: {technical_skills}. 
            Experience: {experience_count} positions. 
            
            Requirements:
            - Create a short professional summary of strictly 4 to 5 lines maximum.
            - Highlight key technical skills.
            - Show experience level briefly.
            - Make it ATS-friendly with relevant keywords.
            - Sound professional and achievement-oriented.
            - Tailor specifically for a {job_title} role.
            - Do not exceed 5 lines under any circumstances.
            
            Return only the summary text without any additional explanations or intro."""

        # Call AI
        summary = call_gemini_ai(prompt, 4096)
        
        # 3. Return Summary AND New Credit Balance
        return jsonify({
            'success': True,
            'summary': summary,
            'credits_left': remaining_credits 
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ==========================================
# 🟢 AI ROUTE: Description Generator (Strictly 2 Lines)
# ==========================================
@app.route('/api/ai/description', methods=['POST'])
def generate_ai_description():
    """Generate description for education/experience/projects"""
    
    # 1. Login Check
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    # 2. Credits Check & Deduct (-1)
    has_credits, remaining_credits = check_and_deduct_credits(session['user_id'])
    
    if not has_credits:
        return jsonify({
            'success': False, 
            'error': 'NO_CREDITS', 
            'message': 'No credits left! Please upgrade.'
        }), 403

    try:
        data = request.json
        section_type = data.get('section_type')
        content = data.get('content', {})
        
        # 🟢 UPDATED PROMPTS FOR STRICTLY 2 LINES ONLY
        if section_type == 'education':
            prompt = f"""Generate a professional description for education entry.
            Degree: {content.get('degree')}
            Field: {content.get('field')}
            School: {content.get('school')}
            Requirements:
            - Strictly limit the entire response to exactly 2 lines/sentences.
            - Keep it short, clean, and highly impactful.
            Return only the description text without numbers, bullets, or extra words."""

        elif section_type == 'experience':
            prompt = f"""Generate a professional work experience description.
            Position: {content.get('position')}
            Company: {content.get('company')}
            Requirements:
            - Strictly limit the entire response to exactly 2 lines/sentences.
            - Highlight core responsibilities and skills in those 2 lines.
            Return only the description text without numbers, bullets, or extra words."""

        elif section_type == 'project':
            prompt = f"""Generate a professional project description.
            Project: {content.get('name')}
            Requirements:
            - Strictly limit the entire response to exactly 2 lines/sentences.
            - Explain the goal and technology stack used briefly in those 2 lines.
            Return only the description text without numbers, bullets, or extra words."""

        else:
            return jsonify({'error': 'Invalid section type'}), 400
        
        # Call AI
        description = call_gemini_ai(prompt, 4096)
        
        return jsonify({
            'success': True,
            'description': description,
            'credits_left': remaining_credits
        })
        
    except Exception as e:
        return jsonify({'error': str(e)}), 500

@app.route('/api/ai/suggestions', methods=['POST'])
@rate_limit(15, 600, key_func=user_or_ip_key)
def get_ai_suggestions():
    if not session.get('user_id'):
        return jsonify({'success': False, 'error': 'LOGIN_REQUIRED',
                        'message': 'Please login to use AI suggestions.'}), 401
    try:
        data = request.get_json(silent=True) or {}
        step = data.get('step')
        resume_data = data.get('resume_data')
        
        prompt = f"""Suggest improvements for the {step} section of this resume.
        Resume Data: {json.dumps(resume_data)}
        Return valid JSON array."""

        # --- CHANGED: Increased token limit to 4096 ---
        suggestions_result = call_gemini_ai(prompt, 4096)
        
        try:
            suggestions_result = suggestions_result.strip()
            if suggestions_result.startswith('```json'):
                suggestions_result = suggestions_result[7:]
            if suggestions_result.endswith('```'):
                suggestions_result = suggestions_result[:-3]
            
            suggestions = json.loads(suggestions_result)
            return jsonify({'suggestions': suggestions})
        except:
            return jsonify({'suggestions': get_fallback_suggestions(step)})
            
    except Exception as e:
        return jsonify({'error': str(e)}), 500

def get_fallback_suggestions(step):
    fallback_suggestions = {
        'personal': ["Ensure your contact information is professional", "Use a custom email"],
        'education': ["List education in reverse chronological order"],
        'experience': ["Use action verbs", "Quantify achievements"],
        'skills': ["Categorize skills into Technical and Soft"],
        'projects': ["Include GitHub links if available"]
    }
    return fallback_suggestions.get(step, ["Review this section for completeness"])

# (Keep export routes unchanged)
# ==========================================
# 💾 RESUME SAVE & LOAD APIs
# ==========================================
# app.py

@app.route('/api/save-resume', methods=['POST'])
def save_resume():
    if 'user_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    resume_data = data.get('data') or {}
    design_tpl = (resume_data.get('design') or {}).get('template') if isinstance(resume_data, dict) else None
    template_name = normalize_template_name(data.get('template_name') or design_tpl, default='default')
    resume_id = data.get('resume_id') or data.get('id')
    
    # 👇 NEW: Check if this is an auto-save (e.g. before download)
    is_auto_save = data.get('is_auto_save', False)

    personal = resume_data.get('personal', {}) if isinstance(resume_data, dict) else {}
    full_name = (personal.get('name') or personal.get('fullName') or personal.get('firstName') or '').strip()
    role_title = (personal.get('title') or personal.get('jobTitle') or '').strip()
    title = (f"{full_name} {role_title}".strip() or "Untitled Resume")[:150]

    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        if resume_id:
            # Update Existing (No Count Increase)
            cursor.execute("""
                UPDATE saved_resumes 
                SET resume_data = %s, template_name = %s, title = %s, updated_at = NOW()
                WHERE id = %s AND user_id = %s
            """, (json.dumps(resume_data), template_name, title, resume_id, session['user_id']))
        else:
            # Insert New
            cursor.execute("""
                INSERT INTO saved_resumes (user_id, template_name, title, resume_data) 
                VALUES (%s, %s, %s, %s)
            """, (session['user_id'], template_name, title, json.dumps(resume_data)))
            resume_id = cursor.lastrowid
            
            # 👇 FIX: Log 'created' ONLY if it's a Manual Save (Not Auto-Save)
            # This prevents double counting when user downloads a new resume
            if not is_auto_save:
                cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details) VALUES (%s, 'created', %s)", 
                               (session['user_id'], template_name))

        conn.commit()
        return jsonify({'success': True, 'id': int(resume_id), 'resume_id': int(resume_id), 'title': title, 'message': 'Resume saved successfully!'})
        
    except Exception as e:
        print(f"Save Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()

# Load Single Resume (For Builder)
@app.route('/api/get-resume/<int:resume_id>')
def get_resume(resume_id):
    # Security: User sirf apna ya Admin kisi ka bhi dekh sake
    if 'user_id' not in session and 'admin_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db_connection()
    cursor = conn.cursor()
    
    # Check ownership if not admin
    if 'admin_id' in session:
        cursor.execute("SELECT * FROM saved_resumes WHERE id = %s", (resume_id,))
    else:
        cursor.execute("SELECT * FROM saved_resumes WHERE id = %s AND user_id = %s", (resume_id, session['user_id']))
    
    resume = cursor.fetchone()
    conn.close()
    
    if resume:
        # JSON string ko wapas Object banao
        if isinstance(resume['resume_data'], str):
            resume['resume_data'] = json.loads(resume['resume_data'])
        return jsonify({'success': True, 'resume': resume, 'data': resume['resume_data']})
    else:
        return jsonify({'success': False, 'message': 'Resume not found'}), 404

# ==========================================
# 📄 PDF EXPORT ROUTE (ReportLab PDF Engine)
# ==========================================
@app.route('/api/export/pdf', methods=['POST'])
def export_pdf():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        cursor.execute("SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()

        db_plan = str(user['plan_type']).strip().capitalize() if user else 'Free'
        current_limit = int(user['resume_limit']) if user else 3
        current_plan = db_plan
        if payments_sandbox_enabled():
            current_plan, _, current_limit = apply_demo_user_overlay(session['user_id'], db_plan, 0, current_limit)

        if str(current_plan).lower() == 'free' and current_limit <= 0:
            return jsonify({'success': False, 'error': 'LIMIT_REACHED', 'message': 'Free limit over'}), 403

        data = request.get_json(silent=True) or {}
        # 🟢 Clean accurate template name (never fall back to 'modern' for default design)
        template_name = normalize_template_name(data.get('template_name'), default='default')
        ensure_default_template_row(cursor, conn)

        # 🔒 Premium templates need an unlocked plan/purchase (same rule as /api/check-template-access)
        has_access, _is_premium, _reason, _display = check_user_template_access(conn, template_name)
        if not has_access:
            return jsonify({'success': False, 'error': 'PREMIUM_REQUIRED',
                            'message': 'This template is premium. Please upgrade or unlock it to download.'}), 403

        resume_data = data.get('resume_data')
        full_html = data.get('full_html', '')
        candidate_name = data.get('candidate_name', 'Resume')

        if not resume_data and not full_html:
            return jsonify({'success': False, 'message': 'Resume data missing'}), 400

        # Fast Vector Text PDF (ReportLab Engine)
        pdf_bytes = render_resume_pdf(
            template_name=template_name,
            resume_data=resume_data,
            full_html=full_html,
            candidate_name=candidate_name,
        )

        if not pdf_bytes:
            return jsonify({'success': False, 'message': 'PDF generation failed on server.'}), 500

        # Limit deduction
        if payments_sandbox_enabled() and consume_demo_download(session['user_id'], db_plan):
            pass
        elif current_plan == 'Free':
            cursor.execute("UPDATE users SET resume_limit = %s WHERE id = %s", (current_limit - 1, session['user_id']))

        # 🟢 SIRF WOHI TEMPLATE INCREMENT HOGA JO CHUNA GAYA HAI
        cursor.execute("""
            UPDATE templates 
            SET downloads = COALESCE(downloads, 0) + 1 
            WHERE LOWER(name) = %s
        """, (template_name,))

        # 🟢 RESUME ACTIVITY ME BHI WOHI ACTUAL TEMPLATE NAME JAYEGA
        cursor.execute("""
            INSERT INTO resume_activity (user_id, activity_type, details, created_at) 
            VALUES (%s, 'downloaded_pdf', %s, NOW())
        """, (session['user_id'], template_name))

        cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))
        conn.commit()

        print(f"✅ Success Download Count: {template_name} for User {session['user_id']}")

        return send_file(
            io.BytesIO(pdf_bytes),
            mimetype='application/pdf',
            as_attachment=True,
            download_name=f"{candidate_name}.pdf"
        )

    except Exception as e:
        print(f"❌ PDF Export Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn: conn.close()
        
@app.route('/api/builder/export/<fmt>', methods=['POST'])
def builder_export(fmt):
    exporters = {
        'pdf': (render_pdf, 'application/pdf', 'downloaded_pdf'),
        'docx': (render_docx, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'downloaded_docx'),
        'txt': (render_txt, 'text/plain; charset=utf-8', 'downloaded_txt'),
    }
    if fmt not in exporters:
        return jsonify({'error': 'not_found', 'message': 'Unsupported export format.'}), 404
    if 'user_id' not in session:
        return jsonify({'error': 'login_required', 'message': 'Log in to download your resume.',
                        'url': '/login?tab=signup', 'label': 'Log in'}), 401

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        body = request.get_json(silent=True) or {}
        resume = clean_resume(body.get('data'))
        template_name = normalize_template_name(resume['design']['template'], default='default')
        ensure_default_template_row(cursor, conn)

        has_access, _is_prem, _reason, _disp = check_user_template_access(conn, template_name)
        if not has_access:
            return jsonify({'error': 'premium',
                            'message': f"The {template_name.title()} template is premium. Unlock it or get Pro to download.",
                            'url': '/pricing', 'label': 'See pricing'}), 403

        cursor.execute("SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
        db_plan = str(user['plan_type']).strip().capitalize() if user else 'Free'
        current_limit = int(user['resume_limit']) if user else 3
        current_plan = db_plan
        if payments_sandbox_enabled():
            current_plan, _, current_limit = apply_demo_user_overlay(session['user_id'], db_plan, 0, current_limit)
        if str(current_plan).lower() == 'free' and current_limit <= 0:
            return jsonify({'error': 'limit', 'message': 'You have used all your free downloads. Upgrade to keep downloading.',
                            'url': '/pricing', 'label': 'Get Pro'}), 402

        render_fn, mime, activity_type = exporters[fmt]
        out_bytes = render_fn(resume)
        if not out_bytes:
            return jsonify({'error': 'failed', 'message': 'Could not generate file.'}), 500

        if payments_sandbox_enabled() and consume_demo_download(session['user_id'], db_plan):
            pass
        elif current_plan == 'Free':
            cursor.execute("UPDATE users SET resume_limit = %s WHERE id = %s", (current_limit - 1, session['user_id']))
        cursor.execute("UPDATE templates SET downloads = COALESCE(downloads, 0) + 1 WHERE LOWER(name) = %s", (template_name,))
        cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details, created_at) VALUES (%s, %s, %s, NOW())",
                       (session['user_id'], activity_type, template_name))
        cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))
        conn.commit()

        if fmt == 'pdf':
            person_name = (resume['personal'].get('name') or '').strip()
            archive_title = f"{person_name} Resume" if person_name else "My Resume"
            threading.Thread(
                target=_archive_pdf_async,
                args=(session['user_id'], bytes(out_bytes), archive_title, template_name),
                daemon=True,
            ).start()

        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", resume['personal'].get('name') or '').strip("_") or "My"
        return send_file(io.BytesIO(out_bytes), mimetype=mime, as_attachment=True, download_name=f"{safe_name}_Resume.{fmt}")
    except Exception as e:
        print(f"Builder export error ({fmt}): {e}")
        return jsonify({'error': 'server_error', 'message': 'Download failed on server. Please try again.'}), 500
    finally:
        if cursor: cursor.close()
        if conn: conn.close()


@app.route('/api/ai/generate', methods=['POST'])
@rate_limit(30, 600, key_func=user_or_ip_key)
def api_ai_generate():
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'login_required', 'message': 'Log in to use AI writing.',
                        'url': '/login?tab=signup', 'label': 'Log in'}), 401
    body = request.get_json(silent=True) or {}
    is_structured = isinstance(body, dict) and str(body.get('kind', '')) in AI_TASKS
    legacy_prompt = str(body.get('prompt', '') or '').strip()[:4000] if isinstance(body, dict) else ''
    if not is_structured and not legacy_prompt:
        return jsonify({'success': False, 'error': 'bad_request', 'message': 'Invalid request.'}), 400

    uid = session['user_id']
    ok, credits_left = check_and_deduct_credits(uid)
    if not ok:
        return jsonify({'success': False, 'error': 'no_credits', 'message': 'You have used all your AI credits. Upgrade to get more.',
                        'url': '/pricing', 'label': 'Get AI credits'}), 402

    def _refund_credit():
        if credits_left == 'Unlimited':
            return
        rconn = get_db_connection()
        try:
            rcur = rconn.cursor()
            rcur.execute("UPDATE users SET ai_credits = COALESCE(ai_credits, 0) + 1 WHERE id = %s", (uid,))
            rconn.commit()
        finally:
            rconn.close()

    try:
        if is_structured:
            kind = str(body['kind'])
            html = ai_service.generate(kind, body.get('context'), str(body.get('text', ''))[:6000])
            resp = {'html': html}
            if isinstance(credits_left, int):
                resp['credits_left'] = credits_left
            return jsonify(resp)
        content = call_gemini_ai(legacy_prompt)
        return jsonify({'success': True, 'content': content, 'credits_left': credits_left})
    except ai_service.AIUnavailable as exc:
        _refund_credit()
        return jsonify({'success': False, 'error': 'unavailable', 'message': str(exc)}), 503
    except ai_service.AIError as exc:
        _refund_credit()
        return jsonify({'success': False, 'error': 'ai_error', 'message': str(exc)}), 502
    except Exception as exc:
        _refund_credit()
        print(f"AI generate error: {exc}")
        return jsonify({'success': False, 'error': 'ai_error', 'message': 'AI could not write this right now. Please try again.'}), 502


@app.route('/api/export/docx', methods=['POST'])
def export_docx():
    # ... (Keep existing DOCX export logic) ...
    return jsonify({'error': 'Use previous working DOCX code here'}) # Re-paste previous logic if needed

@app.route('/api/resume/history', methods=['GET'])
def get_resume_history():
    return jsonify({'success': True, 'resumes': []})

@app.route('/api/health/ai', methods=['GET'])
def ai_health_check():
    api_ready = False
    if API_KEY and API_KEY != 'your-google-api-key-here':
        api_ready = True
    return jsonify({
        'gemini_available': api_ready,
        'model_used':'gemini-2.5-flash',
        'status': 'operational' if api_ready else 'configured_but_not_verified'
    })

# ==========================================
# COVER LETTER ROUTES (Builder, Gallery, Save/Load & Export)
# ==========================================
_cover_table_ensured = False
_cover_table_lock = threading.Lock()


def ensure_cover_letters_table(cursor, conn=None):
    """Create saved_cover_letters table on first use if it does not already exist."""
    global _cover_table_ensured
    if _cover_table_ensured:
        return
    with _cover_table_lock:
        if _cover_table_ensured:
            return
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS saved_cover_letters (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                title VARCHAR(160) NOT NULL DEFAULT 'Untitled cover letter',
                template_name VARCHAR(64) NOT NULL DEFAULT 'classic',
                data LONGTEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_cover_user_updated (user_id, updated_at)
            )
        """)
        if conn:
            conn.commit()
        _cover_table_ensured = True


def _cover_entitlements():
    """Return user Pro status and unlocked cover template IDs without crashing when DB is offline."""
    user_id = session.get('user_id')
    if not user_id:
        return {'pro': False, 'cover': []}
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute("SELECT plan_type FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        plan = str((u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free').strip() if u else 'Free'
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        is_pro = is_pro_plan(plan)
        cursor.execute("SELECT LOWER(template_name) as t_name FROM user_purchases WHERE user_id = %s", (user_id,))
        rows = list(cursor.fetchall() or [])
        if payments_sandbox_enabled():
            for name in demo_unlocked_template_names(user_id):
                rows.append({'t_name': name})
        unlocked = []
        for row in rows:
            val = (row['t_name'] if isinstance(row, dict) else row[0]) or ''
            if val.startswith('cover:'):
                unlocked.append(val.split(':', 1)[1])
            elif val in cover_all_specs():
                unlocked.append(val)
        return {'pro': is_pro, 'cover': unlocked}
    except Exception as exc:
        print(f"Cover entitlements warning: {exc}")
        return {'pro': False, 'cover': []}
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _check_cover_template_access(conn, tid):
    """Return (allowed, error_code) for a cover letter template ID."""
    spec = cover_all_specs().get(tid)
    if not spec or not spec.get('premium'):
        return True, None
    user_id = session.get('user_id')
    if not user_id:
        return False, 'login_required'
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("SELECT plan_type FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        plan = str((u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free').strip() if u else 'Free'
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        if is_pro_plan(plan):
            return True, None
        if payments_sandbox_enabled():
            unlocked = demo_unlocked_template_names(user_id)
            if f"cover:{tid}" in unlocked or tid in unlocked:
                return True, None
        cursor.execute(
            "SELECT id FROM user_purchases WHERE user_id = %s AND LOWER(template_name) IN (%s, %s) LIMIT 1",
            (user_id, f"cover:{tid}", tid),
        )
        if cursor.fetchone():
            return True, None
        return False, 'premium'
    finally:
        cursor.close()


def _resolve_template_pricing(cursor, template_name, kind=''):
    """Authoritative server-side price lookup for both resume and cover letter templates."""
    raw = normalize_template_name(template_name, default='')
    if not raw:
        return '', None, False
    if kind == 'cover' or raw.startswith('cover:'):
        base_id = raw.split(':', 1)[1] if raw.startswith('cover:') else raw
        spec = cover_all_specs().get(base_id)
        if not spec:
            return raw, None, False
        return f"cover:{base_id}", float(spec.get('price') or 0), bool(spec.get('premium'))
    cursor.execute("SELECT price, is_premium FROM templates WHERE LOWER(name) = %s LIMIT 1", (raw,))
    row = cursor.fetchone()
    if row:
        price = float(row['price'] if isinstance(row, dict) else row[0] or 0)
        is_prem = bool(row.get('is_premium') if isinstance(row, dict) else row[1])
        return raw, price, is_prem
    spec = all_specs().get(raw)
    if not spec:
        return raw, None, False
    return raw, float(spec.get('price') or 0), bool(spec.get('premium'))


@app.route('/cover-letter')
@guest_cached
def cover_letter_builder():
    lid = request.args.get('id', type=int)
    if lid and not session.get('user_id'):
        return redirect(url_for('login_page', next=request.full_path.rstrip('?')))
    tpl = normalize_template_name(request.args.get('template'), default='')
    specs_map = cover_all_specs()
    return render_template(
        'cover_letter.html',
        letter_id=lid,
        initial_template=tpl if tpl in specs_map else '',
        specs=cover_browser_specs(),
        fonts=font_list(),
        templates=cover_list_templates(),
        ent=_cover_entitlements(),
    )


@app.route('/cover-letter/templates')
@guest_cached
def cover_letter_templates():
    return render_template(
        'cover_letter_templates.html',
        templates=cover_list_templates(),
        q=request.args.get('q', '')[:60],
        ent=_cover_entitlements(),
    )


@app.route('/api/cover-letter/export/<fmt>', methods=['POST'])
@rate_limit(30, 600, key_func=user_or_ip_key)
def cover_letter_export(fmt):
    exporters = {
        'pdf': (render_cover_pdf, 'application/pdf', 'downloaded_cover_pdf'),
        'docx': (render_cover_docx, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'downloaded_cover_docx'),
        'txt': (render_cover_txt, 'text/plain; charset=utf-8', 'downloaded_cover_txt'),
    }
    if fmt not in exporters:
        return jsonify({'error': 'not_found', 'message': 'Unsupported export format.'}), 404
    if 'user_id' not in session:
        return jsonify({'error': 'login_required', 'message': 'Log in to download your cover letter.',
                        'url': '/login?tab=signup', 'label': 'Log in'}), 401

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        body = request.get_json(silent=True) or {}
        letter = clean_letter(body.get('data'))
        tid = letter['design']['template']

        allowed, err_code = _check_cover_template_access(conn, tid)
        if not allowed:
            spec = cover_all_specs()[tid]
            return jsonify({
                'error': 'premium',
                'message': f"The {spec['name']} cover letter template is premium. Unlock it for ₹{spec['price']} or get Pro to download.",
                'url': '/pricing',
                'label': 'See pricing',
            }), 403

        cursor.execute("SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s", (session['user_id'],))
        user = cursor.fetchone()
        db_plan = str(user['plan_type']).strip().capitalize() if user else 'Free'
        current_limit = int(user['resume_limit']) if user else 3
        current_plan = db_plan
        if payments_sandbox_enabled():
            current_plan, _, current_limit = apply_demo_user_overlay(session['user_id'], db_plan, 0, current_limit)
        if str(current_plan).lower() == 'free' and current_limit <= 0:
            return jsonify({'error': 'limit', 'message': 'You have used all your free downloads. Upgrade to keep downloading.',
                            'url': '/pricing', 'label': 'Get Pro'}), 402

        render_fn, mime, activity_type = exporters[fmt]
        out_bytes = render_fn(letter)
        if not out_bytes:
            return jsonify({'error': 'failed', 'message': 'Could not generate file.'}), 500

        if payments_sandbox_enabled() and consume_demo_download(session['user_id'], db_plan):
            pass
        elif current_plan == 'Free':
            cursor.execute("UPDATE users SET resume_limit = %s WHERE id = %s", (current_limit - 1, session['user_id']))
        cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details, created_at) VALUES (%s, %s, %s, NOW())",
                       (session['user_id'], activity_type, tid))
        cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))
        conn.commit()

        safe_name = re.sub(r"[^A-Za-z0-9]+", "_", letter['sender'].get('name') or '').strip("_") or "My"
        if fmt == 'pdf':
            person_name = (letter['sender'].get('name') or '').strip()
            archive_title = f"{person_name} Cover Letter" if person_name else "My Cover Letter"
            threading.Thread(
                target=_archive_pdf_async,
                args=(session['user_id'], bytes(out_bytes), archive_title, f"cover:{tid}"),
                daemon=True,
            ).start()

        return send_file(io.BytesIO(out_bytes), mimetype=mime, as_attachment=True, download_name=f"{safe_name}_Cover_Letter.{fmt}")
    except Exception as e:
        print(f"Cover letter export error ({fmt}): {e}")
        return jsonify({'error': 'server_error', 'message': 'Download failed on server. Please try again.'}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route('/api/cover-letter/save', methods=['POST'])
def cover_letter_save():
    if 'user_id' not in session:
        return jsonify({'success': False, 'error': 'login_required', 'message': 'Log in to save your cover letter.'}), 401
    body = request.get_json(silent=True) or {}
    letter = clean_letter(body.get('data'))
    title = " - ".join(x for x in (letter['job']['position'], letter['recipient']['company']) if x)[:150] or \
        (letter['sender']['name'] + " cover letter").strip()[:150] or "Untitled cover letter"
    payload = json.dumps(letter, separators=(",", ":"))
    lid = body.get('id')

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        ensure_cover_letters_table(cursor, conn)
        if lid:
            cursor.execute("SELECT id FROM saved_cover_letters WHERE id = %s AND user_id = %s", (int(lid), session['user_id']))
            if not cursor.fetchone():
                return jsonify({'success': False, 'error': 'not_found', 'message': 'Saved cover letter not found.'}), 404
            cursor.execute(
                "UPDATE saved_cover_letters SET title=%s, template_name=%s, data=%s, updated_at=NOW() WHERE id=%s AND user_id=%s",
                (title, letter['design']['template'], payload, int(lid), session['user_id']),
            )
        else:
            cursor.execute(
                "INSERT INTO saved_cover_letters (user_id, title, template_name, data) VALUES (%s, %s, %s, %s)",
                (session['user_id'], title, letter['design']['template'], payload),
            )
            lid = cursor.lastrowid
            cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details) VALUES (%s, 'created_cover_letter', %s)",
                           (session['user_id'], letter['design']['template']))
        conn.commit()
        return jsonify({'success': True, 'id': int(lid), 'title': title})
    except Exception as exc:
        print(f"Cover letter save error: {exc}")
        return jsonify({'success': False, 'message': 'Could not save cover letter right now.'}), 500
    finally:
        cursor.close()
        conn.close()


@app.route('/api/cover-letter/load/<int:lid>')
def cover_letter_load(lid):
    if 'user_id' not in session:
        return jsonify({'error': 'login_required', 'message': 'Log in to open your cover letter.'}), 401
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        ensure_cover_letters_table(cursor, conn)
        cursor.execute("SELECT data FROM saved_cover_letters WHERE id = %s AND user_id = %s", (lid, session['user_id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'not_found'}), 404
        raw = row['data'] if isinstance(row, dict) else row[0]
        return jsonify({'id': lid, 'data': json.loads(raw)})
    finally:
        cursor.close()
        conn.close()


# ==========================================
# 🟢 AI ROUTE: Cover Letter (With Credit System)
# ==========================================
@app.route('/api/ai/write-cover-letter', methods=['POST'])
def write_cover_letter_ai():
    # 1. Login Check
    if 'user_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    # 2. Credits Check & Deduct (-1)
    has_credits, remaining_credits = check_and_deduct_credits(session['user_id'])
    
    if not has_credits:
        # Agar credits 0 hain to error bhejo
        return jsonify({
            'success': False, 
            'error': 'NO_CREDITS', 
            'message': 'No credits left! Please upgrade.'
        }), 403

    try:
        data = request.json
        job_role = data.get('job_role')
        company = data.get('company')
        
        # AI Prompt
        prompt = f"""Write a professional cover letter for a {job_role} position at {company}.
        Keep it professional, engaging, and under 200 words. 
        Do not include headers like 'Subject:', just the body."""
        
        # Call Gemini AI
        content = call_gemini_ai(prompt)
        
        # 3. Return Content + Remaining Credits
        return jsonify({
            'success': True,
            'content': content,
            'credits_left': remaining_credits  # Frontend ko batao kitne bache
        })
        
    except Exception as e:
        return jsonify({'success': False, 'error': str(e)}), 500
   
   
# ==========================================
# 👑 ADMIN AUTHENTICATION ROUTES
# ==========================================

# 1. Login Page
@app.route('/furqan/login')
def admin_login_page():
    # Agar Admin pehle se logged in hai (admin_id check karo)
    if 'admin_id' in session:
        return redirect(url_for('admin_dashboard'))
    return render_template('admin_login.html')

# ==========================================
# 🖼️ GALLERY / STORAGE MANAGEMENT APIs
# ==========================================

def _scan_referenced_html_image_stems():
    """Collect image filenames/stems statically referenced in Jinja templates (e.g. home.html, logos)."""
    refs = {'favicon', 'logo', 'default'}
    tpl_dir = os.path.join(app.root_path, 'templates')
    img_re = re.compile(r'images/(?:template-previews/|cover-previews/|blog/)?([A-Za-z0-9._-]+?\.(?:png|jpe?g|webp|svg|gif))', re.I)
    for root, _dirs, files in os.walk(tpl_dir):
        for fname in files:
            if not fname.endswith('.html'):
                continue
            try:
                with open(os.path.join(root, fname), 'r', encoding='utf-8', errors='ignore') as f:
                    txt = f.read()
                for m in img_re.findall(txt):
                    low = m.lower()
                    refs.add(low)
                    refs.add(low.rsplit('.', 1)[0])
            except Exception:
                continue
    return refs


@app.route('/api/admin/gallery-scan')
@admin_required(super_only=False)
def scan_gallery():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    blog_folder = os.path.join(app.root_path, 'static/images/blog')
    tpl_folder = os.path.join(app.root_path, 'static/images/template-previews')
    root_img_folder = os.path.join(app.root_path, 'static/images')
    os.makedirs(blog_folder, exist_ok=True)
    os.makedirs(tpl_folder, exist_ok=True)

    # 1. Fetch active DB image references from BOTH blog_posts and templates tables
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    used_blog = set()
    used_tpl = set()
    try:
        try:
            cursor.execute("SELECT image_file, content FROM blog_posts")
            for row in (cursor.fetchall() or []):
                img = str((row.get('image_file') if isinstance(row, dict) else row[0]) or '').strip()
                if img and not img.startswith(('http://', 'https://')):
                    low = os.path.basename(img).lower()
                    used_blog.add(low)
                    used_blog.add(low.rsplit('.', 1)[0])
                body = str((row.get('content') if isinstance(row, dict) else row[1]) or '')
                for m in re.findall(r'/static/images/blog/([A-Za-z0-9._-]+)', body, re.I):
                    low = m.lower()
                    used_blog.add(low)
                    used_blog.add(low.rsplit('.', 1)[0])
        except Exception as blog_err:
            print(f"Gallery scan blog warning: {blog_err}")

        try:
            cursor.execute("SELECT image_file FROM templates")
            for row in (cursor.fetchall() or []):
                img = str((row.get('image_file') if isinstance(row, dict) else row[0]) or '').strip()
                if not img or img.startswith(('http://', 'https://')):
                    continue
                low = os.path.basename(img).lower()
                used_tpl.add(low)
                used_tpl.add(low.rsplit('.', 1)[0])
        except Exception as tpl_err:
            print(f"Gallery scan templates warning: {tpl_err}")
    finally:
        cursor.close()
        conn.close()

    html_refs = _scan_referenced_html_image_stems()
    gallery_data = []
    img_exts = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg')

    def _add_entry(folder_key, full_path, rel_static, is_used, extra_size_bytes=0):
        fname = os.path.basename(full_path)
        size_kb = round((os.path.getsize(full_path) + extra_size_bytes) / 1024, 2)
        gallery_data.append({
            'name': fname,
            'folder': folder_key,
            'url': url_for('static', filename=rel_static),
            'status': 'used' if is_used else 'garbage',
            'size': size_kb,
        })

    # 2. Scan static/images/blog
    for fname in sorted(os.listdir(blog_folder)):
        fpath = os.path.join(blog_folder, fname)
        if fname.startswith('.') or not os.path.isfile(fpath):
            continue
        low = fname.lower()
        stem = low.rsplit('.', 1)[0]
        _add_entry('blog', fpath, f'images/blog/{fname}', (low in used_blog or stem in used_blog))

    # 3. Scan static/images/template-previews (DB-backed template previews replaced by Cloudinary show as garbage!)
    thumb_dir = os.path.join(tpl_folder, 'thumb')
    for fname in sorted(os.listdir(tpl_folder)):
        fpath = os.path.join(tpl_folder, fname)
        if fname.startswith('.') or not os.path.isfile(fpath) or not fname.lower().endswith(img_exts):
            continue
        low = fname.lower()
        stem = low.rsplit('.', 1)[0]
        is_used = (low in used_tpl or stem in used_tpl)
        thumb_bytes = 0
        thumb_path = os.path.join(thumb_dir, f"{stem}.webp")
        if os.path.isfile(thumb_path):
            thumb_bytes = os.path.getsize(thumb_path)
        _add_entry('template-previews', fpath, f'images/template-previews/{fname}', is_used, extra_size_bytes=thumb_bytes)

    # 4. Scan top-level static/images files (excluding core logo/favicon unless unused)
    for fname in sorted(os.listdir(root_img_folder)):
        fpath = os.path.join(root_img_folder, fname)
        if fname.startswith('.') or not os.path.isfile(fpath) or not fname.lower().endswith(img_exts):
            continue
        low = fname.lower()
        stem = low.rsplit('.', 1)[0]
        is_used = (low in html_refs or stem in html_refs)
        _add_entry('images', fpath, f'images/{fname}', is_used)

    # Garbage (unused) first so admin spots them immediately
    gallery_data.sort(key=lambda item: (0 if item['status'] == 'garbage' else 1, item['folder'], item['name'].lower()))
    return jsonify(gallery_data)

@app.route('/api/admin/delete-image', methods=['POST'])
@admin_required(super_only=True)
def delete_image():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    filename = data.get('filename')
    folder_key = str(data.get('folder') or 'blog').strip().lower()
    folder_map = {
        'blog': os.path.join(app.root_path, 'static/images/blog'),
        'template-previews': os.path.join(app.root_path, 'static/images/template-previews'),
        'images': os.path.join(app.root_path, 'static/images'),
    }
    target_dir = folder_map.get(folder_key)
    if not target_dir:
        return jsonify({'error': 'Invalid folder'}), 400
    if not filename: 
        return jsonify({'error': 'Filename missing'}), 400
    
    filename = secure_filename(filename)
    if folder_key == 'images' and filename.lower() in ('favicon.png', 'logo.svg'):
        return jsonify({'error': 'Core brand assets cannot be deleted.'}), 400

    file_path = os.path.join(target_dir, filename)
    
    try:
        if os.path.isfile(file_path):
            os.remove(file_path)
            if folder_key == 'template-previews':
                stem = filename.rsplit('.', 1)[0]
                thumb_path = os.path.join(target_dir, 'thumb', f"{stem}.webp")
                if os.path.isfile(thumb_path):
                    os.remove(thumb_path)
            return jsonify({'success': True, 'message': 'Image deleted permanently'})
        else:
            return jsonify({'error': 'File not found'}), 404
    except Exception as e:
        return jsonify({'error': str(e)}), 500

# ==========================================
# 🔐 ADMIN LOGIN API (Final Perfect Version)
# ==========================================

@app.route('/api/admin/login', methods=['POST'])
@rate_limit(limit=10, window_seconds=300)
def admin_login():
    try:
        data = request.get_json(silent=True) or {}
        email = str(data.get('email') or '').strip()
        password = str(data.get('password') or '').strip()

        if not email or not password:
            return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM admins WHERE email = %s", (email,))
            admin = cursor.fetchone()

            ok, needs_upgrade = (False, False)
            if admin:
                ok, needs_upgrade = verify_admin_password(admin.get('password'), password)

            # Same message for "no such admin" and "wrong password" (no user enumeration)
            if not admin or not ok:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

            # Status is checked only AFTER the password is correct
            if str(admin.get('status') or '').strip().lower() == 'suspended':
                return jsonify({'success': False, 'message': '🚫 Account Suspended. Contact Super Admin.'}), 403

            # Silent upgrade: plain-text -> bcrypt
            if needs_upgrade:
                try:
                    cursor.execute("UPDATE admins SET password = %s WHERE id = %s",
                                   (hash_admin_password(password), admin['id']))
                    conn.commit()
                except Exception as upg_err:
                    conn.rollback()
                    print(f"⚠️ Admin password upgrade skipped (is admins.password VARCHAR(255)?): {upg_err}")
        finally:
            conn.close()

        session.clear()
        session['admin_id'] = admin['id']
        session['admin_name'] = admin['full_name']
        session['admin_role'] = admin.get('role', 'Admin')
        session['admin_verified_at'] = time.time()
        return jsonify({'success': True, 'redirect': url_for('admin_dashboard')})

    except Exception as e:
        print(f"🔥 Admin login error: {type(e).__name__}")
        return jsonify({'success': False, 'message': 'Server error. Please try again.'}), 500

# ==========================================
# 👑 ADMIN DASHBOARD ROUTE (Updated with Transactions)
# ==========================================
@app.route('/furqan')
def admin_dashboard():
    if 'admin_id' not in session:
        return redirect(url_for('admin_login_page'))
    
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    ensure_default_template_row(cursor, conn)
    
    # 1. Fetch Stats
    cursor.execute("SELECT COUNT(*) as count FROM users")
    total_users = int(cursor.fetchone()['count'] or 0)
    
    # 🟢 FIX: Ab ye seedha 'saved_resumes' table se count karega (Sahi ginti)
    cursor.execute("SELECT COUNT(*) as count FROM saved_resumes")
    total_resumes = int(cursor.fetchone()['count'] or 0)
    
    cursor.execute("SELECT COUNT(*) as count FROM resume_activity WHERE activity_type = 'ai_usage'")
    ai_usage_count = int(cursor.fetchone()['count'] or 0)
    
    cursor.execute("SELECT COUNT(*) as count FROM users WHERE DATE(created_at) = CURDATE()")
    today_signups = int(cursor.fetchone()['count'] or 0)

    cursor.execute(f"""
        SELECT COUNT(*) as count FROM resume_activity
        WHERE activity_type IN ('downloaded_pdf', 'downloaded_docx')
          AND {_CLEAN_ACTIVITY_FILTER}
          AND DATE(created_at) = CURDATE()
    """)
    today_downloads = int(cursor.fetchone()['count'] or 0)

    # 2. Fetch ALL Users
    cursor.execute("SELECT * FROM users ORDER BY created_at DESC")
    raw_users = cursor.fetchall()

    if raw_users and not isinstance(raw_users[0], dict):
     col_names = [desc[0] for desc in cursor.description]
     all_users = [dict(zip(col_names, row)) for row in raw_users]
    else:
     all_users = raw_users
    
    # 3. Fetch ALL Templates
    cursor.execute("SELECT * FROM templates ORDER BY downloads DESC, created_at DESC")
    all_templates = cursor.fetchall()
    
    # 4. Fetch TOP 3 Templates for Analytics (Most Used)
    cursor.execute("SELECT * FROM templates ORDER BY downloads DESC LIMIT 3")
    top_templates = cursor.fetchall()

    # Calculate Real Total Downloads & Percentages
    cursor.execute("SELECT COALESCE(SUM(downloads), 0) as total FROM templates")
    res = cursor.fetchone()
    total_downloads = int(res['total']) if res and res['total'] else 0
    denom = total_downloads if total_downloads > 0 else 1

    # Har template mein 'percent' field add karo
    for t in top_templates:
        dl = int(t.get('downloads') or 0)
        t['downloads'] = dl
        t['percent'] = round((dl / denom) * 100) if total_downloads > 0 else 0

    cursor.execute("SELECT * FROM blog_posts ORDER BY created_at DESC")
    all_blogs = cursor.fetchall()
    
    # 5. FETCH ALL ADMINS
    cursor.execute("SELECT * FROM admins")
    all_admins = cursor.fetchall()
    
    cursor.execute("SELECT * FROM support_tickets ORDER BY created_at DESC LIMIT 10")
    support_tickets = cursor.fetchall()
    
   # 6. 🟢 NEW: FETCH ALL TRANSACTIONS (Payments) - CRASH PROOF
    try:
        # Assuming your time column is named 'created_at' 
        cursor.execute("""
            SELECT t.transaction_id, 
                   t.transaction_id as razorpay_order_id, 
                   t.amount, 
                   t.status, 
                   t.created_at as timestamp, 
                   u.full_name, 
                   u.email
            FROM transactions t
            JOIN users u ON t.user_id = u.id
            ORDER BY t.created_at DESC
            LIMIT 100
        """)
        all_transactions = cursor.fetchall()
    except Exception as e:
        # Agar column name galat hua, toh page crash nahi hoga!
        print(f"⚠️ Transaction fetch warning: {e}")
        all_transactions = []
    
    # 7. 🟢 NEW: REVENUE & PREMIUM TEMPLATES STATS (FIXED: Counting actual purchases)
    try:
        # 7A: Total Revenue (Sirf Success wale payments ka sum)
        cursor.execute("SELECT SUM(amount) as total FROM transactions WHERE status = 'Success'")
        rev_data = cursor.fetchone()
        total_revenue = rev_data['total'] if rev_data and rev_data['total'] else 0

        # 7B: Top Selling Premium Templates (Asli Sales user_purchases se)
        cursor.execute("""
            SELECT template_name as display_name, COUNT(id) as sold_count 
            FROM user_purchases 
            GROUP BY template_name 
            ORDER BY sold_count DESC 
            LIMIT 3
        """)
        top_premium = cursor.fetchall()
        
        # HTML template ko 'downloads' variable chahiye hota hai, isliye map kar diya
        for t in top_premium:
            t['downloads'] = t['sold_count']

        # 7C: Total Premium Templates Sold (Asli Count user_purchases se)
        cursor.execute("SELECT COUNT(id) as total FROM user_purchases")
        prem_data = cursor.fetchone()
        total_premium_sales = prem_data['total'] if prem_data and prem_data['total'] else 0

    except Exception as e:
        print(f"⚠️ Revenue fetch warning: {e}")
        total_revenue, total_premium_sales, top_premium = 0, 0, []
        
    conn.close()

    # Return Template
    return render_template('admin.html', 
                           admin_name=session.get('admin_name', 'Admin'),
                           total_users=total_users,
                           total_resumes=total_resumes, 
                           total_downloads=total_downloads,
                           today_downloads=today_downloads,
                           ai_usage_count=ai_usage_count,
                           today_signups=today_signups,
                           active_templates=len(all_templates),
                           all_users=all_users,
                           all_templates=all_templates, 
                           total_templates_count=len(all_templates),
                           top_templates=top_templates,
                           all_blogs=all_blogs,
                           all_admins=all_admins,
                           support_tickets=support_tickets,
                           all_transactions=all_transactions,
                           total_revenue=total_revenue,
                           total_premium_sales=total_premium_sales,
                           top_premium=top_premium)# <-- 🟢 Pass variable to HTML
                            
    

@app.route('/api/admin/add-user', methods=['POST'])
@admin_required(super_only=True)
def admin_add_user():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json or {}
    valid_pw, pw_err = validate_password(str(data.get('password', '')))
    if not valid_pw:
        return jsonify({'success': False, 'message': pw_err}), 400
    hashed_pw = bcrypt.generate_password_hash(data['password']).decode('utf-8')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute(
            "INSERT INTO users (full_name, email, password_hash, plan_type) VALUES (%s, %s, %s, 'Free')",
            (data['name'], data['email'], hashed_pw)
        )
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()


# ==========================================
# ⚙️ SYSTEM SETTINGS APIs
# ==========================================

# 1. Get All Settings
@app.route('/api/admin/settings', methods=['GET'])
@admin_required(super_only=True)
def get_settings():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM system_settings")
    settings = {row['setting_key']: row['setting_value'] for row in cursor.fetchall()}
    conn.close()
    
    return jsonify(settings)

# 2. Update Settings
@app.route('/api/admin/update-settings', methods=['POST'])
@admin_required(super_only=True)
def update_settings():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS system_settings (
                setting_key VARCHAR(100) PRIMARY KEY,
                setting_value TEXT
            )
        """)
        for key, value in data.items():
            cursor.execute("""
                INSERT INTO system_settings (setting_key, setting_value) 
                VALUES (%s, %s) 
                ON DUPLICATE KEY UPDATE setting_value = %s
            """, (key, str(value), str(value)))
            
        conn.commit()
        if 'maintenance_mode' in data:
            is_maint = str(data['maintenance_mode']).strip().lower() in ('true', '1', 'yes', 'on')
            _set_maintenance_cache(is_maint)
            page_cache.clear()
        else:
            is_maint = _is_maintenance_mode()
        return jsonify({
            'success': True,
            'message': 'Settings saved successfully!',
            'maintenance_mode': is_maint,
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()
        
# 3. Delete User API
@app.route('/api/admin/delete-user/<int:user_id>', methods=['DELETE'])
@admin_required(super_only=True)
def admin_delete_user(user_id):
    # 🟢 EXACT MATCH: Aapka admin session 'admin_id' use karta hai
    if not session.get('admin_id'):
        return jsonify({'success': False, 'message': 'Unauthorized - Admin login required'}), 403

    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        # 1. Child tables clean karo (Foreign key error rokne ke liye)
        tables_to_clean = [
            ("user_purchases", "user_id"),
            ("reviews", "user_id"),
            ("resumes", "user_id"),
            ("activity_logs", "user_id"),
            ("ai_cover_letters", "user_id"),
            ("user_downloads", "user_id")
        ]

        for table, col in tables_to_clean:
            try:
                cursor.execute(f"DELETE FROM {table} WHERE {col} = %s", (user_id,))
            except Exception:
                pass

        # 2. Main users table se delete karo
        cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
        conn.commit()

        return jsonify({'success': True, 'message': 'User deleted successfully'})

    except Exception as e:
        if conn:
            conn.rollback()
        print(f"Delete Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

# 4. Reset Password API (Admin Power)
@app.route('/api/admin/reset-password', methods=['POST'])
@admin_required(super_only=True)
def admin_reset_password():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    new_hash = bcrypt.generate_password_hash(data['new_password']).decode('utf-8')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, data['user_id']))
    conn.commit()
    conn.close()
    return jsonify({'success': True})

# ==========================================
# 🟢 ADMIN ACTIONS: Edit & Suspend
# ==========================================

# 1. Edit User Details
@app.route('/api/admin/edit-user', methods=['POST'])
@admin_required(super_only=False)
def admin_edit_user():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            UPDATE users 
            SET full_name = %s, email = %s, plan_type = %s 
            WHERE id = %s
        """, (data['name'], data['email'], data['plan'], data['user_id']))
        
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)})
    finally:
        conn.close()

# app.py mein ye route replace karo

# 1. Toggle User Status (URL CHANGED)
@app.route('/api/admin/toggle-user-status/<int:user_id>', methods=['POST']) 
@admin_required(super_only=False)
def admin_toggle_status(user_id):
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    
    if user:
        new_status = 'Suspended' if user['status'] == 'Active' else 'Active'
        cursor.execute("UPDATE users SET status = %s WHERE id = %s", (new_status, user_id))
        conn.commit()
        conn.close()
        return jsonify({'success': True, 'new_status': new_status})
    
    conn.close()
    return jsonify({'success': False, 'message': 'User ID not found'})

# 👇 UPDATED admin_analytics FUNCTION (Shows ALL Templates including 0 downloads)
@app.route('/api/admin/analytics')
@admin_required(super_only=False)
def admin_analytics():
    if 'admin_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    ensure_default_template_row(cursor, conn)

    # 1. User Growth
    cursor.execute("""
        SELECT DATE_FORMAT(created_at, '%d %b') as date_label, COUNT(*) as count 
        FROM users 
        WHERE created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
        GROUP BY DATE(created_at), date_label 
        ORDER BY DATE(created_at) ASC
    """)
    growth_data = cursor.fetchall()
    
    # 2. Downloads Trend (exclude legacy duplicate 'Resume PDF' / '? ...' rows)
    cursor.execute(f"""
        SELECT DATE_FORMAT(created_at, '%d %b') as date_label, COUNT(*) as count 
        FROM resume_activity 
        WHERE activity_type IN ('downloaded_pdf', 'downloaded_docx') 
        AND {_CLEAN_ACTIVITY_FILTER}
        AND created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
        GROUP BY DATE(created_at), date_label 
        ORDER BY DATE(created_at) ASC
    """)
    download_data = cursor.fetchall()

    # 3. Template Usage (Direct DB Template Count)
    cursor.execute("SELECT display_name, COALESCE(downloads, 0) as downloads FROM templates ORDER BY downloads DESC")
    templates_data = cursor.fetchall()
    conn.close()

    labels = [t['display_name'] for t in templates_data if (t['downloads'] or 0) > 0]
    counts = [int(t['downloads']) for t in templates_data if (t['downloads'] or 0) > 0]
    total_downloads = sum(int(t['downloads'] or 0) for t in templates_data)

    # Agar kisi template ka download abhi 0 ho toh default list handle karo
    if not labels:
        labels = [t['display_name'] for t in templates_data]
        counts = [0 for _ in templates_data]

    return jsonify({
        'total_downloads': total_downloads,
        'user_growth': {
            'labels': [row['date_label'] for row in growth_data],
            'data': [int(row['count']) for row in growth_data]
        },
        'downloads_trend': {
            'labels': [row['date_label'] for row in download_data],
            'data': [int(row['count']) for row in download_data]
        },
        'template_usage': {
            'labels': labels,
            'data': counts
        }
    })    
 

# 1. Get All Templates (Public - For Website & Admin)
# ==========================================
# 🎨 TEMPLATE MANAGEMENT APIS (Updated Logic)
# ==========================================

# 1. Get All Templates (With User Access Info)
@app.route('/api/templates', methods=['GET'])
def get_templates():
    templates, user_plan = _load_enriched_templates(session.get('user_id'))
    return jsonify({
        'templates': templates,
        'user_plan': user_plan
    })

# ==========================================
# 🛒 RAZORPAY FOR SINGLE TEMPLATES
# ==========================================

# 🟢 UPDATED: Dynamic 3x Pricing Logic
@app.route('/api/create-template-order', methods=['POST'])
@rate_limit(10, 60)
def create_template_order():
    if 'user_id' not in session:
        return jsonify({'error': 'Please login first'}), 401
    if not payments_sandbox_enabled() and not razorpay_client:
        return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503
        
    try:
        data = request.get_json(silent=True) or {}
        kind = str(data.get('kind', '') or '').strip().lower()
        plan_type = str(data.get('plan_type', '')).strip().lower() # 'single' or 'lifetime'
        if plan_type not in ('single', 'lifetime'):
            return jsonify({'success': False, 'message': 'Invalid template or purchase type.'}), 400
    
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            # 1. Server-side authoritative price lookup (resume or cover letter template)
            stored_name, base_price, is_premium = _resolve_template_pricing(cursor, data.get('template_name'), kind=kind)
            if not stored_name or base_price is None:
                return jsonify({'success': False, 'message': 'Template not found'}), 404
            if not is_premium:
                return jsonify({'success': False, 'message': 'This template is already free.'}), 400
            if base_price <= 0:
                return jsonify({'success': False, 'message': 'Invalid template price configured.'}), 400
            
            final_price = base_price if plan_type == 'single' else (base_price * 3)
            amount_paise = int(round(final_price * 100)) # Razorpay needs paise

            if payments_sandbox_enabled():
                return jsonify({
                    'success': True,
                    'demo': True,
                    'order_id': f"demo_tpl_{session['user_id']}_{secrets.token_hex(4)}",
                    'amount': amount_paise,
                    'currency': 'INR',
                    'plan_type': plan_type,
                    'template_name': stored_name,
                    'kind': kind,
                })
            
            receipt_id = f"tpl_{session['user_id']}_{secrets.token_hex(4)}"
            
            order_data = {
                "amount": amount_paise,
                "currency": "INR",
                "receipt": receipt_id,
                "notes": {
                    "template": stored_name, 
                    "user": str(session['user_id']),
                    "access_type": plan_type
                }
            }
            
            # 3. Create order via Razorpay client
            order = razorpay_client.order.create(data=order_data)
            
            return jsonify({
                'success': True, 
                'order_id': order['id'], 
                'amount': order['amount'], 
                'currency': order.get('currency', 'INR'),
                'key_id': RAZORPAY_KEY_ID,
                'plan_type': plan_type
            })
        finally:
            cursor.close()
            conn.close()
    except Exception as e:
        print(f"Order Error: {e}")
        return jsonify({'success': False, 'message': 'Unable to create template order.'}), 500


# 🟢 UPDATE PAYMENT SUCCESS ROUTE TO SAVE ACCESS TYPE
@app.route('/api/verify-payment', methods=['POST'])
def verify_payment():
    # Legacy endpoint intentionally disabled. It previously trusted client data
    # and could unlock a template without a verified Razorpay payment.
    return jsonify({'success': False, 'message': 'Legacy payment endpoint disabled.'}), 410


@app.route('/api/verify-template-payment', methods=['POST'])
@rate_limit(10, 60, key_func=user_or_ip_key)
def verify_template_payment():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        order_id = str(data.get('razorpay_order_id') or '').strip()
        payment_id = str(data.get('razorpay_payment_id') or '').strip()

        if payments_sandbox_enabled() and (data.get('demo') or order_id.startswith('demo_tpl_')):
            plan_type = str(data.get('plan_type') or 'single').strip().lower()
            if plan_type not in ('single', 'lifetime'):
                return jsonify({'success': False, 'message': 'Invalid demo template order.'}), 400
            kind = str(data.get('kind', '') or '').strip().lower()
            raw_tpl = normalize_template_name(data.get('template_name'), default='')
            if not raw_tpl:
                return jsonify({'success': False, 'message': 'Missing demo template name.'}), 400
            stored_name = f"cover:{raw_tpl}" if (kind == 'cover' and not raw_tpl.startswith('cover:')) else raw_tpl
            base_price = float(data.get('amount') or 0) / 100.0 if data.get('amount') else 0.0
            if base_price <= 0:
                try:
                    conn = get_db_connection()
                    cursor = get_safe_cursor(conn)
                    resolved_name, resolved_price, _ = _resolve_template_pricing(cursor, raw_tpl, kind=kind)
                    if resolved_name:
                        stored_name = resolved_name
                    if resolved_price:
                        base_price = resolved_price
                except Exception:
                    pass
                finally:
                    if cursor:
                        cursor.close()
                        cursor = None
                    if conn:
                        conn.close()
                        conn = None
            final_price = base_price if plan_type == 'single' else (base_price * 3)
            demo_tx = record_demo_template(
                session['user_id'],
                stored_name,
                plan_type,
                final_price,
                payment_id or f"demo_pay_{secrets.token_hex(4)}",
            )
            dispatch_demo_receipt_email(get_db_connection, get_safe_cursor, session['user_id'], demo_tx)
            return jsonify({
                'success': True,
                'demo': True,
                'saved_to_db': False,
                'saved_to_admin': False,
                'receipt_no': demo_tx['receipt_no'],
                'receipt_url': url_for('dashboard_receipt', tx_id=demo_tx['id']),
                'redirect_url': '/dashboard/billing',
                'message': f'Demo Template Unlocked ({plan_type}) & Receipt Ready! (Not saved to Admin/DB)',
            })

        if not razorpay_client or not RAZORPAY_KEY_SECRET:
            return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503

        signature = str(data.get('razorpay_signature') or '').strip()

        if not verify_payment_signature_strict(RAZORPAY_KEY_SECRET, order_id, payment_id, signature):
            return jsonify({'success': False, 'message': 'Payment verification failed!'}), 400

        user_id = session['user_id']
        order = razorpay_client.order.fetch(order_id)
        payment = razorpay_client.payment.fetch(payment_id)
        notes = order.get('notes') or {}
        template_name = normalize_template_name(notes.get('template'), default='')
        plan_type = str(notes.get('access_type', '')).strip().lower()

        if str(notes.get('user')) != str(user_id):
            return jsonify({'success': False, 'message': 'Payment order does not belong to this account.'}), 403
        if plan_type not in ('single', 'lifetime') or not template_name:
            return jsonify({'success': False, 'message': 'Invalid purchase order.'}), 400

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        stored_name, base_price, _is_prem = _resolve_template_pricing(cursor, template_name)
        if not stored_name or base_price is None:
            return jsonify({'success': False, 'message': 'Template not found.'}), 404

        final_price = base_price if plan_type == 'single' else base_price * 3
        expected_paise = int(round(final_price * 100))

        if str(order.get('currency') or '').upper() != 'INR' or int(order.get('amount', 0)) != expected_paise:
            return jsonify({'success': False, 'message': 'Payment amount mismatch.'}), 400

        ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_paise, require_captured=False)
        if not ok_entity:
            return jsonify({'success': False, 'message': err_msg}), 400

        newly_done = fulfill_template_payment(conn, cursor, user_id, stored_name, plan_type, final_price, payment_id)
        if newly_done:
            _invalidate_user_ent_cache(user_id)
            templates_cache.clear()
        return jsonify({
            'success': True,
            'message': f'Template Unlocked for {plan_type}!' if newly_done else 'Payment already processed.'
        })
    except Exception as e:
        if conn:
            conn.rollback()
        print(f"Template Verification Error: {e}")
        return jsonify({'success': False, 'message': 'Payment verification failed.'}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()
    
# ==========================================
# 2. Add New Template (Advanced - Files & DB)
# ==========================================
@app.route('/api/admin/add-template', methods=['POST'])
@admin_required(super_only=False)
def add_template():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    try:
        name = (request.form.get('name') or '').strip().lower()
        display_name = (request.form.get('display_name') or '').strip()
        category = (request.form.get('category') or 'professional').strip().lower()
        description = (request.form.get('description') or '').strip()
        badge = (request.form.get('badge') or '').strip()
        is_premium = str(request.form.get('is_premium') or '').strip().lower() in ('true', '1', 'yes', 'on')
        try:
            price_val = max(0, int(float(request.form.get('price') or 0)))
        except (TypeError, ValueError):
            price_val = 0
        position = request.form.get('position')
        
        json_spec = (request.form.get('json_spec') or request.form.get('spec_json') or '').strip()

        # 🛡️ name becomes a file name -> allow only safe characters (blocks ../ tricks)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", name):
            return jsonify({'success': False,
                            'message': 'Invalid template name. Use only a-z, 0-9, - and _ (2-40 chars).'}), 400
        if json_spec and len(json_spec) > 200_000:
            return jsonify({'success': False, 'message': 'Template file too large.'}), 400
        
        # Keep Cloudinary / external HTTPS URLs untouched; only normalize local 127.0.0.1/localhost dev paths
        raw_img_url = (request.form.get('image_url') or '').strip()
        if ('127.0.0.1' in raw_img_url or 'localhost' in raw_img_url) and '/static/images/template-previews/' in raw_img_url:
            raw_img_url = raw_img_url.split('/static/images/template-previews/', 1)[1].lstrip('/')
        image_url = raw_img_url or f"{name}.png"

        # Save JSON template spec (cloned from default if not supplied)
        json_path = os.path.join(app.root_path, 'templates/resume_templates', f"{name}.json")
        if json_spec:
            try:
                spec_obj = json.loads(json_spec)
            except ValueError:
                return jsonify({'success': False, 'message': 'Invalid JSON spec syntax.'}), 400
            if not isinstance(spec_obj, dict):
                return jsonify({'success': False, 'message': 'JSON spec must be a JSON object.'}), 400
        elif os.path.exists(json_path):
            with open(json_path, "r", encoding="utf-8") as f:
                spec_obj = json.load(f)
        else:
            spec_obj = dict(get_spec('default'))

        spec_obj['id'] = name
        spec_obj['name'] = display_name or spec_obj.get('name') or name.title()
        spec_obj['label'] = display_name or spec_obj.get('label') or name.title()
        if description:
            spec_obj['description'] = description
        spec_obj['premium'] = bool(is_premium)
        spec_obj['price'] = int(price_val)
        if raw_img_url.startswith(('http://', 'https://')):
            spec_obj['preview'] = raw_img_url
        elif not spec_obj.get('preview') and raw_img_url:
            spec_obj['preview'] = f"images/template-previews/{raw_img_url}"
        with open(json_path, "w", encoding="utf-8") as f:
            json.dump(spec_obj, f, indent=2)

        # Database Insertion
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            sort_order = 0
            if position == 'start':
                cursor.execute("SELECT MAX(sort_order) as max_val FROM templates")
                result = cursor.fetchone()
                max_val = result['max_val'] if result and result['max_val'] else 0
                sort_order = max_val + 10

            insert_sql = """
                INSERT INTO templates
                (name, display_name, category, description, image_file, badge, is_premium, price, sort_order)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """
            insert_vals = (name, display_name or name.title(), category, description, image_url, badge, is_premium, price_val, sort_order)
            try:
                cursor.execute(insert_sql, insert_vals)
            except pymysql.err.DataError as data_err:
                if getattr(data_err, 'args', [None])[0] == 1406:
                    cursor.execute("ALTER TABLE templates MODIFY COLUMN image_file TEXT NULL")
                    cursor.execute(insert_sql, insert_vals)
                else:
                    raise

            conn.commit()
            templates_cache.clear()
            page_cache.clear()
        finally:
            cursor.close()
            conn.close()
        
        return jsonify({'success': True, 'message': 'Template published with Cloudinary preview & pricing!'})

    except Exception as e:
        print(f"Add Template Error: {e}")
        return jsonify({'success': False, 'message': 'Could not create template.'}), 500


@app.route('/api/admin/template/<int:tpl_id>', methods=['GET'])
@admin_required(super_only=False)
def get_admin_template_detail(tpl_id):
    if 'admin_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("SELECT * FROM templates WHERE id = %s LIMIT 1", (tpl_id,))
        row = cursor.fetchone()
        if not row:
            return jsonify({'success': False, 'message': 'Template not found'}), 404
        name = str(row.get('name') or '').strip().lower()
        json_path = os.path.join(app.root_path, 'templates/resume_templates', f"{name}.json")
        json_spec_str = ''
        if name and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", name) and os.path.exists(json_path):
            try:
                with open(json_path, 'r', encoding='utf-8') as f:
                    json_spec_str = f.read()
            except Exception:
                json_spec_str = ''
        return jsonify({
            'success': True,
            'template': {
                'id': row['id'],
                'name': name,
                'display_name': row.get('display_name') or '',
                'category': row.get('category') or 'professional',
                'description': row.get('description') or '',
                'image_file': row.get('image_file') or '',
                'badge': row.get('badge') or '',
                'is_premium': bool(row.get('is_premium')),
                'price': int(float(row.get('price') or 0)),
            },
            'json_spec': json_spec_str,
        })
    finally:
        cursor.close()
        conn.close()


# 3. Toggle Premium / Full Edit Template (DB + JSON spec + Cloudinary URL + Price)
@app.route('/api/admin/update-template', methods=['POST'])
@admin_required(super_only=False)
def update_template():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    tpl_id = data.get('id')
    if not tpl_id:
        return jsonify({'success': False, 'message': 'Template ID required.'}), 400

    display_name = str(data.get('display_name') or '').strip()
    category = str(data.get('category') or '').strip().lower()
    description = str(data.get('description') or '').strip()
    badge = str(data.get('badge') or '').strip()
    is_premium = bool(data.get('is_premium'))
    try:
        price_val = max(0, int(float(data.get('price') if data.get('price') is not None else 0)))
    except (TypeError, ValueError):
        price_val = None
    raw_img_url = str(data.get('image_url') or '').strip()
    if ('127.0.0.1' in raw_img_url or 'localhost' in raw_img_url) and '/static/images/template-previews/' in raw_img_url:
        raw_img_url = raw_img_url.split('/static/images/template-previews/', 1)[1].lstrip('/')

    json_spec = str(data.get('json_spec') or '').strip()
    spec_obj = None
    if json_spec:
        if len(json_spec) > 200_000:
            return jsonify({'success': False, 'message': 'Template JSON too large.'}), 400
        try:
            spec_obj = json.loads(json_spec)
        except ValueError:
            return jsonify({'success': False, 'message': 'Invalid JSON spec syntax.'}), 400
        if not isinstance(spec_obj, dict):
            return jsonify({'success': False, 'message': 'JSON spec must be a JSON object.'}), 400

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("SELECT name, display_name, category, description, image_file, price FROM templates WHERE id = %s LIMIT 1", (tpl_id,))
        existing = cursor.fetchone()
        if not existing:
            return jsonify({'success': False, 'message': 'Template not found.'}), 404

        tpl_name = str(existing.get('name') or '').strip().lower()
        final_display = display_name or existing.get('display_name') or tpl_name.title()
        final_category = category or existing.get('category') or 'professional'
        final_desc = description if 'description' in data else (existing.get('description') or '')
        final_img = raw_img_url if 'image_url' in data and raw_img_url else (existing.get('image_file') or f"{tpl_name}.png")
        final_price = price_val if price_val is not None else int(float(existing.get('price') or 0))

        update_sql = """
            UPDATE templates
            SET display_name=%s,
                category=%s,
                description=%s,
                image_file=%s,
                is_premium=%s,
                price=%s,
                badge=%s
            WHERE id=%s
        """
        update_vals = (final_display, final_category, final_desc, final_img, is_premium, final_price, badge, tpl_id)
        try:
            cursor.execute(update_sql, update_vals)
        except pymysql.err.DataError as data_err:
            if getattr(data_err, 'args', [None])[0] == 1406:
                cursor.execute("ALTER TABLE templates MODIFY COLUMN image_file TEXT NULL")
                cursor.execute(update_sql, update_vals)
            else:
                raise

        if tpl_name and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", tpl_name):
            json_path = os.path.join(app.root_path, 'templates/resume_templates', f"{tpl_name}.json")
            if spec_obj is None and os.path.exists(json_path):
                try:
                    with open(json_path, 'r', encoding='utf-8') as f:
                        spec_obj = json.load(f)
                except Exception:
                    spec_obj = None
            if isinstance(spec_obj, dict):
                spec_obj['id'] = tpl_name
                spec_obj['name'] = final_display
                spec_obj['label'] = final_display
                spec_obj['description'] = final_desc
                spec_obj['premium'] = bool(is_premium)
                spec_obj['price'] = int(final_price)
                if str(final_img).startswith(('http://', 'https://')):
                    spec_obj['preview'] = final_img
                with open(json_path, 'w', encoding='utf-8') as f:
                    json.dump(spec_obj, f, indent=2)

        conn.commit()
        templates_cache.clear()
        page_cache.clear()
        return jsonify({'success': True, 'message': 'Template updated completely!'})
    finally:
        cursor.close()
        conn.close()

# 4. Delete Template
@app.route('/api/admin/delete-template/<int:id>', methods=['DELETE'])
@admin_required(super_only=True)
def delete_template(id):
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("DELETE FROM templates WHERE id = %s", (id,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})    

# ==========================================
# 📊 EXPORT APIS (Fixed & Renamed)
# ==========================================

# 1. Export Users to CSV (Excel Compatible)
@app.route('/api/admin/export/csv')
@admin_required(super_only=True)
def admin_export_csv(): # <--- Renamed
    if 'admin_id' not in session: return redirect(url_for('admin_login_page'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT id, full_name, email, plan_type, status, created_at FROM users")
    users = cursor.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    
    # Header
    writer.writerow(['User ID', 'Full Name', 'Email', 'Plan', 'Status', 'Join Date'])
    
    # Rows
    for user in users:
        writer.writerow([user['id'], user['full_name'], user['email'], user['plan_type'], user['status'], user['created_at']])
    
    output.seek(0)
    
    return Response(
        output,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment;filename=users_report.csv"}
    )

# 2. Export Analytics Report to PDF
@app.route('/api/admin/export/pdf')
@admin_required(super_only=True)
def admin_export_pdf(): # <--- 🔴 NAME CHANGED HERE (Error Solved)
    if 'admin_id' not in session: return redirect(url_for('admin_login_page'))
    
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", size=12)
    
    pdf.cell(200, 10, txt="ATS Resume Builder - Admin Report", ln=1, align='C')
    pdf.cell(200, 10, txt=f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ln=1, align='C')
    pdf.ln(10)
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    cursor.execute("SELECT COUNT(*) as count FROM users")
    users_count = int(cursor.fetchone()['count'] or 0)
    
    cursor.execute("SELECT COUNT(*) as count FROM saved_resumes")
    resumes_count = int(cursor.fetchone()['count'] or 0)

    cursor.execute("SELECT COALESCE(SUM(downloads), 0) as count FROM templates")
    downloads_count = int(cursor.fetchone()['count'] or 0)
    
    conn.close()

    pdf.cell(200, 10, txt=f"Total Users: {users_count}", ln=1)
    pdf.cell(200, 10, txt=f"Total Resumes Created: {resumes_count}", ln=1)
    pdf.cell(200, 10, txt=f"Total Resume Downloads: {downloads_count}", ln=1)
    
    raw_pdf = pdf.output(dest='S')
    pdf_bytes = raw_pdf.encode('latin-1') if isinstance(raw_pdf, str) else bytes(raw_pdf)
    response = make_response(pdf_bytes)
    response.headers['Content-Type'] = 'application/pdf'
    response.headers['Content-Disposition'] = 'attachment; filename=analytics_report.pdf'
    return response
   
# 4. Admin Logout Route
@app.route('/furqan/logout')
def admin_logout():
    session.pop('admin_id', None)
    session.pop('admin_name', None)
    session.pop('is_admin_logged_in', None)
    return redirect(url_for('admin_login_page'))
    
from flask import render_template_string

@app.route('/admin')
@app.route('/admin-login')
@app.route('/admin/<path:subpath>')
def trap_admin_route(subpath=None):
    custom_html = """
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Access Denied</title>
        <script src="https://cdn.tailwindcss.com"></script>
        <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
    </head>
    <body class="bg-slate-950 text-white min-h-screen flex items-center justify-center p-4">
        <div class="max-w-md w-full text-center bg-slate-900/90 backdrop-blur-xl border border-red-500/40 p-6 sm:p-8 rounded-3xl shadow-2xl relative overflow-hidden">
            
            <!-- Glow background -->
            <div class="absolute -top-12 -left-12 w-36 h-36 bg-red-600/20 rounded-full blur-3xl pointer-events-none"></div>
            <div class="absolute -bottom-12 -right-12 w-36 h-36 bg-purple-600/20 rounded-full blur-3xl pointer-events-none"></div>

            <!-- Full Meme Image Box (No Cropping) -->
            <div class="w-full rounded-2xl overflow-hidden mb-6 border border-white/10 shadow-lg bg-black flex items-center justify-center">
                <img src="https://res.cloudinary.com/lvdqyicr/image/upload/v1787843362/Gemini_Generated_Image_h0kw0qh0kw0qh0kw.png" 
                     alt="Chala Ja" 
                     class="w-full h-auto max-h-[380px] object-contain block">
            </div>

            <h1 class="text-2xl font-black text-white mb-2 tracking-wide flex items-center justify-center gap-2">
                <span>Looking For Something?</span> 😉
            </h1>
            <p class="text-gray-400 text-sm mb-6 leading-relaxed">
                Yahan kuch nahi hai bhai! Galat raste par aa gaye ho.
            </p>

            <a href="/" class="inline-flex items-center justify-center gap-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-sm font-bold px-6 py-3.5 rounded-xl transition-all shadow-lg shadow-blue-600/30 hover:scale-[1.02] active:scale-95 w-full">
                <i class="fas fa-arrow-left"></i> Chala ja home pag par BSDK 🫵🏻😂
            </a>
        </div>
    </body>
    </html>
    """
    return render_template_string(custom_html), 403
    
# ==========================================
# 🔐 SECURITY & ADMIN APIs
# ==========================================

# 1. Change Password (Direct Reset)
@app.route('/api/admin/change-password', methods=['POST'])
@admin_required(super_only=False)
def change_admin_password():
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    new_password = str(data.get('new_password') or '').strip()
    
    if len(new_password) < ADMIN_PW_MIN_LEN or len(new_password) > ADMIN_PW_MAX_LEN:
        msg = f'Password must be {ADMIN_PW_MIN_LEN}-{ADMIN_PW_MAX_LEN} characters'
        return jsonify({'success': False, 'error': msg, 'message': msg}), 400
    
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE admins SET password = %s WHERE id = %s",
                       (hash_admin_password(new_password), session['admin_id']))
        conn.commit()
    finally:
        conn.close()
    
    return jsonify({'success': True, 'message': 'Password updated successfully!'})

# ==========================================
# 🛑 SUPER ADMIN ONLY ACTIONS (UPDATED)
# ==========================================

# 1. Add New Admin (Only Super Admin)
@app.route('/api/admin/add-admin', methods=['POST'])
@admin_required(super_only=True)
def add_new_admin():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401

    # 👇 SIRF SUPER ADMIN ALLOWED
    if session.get('admin_role') != 'Super Admin':
        return jsonify({'success': False, 'message': 'Permission Denied! Only Super Admin can add users.'}), 403

    data = request.get_json(silent=True) or {}
    full_name = str(data.get('full_name') or '').strip()[:100]
    email = str(data.get('email') or '').strip()[:150]
    password = str(data.get('password') or '').strip()
    role = str(data.get('role') or 'Admin').strip()

    if not full_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({'success': False, 'message': 'Valid name and email are required'}), 400
    if role not in ('Admin', 'Super Admin'):
        return jsonify({'success': False, 'message': 'Invalid role'}), 400
    if len(password) < ADMIN_PW_MIN_LEN or len(password) > ADMIN_PW_MAX_LEN:
        return jsonify({'success': False,
                        'message': f'Password must be {ADMIN_PW_MIN_LEN}-{ADMIN_PW_MAX_LEN} characters'}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("INSERT INTO admins (full_name, email, password, role) VALUES (%s, %s, %s, %s)",
                       (full_name, email, hash_admin_password(password), role))
        conn.commit()
        return jsonify({'success': True})
    except Exception as e:
        conn.rollback()
        print(f"Add admin error: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'message': 'Could not add admin (email may already exist).'}), 500
    finally:
        conn.close()


# ==========================================
# 📧 HELPER: Build Clean Inbox-First Newsletter HTML + Plain Text
# ==========================================
def build_newsletter_text(user_name, subject, intro_text, action_btn_text, action_btn_url, footer_note):
    display_name = user_name if user_name else "there"
    parts = [f"Hi {display_name},", "", (intro_text or "").strip()]
    if action_btn_url and str(action_btn_url).strip():
        label = str(action_btn_text).strip() if action_btn_text and str(action_btn_text).strip() else "Read more"
        parts.extend(["", f"{label}: {str(action_btn_url).strip()}"])
    note = (footer_note or "").strip() or "Need help with your resume? Just hit reply — I read every message."
    parts.extend(["", note, "", "— Mohammad Meraj", "ATS Resume Pro"])
    return "\n".join(parts)


def build_newsletter_html(user_name, subject, intro_text, banner_image_url, action_btn_text, action_btn_url, footer_note):
    display_name = html_escape(user_name) if user_name else "there"

    # Optional banner only when explicitly provided (omitting it helps Gmail Primary Inbox placement)
    banner_html = ""
    if banner_image_url and str(banner_image_url).strip():
        clean_banner = html_escape(str(banner_image_url).strip(), quote=True)
        banner_html = (
            f'<div style="margin:0 0 20px 0;">'
            f'<img src="{clean_banner}" alt="ATS Resume Pro" '
            f'style="width:100%;max-width:580px;height:auto;border-radius:10px;display:block;border:1px solid #e2e8f0;">'
            f'</div>'
        )

    # Clean paragraph formatting like a real personal email (no heavy marketing card or dark banners)
    raw_intro = (intro_text or "").strip()
    paragraphs = [p.strip() for p in re.split(r'\r?\n\s*\r?\n', raw_intro) if p.strip()]
    if paragraphs:
        body_html = "".join(
            f'<p style="margin:0 0 15px 0;color:#1e293b;font-size:15px;line-height:1.68;">'
            f'{html_escape(p).replace(chr(13) + chr(10), "<br>").replace(chr(10), "<br>")}'
            f'</p>'
            for p in paragraphs
        )
    else:
        body_html = ""

    # Understated Emerald link + clean button (avoid flashy gradient promo-style boxes)
    action_html = ""
    if action_btn_url and str(action_btn_url).strip():
        clean_url = html_escape(str(action_btn_url).strip(), quote=True)
        btn_label = html_escape(
            str(action_btn_text).strip() if action_btn_text and str(action_btn_text).strip() else "Read the guide"
        )
        action_html = f"""
        <p style="margin:22px 0;">
            <a href="{clean_url}" target="_blank" style="background-color:#0f766e;color:#ffffff;padding:11px 22px;text-decoration:none;border-radius:8px;font-weight:600;font-size:14px;display:inline-block;">{btn_label} &rarr;</a>
        </p>
        """

    note_text = html_escape((footer_note or "").strip() or "Have feedback or stuck on a resume section? Simply reply to this email.")

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:24px 16px;background-color:#ffffff;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#0f172a;">
    <div style="max-width:580px;margin:0 auto;">
        {banner_html}
        <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#0f172a;">Hi {display_name},</p>

        {body_html}

        {action_html}

        <p style="margin:24px 0 8px 0;font-size:14px;line-height:1.6;color:#475569;">{note_text}</p>

        <p style="margin:18px 0 0 0;padding-top:14px;border-top:1px solid #e2e8f0;font-size:13px;line-height:1.6;color:#64748b;">
            Best,<br>
            <strong style="color:#0f766e;">Mohammad Meraj</strong><br>
            ATS Resume Pro &middot; <a href="{SITE_URL}" style="color:#0f766e;text-decoration:none;">atsresumepro.onrender.com</a>
        </p>
    </div>
</body>
</html>"""


# ==========================================
# 📧 ADMIN NEWSLETTER & TEST SENDER API
# ==========================================
@app.route('/api/admin/send-newsletter', methods=['POST'])
@admin_required(super_only=True)
def send_newsletter():
    if 'admin_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401

    data = request.json or {}
    send_type = data.get('send_type', 'blast')
    test_email = data.get('test_email', '').strip()
    
    subject = data.get('subject', '').strip()
    message_body = data.get('message', '').strip()
    banner_image = data.get('banner_image', '').strip()
    action_btn_text = data.get('action_btn_text', '').strip()
    action_btn_url = data.get('action_btn_url', '').strip()
    footer_note = data.get('footer_note', '').strip()

    if not subject or not message_body:
        return jsonify({'success': False, 'message': 'Subject and message are required!'}), 400

    BREVO_API_KEY = os.getenv("BREVO_API_KEY")
    if not BREVO_API_KEY:
        return jsonify({'success': False, 'message': 'BREVO_API_KEY missing in .env file!'}), 500

    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }

    # --- MODE 1: SINGLE TEST EMAIL ---
    if send_type == 'test':
        if not test_email:
            return jsonify({'success': False, 'message': 'Please provide a test email address!'}), 400

        test_html = build_newsletter_html("Admin Tester", subject, message_body, banner_image, action_btn_text, action_btn_url, footer_note)
        test_text = build_newsletter_text("Admin Tester", subject, message_body, action_btn_text, action_btn_url, footer_note)
        payload = {
            "sender": {"name": "Mohammad Meraj | ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
            "replyTo": {"name": "Mohammad Meraj", "email": "atsresumepro01@gmail.com"},
            "to": [{"email": test_email, "name": "Admin Tester"}],
            "subject": subject,
            "htmlContent": test_html,
            "textContent": test_text
        }

        try:
            res = requests.post(url, json=payload, headers=headers, timeout=15)
            if res.status_code in [200, 201, 202]:
                return jsonify({'success': True, 'message': f'✅ Test email sent successfully to {test_email}!'})
            else:
                return jsonify({'success': False, 'message': f'Brevo API Error ({res.status_code}): {res.text}'}), 500
        except Exception as e:
            return jsonify({'success': False, 'message': f"Request Error: {str(e)}"}), 500

    # --- MODE 2: BLAST TO ALL REGISTERED USERS ---
    conn = get_db_connection()
    try:
        try:
            import pymysql
            cursor = conn.cursor(pymysql.cursors.DictCursor)
        except Exception:
            cursor = conn.cursor()

        cursor.execute("SELECT email, full_name FROM users WHERE email IS NOT NULL AND email != ''")
        users = cursor.fetchall()

        if not users:
            return jsonify({'success': False, 'message': 'No registered users found!'}), 404

        sent_count = 0
        for u in users:
            if isinstance(u, dict):
                u_email = u.get('email')
                u_name = u.get('full_name') or 'User'
            else:
                u_email = u[0]
                u_name = u[1] if len(u) > 1 and u[1] else 'User'

            if not u_email:
                continue

            user_html = build_newsletter_html(u_name, subject, message_body, banner_image, action_btn_text, action_btn_url, footer_note)
            user_text = build_newsletter_text(u_name, subject, message_body, action_btn_text, action_btn_url, footer_note)
            payload = {
                "sender": {"name": "Mohammad Meraj | ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
                "replyTo": {"name": "Mohammad Meraj", "email": "atsresumepro01@gmail.com"},
                "to": [{"email": u_email, "name": u_name}],
                "subject": subject,
                "htmlContent": user_html,
                "textContent": user_text
            }
            try:
                res = requests.post(url, json=payload, headers=headers, timeout=10)
                if res.status_code in [200, 201, 202]:
                    sent_count += 1
            except Exception as mail_err:
                print(f"Failed sending to {u_email}: {mail_err}")

        return jsonify({'success': True, 'message': f'🎉 Newsletter successfully blasted to {sent_count} users!'})

    except Exception as e:
        print(f"🔥 Newsletter DB Exception: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        if conn:
            conn.close()
        
    
# ==========================================
# 🛑 ADMIN MANAGEMENT APIs (Fix)
# ==========================================

# 1. Toggle Status ADMIN (Suspend/Active) -> URL CHANGED
# 2. Toggle Admin Status (URL CHANGED)
@app.route('/api/admin/toggle-admin-status/<int:id>', methods=['POST']) 
@admin_required(super_only=True)
def toggle_admin_status(id):
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    # Super Admin Check
    if session.get('admin_role') != 'Super Admin':
        return jsonify({'success': False, 'message': 'Permission Denied!'}), 403
        
    if id == session['admin_id']:
        return jsonify({'success': False, 'message': "You cannot suspend yourself!"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT status FROM admins WHERE id = %s", (id,))
    admin = cursor.fetchone()
    
    if not admin:
        conn.close()
        return jsonify({'success': False, 'message': 'Admin ID not found'}), 404
        
    new_status = 'suspended' if admin['status'] == 'active' else 'active'
    cursor.execute("UPDATE admins SET status = %s WHERE id = %s", (new_status, id))
    conn.commit()
    conn.close()
    
    return jsonify({'success': True, 'new_status': new_status})

# 3. Delete Admin (Only Super Admin)
@app.route('/api/admin/delete-admin/<int:id>', methods=['DELETE'])
@admin_required(super_only=True)
def delete_admin(id):
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    if session.get('admin_role') != 'Super Admin':
        return jsonify({'success': False, 'message': 'Permission Denied!'}), 403
    
    if id == session['admin_id']:
        return jsonify({'success': False, 'message': "You cannot delete yourself!"}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 👇 FIX: Query 'admins' table
    cursor.execute("DELETE FROM admins WHERE id = %s", (id,))
    conn.commit()
    conn.close()
    
    return jsonify({'success': True})

# ==========================================
# 👤 SUPER ADMIN: USER DETAIL & RESOURCE MANAGER
# ==========================================

# 1. Get Single User Details (For Admin View)
@app.route('/api/admin/user-details/<int:user_id>', methods=['GET'])
@admin_required(super_only=False)
def get_user_details(user_id):
    if 'admin_id' not in session: 
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        # 1. User Basic Info (IST formatted)
        cursor.execute("""
            SELECT 
                id, full_name, email, plan_type, status, ai_credits, profile_pic,
                DATE_FORMAT(DATE_ADD(joined_at, INTERVAL 330 MINUTE), '%%b %%d, %%Y') as joined_date,
                DATE_FORMAT(DATE_ADD(COALESCE(last_active, joined_at), INTERVAL 330 MINUTE), '%%b %%d, %%Y - %%h:%%i %%p') as formatted_last_active
            FROM users 
            WHERE id = %s
        """, (user_id,))
        user = cursor.fetchone()

        if not user:
            return jsonify({'success': False, 'message': 'User not found'}), 404

        joined_at_str = user.get('joined_date') or 'N/A'
        last_active_str = user.get('formatted_last_active') or joined_at_str

        # 2. Resumes Created Count & Real Download Count
        cursor.execute("SELECT COUNT(*) as count FROM saved_resumes WHERE user_id = %s", (user_id,))
        res_count_row = cursor.fetchone()
        resume_count = res_count_row['count'] if isinstance(res_count_row, dict) else res_count_row[0]

        cursor.execute(f"""
            SELECT COUNT(*) as count FROM resume_activity
            WHERE user_id = %s
              AND activity_type IN ('downloaded_pdf', 'downloaded_docx')
              AND {_CLEAN_ACTIVITY_FILTER}
        """, (user_id,))
        dl_count_row = cursor.fetchone()
        download_count = dl_count_row['count'] if isinstance(dl_count_row, dict) else dl_count_row[0]

        # 3. Saved Documents
        cursor.execute("""
            SELECT id, title, template_name, 
                   DATE_FORMAT(DATE_ADD(updated_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_updated_at
            FROM saved_resumes 
            WHERE user_id = %s 
            ORDER BY updated_at DESC
        """, (user_id,))
        saved_docs_raw = cursor.fetchall() or []
        saved_docs = []
        for d in saved_docs_raw:
            saved_docs.append({
                'id': d['id'],
                'title': d['title'] or 'Untitled Resume',
                'template_name': d['template_name'] or 'default',
                'updated_at': d.get('formatted_updated_at') or 'Recently'
            })

        # 4. Downloaded PDFs
        cursor.execute("""
            SELECT id, resume_title, template_name, pdf_url, 
                   DATE_FORMAT(DATE_ADD(downloaded_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_downloaded_at
            FROM user_downloaded_resumes 
            WHERE user_id = %s 
            ORDER BY downloaded_at DESC
        """, (user_id,))
        downloaded_pdfs_raw = cursor.fetchall() or []
        downloaded_pdfs = []
        for p in downloaded_pdfs_raw:
            downloaded_pdfs.append({
                'id': p['id'],
                'resume_title': p['resume_title'] or 'Generated Resume',
                'template_name': p['template_name'] or 'default',
                'pdf_url': p['pdf_url'],
                'downloaded_at': p.get('formatted_downloaded_at') or 'Recently'
            })

        # 5. Purchased Premium Templates
        purchases = []
        try:
            cursor.execute("""
                SELECT template_name, access_type, 
                       DATE_FORMAT(DATE_ADD(purchase_date, INTERVAL 330 MINUTE), '%%d %%b %%Y') as purchase_date 
                FROM user_purchases 
                WHERE user_id = %s 
                ORDER BY purchase_date DESC
            """, (user_id,))
            purchases = cursor.fetchall() or []
        except Exception:
            purchases = []

        # 6. Active Dates for Calendar
        active_dates = []
        try:
            cursor.execute("""
                SELECT DISTINCT DATE_FORMAT(activity_date, '%%Y-%%m-%%d') as act_date 
                FROM user_login_history 
                WHERE user_id = %s
            """, (user_id,))
            date_rows = cursor.fetchall() or []
            active_dates = [d['act_date'] if isinstance(d, dict) else d[0] for d in date_rows]
        except Exception as e:
            print("Error fetching active dates:", e)
            active_dates = []

        return jsonify({
            'success': True,
            'user': {
                'id': user['id'],
                'full_name': user['full_name'],
                'email': user['email'],
                'plan_type': user['plan_type'] or 'Free',
                'ai_credits': user['ai_credits'] if user['ai_credits'] is not None else 0,
                'status': user['status'] or 'Active',
                'joined_at': joined_at_str,
                'last_active': last_active_str,
                'resume_count': resume_count,
                'download_count': download_count,
                'saved_docs': saved_docs,
                'downloaded_pdfs': downloaded_pdfs,
                'purchases': purchases,
                'active_dates': active_dates
            }
        })
    except Exception as e:
        print("Error fetching details:", e)
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        cursor.close()
        conn.close()

# ==========================================
# ⚡ ULTRA-FAST LAST ACTIVE TRACKER (Throttled to 5 mins)
# ==========================================
@app.before_request
def update_user_last_active():
    # Static files aur admin routes par bilkul na chale
    if request.path.startswith(('/static', '/furqan', '/api/admin', '/favicon', '/sw.js')):
        return

    user_id = session.get('user_id')
    if not user_id:
        return

    # 🟢 SPEED FIX: Agar pichhle 5 minute (300 sec) me update ho chuka hai, to DB connection MAT kholo!
    now_ts = time.time()
    last_tracked = session.get('last_activity_tracked', 0)
    
    if now_ts - last_tracked < 300:
        return  # ⚡ Instant bypass (0.001 ms)

    conn = None
    cursor = None
    blocked = False
    try:
        session['last_activity_tracked'] = now_ts
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        
        cursor.execute("SELECT status FROM users WHERE id = %s", (user_id,))
        _row = cursor.fetchone()
        if _row:
            _status = _row.get('status') if isinstance(_row, dict) else _row[0]
            blocked = is_user_blocked(_status)
        cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (user_id,))
        cursor.execute("""
            INSERT IGNORE INTO user_login_history (user_id, activity_date) 
            VALUES (%s, DATE(DATE_ADD(NOW(), INTERVAL 330 MINUTE)))
        """, (user_id,))
        conn.commit()
    except Exception as e:
        print(f"Tracking error: {e}")
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

    if blocked:
        session.clear()
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Your account has been suspended. Please contact support.'}), 403
        return redirect(url_for('login_page', error='Your account has been suspended. Please contact support.'))

# 2. Update User Resources (Plan & Credits)
@app.route('/api/admin/update-user-resources', methods=['POST'])
@admin_required(super_only=True)
def update_user_resources():
    if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.json
    user_id = data.get('user_id')
    new_plan = data.get('plan_type')
    new_credits = data.get('ai_credits')
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute("""
            UPDATE users 
            SET plan_type = %s, ai_credits = %s 
            WHERE id = %s
        """, (new_plan, new_credits, user_id))
        
        conn.commit()
        return jsonify({'success': True, 'message': 'User resources updated successfully!'})
    except Exception as e:
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        conn.close()
        
# ==========================================
# 🛠️ DATABASE IMAGE FIXER (RUN ONCE)
# ==========================================
@app.route('/fix-template-images', methods=['POST'])
@admin_required(super_only=True)
def fix_template_images():
    if 'admin_id' not in session: return "Admin login required", 403
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Magic Query: Har template ka image_file wahi kar do jo uska naam hai + .png
        # Example: Agar naam 'modern' hai to image ho jayegi 'modern.png'
        
        sql = "UPDATE templates SET image_file = CONCAT(name, '.png')"
        cursor.execute(sql)
        conn.commit()
        
        return jsonify({
            'success': True, 
            'message': 'All template images updated to match their names! (e.g. modern -> modern.png)'
        })
        
    except Exception as e:
        return f"Error: {e}"
    finally:
        conn.close()

# ==========================================
# 🧹 DATABASE CLEANER (Run Once)
# ==========================================
@app.route('/clean-old-templates', methods=['POST'])
@admin_required(super_only=True)
def clean_old_templates():
    if 'admin_id' not in session: return "Admin login required", 403
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Jin templates ka naam 'temp' se shuru hota hai unhe uda do
        # Kyunki humne naye naam (modern, classic) rakh liye hain
        sql = "DELETE FROM templates WHERE name LIKE 'temp%'"
        cursor.execute(sql)
        conn.commit()
        
        deleted_count = cursor.rowcount
        return jsonify({
            'success': True, 
            'message': f'Deleted {deleted_count} old garbage templates (temp1, temp2, etc.)'
        })
        
    except Exception as e:
        return f"Error: {e}"
    finally:
        conn.close()
        
# ==========================================
# 🛠️ FIX EMPTY TEMPLATE NAMES
# ==========================================
@app.route('/fix-missing-names', methods=['POST'])
@admin_required(super_only=True)
def fix_missing_names():
    if 'admin_id' not in session: return "Admin login required", 403
    
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        # Magic Query: Jiska naam khali hai, use 'luxury' set kar do
        cursor.execute("UPDATE saved_resumes SET template_name = 'luxury' WHERE template_name = '' OR template_name IS NULL")
        conn.commit()
        
        return jsonify({
            'success': True, 
            'message': 'Fixed! Empty resumes are now named "luxury".'
        })
        
    except Exception as e:
        return f"Error: {e}"
    finally:
        conn.close()
        
# ==========================================
# 📧 CONTACT US LOGIC (Live Email)
# ==========================================

def send_contact_emails(user_name, user_email, subject, message):
    # 🔐 EMAIL SETTINGS -> set these in Render > Environment (never in code)
    SENDER_EMAIL = os.getenv('SMTP_SENDER_EMAIL', '').strip()
    SENDER_PASSWORD = os.getenv('SMTP_APP_PASSWORD', '').strip()
    ADMIN_EMAIL = os.getenv('CONTACT_ADMIN_EMAIL', '').strip()
    if not (SENDER_EMAIL and SENDER_PASSWORD and ADMIN_EMAIL):
        print("⚠️ Contact e-mail not configured: set SMTP_SENDER_EMAIL, SMTP_APP_PASSWORD, CONTACT_ADMIN_EMAIL")
        return False

    # Header-injection + HTML-injection protection for user supplied text
    user_name = ' '.join(str(user_name or '').split())[:100]
    user_email = ' '.join(str(user_email or '').split())[:150]
    subject = ' '.join(str(subject or '').split())[:150]
    message = html_escape(str(message or '')[:5000]).replace('\n', '<br>')
    user_name = html_escape(user_name)
    user_email_html = html_escape(user_email)
    subject_html = html_escape(subject)
    
    # ----------------------------------------
    # 1. EMAIL TO ADMIN (Aapke liye)
    # ----------------------------------------
    msg_admin = MIMEMultipart()
    msg_admin['From'] = SENDER_EMAIL
    msg_admin['To'] = ADMIN_EMAIL
    msg_admin['Subject'] = f"🔔 New Contact: {subject}"
    
    body_admin = f"""
    <h3>New User Query Received</h3>
    <p><b>Name:</b> {user_name}</p>
    <p><b>Email:</b> {user_email_html}</p>
    <p><b>Subject:</b> {subject_html}</p>
    <hr>
    <p><b>Message:</b><br>{message}</p>
    """
    msg_admin.attach(MIMEText(body_admin, 'html'))

    # ----------------------------------------
    # 2. EMAIL TO USER (Auto Reply)
    # ----------------------------------------
    msg_user = MIMEMultipart()
    msg_user['From'] = f"ATS Resume Builder <{SENDER_EMAIL}>"
    msg_user['To'] = user_email
    msg_user['Subject'] = "We received your message! 🚀"

    # Isme Favicon aur Branding hai
    body_user = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px; border: 1px solid #e0e0e0; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <img src="{url_for('static', filename='images/favicon.png', _external=True)}" alt="ATS Resume Builder" style="width: 50px;">
            <h2 style="color: #4f46e5;">ATS Resume Builder Pro</h2>
        </div>
        
        <p>Hi <b>{user_name}</b>,</p>
        
        <p>Thanks for reaching out to us! We have received your message and created a support ticket.</p>
        
        <p style="background-color: #f3f4f6; padding: 15px; border-left: 4px solid #4f46e5; font-style: italic;">
            "{message}"
        </p>
        
        <p>Our team is reviewing your request. We aim to reply to all queries within <b>24 hours</b>.</p>
        
        <br>
        <p>Best Regards,<br><b>Support Team</b><br>ATS Resume Builder</p>
        <hr>
        <small style="color: gray;">This is an automated message. Please do not reply directly to this email.</small>
    </div>
    """
    msg_user.attach(MIMEText(body_user, 'html'))

    # 🚀 SEND BOTH EMAILS
    try:
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=20)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        
        # Send to Admin
        server.sendmail(SENDER_EMAIL, ADMIN_EMAIL, msg_admin.as_string())
        # Send to User
        server.sendmail(SENDER_EMAIL, user_email, msg_user.as_string())
        
        server.quit()
        return True
    except Exception as e:
        print(f"Email Error: {e}")
        return False

# ROUTE HANDLER
# app.py - Updated Contact Us Route

@app.route('/contact-us', methods=['GET', 'POST'])
@guest_cached
def contact_us():
    if request.method == 'POST':
        # 1. Get All Form Data
        name = request.form.get('name')
        email = request.form.get('email')
        phone = request.form.get('phone')   # 👈 NEW: Phone Number
        subject = request.form.get('subject')
        message = request.form.get('message')
        
        # 2. Save EVERYTHING to Database
        try:
            conn = get_db_connection()
            cursor = conn.cursor()
            # 👇 Query me 'phone' add kiya hai
            cursor.execute("""
                INSERT INTO support_tickets (name, email, phone, subject, message) 
                VALUES (%s, %s, %s, %s, %s)
            """, (name, email, phone, subject, message))
            conn.commit()
            conn.close()
        except Exception as e:
            print(f"DB Error: {e}")

        # 3. Send Email (Purana code same rahega)
        # Note: Aap chaho to send_contact_emails function me bhi phone pass kar sakte ho
        if send_contact_emails(name, email, subject, message):
            return render_template('support/contact_us.html', success="Message sent! Ticket Created.")
        else:
            return render_template('support/contact_us.html', error="Failed to send message.")

    return render_template('support/contact_us.html')
 
# ==========================================
# 🛑 CHECK & DEDUCT LIMIT (For JS Download)
# ==========================================
# app.py -> /api/check-download-limit
@app.route('/api/check-download-limit', methods=['POST'])
def check_download_limit():
    data = request.get_json(silent=True) or {}
    template_name = normalize_template_name(data.get('template_name'), default='default')

    if 'user_id' not in session:
        return jsonify({'success': True, 'message': 'Guest download allowed'})

    user_id = session['user_id']
    conn = None
    try:
        conn = get_db_connection()
        # 🟢 FIX: get_safe_cursor use karo taaki 'dictionary' keyword error na aaye
        cursor = get_safe_cursor(conn)

        cursor.execute("SELECT plan_type, resume_limit FROM users WHERE id = %s", (user_id,))
        user = cursor.fetchone()

        plan = (user.get('plan_type') or 'Free').capitalize() if user else 'Free'
        limits_left = user.get('resume_limit', 3) if user else 3
        if payments_sandbox_enabled():
            plan, _, limits_left = apply_demo_user_overlay(user_id, plan, 0, limits_left)

        if str(plan).lower() == 'free' and limits_left <= 0:
            return jsonify({
                'success': False, 
                'error': 'LIMIT_REACHED', 
                'message': 'Your free download limit is over.'
            })

        return jsonify({'success': True, 'downloads_left': limits_left})

    except Exception as e:
        print(f"Limit Check Error: {e}")
        return jsonify({'success': True})
    finally:
        if conn:
            conn.close()
# ==========================================
# 💳 PAYMENT & CHECKOUT ROUTES
# ==========================================

@app.route('/checkout')
def checkout():
    if 'user_id' not in session:
        return redirect(url_for('login_page'))

    plan = str(request.args.get('plan') or 'monthly').strip().lower()
    default_cycle = 'one_time' if plan == 'lifetime' else ('yearly' if plan in ('yearly', 'pro_yearly') else 'monthly')
    cycle = str(request.args.get('cycle') or default_cycle).strip().lower()
    amount = expected_plan_amount_rupees(plan, cycle)
    if not amount:
        return redirect(url_for('pricing'))

    db_plan = canonical_plan_name(plan, cycle)
    meta = PLAN_CATALOG.get(db_plan.lower(), {'title': f'{db_plan} Plan', 'short': cycle.replace('_', ' '), 'ai': 150})
    return render_template(
        'payment/checkout.html',
        plan=plan,
        cycle=cycle,
        amount=amount,
        plan_title=meta['title'],
        plan_short=meta['short'],
        plan_ai=meta['ai'],
        sandbox=payments_sandbox_enabled(),
    )

@app.route('/api/process-payment', methods=['POST'])
def process_payment():
    # Security: never activate a paid plan from client-supplied JSON.
    # The only supported activation path is verified Razorpay payment below.
    return jsonify({
        'success': False,
        'message': 'Direct plan activation is disabled. Please complete payment through Razorpay.'
    }), 403


# ==========================================
# 💳 RAZORPAY CONFIGURATION 
# ==========================================

RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")

# Razorpay Client Initialize karo
razorpay_client = None
if RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET:
    razorpay_client = razorpay.Client(auth=(RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET))
    print("✅ Razorpay Keys Loaded Successfully!")
else:
    print("⚠️ WARNING: Razorpay Keys not found in environment variables.")

@app.route('/api/create-razorpay-order', methods=['POST'])
@rate_limit(10, 60, key_func=user_or_ip_key)
def create_razorpay_order():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    try:
        data = request.get_json(silent=True) or {}
        plan = str(data.get('plan', 'Premium')).strip().lower()
        cycle = str(data.get('cycle', 'monthly')).strip().lower()
        amount = expected_plan_amount_rupees(plan, cycle)
        if amount is None:
            return jsonify({'success': False, 'message': 'Invalid plan or billing cycle.'}), 400

        if payments_sandbox_enabled():
            return jsonify({
                'success': True,
                'demo': True,
                'order_id': f"demo_order_{session['user_id']}_{secrets.token_hex(4)}",
                'amount': int(amount * 100),
                'currency': 'INR',
                'plan': plan,
                'cycle': cycle,
            })

        if not razorpay_client:
            return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503

        order_data = {
            'amount': int(amount * 100),
            'currency': 'INR',
            'receipt': f"receipt_{session['user_id']}_{secrets.token_hex(6)}",
            'notes': {'plan': plan, 'cycle': cycle, 'user_id': str(session['user_id'])}
        }
        order = razorpay_client.order.create(data=order_data)
        return jsonify({
            'success': True, 'order_id': order['id'], 'amount': order['amount'],
            'currency': order['currency'], 'key_id': RAZORPAY_KEY_ID,
            'plan': plan, 'cycle': cycle
        })
    except Exception as e:
        print(f"Razorpay Order Error: {e}")
        return jsonify({'success': False, 'message': 'Unable to create payment order.'}), 500


@app.route('/api/verify-razorpay-payment', methods=['POST'])
@rate_limit(10, 60, key_func=user_or_ip_key)
def verify_razorpay_payment():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        order_id = str(data.get('razorpay_order_id') or '').strip()
        payment_id = str(data.get('razorpay_payment_id') or '').strip()

        if payments_sandbox_enabled() and (data.get('demo') or order_id.startswith('demo_order_')):
            plan_name = str(data.get('plan') or 'monthly').strip().lower()
            cycle = str(data.get('cycle') or ('one_time' if plan_name == 'lifetime' else plan_name)).strip().lower()
            expected_amount = expected_plan_amount_rupees(plan_name, cycle)
            if expected_amount is None:
                return jsonify({'success': False, 'message': 'Invalid demo plan.'}), 400
            demo_tx = record_demo_subscription(
                session['user_id'],
                plan_name,
                cycle,
                expected_amount,
                payment_id or f"demo_pay_{secrets.token_hex(4)}",
            )
            dispatch_demo_receipt_email(get_db_connection, get_safe_cursor, session['user_id'], demo_tx)
            return jsonify({
                'success': True,
                'demo': True,
                'saved_to_db': False,
                'saved_to_admin': False,
                'plan_type': demo_tx['plan_name'],
                'receipt_no': demo_tx['receipt_no'],
                'receipt_url': url_for('dashboard_receipt', tx_id=demo_tx['id']),
                'redirect_url': '/dashboard/billing',
                'message': f"Demo Plan Activated ({demo_tx['plan_name']}) & Receipt Ready! (Not saved to Admin/DB)",
            })

        if not razorpay_client or not RAZORPAY_KEY_SECRET:
            return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503

        signature = str(data.get('razorpay_signature') or '').strip()
        if not verify_payment_signature_strict(RAZORPAY_KEY_SECRET, order_id, payment_id, signature):
            return jsonify({'success': False, 'message': 'Payment verification failed!'}), 400

        order = razorpay_client.order.fetch(order_id)
        payment = razorpay_client.payment.fetch(payment_id)
        notes = order.get('notes') or {}
        user_id = session['user_id']
        if str(notes.get('user_id')) != str(user_id):
            return jsonify({'success': False, 'message': 'Payment order does not belong to this account.'}), 403

        plan_name = str(notes.get('plan', '')).strip().lower()
        cycle = str(notes.get('cycle', 'monthly')).strip().lower()
        expected_amount = expected_plan_amount_rupees(plan_name, cycle)
        if expected_amount is None or str(order.get('currency') or '').upper() != 'INR' or int(order.get('amount', 0)) != int(expected_amount * 100):
            return jsonify({'success': False, 'message': 'Payment amount/order mismatch.'}), 400

        ok_entity, err_msg = validate_payment_entity(payment, order_id, int(expected_amount * 100), require_captured=False)
        if not ok_entity:
            return jsonify({'success': False, 'message': err_msg}), 400

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        newly_done = fulfill_subscription_payment(conn, cursor, user_id, plan_name, cycle, expected_amount, payment_id)
        if newly_done:
            _invalidate_user_ent_cache(user_id)
        return jsonify({
            'success': True,
            'message': 'Payment Verified & Plan Activated!' if newly_done else 'Payment already processed.'
        })

    except Exception as e:
        if conn:
            conn.rollback()
        print(f'Verification Error: {e}')
        return jsonify({'success': False, 'message': 'Payment verification failed.'}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


@app.route('/api/razorpay-webhook', methods=['POST'])
def razorpay_webhook():
    """Server-to-server Razorpay webhook for payment.captured and order.paid events.
    Handles both subscription plan upgrades and single/lifetime template unlocks idempotently."""
    if not RAZORPAY_WEBHOOK_SECRET:
        return jsonify({'error': 'Webhook secret not configured'}), 503

    raw_body = request.get_data()
    sig = request.headers.get('X-Razorpay-Signature', '')
    if not verify_webhook_signature_strict(RAZORPAY_WEBHOOK_SECRET, raw_body, sig):
        return jsonify({'error': 'Invalid webhook signature'}), 400

    try:
        event = json.loads(raw_body)
        event_name = event.get('event')
        payload = event.get('payload') or {}
        payment_entity = (payload.get('payment') or {}).get('entity') or {}
        order_entity = (payload.get('order') or {}).get('entity') or {}
    except (ValueError, TypeError):
        return '', 200

    if event_name not in ('payment.captured', 'order.paid'):
        return '', 200

    order_id = str(payment_entity.get('order_id') or order_entity.get('id') or '').strip()
    payment_id = str(payment_entity.get('id') or '').strip()
    if not order_id or not payment_id:
        return '', 200

    conn = None
    cursor = None
    try:
        order = razorpay_client.order.fetch(order_id) if razorpay_client else order_entity
        notes = (order or {}).get('notes') or (payment_entity.get('notes') or {})
        require_cap = (event_name == 'payment.captured')

        # Case 1: Subscription Plan purchase (notes.plan + notes.user_id)
        if notes.get('plan') and notes.get('user_id'):
            user_id = int(notes['user_id'])
            plan_name = str(notes['plan']).strip().lower()
            cycle = str(notes.get('cycle', 'monthly')).strip().lower()
            expected_amount = expected_plan_amount_rupees(plan_name, cycle)
            if expected_amount is None:
                return '', 200
            expected_paise = int(expected_amount * 100)
            ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_paise, require_captured=require_cap)
            if not ok_entity:
                return '', 200
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            fulfill_subscription_payment(conn, cursor, user_id, plan_name, cycle, expected_amount, payment_id)
            _invalidate_user_ent_cache(user_id)

        # Case 2: Single / Lifetime Template purchase (notes.template + notes.access_type + notes.user)
        elif notes.get('template') and notes.get('user'):
            user_id = int(notes['user'])
            template_name = normalize_template_name(notes['template'], default='')
            plan_type = str(notes.get('access_type', 'single')).strip().lower()
            if not template_name or plan_type not in ('single', 'lifetime'):
                return '', 200
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            stored_name, base_price, _is_prem = _resolve_template_pricing(cursor, template_name)
            if not stored_name or base_price is None:
                return '', 200
            final_price = base_price if plan_type == 'single' else base_price * 3
            expected_paise = int(round(final_price * 100))
            ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_paise, require_captured=require_cap)
            if not ok_entity:
                return '', 200
            fulfill_template_payment(conn, cursor, user_id, stored_name, plan_type, final_price, payment_id)
            _invalidate_user_ent_cache(user_id)
            templates_cache.clear()

        # Case 3: Top-Up Pack purchase (notes.pack + notes.user_id)
        elif notes.get('pack') and notes.get('user_id'):
            user_id = int(notes['user_id'])
            pack_id = str(notes['pack']).strip().lower()
            pack = TOPUP_PACKS.get(pack_id)
            if not pack:
                return '', 200
            expected_paise = int(round(pack['price'] * 100))
            ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_paise, require_captured=require_cap)
            if not ok_entity:
                return '', 200
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            fulfill_pack_payment(conn, cursor, user_id, pack_id, pack['price'], payment_id)
            _invalidate_user_ent_cache(user_id)
    except Exception as e:
        if conn:
            conn.rollback()
        print(f'Razorpay Webhook Error: {e}')
        return jsonify({'error': 'Webhook processing error'}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    return '', 200


@app.route('/api/create-pack-order', methods=['POST'])
@rate_limit(10, 60, key_func=user_or_ip_key)
def create_pack_order():
    if 'user_id' not in session:
        return jsonify({'error': 'Please login first'}), 401
    try:
        data = request.get_json(silent=True) or {}
        pack_id = str(data.get('pack_id') or '').strip().lower()
        pack = TOPUP_PACKS.get(pack_id)
        if not pack:
            return jsonify({'success': False, 'message': 'Invalid top-up pack.'}), 400
        amount_paise = int(round(pack['price'] * 100))
        if payments_sandbox_enabled():
            return jsonify({
                'success': True,
                'demo': True,
                'order_id': f"demo_pack_{session['user_id']}_{secrets.token_hex(4)}",
                'amount': amount_paise,
                'currency': 'INR',
                'pack_id': pack_id,
                'title': pack['title'],
            })
        if not razorpay_client:
            return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503
        order = razorpay_client.order.create(data={
            'amount': amount_paise,
            'currency': 'INR',
            'receipt': f"pack_{session['user_id']}_{secrets.token_hex(4)}",
            'notes': {'pack': pack_id, 'user_id': str(session['user_id'])},
        })
        return jsonify({
            'success': True,
            'order_id': order['id'],
            'amount': order['amount'],
            'currency': order.get('currency', 'INR'),
            'key_id': RAZORPAY_KEY_ID,
            'title': pack['title'],
        })
    except Exception as exc:
        print(f"Pack order error: {exc}")
        return jsonify({'success': False, 'message': 'Unable to create top-up order.'}), 500


@app.route('/api/verify-pack-payment', methods=['POST'])
@rate_limit(10, 60, key_func=user_or_ip_key)
def verify_pack_payment():
    if 'user_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401

    conn = None
    cursor = None
    try:
        data = request.get_json(silent=True) or {}
        order_id = str(data.get('razorpay_order_id') or '').strip()
        payment_id = str(data.get('razorpay_payment_id') or '').strip()

        if payments_sandbox_enabled() and (data.get('demo') or order_id.startswith('demo_pack_')):
            pack_id = str(data.get('pack_id') or '').strip().lower()
            pack = TOPUP_PACKS.get(pack_id)
            if not pack:
                return jsonify({'success': False, 'message': 'Invalid demo top-up order.'}), 400
            demo_tx = record_demo_pack(
                session['user_id'],
                pack_id,
                pack['price'],
                payment_id or f"demo_pay_{secrets.token_hex(4)}",
            )
            dispatch_demo_receipt_email(get_db_connection, get_safe_cursor, session['user_id'], demo_tx)
            return jsonify({
                'success': True,
                'demo': True,
                'saved_to_db': False,
                'saved_to_admin': False,
                'receipt_no': demo_tx['receipt_no'],
                'receipt_url': url_for('dashboard_receipt', tx_id=demo_tx['id']),
                'redirect_url': '/dashboard/billing',
                'message': f"Demo Top-Up Added ({pack['title']}) & Receipt Ready! (Not saved to Admin/DB)",
            })

        if not razorpay_client or not RAZORPAY_KEY_SECRET:
            return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503

        signature = str(data.get('razorpay_signature') or '').strip()
        if not verify_payment_signature_strict(RAZORPAY_KEY_SECRET, order_id, payment_id, signature):
            return jsonify({'success': False, 'message': 'Payment verification failed!'}), 400

        user_id = session['user_id']
        order = razorpay_client.order.fetch(order_id)
        payment = razorpay_client.payment.fetch(payment_id)
        notes = order.get('notes') or {}
        if str(notes.get('user_id')) != str(user_id):
            return jsonify({'success': False, 'message': 'Payment order does not belong to this account.'}), 403
        pack_id = str(notes.get('pack') or '').strip().lower()
        pack = TOPUP_PACKS.get(pack_id)
        if not pack:
            return jsonify({'success': False, 'message': 'Invalid top-up order.'}), 400
        expected_paise = int(round(pack['price'] * 100))
        if str(order.get('currency') or '').upper() != 'INR' or int(order.get('amount', 0)) != expected_paise:
            return jsonify({'success': False, 'message': 'Payment amount mismatch.'}), 400
        ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_paise, require_captured=False)
        if not ok_entity:
            return jsonify({'success': False, 'message': err_msg}), 400

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        newly_done = fulfill_pack_payment(conn, cursor, user_id, pack_id, pack['price'], payment_id)
        if newly_done:
            _invalidate_user_ent_cache(user_id)
        return jsonify({
            'success': True,
            'message': f"{pack['title']} added to your account!" if newly_done else 'Payment already processed.',
        })
    except Exception as exc:
        if conn:
            conn.rollback()
        print(f"Pack verification error: {exc}")
        return jsonify({'success': False, 'message': 'Payment verification failed.'}), 500
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# ==========================================
# 🔍 SEO ROUTES (Dynamic Sitemap for Render)
# ==========================================

@app.route('/robots.txt')
def robots_txt():
    lines = [
        "User-agent: GPTBot",
        "Allow: /",
        "",
        "User-agent: OAI-SearchBot",
        "Allow: /",
        "",
        "User-agent: ChatGPT-User",
        "Allow: /",
        "",
        "User-agent: ClaudeBot",
        "Allow: /",
        "",
        "User-agent: PerplexityBot",
        "Allow: /",
        "",
        "User-agent: CCBot",
        "Disallow: /",
        "",
        "User-agent: *",
        "Allow: /",
        "Disallow: /api/",
        "Disallow: /checkout",
        "",
        f"Sitemap: {SITE_URL}/sitemap.xml",
    ]
    return Response("\n".join(lines) + "\n", mimetype="text/plain")


@app.route('/templates/<role_slug>')
@guest_cached
def role_template_page(role_slug):
    from backend.services.seo_pages import ROLE_PAGES, get_role_page
    page = get_role_page(role_slug)
    if not page:
        abort(404)
    canonical_url = f"{SITE_URL}/templates/{page['slug']}"
    jsonld_collection = {
        "@context": "https://schema.org",
        "@type": "CollectionPage",
        "name": page["h1"],
        "description": page["meta_description"],
        "url": canonical_url,
        "publisher": {"@type": "Organization", "name": "ATS Resume Pro", "url": SITE_URL},
    }
    jsonld_breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL},
            {"@type": "ListItem", "position": 2, "name": "Resume Templates", "item": f"{SITE_URL}/templates"},
            {"@type": "ListItem", "position": 3, "name": page["role_name"], "item": canonical_url},
        ],
    }
    return render_template(
        'role_template.html',
        page=page,
        all_roles=ROLE_PAGES,
        canonical_url=canonical_url,
        jsonld_collection=jsonld_collection,
        jsonld_breadcrumb=jsonld_breadcrumb,
    )


@app.route('/compare/<cmp_slug>')
@guest_cached
def compare_page(cmp_slug):
    from backend.services.seo_pages import COMPARE_PAGES, get_compare_page
    page = get_compare_page(cmp_slug)
    if not page:
        abort(404)
    canonical_url = f"{SITE_URL}/compare/{page['slug']}"
    jsonld_app = {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": "ATS Resume Pro",
        "applicationCategory": "BusinessApplication",
        "operatingSystem": "Web",
        "url": canonical_url,
        "description": page["meta_description"],
        "offers": {
            "@type": "Offer",
            "price": "0",
            "priceCurrency": "INR",
            "availability": "https://schema.org/InStock",
            "url": f"{SITE_URL}/pricing",
        },
    }
    jsonld_breadcrumb = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL},
            {"@type": "ListItem", "position": 2, "name": "Pricing & Comparisons", "item": f"{SITE_URL}/pricing"},
            {"@type": "ListItem", "position": 3, "name": page["h1"], "item": canonical_url},
        ],
    }
    return render_template(
        'compare_page.html',
        page=page,
        all_compares=COMPARE_PAGES,
        canonical_url=canonical_url,
        jsonld_app=jsonld_app,
        jsonld_breadcrumb=jsonld_breadcrumb,
    )


@app.route('/llms.txt')
def llms_txt():
    content = f"""# ATS Resume Pro
> Free AI-powered ATS resume builder, cover letter generator, and interview prep platform.

## Core Tools
- [AI Resume Builder]({SITE_URL}/builder): Build and export ATS-friendly resumes in PDF, Word, and plain text.
- [ATS Resume Templates]({SITE_URL}/templates): Browse 15+ recruiter-approved, ATS-parseable resume designs.
- [AI Cover Letter Builder]({SITE_URL}/cover-letter): Generate tailored cover letters matching your resume template.
- [AI Interview Prep]({SITE_URL}/interview-prep): Practice STAR behavioral & technical interview questions with AI feedback.
- [Pricing]({SITE_URL}/pricing): Free tier plus Monthly (₹149), Yearly (₹799), and Lifetime (₹1,999) plans.

## Role-Specific Resume Guides
- [Fresher IT Resume Templates]({SITE_URL}/templates/fresher-it-resume): 1-page ATS resume layouts, capstone bullet formulas, and fresher IT skill checklists.
- [Software Engineer Resume Templates]({SITE_URL}/templates/software-engineer-resume): Clean backend, frontend, and full-stack ATS templates & engineering bullets.
- [Data Analyst Resume Templates]({SITE_URL}/templates/data-analyst-resume): SQL, Python, Power BI, and Tableau analyst keyword guides and ATS designs.
- [Product Manager Resume Templates]({SITE_URL}/templates/product-manager-resume): PRD, experimentation, and roadmap-focused PM/APM ATS resume templates.

## Builder Comparisons (Verified as of December 2026)
- [ATS Resume Pro vs Zety]({SITE_URL}/compare/ats-resume-pro-vs-zety): Feature and pricing comparison including free PDF/DOCX export vs subscriptions.
- [ATS Resume Pro vs Canva]({SITE_URL}/compare/ats-resume-pro-vs-canva): ATS text reading order and DOCX portability compared against graphic layouts.
- [Top Novoresume Alternatives]({SITE_URL}/compare/novoresume-alternatives): Comparison of page limits, DOCX export, and transparent lifetime/monthly options.

## Guides & Documentation
- [Career Blog]({SITE_URL}/blog): ATS optimization guides, keyword tips, and resume strategy.
- [Customer Reviews]({SITE_URL}/reviews): Verified feedback from job seekers using ATS Resume Pro.
- [Help Center]({SITE_URL}/help-center): Platform documentation and FAQs.
- [About ATS Resume Pro]({SITE_URL}/about): Company mission and product overview.
"""
    return Response(content, mimetype="text/plain; charset=utf-8")


# Only real, public, indexable pages. (/login, /careers, /press are excluded: login is private,
# careers/press are placeholder pages.)
SITEMAP_PAGES = [
    '/', '/builder', '/templates',
    '/templates/fresher-it-resume',
    '/templates/software-engineer-resume',
    '/templates/data-analyst-resume',
    '/templates/product-manager-resume',
    '/pricing',
    '/compare/ats-resume-pro-vs-zety',
    '/compare/ats-resume-pro-vs-canva',
    '/compare/novoresume-alternatives',
    '/cover-letter', '/cover-letter/templates', '/interview-prep', '/blog',
    '/reviews', '/about', '/contact-us', '/help-center', '/privacy-policy', '/terms-of-service', '/refund-policy'
]


@app.route('/sitemap.xml')
def sitemap_xml():
    def build():
        static_lastmod = datetime.fromtimestamp(_BOOT_VERSION).strftime('%Y-%m-%d')
        xml = ['<?xml version="1.0" encoding="UTF-8"?>',
               '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for page in SITEMAP_PAGES:
            xml.append(f'<url><loc>{SITE_URL}{page}</loc><lastmod>{static_lastmod}</lastmod></url>')
        try:
            ensure_blog_slugs()
            ready = blog_seo_ready()
            conn = get_db_connection()
            try:
                cursor = conn.cursor()
                if ready:
                    cursor.execute("SELECT id, slug, created_at, updated_at FROM blog_posts WHERE status = 'published' ORDER BY id DESC")
                else:
                    cursor.execute("SELECT id, created_at FROM blog_posts ORDER BY id DESC")
                posts = cursor.fetchall()
            finally:
                conn.close()
            for post in posts:
                changed = post.get("updated_at") or post.get("created_at")
                lastmod = f"<lastmod>{changed.strftime('%Y-%m-%d')}</lastmod>" if changed else ""
                xml.append(f'<url><loc>{SITE_URL}{blog_url(post)}</loc>{lastmod}</url>')
        except Exception as e:
            print(f"Sitemap blog error: {type(e).__name__}")
        xml.append('</urlset>')
        return '\n'.join(xml)
    return Response(page_cache.get('sitemap', build, ttl=3600), mimetype="application/xml")


# ==========================================
# 🔑 FORGOT PASSWORD & RESET ROUTES
# ==========================================
# Helper Function: Password Reset Email (Using Brevo API - Render Safe & Secure)
def send_password_reset_email(user_email, otp):
    # 👇 API Key ab direct .env file se aayegi
    BREVO_API_KEY = os.getenv("BREVO_API_KEY") 
    
    # Agar galti se .env me key missing hui to server crash nahi hoga
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px;">
        <h2 style="color: #4F46E5;">Password Reset Request</h2>
        <p>You recently requested to reset your password. Here is your 6-digit OTP:</p>
        <h1 style="background-color: #f3f4f6; padding: 10px; display: inline-block; letter-spacing: 5px;">{otp}</h1>
        <p>If you did not request a password reset, please ignore this email.</p>
    </div>
    """
    
    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email}],
        "subject": "Reset Your Password - ATS Resume Pro",
        "htmlContent": html_content
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code in [200, 201, 202]:
            return True
        else:
            print(f"🔥 Brevo API Error: {response.text}")
            return False
            
    except Exception as e:
        print(f"🔥 Network Error: {e}")
        return False
    
# ==========================================
# 📧 WELCOME EMAIL SENDER (Brevo API - Render Safe)
# ==========================================
def send_welcome_email(user_name, user_email):
    BREVO_API_KEY = os.getenv("BREVO_API_KEY")
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }

    # Clean Name Fallback
    display_name = user_name if user_name else "Professional"

    html_content = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 620px; margin: auto; border: 1px solid #e2e8f0; border-radius: 16px; overflow: hidden; background-color: #ffffff; color: #1e293b;">
        <!-- Header Banner -->
        <div style="background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%); padding: 36px 24px; text-align: center; color: #ffffff;">
            <h1 style="margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -0.5px;">ATS Resume Pro</h1>
            <p style="margin: 8px 0 0 0; font-size: 15px; opacity: 0.9;">Welcome to the next chapter of your career journey! 🚀</p>
        </div>

        <!-- Body Content -->
        <div style="padding: 32px 28px;">
            <p style="font-size: 17px; font-weight: 600; margin-top: 0; color: #0f172a;">Hi {display_name},</p>
            
            <p style="font-size: 15px; line-height: 1.6; color: #475569;">
                Welcome aboard! We’re thrilled to have you with us. Your account is now fully active, and you have instant access to our AI-powered career optimization tools designed to get you noticed by top recruiters.
            </p>

            <!-- Features Grid -->
            <div style="background-color: #f8fafc; border: 1px solid #edf2f7; border-radius: 12px; padding: 20px; margin: 24px 0;">
                <h3 style="margin-top: 0; font-size: 15px; color: #4338ca; text-transform: uppercase; letter-spacing: 0.5px;">What You Can Do Today:</h3>
                
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    📄 <b>High-ATS Templates:</b> Pick clean, recruiter-approved formats that pass automated screening with ease.
                </div>
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    🤖 <b>AI Resume Generator:</b> Craft tailored professional summaries and impact bullet points in seconds.
                </div>
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    ⚡ <b>Cover Letter Creator:</b> Generate customized cover letters matched directly to your target role.
                </div>
                <div style="font-size: 14px; line-height: 1.5;">
                    🎁 <b>Refer & Earn:</b> Invite friends from your dashboard to unlock premium templates for free!
                </div>
            </div>

            <!-- CTA Button -->
            <div style="text-align: center; margin: 32px 0;">
                <a href="{SITE_URL}/builder" target="_blank" style="background: linear-gradient(135deg, #4f46e5 0%, #6366f1 100%); color: #ffffff; padding: 15px 32px; text-decoration: none; border-radius: 10px; font-weight: 700; font-size: 16px; display: inline-block; box-shadow: 0 4px 14px rgba(79, 70, 229, 0.35);">
                    Build Your Resume Now →
                </a>
            </div>

            <p style="font-size: 14px; line-height: 1.6; color: #64748b; margin-bottom: 0;">
                Need help or have questions? Simply reply to this email or visit our <a href="{SITE_URL}/help-center" style="color: #4f46e5; text-decoration: none; font-weight: 600;">Help Center</a>. We're here to help you land your dream job!
            </p>
        </div>

        <!-- Footer -->
        <div style="background-color: #f1f5f9; padding: 20px 24px; text-align: center; font-size: 12px; color: #94a3b8; border-top: 1px solid #e2e8f0;">
            <p style="margin: 0 0 4px 0;">© {datetime.now().year} ATS Resume Builder Pro. All rights reserved.</p>
            <p style="margin: 0;">Empowering professionals to build interview-winning resumes.</p>
        </div>
    </div>
    """

    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email, "name": display_name}],
        "subject": "🎉 Welcome to ATS Resume Pro – Start Building Your Dream Resume!",
        "htmlContent": html_content
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        return response.status_code in [200, 201, 202]
    except Exception as e:
        print(f"🔥 Welcome Email Error: {e}")
        return False

# 1. Send OTP for Forgot Password
@app.route('/api/user/forgot-password', methods=['POST'])
@rate_limit(3, 600)
def forgot_password():
    data = request.get_json(silent=True) or {}
    email = str(data.get('email') or '').strip()

    if not email:
        return jsonify({'success': False, 'message': 'Email is required'}), 400

    # Anti-bombing: one reset mail per address per minute
    if not otp_guard.cooldown_ok('reset', email):
        return jsonify({'success': False, 'message': 'Please wait a minute before requesting another OTP.'}), 429

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT id FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        if not user:
            return jsonify({'success': False, 'message': 'No account found with this email!'}), 404

        otp = generate_secure_otp()

        # OTP is kept in the existing verification_code column; expiry + attempt limit live in otp_guard
        cursor.execute("UPDATE users SET verification_code = %s WHERE email = %s", (otp, email))
        conn.commit()
        otp_guard.start('reset', email, ttl=600)

        if send_password_reset_email(email, otp):
            return jsonify({'success': True, 'message': 'OTP sent to your email!'})
        return jsonify({'success': False, 'message': 'Failed to send email. Try again.'}), 500

    except Exception as e:
        print(f"Forgot password error: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'message': 'Something went wrong. Please try again.'}), 500
    finally:
        conn.close()

# 2. Verify OTP & Set New Password
@app.route('/api/user/reset-password', methods=['POST'])
@rate_limit(10, 600)
def reset_password():
    data = request.get_json(silent=True) or {}
    email = str(data.get('email') or '').strip()
    otp = str(data.get('otp') or '').strip()
    new_password = data.get('new_password')

    if not all([email, otp, new_password]):
        return jsonify({'success': False, 'message': 'All fields are required'}), 400

    valid_pw, pw_err = validate_password(str(new_password))
    if not valid_pw:
        return jsonify({'success': False, 'message': pw_err}), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("SELECT id, verification_code FROM users WHERE email = %s", (email,))
        user = cursor.fetchone()

        # valid only if: an OTP was issued in the last 10 min, < 5 wrong tries, and the code matches
        otp_ok = bool(
            user
            and otp_guard.is_active('reset', email)
            and otp_guard.same(user.get('verification_code'), otp)
        )
        if not otp_ok:
            otp_guard.register_failure('reset', email)
            return jsonify({'success': False, 'message': 'Invalid or expired OTP!'}), 400

        hashed_password = bcrypt.generate_password_hash(new_password).decode('utf-8')
        cursor.execute("""
            UPDATE users
            SET password_hash = %s, verification_code = NULL
            WHERE email = %s
        """, (hashed_password, email))
        conn.commit()
        otp_guard.finish('reset', email)
        return jsonify({'success': True, 'message': 'Password reset successfully! You can now login.'})

    except Exception as e:
        print(f"Reset password error: {type(e).__name__}: {e}")
        return jsonify({'success': False, 'message': 'Something went wrong. Please try again.'}), 500
    finally:
        conn.close()

# Cloudinary Configuration
cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True
)

# ==========================================
# 🔒 VERIFY SINGLE TEMPLATE ACCESS (SECURITY)
# ==========================================
from flask import request, jsonify
from security import check_user_template_access

@app.route('/api/check-template-access', methods=['POST'])
def check_template_access():
    data = request.json or {}
    template_name = str(data.get('template_name', '')).strip().lower()

    if not template_name:
        return jsonify({'has_access': True, 'is_premium': False})

    conn = get_db_connection()
    try:
        has_access, is_premium, reason, display_name = check_user_template_access(conn, template_name)
        
        return jsonify({
            'has_access': has_access,
            'is_premium': is_premium,
            'reason': reason,
            'template_name': display_name
        })
    except Exception as e:
        print(f"Access Check Error: {e}")
        return jsonify({'has_access': False, 'error': str(e)}), 500
    finally:
        conn.close()


from flask import request, jsonify, session, render_template

# 🟢 1. Review Submit Route (User Dashboard & Download Modal dono yahi call karenge)
@app.route('/api/reviews/submit', methods=['POST'])
def submit_review():
    if not session.get('user_id'):
        return jsonify({'success': False, 'message': 'Please login first'}), 401

    data = request.get_json(silent=True) or {}
    try:
        rating = int(data.get('rating', 5))
    except (TypeError, ValueError):
        rating = 0
    comment = str(data.get('comment', '')).strip()
    user_id = session.get('user_id')
    user_name = str(session.get('user_name') or 'Verified Candidate')[:100]

    if rating < 1 or rating > 5:
        return jsonify({'success': False, 'message': 'Rating must be between 1 and 5'}), 400
    if not comment:
        return jsonify({'success': False, 'message': 'Comment is required'}), 400
    comment = comment[:1000]

    # Moderation: new reviews stay hidden until approved in Admin > Reviews.
    # Set REVIEWS_AUTO_APPROVE=1 in env to publish instantly again.
    approved = 1 if os.getenv('REVIEWS_AUTO_APPROVE', '0') == '1' else 0

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # User already reviewed check
        cursor.execute("SELECT id FROM reviews WHERE user_id = %s", (user_id,))
        existing = cursor.fetchone()

        if existing:
            cursor.execute("""
                UPDATE reviews 
                SET rating = %s, comment = %s, is_approved = %s, created_at = NOW() 
                WHERE user_id = %s
            """, (rating, comment, approved, user_id))
        else:
            cursor.execute("""
                INSERT INTO reviews (user_id, user_name, rating, comment, is_approved, created_at)
                VALUES (%s, %s, %s, %s, %s, NOW())
            """, (user_id, user_name, rating, comment, approved))

        conn.commit()  # 🔴 Yeh commit hona compulsory hai!
        msg = 'Review live ho gaya!' if approved else 'Thanks! Your review will appear after approval.'
        return jsonify({'success': True, 'message': msg})

    except Exception as e:
        if conn: conn.rollback()
        print(f"Review submit error: {e}")
        return jsonify({'success': False, 'message': 'Could not save review. Please try again.'}), 500
    finally:
        cursor.close()
        conn.close()

# 🟢 1. Home Page Top 6 Reviews with Google Profile Pictures
@app.route('/api/reviews/recent', methods=['GET'])
def get_recent_reviews():
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        
        query = """
            SELECT 
                r.user_name, 
                r.rating, 
                r.comment, 
                r.created_at, 
                u.profile_pic
            FROM reviews r
            LEFT JOIN users u ON r.user_id = u.id
            WHERE r.is_approved = 1 OR r.is_approved IS TRUE
            ORDER BY r.id DESC
            LIMIT 6
        """
        cursor.execute(query)
        rows = cursor.fetchall()
        
        reviews = []
        for row in rows:
            # Safe row extraction: Dict Cursor ya Tuple Cursor dono chalenge
            if isinstance(row, dict):
                u_name = row.get('user_name') or 'Verified User'
                u_rating = int(row.get('rating') or 5)
                u_comment = row.get('comment') or ''
                created_val = row.get('created_at')
                pic_val = row.get('profile_pic')
            else:
                u_name = row[0] or 'Verified User'
                u_rating = int(row[1]) if row[1] else 5
                u_comment = row[2] or ''
                created_val = row[3]
                pic_val = row[4]

            # Date Formatting
            if hasattr(created_val, 'strftime'):
                formatted_date = created_val.strftime('%d %b %Y')
            elif created_val:
                formatted_date = str(created_val)[:10]
            else:
                formatted_date = 'Recent'

            # Profile Picture Fallback
            if pic_val and str(pic_val).startswith('http'):
                final_pic = pic_val
            else:
                final_pic = f"https://ui-avatars.com/api/?name={str(u_name).replace(' ', '+')}&background=4f46e5&color=fff&bold=true"

            reviews.append({
                'user_name': u_name,
                'rating': u_rating,
                'comment': u_comment,
                'date': formatted_date,
                'user_photo': final_pic
            })
            
        return jsonify({'success': True, 'reviews': reviews})
        
    except Exception as e:
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'reviews': [], 'error': str(e)}), 500
    finally:
        if cursor: cursor.close()
        if conn: conn.close()

def _fetch_approved_reviews(limit=None):
    """Load approved reviews from DB for both SSR (/reviews) and JSON API (/api/reviews/all)."""
    conn = None
    cursor = None
    reviews = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        sql = """
            SELECT r.user_name, r.rating, r.comment, r.created_at, u.profile_pic
            FROM reviews r
            LEFT JOIN users u ON r.user_id = u.id
            WHERE r.is_approved = 1 OR r.is_approved IS TRUE
            ORDER BY r.id DESC
        """
        if limit:
            sql += f" LIMIT {int(limit)}"
        cursor.execute(sql)
        rows = cursor.fetchall() or []
        for row in rows:
            if isinstance(row, dict):
                u_name = row.get('user_name') or 'Verified User'
                u_rating = int(row.get('rating') or 5)
                u_comment = row.get('comment') or ''
                created_val = row.get('created_at')
                pic_val = row.get('profile_pic')
            else:
                u_name = row[0] or 'Verified User'
                u_rating = int(row[1]) if row[1] else 5
                u_comment = row[2] or ''
                created_val = row[3]
                pic_val = row[4]

            if hasattr(created_val, 'strftime'):
                formatted_date = created_val.strftime('%d %b %Y')
                iso_date = created_val.strftime('%Y-%m-%d')
            elif created_val:
                formatted_date = str(created_val)[:10]
                iso_date = str(created_val)[:10]
            else:
                formatted_date = 'Recent'
                iso_date = ''

            if pic_val and str(pic_val).strip().startswith('http'):
                final_pic = str(pic_val).strip()
            else:
                final_pic = f"https://ui-avatars.com/api/?name={str(u_name).replace(' ', '+')}&background=0f766e&color=fff&bold=true"

            reviews.append({
                'user_name': u_name,
                'rating': u_rating,
                'comment': u_comment,
                'date': formatted_date,
                'iso_date': iso_date,
                'user_photo': final_pic,
            })
    except Exception as exc:
        print(f"Reviews fetch warning: {exc}")
    finally:
        if cursor: cursor.close()
        if conn: conn.close()
    return reviews


# 🟢 2. All Reviews Page Route with Google Profile Pictures
@app.route('/api/reviews/all', methods=['GET'])
def get_all_reviews():
    reviews = _fetch_approved_reviews()
    return jsonify({'success': True, 'reviews': reviews})


# 🟢 3. View All Reviews Page Route (Server-Rendered for Search & Speed)
@app.route('/reviews')
@guest_cached
def all_reviews_page():
    ssr_reviews = _fetch_approved_reviews(limit=20)
    review_count = len(ssr_reviews)
    avg_rating = round(sum(r['rating'] for r in ssr_reviews) / review_count, 1) if review_count else 0
    reviews_jsonld = None
    if review_count > 0:
        reviews_jsonld = {
            "@context": "https://schema.org",
            "@type": "SoftwareApplication",
            "name": "ATS Resume Pro",
            "applicationCategory": "BusinessApplication",
            "operatingSystem": "Web Browser",
            "url": f"{SITE_URL}/reviews",
            "aggregateRating": {
                "@type": "AggregateRating",
                "ratingValue": str(avg_rating),
                "reviewCount": str(review_count),
                "bestRating": "5",
                "worstRating": "1",
            },
            "review": [
                {
                    "@type": "Review",
                    "author": {"@type": "Person", "name": r['user_name']},
                    "reviewRating": {"@type": "Rating", "ratingValue": str(r['rating']), "bestRating": "5", "worstRating": "1"},
                    "reviewBody": r['comment'],
                    **({"datePublished": r['iso_date']} if r.get('iso_date') else {}),
                }
                for r in ssr_reviews[:10]
            ],
        }
    return render_template(
        'reviews.html',
        ssr_reviews=ssr_reviews,
        review_count=review_count,
        avg_rating=avg_rating,
        reviews_jsonld=reviews_jsonld,
    )

        
# 🟢 5. Admin Approve/Hide Toggle Route (/furqan panel ke liye)
@app.route('/api/admin/reviews/toggle', methods=['POST'])
@admin_required(super_only=False)
def admin_toggle_review():
    # (Old check `session.get('is_admin')` never matched: that key is never set anywhere,
    #  so approving/hiding reviews always failed. @admin_required above does the real check.)
    data = request.get_json(silent=True) or {}
    review_id = data.get('review_id')
    status = 1 if data.get('status') in (True, 1, '1', 'true', 'True') else 0
    try:
        review_id = int(review_id)
    except (TypeError, ValueError):
        return jsonify({'success': False, 'message': 'Invalid review id'}), 400

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("UPDATE reviews SET is_approved = %s WHERE id = %s", (status, review_id))
        conn.commit()
        return jsonify({'success': True, 'message': 'Review status updated instantly'})
    finally:
        conn.close()
        
# 1. Fetch all reviews for Admin Panel
@app.route('/api/admin/reviews/all', methods=['GET'])
@admin_required(super_only=False)
def admin_get_all_reviews():
    if 'admin_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("""
            SELECT r.id, r.user_id, r.user_name, r.rating, r.comment, r.is_approved, 
                   DATE_FORMAT(DATE_ADD(r.created_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_date,
                   u.email
            FROM reviews r
            LEFT JOIN users u ON r.user_id = u.id
            ORDER BY r.id DESC
        """)
        reviews = cursor.fetchall() or []
        return jsonify({'success': True, 'reviews': reviews})
    except Exception as e:
        print(f"Error fetching admin reviews: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        cursor.close()
        conn.close()

# 2. Delete abusive review permanently
# 🟢 Delete Abusive Review with Optional Warning Email
@app.route('/api/admin/reviews/delete/<int:review_id>', methods=['POST'])
@admin_required(super_only=False)
def admin_delete_review_with_warning(review_id):
    if 'admin_id' not in session:
        return jsonify({'error': 'Unauthorized'}), 401
    
    data = request.get_json(silent=True) or {}
    send_warning = data.get('send_warning', False)
    warning_reason = data.get('reason', 'Violation of community guidelines and vulgar content.').strip()

    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        # 1. Fetch user & review details before deletion
        cursor.execute("""
            SELECT r.id, r.comment, r.user_name, u.email 
            FROM reviews r
            LEFT JOIN users u ON r.user_id = u.id
            WHERE r.id = %s
        """, (review_id,))
        review_item = cursor.fetchone()

        if not review_item:
            return jsonify({'success': False, 'message': 'Review not found'}), 404

        target_email = review_item.get('email')
        target_name = review_item.get('user_name') or 'User'
        flagged_comment = review_item.get('comment')

        # 2. Warning Email via Brevo (agar checkbox checked ho aur email valid ho)
        if send_warning and target_email:
            BREVO_API_KEY = os.getenv("BREVO_API_KEY")
            if BREVO_API_KEY:
                mail_payload = {
                    "sender": {"name": "ATS Resume Pro Trust & Safety", "email": "atsresumepro01@gmail.com"},
                    "to": [{"email": target_email, "name": target_name}],
                    "subject": "⚠️ Policy Violation Warning: Your Review Has Been Removed",
                    "htmlContent": f"""
                        <div style="font-family: Arial, sans-serif; padding: 24px; color: #1e293b; max-width: 600px; border: 1px solid #e2e8f0; border-radius: 12px;">
                            <h2 style="color: #dc2626;">Content Removal Notice</h2>
                            <p>Hi <b>{target_name}</b>,</p>
                            <p>Your recent review submitted on <b>ATS Resume Pro</b> has been deleted by our moderation team due to a violation of our community standards.</p>
                            
                            <div style="background-color: #fef2f2; border-left: 4px solid #ef4444; padding: 12px; margin: 16px 0;">
                                <p style="margin: 0; font-size: 13px; color: #991b1b;"><b>Removed Content:</b><br>"{flagged_comment}"</p>
                            </div>
                            
                            <p><b>Reason for Action:</b><br>{warning_reason}</p>
                            <p style="font-size: 13px; color: #64748b; margin-top: 20px;">Continued violations may result in account suspension or loss of access to premium services.</p>
                        </div>
                    """
                }
                headers = {
                    "accept": "application/json",
                    "api-key": BREVO_API_KEY,
                    "content-type": "application/json"
                }
                try:
                    requests.post("https://api.brevo.com/v3/smtp/email", json=mail_payload, headers=headers, timeout=10)
                except Exception as mail_err:
                    print(f"Warning email dispatch failed: {mail_err}")

        # 3. Delete from reviews table
        cursor.execute("DELETE FROM reviews WHERE id = %s", (review_id,))
        conn.commit()

        return jsonify({'success': True, 'message': 'Review deleted successfully and user notified.'})

    except Exception as e:
        if conn: conn.rollback()
        print(f"Review delete error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    finally:
        cursor.close()
        conn.close()

def archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name):
    """Upload a generated resume PDF to Cloudinary (raw) and save its URL in user_downloaded_resumes."""
    if not user_id or not isinstance(pdf_bytes, (bytes, bytearray)) or not bytes(pdf_bytes).startswith(b'%PDF-'):
        return None
    if len(pdf_bytes) > 5 * 1024 * 1024:
        return None

    c_name = (os.getenv("CLOUDINARY_CLOUD_NAME") or "lvdqyicr").strip()
    c_key = (os.getenv("CLOUDINARY_API_KEY") or "").strip()
    c_secret = (os.getenv("CLOUDINARY_API_SECRET") or "").strip()
    if not c_key or not c_secret:
        print("⚠️ Cloudinary archive skipped: API credentials missing.")
        return None

    clean_title = re.sub(r'[<>]', '', str(resume_title or 'My Resume')).strip()[:120] or 'My Resume'
    clean_tpl = normalize_template_name(template_name, default='default')

    upload_result = cloudinary.uploader.upload(
        bytes(pdf_bytes),
        resource_type="raw",
        folder="user_resumes/",
        public_id=f"user_{user_id}_{int(time.time())}_{secrets.token_hex(3)}.pdf",
        cloud_name=c_name,
        api_key=c_key,
        api_secret=c_secret,
    )
    pdf_secure_url = upload_result.get('secure_url')
    public_id = upload_result.get('public_id')
    if not pdf_secure_url:
        raise RuntimeError("Cloudinary upload returned no secure_url")

    conn = get_db_connection()
    cursor = None
    try:
        cursor = get_safe_cursor(conn)
        cursor.execute("""
            INSERT INTO user_downloaded_resumes
            (user_id, resume_title, template_name, pdf_url, cloudinary_public_id, downloaded_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
        """, (user_id, clean_title, clean_tpl, pdf_secure_url, public_id))
        conn.commit()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    print(f"✅ Cloudinary Upload & DB Save SUCCESS: {pdf_secure_url}")
    return pdf_secure_url


def _archive_pdf_async(user_id, pdf_bytes, resume_title, template_name):
    """Background worker so builder PDF downloads return immediately without blocking on Cloudinary."""
    try:
        archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name)
    except Exception as exc:
        print(f"⚠️ Background Cloudinary PDF archive error: {exc}")


@app.route('/api/upload-downloaded-pdf', methods=['POST'])
@rate_limit(15, 600, key_func=user_or_ip_key)
def upload_downloaded_pdf():
    user_id = session.get('user_id')
    if not user_id:
        return jsonify({'success': False, 'message': 'User not authenticated'}), 401
    
    data = request.get_json(silent=True) or {}
    pdf_base64 = data.get('pdf_base64')
    template_name = normalize_template_name(data.get('template_name'), default='default')
    resume_title = re.sub(r'[<>]', '', str(data.get('title') or 'My Resume'))[:120]

    if not pdf_base64 or not isinstance(pdf_base64, str):
        return jsonify({'success': False, 'message': 'PDF payload missing'}), 400

    try:
        if 'base64,' in pdf_base64:
            pdf_base64 = pdf_base64.split('base64,', 1)[1]

        pdf_bytes = base64.b64decode(pdf_base64.strip(), validate=True)
        if len(pdf_bytes) > 5 * 1024 * 1024 or not pdf_bytes.startswith(b'%PDF-'):
            return jsonify({'success': False, 'message': 'Invalid or oversized PDF payload.'}), 400

        archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name)
        return jsonify({'success': True, 'message': 'Archived successfully'})

    except Exception as e:
        print(f"❌ EXACT PDF STORAGE CRASH: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500
    
    
from flask import send_from_directory

@app.route('/favicon.ico')
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, 'static', 'images'),
        'favicon.png', 
        mimetype='image/vnd.microsoft.icon'
    )
           
@app.route('/manifest.json')
def manifest():
    return app.send_static_file('manifest.json')

@app.route('/sw.js')
def sw():
    return app.send_static_file('sw.js')

# ==========================================
# 📦 MONTHLY RESUME ARCHIVER (NON-DESTRUCTIVE)
# ==========================================
import zipfile
from apscheduler.schedulers.background import BackgroundScheduler

def generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com"):
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        # 1. Pichhle 30 dinon ke downloaded resumes + user info fetch karo
        cursor.execute("""
            SELECT r.id, r.pdf_url, r.resume_title, r.template_name, r.downloaded_at, 
                   u.full_name, u.email
            FROM user_downloaded_resumes r
            JOIN users u ON r.user_id = u.id
            WHERE r.downloaded_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
            ORDER BY r.downloaded_at DESC
        """)
        records = cursor.fetchall()
        
        if not records:
            print("ℹ️ Monthly Backup: No new downloaded resumes found in last 30 days.")
            return False

        # 2. In-Memory ZIP File taiyar karo
        zip_buffer = io.BytesIO()
        csv_rows = ["User Name,Email,Template,Resume Title,Downloaded At,Cloudinary URL"]
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for idx, item in enumerate(records):
                user_name = str(item['full_name'] or 'User').strip().replace(' ', '_')
                doc_title = str(item['resume_title'] or 'Resume').strip().replace(' ', '_')
                pdf_filename = f"{user_name}_{doc_title}_{item['id']}.pdf"
                
                # Cloudinary se raw PDF stream karo
                try:
                    pdf_res = requests.get(item['pdf_url'], timeout=20)
                    if pdf_res.status_code == 200:
                        # Resumes folder me PDF add karo
                        zip_file.writestr(f"resumes/{pdf_filename}", pdf_res.content)
                        
                        # CSV Report row add karo
                        csv_rows.append(
                            f'"{item["full_name"]}","{item["email"]}","{item["template_name"]}","{item["resume_title"]}","{item["downloaded_at"]}","{item["pdf_url"]}"'
                        )
                except Exception as dl_err:
                    print(f"⚠️ Error packing PDF {item['id']}: {dl_err}")

            # Manifest CSV report ZIP ke andar root me add karo
            zip_file.writestr("Monthly_Users_Report.csv", "\n".join(csv_rows))

        zip_buffer.seek(0)
        zip_base64 = base64.b64encode(zip_buffer.read()).decode('utf-8')
        
        # 3. Brevo API ke zariye email par ZIP attach karke bhejo
        BREVO_API_KEY = os.getenv("BREVO_API_KEY")
        if not BREVO_API_KEY:
            print("❌ BREVO_API_KEY missing in .env!")
            return False

        current_month_str = datetime.now().strftime('%B %Y')
        payload = {
            "sender": {"name": "ATS Resume Archiver", "email": "atsresumepro01@gmail.com"},
            "to": [{"email": admin_email, "name": "Super Admin"}],
            "subject": f"📦 Monthly Resume Archive Backup - {current_month_str}",
            "htmlContent": f"""
                <div style="font-family: Arial, sans-serif; padding: 20px; color: #1e293b;">
                    <h2 style="color: #4f46e5;">Monthly Resumes Backup ({current_month_str})</h2>
                    <p>Attached is the full ZIP package containing all actual user resumes downloaded in the past 30 days.</p>
                    <ul>
                        <li><b>Total Downloaded Resumes:</b> {len(records)}</li>
                        <li><b>Spreadsheet:</b> <code>Monthly_Users_Report.csv</code> included inside ZIP</li>
                        <li><b>Cloudinary Status:</b> Intact & Active (No links broken)</li>
                    </ul>
                    <p style="color: #64748b; font-size: 12px; margin-top: 20px;">Automated scheduler generated from ATS Resume Pro.</p>
                </div>
            """,
            "attachment": [
                {
                    "name": f"Resumes_Backup_{datetime.now().strftime('%Y_%m')}.zip",
                    "content": zip_base64
                }
            ]
        }

        headers = {
            "accept": "application/json",
            "api-key": BREVO_API_KEY,
            "content-type": "application/json"
        }

        res = requests.post("https://api.brevo.com/v3/smtp/email", json=payload, headers=headers, timeout=60)
        
        if res.status_code in [200, 201, 202]:
            print(f"🎉 Monthly Archive successfully mailed to {admin_email}!")
            return True
        else:
            print(f"❌ Brevo Error ({res.status_code}): {res.text}")
            return False

    except Exception as e:
        print(f"❌ Monthly Archive System Error: {e}")
        return False
    finally:
        cursor.close()
        conn.close()


# ==========================================
# 🛡️ ATS RESUME SCANNER & AUDIT TOOL (AI-POWERED)
# ==========================================

import re



# ==========================================
# ⚡ SUPER-FAST ATS RESUME SCANNER (NO TIMEOUT)
# ==========================================
 
def build_resume_scan_fallback(extracted_text, target_role='', job_description='', score=20):
    text = extracted_text or ''
    lowered = text.lower()
    combined = f'{target_role} {job_description}'.lower()

    role_groups = {
        'Frontend Developer': ['html', 'css', 'javascript', 'react', 'vue', 'angular'],
        'Backend Developer': ['python', 'java', 'node.js', 'django', 'flask', 'api', 'sql'],
        'Data Analyst': ['python', 'sql', 'excel', 'tableau', 'power bi', 'statistics'],
        'DevOps Engineer': ['docker', 'kubernetes', 'aws', 'azure', 'jenkins', 'ci/cd'],
        'QA Engineer': ['selenium', 'testing', 'qa', 'test case', 'automation'],
        'UI/UX Designer': ['figma', 'user experience', 'wireframe', 'prototype', 'user interface']
    }
    role_scores = {
        role: sum(1 for keyword in keywords if keyword in lowered or keyword in combined)
        for role, keywords in role_groups.items()
    }
    inferred_role = target_role or max(role_scores, key=role_scores.get)
    if not target_role and not role_scores.get(inferred_role):
        inferred_role = 'Technology Professional'

    role_keywords = role_groups.get(inferred_role, [])
    matched = [keyword for keyword in role_keywords if keyword in lowered]
    missing = [keyword for keyword in role_keywords if keyword not in lowered]
    email = re.search(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', text)
    phone = re.search(r'(?:\+?\d[\d\s().-]{7,}\d)', text)
    first_lines = [line.strip() for line in text.splitlines() if line.strip()]
    full_name = first_lines[0] if first_lines and len(first_lines[0].split()) <= 5 else ''
    summary = (
        f'This resume shows evidence for {inferred_role} based on {len(matched)} relevant keyword(s). '
        f'It contains approximately {len(text)} extracted characters. '
        f'The strongest demonstrated areas are {", ".join(matched[:4]) or "not yet clear"}. '
        f'Add measurable achievements and verify the missing requirements before applying.'
    )
    recommendations = [
        f'Add verified {keyword} experience to Skills or Projects.' for keyword in missing[:4]
    ]
    if not recommendations:
        recommendations.append('Add measurable results to your experience bullets.')

    return {
        'ats_score': score,
        'summary_verdict': summary,
        'inferred_role': inferred_role,
        'job_fit_percent': min(95, max(15, score + len(matched) * 5)),
        'job_fit_verdict': f'{inferred_role} fit is estimated from the uploaded resume. {len(matched)} relevant skill(s) were found and {len(missing)} should be strengthened.',
        'matched_strengths': matched or ['Resume text was extracted, but role-specific strengths were not clear.'],
        'missing_requirements': missing or ['Quantified achievements and role-specific evidence'],
        'recommended_additions': recommendations,
        'application_advice': 'This is an evidence-based estimate, not a hiring guarantee. Apply after addressing the listed gaps.',
        'formatting_status': 'Needs review',
        'section_scores': {
            'contact': 80 if email else 25,
            'summary': 70 if len(text) > 400 else 30,
            'skills': min(95, 35 + len(matched) * 10),
            'experience': 75 if 'experience' in lowered or 'work' in lowered else 30,
            'education': 75 if any(word in lowered for word in ('education', 'university', 'degree')) else 30,
            'formatting': min(95, score)
        },
        'ats_checklist': [
            {'label': 'Contact information', 'status': 'pass' if email else 'fail', 'detail': 'Email detected.' if email else 'No email address was detected.'},
            {'label': 'Phone number', 'status': 'pass' if phone else 'warning', 'detail': 'Phone number detected.' if phone else 'Add a reachable phone number.'},
            {'label': 'Role keywords', 'status': 'pass' if matched else 'warning', 'detail': f'{len(matched)} relevant keyword(s) found for {inferred_role}.'},
            {'label': 'Quantified achievements', 'status': 'warning', 'detail': 'Add numbers, percentages, scale, or time saved to experience bullets.'}
        ],
        'critical_issues': [{'issue': 'Resume-specific improvements', 'suggestion': item} for item in recommendations[:3]],
        'missing_keywords': missing[:8],
        'keyword_evidence': [
            {'keyword': keyword, 'status': 'present', 'where': 'Extracted resume text', 'suggestion': 'Keep this evidence specific in the relevant section.'}
            for keyword in matched
        ] + [
            {'keyword': keyword, 'status': 'missing', 'where': 'Not detected', 'suggestion': f'Add {keyword} only if you have real experience.'}
            for keyword in missing[:8]
        ],
        'rewrite_suggestions': {
            'summary': summary,
            'skills': ', '.join(matched + missing[:4]) or 'Add verified role-specific skills.'
        },
        'resume_data': {
            'personal': {'fullName': full_name, 'jobTitle': inferred_role, 'email': email.group(0) if email else '', 'phone': phone.group(0) if phone else '', 'location': '', 'summary': summary, 'linkedin': '', 'github': '', 'portfolio': ''},
            'education': [], 'experience': [], 'projects': [], 'skills': {'technical': ', '.join(matched), 'soft': '', 'tools': ''},
            'extraInfo': ([{'title': 'Imported Resume Content', 'category': 'Other', 'desc': text[:12000]}] if text else []),
            'certifications': []
        },
        'bullet_improvements': []
    }

def scan_resume_pdf():
    if 'resume_pdf' not in request.files:
        return jsonify({'success': False, 'message': 'PDF file missing'}), 400
    
    file = request.files['resume_pdf']
    if not file or not file.filename.lower().endswith('.pdf'):
        return jsonify({'success': False, 'message': 'Only valid PDF files are allowed.'}), 400

    if not API_KEY or len(API_KEY) < 10:
        return jsonify({'success': False, 'message': 'API Key missing in environment.'}), 500

    try:
        pdf_bytes = file.read()
        if len(pdf_bytes) == 0:
            return jsonify({'success': False, 'message': 'Uploaded PDF file is empty.'}), 400

        target_role = request.form.get('target_role', '').strip()
        job_description = request.form.get('job_description', '').strip()

        # ⚡ 1. FAST ATTEMPT: Text Extraction First
        extracted_text = ""
        try:
            pdf_reader = PdfReader(io.BytesIO(pdf_bytes))
            for page in pdf_reader.pages:
                t = page.extract_text()
                if t:
                    extracted_text += t + "\n"
            extracted_text = extracted_text.strip()
        except Exception as read_err:
            print(f"Text extract warning: {read_err}")
            extracted_text = ""

        # Content-based fallback score used only when the AI response cannot be parsed.
        text_lower = extracted_text.lower()
        score_parts = [
            min(20, 5 if re.search(r'@[\w.-]+\.[a-z]{2,}', text_lower) else 0),
            min(20, 10 if any(word in text_lower for word in ('experience', 'work history')) else 0),
            min(20, 10 if 'skills' in text_lower else 0),
            min(20, 10 if any(word in text_lower for word in ('education', 'university', 'degree')) else 0),
            min(20, 10 if len(extracted_text) >= 1200 else 5 if len(extracted_text) >= 500 else 0)
        ]
        fallback_score = max(15, min(95, sum(score_parts) + (10 if len(extracted_text) >= 2000 else 0)))

        # Optimized Prompt Schema
        system_instruction = f"""
You are an expert ATS Auditor and Technical Recruiter.
Analyze this resume for the target role: "{target_role or 'No target role provided; infer the best-fit role or roles from the resume.'}".

Strictly return ONLY a valid, parseable JSON object with no trailing commas, no unescaped quotes, matching this exact structure:
{{
    "ats_score": 0,
    "summary_verdict": "A clear 4-6 sentence explanation of the resume quality, strongest evidence, main risks, and what the user should do next.",
    "inferred_role": "Best matching role inferred from the resume, or the provided target role.",
    "job_fit_percent": 78,
    "job_fit_verdict": "Good potential, but improve the listed gaps before applying.",
    "matched_strengths": ["Relevant experience", "Required technical skills"],
    "missing_requirements": ["A requirement not demonstrated in the resume"],
    "recommended_additions": ["Add a quantified achievement", "Add a relevant keyword only if truthful"],
    "application_advice": "Apply after addressing the highest-impact gaps.",
    "resume_data": {{
        "personal": {{"fullName": "", "jobTitle": "", "email": "", "phone": "", "location": "", "summary": "", "linkedin": "", "github": "", "portfolio": ""}},
        "education": [], "experience": [], "projects": [],
        "skills": {{"technical": "", "soft": "", "tools": ""}},
        "extraInfo": [], "certifications": []
    }},
    "formatting_status": "Pass",
    "section_scores": {{"contact": 90, "summary": 80, "skills": 85, "experience": 78, "education": 88, "formatting": 82}},
    "ats_checklist": [
        {{"label": "Contact information", "status": "pass", "detail": "Email and phone are easy to find."}},
        {{"label": "Standard headings", "status": "warning", "detail": "Use common headings such as Experience and Skills."}}
    ],
    "critical_issues": [
        {{"issue": "Brief issue title", "suggestion": "Clear action to fix"}}
    ],
    "missing_keywords": ["Keyword1", "Keyword2", "Tool1", "Framework1"],
    "keyword_evidence": [
        {{"keyword": "Docker", "status": "missing", "where": "Not found", "suggestion": "Add Docker to Skills or a relevant project bullet."}}
    ],
    "rewrite_suggestions": {{
        "summary": "An improved professional summary tailored to the target role.",
        "skills": "A prioritized skills line using the strongest relevant keywords."
    }},
    "bullet_improvements": [
        {{
            "original": "Weak bullet point from resume",
            "improved": "High impact quantified rewrite"
        }}
    ]
}}

Return 5-8 checklist items, one keyword_evidence item for every important missing or matched keyword, useful rewrite text, and a complete resume_data object populated from the uploaded resume. Calculate ats_score from the actual evidence in the resume; do not reuse the example values above.
If no target role or job description is provided, infer the best-fit role(s) from the resume and explain what skills or evidence would improve the user's chances. Never guarantee employment; describe the fit as an estimate based only on the supplied resume.
"""

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={API_KEY}"

        # ⚡ 2. Payload Construction
        job_context = f"\n\nTARGET JOB DESCRIPTION:\n{job_description[:5000]}" if job_description else ''

        if len(extracted_text) > 40:
            print("🚀 Using Fast Text-based Analysis (Super Fast)")
            # Clean text to prevent breaking strings in prompt
            safe_text = extracted_text[:4000].replace('"', "'")
            prompt_content = f"{system_instruction}\n\nRESUME CONTENT:\n{safe_text}{job_context}"
            payload = {
                "contents": [
                    {
                        "parts": [{"text": prompt_content}]
                    }
                ],
                "generation_config": {
                    "temperature": 0.2,
                    "max_output_tokens": 4096,
                    "response_mime_type": "application/json"
                }
            }
        else:
            print("🖼️ Using Vision PDF Analysis (Image/Canvas PDF fallback)")
            pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": system_instruction + job_context},
                            {
                                "inline_data": {
                                    "mime_type": "application/pdf",
                                    "data": pdf_base64
                                }
                            }
                        ]
                    }
                ],
                "generation_config": {
                    "temperature": 0.2,
                    "max_output_tokens": 4096,
                    "response_mime_type": "application/json"
                }
            }

        # ⚡ 3. Request execution
        response = requests.post(url, json=payload, timeout=60)

        if response.status_code != 200:
            print(f"Gemini API Error ({response.status_code}): {response.text}")
            return jsonify({'success': False, 'message': 'AI service busy. Please retry.'}), 500

        result = response.json()
        candidates = result.get('candidates', [])
        if not candidates:
            return jsonify({'success': False, 'message': 'No analysis generated.'}), 500

        raw_ai_text = candidates[0].get('content', {}).get('parts', [{}])[0].get('text', '').strip()

        # Clean JSON String safely
        cleaned = raw_ai_text
        if cleaned.startswith("```json"): 
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"): 
            cleaned = cleaned[3:]
        if cleaned.endswith("```"): 
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        # JSON Extractor Regex
        match = re.search(r'\{.*\}', cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)

        # 🛡️ Safe JSON Parser with Fallback
        try:
            audit_data = json.loads(cleaned)
        except json.JSONDecodeError:
            # Fallback agar unescaped character ho
            cleaned_safe = re.sub(r'[\r\n\t]', ' ', cleaned)
            try:
                audit_data = json.loads(cleaned_safe)
            except Exception:
                audit_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)

        # Guard against the model returning the old example/demo response unchanged.
        generic_verdict = 'Your resume has been parsed successfully and shows strong core skills aligned with the target role.'
        summary_text = str(audit_data.get('summary_verdict') or '').lower()
        if audit_data.get('summary_verdict') == generic_verdict or audit_data.get('job_fit_percent') == 72 or ('parsed successfully' in summary_text and 'strong core skills' in summary_text):
            audit_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)

        resume_data = audit_data.get('resume_data')
        def has_resume_values(value):
            if isinstance(value, dict):
                return any(has_resume_values(item) for item in value.values())
            if isinstance(value, list):
                return any(has_resume_values(item) for item in value)
            return bool(str(value or '').strip())

        structured_sections = ('education', 'experience', 'projects', 'extraInfo', 'certifications')
        has_structured_content = isinstance(resume_data, dict) and (
            any(resume_data.get(section) for section in structured_sections)
            or has_resume_values(resume_data.get('skills', {}))
        )
        if not isinstance(resume_data, dict) or not has_resume_values(resume_data) or not has_structured_content:
            fallback_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)
            audit_data['resume_data'] = fallback_data['resume_data']

        return jsonify({'success': True, 'audit': audit_data})

    except requests.exceptions.Timeout:
        print("❌ Request Timed Out with Gemini")
        return jsonify({
            'success': False, 
            'message': 'AI analysis took longer than expected. Please retry.'
        }), 504

    except Exception as e:
        print(f"❌ Scan Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500
    

from pypdf import PdfReader
from docx import Document
# ==========================================================
# 🚀 100% BULLETPROOF JSON PARSER (STRICT=FALSE)
# ==========================================================
# ==========================================================
# 🚀 100% BULLETPROOF JSON REPAIR & AI CALLER ENGINE
# ==========================================================
def repair_and_parse_json(raw_text):
    if not raw_text:
        return None

    text = str(raw_text).strip()
    
    # 1. Clean Markdown
    if text.startswith("```json"): text = text[7:]
    elif text.startswith("```"): text = text[3:]
    if text.endswith("```"): text = text[:-3]
    text = text.strip()

    first_brace = text.find('{')
    if first_brace == -1:
        return None
    text = text[first_brace:]

    # 2. Direct parse attempt (strict=False)
    try:
        return json.loads(text, strict=False)
    except Exception:
        pass

    # 3. Handle Truncated JSON (Auto-Close Strings, Arrays & Objects)
    cleaned = text
    # Agar trailing unterminated quote ho
    quote_count = cleaned.count('"') - cleaned.count(r'\"')
    if quote_count % 2 != 0:
        cleaned += '"'

    # Auto balance brackets
    open_brackets = cleaned.count('[') - cleaned.count(']')
    open_braces = cleaned.count('{') - cleaned.count('}')

    cleaned += ']' * max(0, open_brackets)
    cleaned += '}' * max(0, open_braces)

    try:
        return json.loads(cleaned, strict=False)
    except Exception:
        pass

    # 4. Aggressive Regex Sanitization
    try:
        sanitized = re.sub(r'[\r\n\t]+', ' ', cleaned)
        sanitized = re.sub(r',\s*([\]}])', r'\1', sanitized) # Remove trailing commas
        return json.loads(sanitized, strict=False)
    except Exception as e:
        print(f"⚠️ JSON repair failed completely: {e}")
        return None


def call_gemini_json(prompt, max_tokens=8192):
    clean_key = str(API_KEY or '').strip()
    if not clean_key or len(clean_key) < 10:
        print("❌ API_KEY missing or invalid in call_gemini_json")
        return None

    # 🟢 DIRECT CLEAN URL (No markdown brackets or parentheses)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={clean_key}"

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generation_config": {
            "temperature": 0.1,
            "max_output_tokens": max_tokens,
            "response_mime_type": "application/json"
        }
    }
    headers = {"Content-Type": "application/json"}
    
    try:
        res = requests.post(url, json=payload, headers=headers, timeout=75)
        if res.status_code == 200:
            result = res.json()
            candidates = result.get('candidates', [])
            if candidates:
                return candidates[0].get('content', {}).get('parts', [{}])[0].get('text', '')
        else:
            print(f"Gemini API Error: {res.status_code} - {res.text}")
    except Exception as e:
        print(f"Gemini Call Failed: {e}")
    return None

@app.route('/api/import-and-audit-resume', methods=['POST'])
@rate_limit(6, 600)   # free tool stays open to guests, but limited per visitor
def import_and_audit_resume():
    if 'resume_file' not in request.files:
        return jsonify({'success': False, 'message': 'No file uploaded'}), 400

    file = request.files['resume_file']
    filename = file.filename.lower()
    extracted_text = ""
    extracted_photo_base64 = ""

    try:
        # 1. Text & Profile Photo Extraction
        if filename.endswith('.pdf'):
            reader = PdfReader(file)
            for page in reader.pages:
                t = page.extract_text()
                if t:
                    extracted_text += t + "\n"

            # Profile Photo Extraction
            try:
                if len(reader.pages) > 0:
                    first_page = reader.pages[0]
                    if hasattr(first_page, 'images') and first_page.images:
                        for img in first_page.images:
                            img_bytes = img.data
                            if len(img_bytes) > 3072:
                                mime_ext = "png" if img.name.lower().endswith('.png') else "jpeg"
                                b64_str = base64.b64encode(img_bytes).decode('utf-8')
                                extracted_photo_base64 = f"data:image/{mime_ext};base64,{b64_str}"
                                print(f"✅ Extracted profile image ({len(img_bytes)} bytes)")
                                break
            except Exception as img_err:
                print(f"⚠️ Image extraction note: {img_err}")

        elif filename.endswith('.docx'):
            doc = Document(file)
            extracted_text = "\n".join([p.text for p in doc.paragraphs if p.text])
        else:
            return jsonify({'success': False, 'message': 'Please upload PDF or DOCX format'}), 400

        extracted_text = extracted_text.strip()
        if not extracted_text:
            return jsonify({'success': False, 'message': 'Could not extract readable text.'}), 400

        clean_text = extracted_text[:8000].replace('"', "'").replace('\\', ' ')

        # 2. Optimized Prompt (Short & concise mistakes to prevent token cut-off)
        prompt = f"""You are an ATS Resume Parser and Auditor.
Extract resume content into JSON and provide an ATS score (0-100) and top 3 short mistake descriptions.

RESUME CONTENT:
{clean_text}

Return strictly a valid JSON matching this schema:
{{
    "ats_score": 75,
    "is_ats_friendly": true,
    "mistakes": [
        "Short mistake 1",
        "Short mistake 2",
        "Short mistake 3"
    ],
    "raw_data": {{
        "personal": {{
            "fullName": "",
            "jobTitle": "",
            "email": "",
            "phone": "",
            "location": "",
            "linkedin": "",
            "github": "",
            "portfolio": "",
            "summary": ""
        }},
        "education": [
            {{"school": "", "degree": "", "field": "", "year": "", "desc": ""}}
        ],
        "experience": [
            {{"company": "", "position": "", "start": "", "end": "", "desc": ""}}
        ],
        "projects": [
            {{"name": "", "tech": "", "desc": ""}}
        ],
        "skills": {{
            "technical": "",
            "soft": "",
            "tools": ""
        }},
        "certifications": [
            {{"name": "", "org": "", "date": "", "id": ""}}
        ]
    }}
}}"""

        # 3. AI Execution with 8192 Tokens
        raw_response = call_gemini_json(prompt, max_tokens=8192)
        parsed_data = repair_and_parse_json(raw_response)

        # 4. Fallback if AI fails
        if not parsed_data or not isinstance(parsed_data, dict) or not parsed_data.get('raw_data'):
            print("⚠️ Running Regex fallback extractor...")
            email_match = re.search(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', extracted_text)
            phone_match = re.search(r'(?:\+?\d[\d\s().-]{8,}\d)', extracted_text)
            lines = [l.strip() for l in extracted_text.splitlines() if l.strip()]
            
            cand_name = lines[0] if lines and len(lines[0].split()) <= 4 else "Candidate Name"
            cand_title = lines[1] if len(lines) > 1 and len(lines[1].split()) <= 5 else "Software Professional"

            parsed_data = {
                "ats_score": 70,
                "is_ats_friendly": True,
                "mistakes": [
                    "Resume bullet points lack quantifiable impact metrics.",
                    "Skills section needs to include more targeted technical keywords.",
                    "Summary should be specifically tailored to the target role."
                ],
                "raw_data": {
                    "personal": {
                        "fullName": cand_name,
                        "jobTitle": cand_title,
                        "email": email_match.group(0) if email_match else "",
                        "phone": phone_match.group(0) if phone_match else "",
                        "location": "",
                        "linkedin": "",
                        "github": "",
                        "portfolio": "",
                        "summary": extracted_text[:350]
                    },
                    "education": [],
                    "experience": [],
                    "projects": [],
                    "skills": {"technical": "", "soft": "", "tools": ""},
                    "certifications": []
                }
            }

        # 5. Build AI Improved Data
        raw = parsed_data.get("raw_data", {})
        improved = json.loads(json.dumps(raw))
        job_t = improved.get("personal", {}).get("jobTitle") or "Software Professional"
        improved["personal"]["summary"] = f"Results-driven {job_t} with demonstrated experience in designing scalable architectures, streamlining development workflows, and delivering high-impact solutions."
        
        # Mirror sections
        for sec in ['education', 'experience', 'projects', 'certifications']:
            if not improved.get(sec) and raw.get(sec):
                improved[sec] = raw[sec]
        if not improved.get("skills", {}).get("technical") and raw.get("skills", {}).get("technical"):
            improved["skills"] = raw["skills"]

        # Attach Photo
        if extracted_photo_base64:
            if "raw_data" in parsed_data and "personal" in parsed_data["raw_data"]:
                parsed_data["raw_data"]["personal"]["profilePhoto"] = extracted_photo_base64
            if "personal" in improved:
                improved["personal"]["profilePhoto"] = extracted_photo_base64

        parsed_data["improved_data"] = improved

        return jsonify({
            'success': True, 
            'data': parsed_data,
            'extracted_photo': extracted_photo_base64
        })

    except Exception as e:
        print(f"❌ Resume import error: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({'success': False, 'message': str(e)}), 500
         
# 🟢 Instant Test Trigger Route (Testing ke liye)
@app.route('/api/admin/trigger-monthly-backup', methods=['POST'])
@admin_required(super_only=True)
def trigger_monthly_backup():
    if 'admin_id' not in session:
        return jsonify({'success': False, 'message': 'Unauthorized'}), 401
        
    success = generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com")
    if success:
        return jsonify({'success': True, 'message': 'ZIP archive sent to merajmohammed00123@gmail.com successfully!'})
    else:
        return jsonify({'success': False, 'message': 'Backup failed or no records in last 30 days.'}), 500

# 🟢 Scheduler Initialization (Har mahine ki 1st date ko chalega)
try:
    scheduler = BackgroundScheduler()
    # Har mahine ki 1st tareekh ko raat 12:00 baje run hoga
    scheduler.add_job(
        func=lambda: generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com"),
        trigger="cron",
        day=1,
        hour=0,
        minute=0
    )
    scheduler.start()
    print("⏰ Monthly Resume Archiver Scheduler started (1st of every month)!")
except Exception as sched_err:
    print(f"⚠️ Scheduler init warning: {sched_err}")


    
# ==========================================
# 🟢 APP RUNNER
# ==========================================
if __name__ == '__main__':
    print("🚀 ATS Resume Builder Pro - Multi Page Version")
    if API_KEY and API_KEY != 'your-google-api-key-here':
        print("🔑 GOOGLE_API_KEY Status: LOADED")
    else:
        print("⚠️  GOOGLE_API_KEY Status: MISSING (Check .env file)")
    app.run(debug=True, host='0.0.0.0', port=int(os.environ.get('PORT', 5000)))