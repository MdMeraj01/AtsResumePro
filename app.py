"""ATS Resume Builder Pro — Clean Application Factory Entrypoint."""
import os
import threading
from apscheduler.schedulers.background import BackgroundScheduler
from flask import Flask

from backend.config import API_KEY, ROOT_DIR, SITE_URL, configure_app
from backend.database.connection import get_db_connection
from backend.extensions import (
    bcrypt,
    blog_cache,
    init_extensions,
    oauth,
    page_cache,
    razorpay_client,
    templates_cache,
    user_ent_cache,
)
from backend.middleware.request_middleware import register_middleware, warm_page_cache
from backend.routes import register_routes
from backend.services.demo_sandbox import payments_sandbox_enabled
from backend.services.email_service import (
    build_newsletter_html,
    build_newsletter_text,
    generate_monthly_pdf_backup,
)
from backend.utils.media_helpers import register_template_helpers


def create_app():
    """Create and wire the Flask application from modular backend packages."""
    flask_app = Flask(
        __name__,
        template_folder=os.path.join(ROOT_DIR, "templates"),
        static_folder=os.path.join(ROOT_DIR, "static"),
    )
    configure_app(flask_app)
    init_extensions(flask_app)
    register_template_helpers(flask_app)
    register_middleware(flask_app)
    register_routes(flask_app)

    if os.getenv("RENDER") == "true" or os.getenv("WARM_PAGE_CACHE") == "1":
        threading.Thread(target=warm_page_cache, args=(flask_app,), name="page-cache-warmup", daemon=True).start()

    return flask_app


app = create_app()


def _start_monthly_scheduler():
    try:
        scheduler = BackgroundScheduler()
        scheduler.add_job(
            func=lambda: generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com"),
            trigger="cron",
            day=1,
            hour=0,
            minute=0,
        )
        scheduler.start()
        print("⏰ Monthly Resume Archiver Scheduler started (1st of every month)!")
    except Exception as sched_err:
        print(f"⚠️ Scheduler init warning: {sched_err}")


if os.getenv("FLASK_SKIP_SCHEDULER") != "1":
    _start_monthly_scheduler()


if __name__ == "__main__":
    print("🚀 ATS Resume Builder Pro - Modular Backend Edition")
    if API_KEY and API_KEY != "your-google-api-key-here":
        print("🔑 GOOGLE_API_KEY Status: LOADED")
    else:
        print("⚠️  GOOGLE_API_KEY Status: MISSING (Check .env file)")
    app.run(debug=True, host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
