"""Central configuration constants, environment loading, and Flask app settings."""
import os
from urllib.parse import urlparse
from dotenv import load_dotenv

load_dotenv()

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_URL = os.getenv("SITE_URL", "https://atsresumepro.onrender.com").rstrip("/")

API_KEY = os.getenv("GOOGLE_API_KEY")
if API_KEY:
    print(f"✅ GOOGLE_API_KEY Found! (Length: {len(API_KEY)})")
else:
    print("❌ GOOGLE_API_KEY NOT Found! Please check your .env file.")
    API_KEY = "your-google-api-key-here"

RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")

RESUME_TEMPLATES = [
    "default", "modern", "classic", "minimal", "creative",
    "professional", "elegant", "emerald", "executive", "bold", "compact",
    "stylish", "infographic", "luxury", "clean", "simple",
]

ADMIN_PW_MIN_LEN = 8
ADMIN_PW_MAX_LEN = 72
BLOCKED_USER_STATUSES = {"banned", "suspended"}

DISPOSABLE_DOMAINS = {
    "tempmail.com", "10minutemail.com", "guerrillamail.com", "mailinator.com",
    "trashmail.com", "yopmail.com", "sharklasers.com", "dispostable.com",
    "getnada.com", "crazymailing.com", "fakemailgenerator.com", "dropmail.me",
}

CORS_ORIGINS = [
    o.strip()
    for o in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:5000,http://127.0.0.1:5000,https://atsresumepro.onrender.com",
    ).split(",")
    if o.strip()
]

ALLOWED_ORIGIN_HOSTS = {
    urlparse(o.strip()).netloc.lower()
    for o in (os.getenv("CORS_ORIGINS", "") + "," + SITE_URL).split(",")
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

SENSITIVE_HTML_PREFIXES = ("/dashboard", "/checkout", "/login", "/furqan", "/admin", "/interview-prep")
MAINT_ALLOWED_PREFIXES = ("/static/", "/furqan", "/admin", "/api/admin/")
NOINDEX_PREFIXES = (
    "/login", "/logout", "/auth/", "/callback/", "/dashboard", "/checkout", "/payment/", "/api/",
    "/furqan", "/admin", "/careers", "/press",
)

SITEMAP_PAGES = [
    "/", "/builder", "/templates",
    "/templates/fresher-it-resume",
    "/templates/software-engineer-resume",
    "/templates/data-analyst-resume",
    "/templates/product-manager-resume",
    "/pricing",
    "/compare/ats-resume-pro-vs-zety",
    "/compare/ats-resume-pro-vs-canva",
    "/compare/novoresume-alternatives",
    "/cover-letter", "/cover-letter/templates", "/interview-prep", "/blog",
    "/tools",
    "/tools/ats-resume-checker",
    "/tools/jd-keyword-matcher",
    "/tools/pdf-ats-reader",
    "/tools/action-verbs",
    "/tools/readability-checker",
    "/tools/bullet-rewriter",
    "/tools/linkedin-optimizer",
    "/tools/recruiter-email-generator",
    "/tools/ai-resume-tailor",
    "/tools/salary-negotiation",
    "/reviews", "/about", "/contact-us", "/help-center", "/privacy-policy", "/terms-of-service", "/refund-policy",
]


def configure_app(app):
    """Apply core Flask security, session, DB defaults, and proxy settings."""
    secret = os.getenv("FLASK_SECRET_KEY")
    if not secret:
        raise RuntimeError("FLASK_SECRET_KEY is required in production")

    app.config["SECRET_KEY"] = secret
    app.config["SESSION_COOKIE_NAME"] = "ats_session"
    app.config["SESSION_COOKIE_HTTPONLY"] = True
    app.config["SESSION_COOKIE_SECURE"] = (
        os.getenv("FLASK_ENV", "").lower() == "production" or os.getenv("RENDER") == "true"
    )
    app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
    app.config["PERMANENT_SESSION_LIFETIME"] = 60 * 60 * 24 * 7
    app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024

    app.config["MYSQL_HOST"] = "127.0.0.1"
    app.config["MYSQL_PORT"] = 3306
    app.config["MYSQL_USER"] = "root"
    app.config["MYSQL_PASSWORD"] = ""
    app.config["MYSQL_DB"] = "ats_resume_db"
    app.config["MYSQL_CURSORCLASS"] = "DictCursor"

    if os.getenv("RENDER") == "true":
        from werkzeug.middleware.proxy_fix import ProxyFix
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=0, x_proto=1, x_host=0, x_prefix=0)
