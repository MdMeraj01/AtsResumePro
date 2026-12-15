"""SEO landing pages (/templates/<role>, /compare/<slug>), robots.txt, llms.txt, and dynamic sitemap.xml."""

import base64
import csv
from datetime import datetime
import hashlib
import hmac
from html import escape as html_escape
import io
import json
import os
import random
import re
import secrets
import smtplib
import string
import threading
import time
import zipfile
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from urllib.parse import urlparse

import cloudinary
import cloudinary.uploader
import dns.resolver
import pymysql
import requests
from docx import Document
from flask import (
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    render_template_string,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from fpdf import FPDF
from pypdf import PdfReader
from werkzeug.security import safe_join
from werkzeug.utils import secure_filename
from backend import config, extensions as ext
from backend.ai import ai_service
from backend.ai.gemini_client import (
    build_resume_scan_fallback,
    call_gemini_ai,
    call_gemini_json,
    check_and_deduct_credits,
    get_fallback_response,
    get_fallback_suggestions,
    repair_and_parse_json,
    scan_resume_pdf,
)
from backend.ai.prompt_templates import TASKS as AI_TASKS
from backend.config import (
    ADMIN_PW_MAX_LEN,
    ADMIN_PW_MIN_LEN,
    API_KEY,
    DISPOSABLE_DOMAINS,
    RAZORPAY_KEY_ID,
    RAZORPAY_KEY_SECRET,
    RAZORPAY_WEBHOOK_SECRET,
    RESUME_TEMPLATES,
    SITEMAP_PAGES,
    SITE_URL,
)
from backend.database.connection import (
    CLEAN_ACTIVITY_FILTER,
    cached_premium_names as _cached_premium_names,
    cached_template_rows as _cached_template_rows,
    ensure_cover_letters_table,
    ensure_default_template_row,
    get_db_connection,
    get_safe_cursor,
    invalidate_user_ent_cache as _invalidate_user_ent_cache,
    is_default_template_ensured,
    normalize_template_name,
)
from backend.extensions import (
    BOOT_VERSION,
    bcrypt,
    page_cache,
    razorpay_client,
    templates_cache,
    user_ent_cache,
)
from backend.middleware.request_middleware import guest_cached, is_maintenance_mode, set_maintenance_cache
from backend.pdf.cover_renderer import render_cover_pdf
from backend.pdf.fonts import public_list as font_list
from backend.pdf.pdf_renderer import render_pdf
from backend.pdf.pdf_service import render_resume_pdf
from backend.security import otp_guard
from backend.security.auth_helpers import (
    admin_required,
    clean_display_name,
    generate_unique_referral_code,
    hash_admin_password,
    is_pro_reward_active,
    is_user_blocked,
    verify_admin_password,
)
from backend.security.security import (
    check_user_template_access,
    generate_secure_otp,
    rate_limit,
    user_or_ip_key,
    validate_full_name,
    validate_password,
    validate_real_email,
)
from backend.services import blog_seo
from backend.services.blog_service import (
    _blog_payload,
    _looks_like_bot,
    blog_columns,
    blog_redirects_ready,
    blog_seo_ready,
    blog_url,
    ensure_blog_slugs,
    unique_blog_slug,
)
from backend.services.cover_export_service import render_cover_docx, render_cover_txt
from backend.services.cover_letter_service import clean_letter
from backend.services.cover_template_service import (
    all_specs as cover_all_specs,
    browser_specs as cover_browser_specs,
    list_templates as cover_list_templates,
)
from backend.services.demo_sandbox import (
    apply_demo_user_overlay,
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
from backend.services.email_service import (
    _archive_pdf_async,
    archive_pdf_to_cloudinary,
    build_newsletter_html,
    build_newsletter_text,
    generate_monthly_pdf_backup,
    send_contact_emails,
    send_password_reset_email,
    send_signup_otp_email,
    send_welcome_email,
)
from backend.services.entitlement_service import (
    _cached_community_purchases,
    _cached_user_snapshot,
    _check_cover_template_access,
    _cover_entitlements,
    _effective_user_entitlements,
    _format_live_template_entry,
    _get_live_template_purchases,
    _load_enriched_templates,
    _pricing_catalog_data,
    _pricing_overview,
    _resolve_template_pricing,
    _user_has_subscription,
)
from backend.services.export_service import render_docx, render_txt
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
from backend.services.receipt_service import receipt_number, receipt_pdf_for_tx
from backend.services.resume_service import clean_resume
from backend.services.template_service import all_specs, browser_specs, get_spec, list_templates as resume_list_templates
from backend.utils.media_helpers import blog_img, cld_optimize, template_image_src



def register_seo_routes(app):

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
    - [Free Resume Tools Hub]({SITE_URL}/tools): Free ATS Score Checker, JD Keyword Matcher, PDF ATS Reader, Action Verb Finder, Readability Analyzer, plus Pro AI Tools & Yearly/Lifetime Exclusives.
    - [Free ATS Resume Score Checker]({SITE_URL}/tools/ats-resume-checker): Scan PDF or resume text for ATS compatibility, missing sections, metrics, and verbs.
    - [Resume vs JD Keyword Matcher]({SITE_URL}/tools/jd-keyword-matcher): Match resume text against any job description to discover missing role keywords.
    - [PDF to ATS Plain-Text Reader]({SITE_URL}/tools/pdf-ats-reader): Inspect raw PDF reading order and catch scanned image exports.
    - [Action Verb & Power Words Finder]({SITE_URL}/tools/action-verbs): Replace weak duty phrases with high-impact ATS action verbs.
    - [Readability & 6-Second Scan Checker]({SITE_URL}/tools/readability-checker): Check word count, 1-page vs 2-page fit, pronouns, and metric density.
    - [AI Bullet Rewriter]({SITE_URL}/tools/bullet-rewriter), [LinkedIn Optimizer]({SITE_URL}/tools/linkedin-optimizer), [Recruiter Email AI]({SITE_URL}/tools/recruiter-email-generator): Pro Monthly, Yearly & Lifetime AI career suite.
    - [AI Job-Specific Resume Tailor]({SITE_URL}/tools/ai-resume-tailor) & [AI Salary Negotiation Coach]({SITE_URL}/tools/salary-negotiation): Exclusive Yearly & Lifetime Pro features.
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


    @app.route('/sitemap.xml')
    def sitemap_xml():
        def build():
            static_lastmod = datetime.fromtimestamp(BOOT_VERSION).strftime('%Y-%m-%d')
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
