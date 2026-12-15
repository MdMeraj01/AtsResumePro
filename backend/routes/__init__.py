"""Modular route registry preserving all Flask endpoint names and URL paths."""

from backend.routes.main_routes import register_main_routes
from backend.routes.seo_routes import register_seo_routes
from backend.routes.auth_routes import register_auth_routes
from backend.routes.dashboard_routes import register_dashboard_routes
from backend.routes.builder_routes import register_builder_routes
from backend.routes.cover_letter_routes import register_cover_letter_routes
from backend.routes.blog_routes import register_blog_routes
from backend.routes.payment_routes import register_payment_routes
from backend.routes.admin_routes import register_admin_routes
from backend.routes.tools_routes import register_tools_routes


def register_routes(app):
    register_main_routes(app)
    register_seo_routes(app)
    register_auth_routes(app)
    register_dashboard_routes(app)
    register_builder_routes(app)
    register_cover_letter_routes(app)
    register_blog_routes(app)
    register_payment_routes(app)
    register_admin_routes(app)
    register_tools_routes(app)
