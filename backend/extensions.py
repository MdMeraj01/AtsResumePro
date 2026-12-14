"""Shared Flask extensions, OAuth providers, Razorpay client, Cloudinary, and TTL caches."""
import os
import time
import cloudinary
import razorpay
from authlib.integrations.flask_client import OAuth
from flask_bcrypt import Bcrypt
from flask_cors import CORS

from backend import config
from backend.utils import perf_utils

BOOT_VERSION = int(time.time())

page_cache = perf_utils.TTLCache(ttl=1800)
blog_cache = perf_utils.TTLCache(ttl=60)
templates_cache = perf_utils.TTLCache(ttl=60)
user_ent_cache = perf_utils.TTLCache(ttl=20)
maintenance_cache = perf_utils.TTLCache(ttl=60)

bcrypt = Bcrypt()
oauth = OAuth()
google = None

razorpay_client = None
if config.RAZORPAY_KEY_ID and config.RAZORPAY_KEY_SECRET:
    razorpay_client = razorpay.Client(auth=(config.RAZORPAY_KEY_ID, config.RAZORPAY_KEY_SECRET))
    print("✅ Razorpay Keys Loaded Successfully!")
else:
    print("⚠️ WARNING: Razorpay Keys not found in environment variables.")

cloudinary.config(
    cloud_name=os.getenv("CLOUDINARY_CLOUD_NAME"),
    api_key=os.getenv("CLOUDINARY_API_KEY"),
    api_secret=os.getenv("CLOUDINARY_API_SECRET"),
    secure=True,
)


def init_extensions(app):
    """Bind CORS, Bcrypt, and Google/GitHub OAuth clients to the Flask app."""
    global google
    CORS(app, resources={r"/api/*": {"origins": config.CORS_ORIGINS}})
    bcrypt.init_app(app)
    oauth.init_app(app)

    google = oauth.register(
        name="google",
        client_id=os.getenv("GOOGLE_CLIENT_ID"),
        client_secret=os.getenv("GOOGLE_CLIENT_SECRET"),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )

    oauth.register(
        name="github",
        client_id=os.getenv("GITHUB_CLIENT_ID"),
        client_secret=os.getenv("GITHUB_CLIENT_SECRET"),
        access_token_url="https://github.com/login/oauth/access_token",
        access_token_params=None,
        authorize_url="https://github.com/login/oauth/authorize",
        authorize_params=None,
        api_base_url="https://api.github.com/",
        client_kwargs={"scope": "user:email"},
    )
    return google
