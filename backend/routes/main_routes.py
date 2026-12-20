"""Public marketing pages, static pages, builder/templates views, contact form, and PWA endpoints."""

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
    format_amount_value,
    fulfill_pack_payment,
    fulfill_subscription_payment,
    fulfill_template_payment,
    get_effective_plan_catalog,
    get_effective_topup_packs,
    is_pro_plan,
    validate_payment_entity,
    verify_payment_signature_strict,
    verify_webhook_signature_strict,
)
from backend.services.receipt_service import receipt_number, receipt_pdf_for_tx
from backend.services.resume_service import clean_resume
from backend.services.template_service import all_specs, browser_specs, get_spec, list_templates as resume_list_templates
from backend.utils.media_helpers import blog_img, cld_optimize, template_image_src



def register_main_routes(app):

    @app.route('/healthz')
    def healthz():
        """Cheap keep-alive/uptime endpoint: no database, no session, no template."""
        return 'ok', 200, {'Cache-Control': 'no-store'}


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


    @app.route('/builder')
    @guest_cached
    def builder():
        user_id = session.get('user_id')
        user_unlocked = []
        is_pro_user = False
        premium_templates = []
        live_purchases = {}
        raw_rid = (request.args.get('id') or request.args.get('resume_id') or '').strip()
        rid = request.args.get('id', type=int) or request.args.get('resume_id', type=int)
        if raw_rid:
            if not user_id:
                return redirect(url_for('login_page'))
            if not rid or rid <= 0:
                return redirect(url_for('builder'))
        tpl = normalize_template_name(request.args.get('template'), default='')

        need_prem_db = templates_cache.peek('premium_names') is None
        need_comm_db = templates_cache.peek('community_purchases') is None
        need_user_db = bool(user_id) and (user_ent_cache.peek(f"u:{user_id}") is None)

        conn = None
        cursor = None
        not_owned = False
        try:
            if need_prem_db or need_comm_db or need_user_db or rid:
                conn = get_db_connection()
                cursor = get_safe_cursor(conn)

            if rid:
                cursor.execute(
                    "SELECT id FROM saved_resumes WHERE id = %s AND user_id = %s LIMIT 1",
                    (rid, user_id),
                )
                if not cursor.fetchone():
                    not_owned = True

            if not not_owned:
                premium_templates = _cached_premium_names(cursor)
                if user_id:
                    _plan, is_pro_user, user_unlocked = _effective_user_entitlements(user_id, existing_cursor=cursor)

                live_purchases = _get_live_template_purchases(user_id, existing_cursor=cursor)

        except Exception as e:
            print(f"Builder route warning: {e}")
            if rid:
                not_owned = True
        finally:
            if cursor: cursor.close()
            if conn: conn.close()

        if not_owned:
            return redirect(url_for('builder'))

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
        need_tpl_db = (not is_default_template_ensured()) or (templates_cache.peek('templates_all') is None)
        need_comm_db = templates_cache.peek('community_purchases') is None
        need_user_db = bool(uid) and (user_ent_cache.peek(f"u:{uid}") is None)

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


    @app.route('/interview-prep')
    def interview_prep():
        uid = session.get('user_id')
        has_access = _user_has_subscription(uid) if uid else False
        return render_template('interview.html', has_interview_access=has_access, is_logged_in=bool(uid))


    @app.route('/pricing')
    @guest_cached
    def pricing():
        resume_tpls, cover_tpls, fan_previews = _pricing_catalog_data()
        eff_plans = get_effective_plan_catalog()
        eff_packs = get_effective_topup_packs()
        saving = eff_plans['monthly']['price'] * 12 - eff_plans['yearly']['price']
        saving_usd = max(0, round(eff_plans['monthly']['price_usd'] * 12 - eff_plans['yearly']['price_usd'], 2))
        monthly_usd_eq = round(eff_plans['yearly']['price_usd'] / 12.0, 2)
        return render_template(
            'pricing.html',
            plans=eff_plans,
            packs=eff_packs,
            free=FREE_ALLOWANCE,
            saving=saving,
            saving_usd=format_amount_value(saving_usd),
            monthly_usd_eq=format_amount_value(monthly_usd_eq),
            resume_tpls=resume_tpls,
            cover_tpls=cover_tpls,
            fan_previews=fan_previews,
            ov=_pricing_overview(),
        )


    @app.route('/about')
    @guest_cached
    def about():
        # File location: templates/company/about.html
        return render_template('company/about.html')


    @app.route('/careers')
    def careers():
        # File location: templates/company/careers.html
        return render_template('company/careers.html')


    @app.route('/refund-policy')
    @guest_cached
    def refund_policy():
        return render_template('support/refund_policy.html')

    @app.route('/refund')
    def refund_redirect():
        return redirect(url_for('refund_policy'), code=301)

    @app.route('/press')
    def press():
        # File location: templates/company/press.html
        return render_template('company/press.html')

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

    @app.route('/privacy')
    def privacy_redirect():
        return redirect(url_for('privacy_policy'), code=301)

    @app.route('/terms-of-service')
    @guest_cached
    def terms_of_service():
        # File location: templates/support/terms_of_service.html
        return render_template('support/terms_of_service.html')

    @app.route('/terms')
    def terms():
        return redirect(url_for('terms_of_service'), code=301)

    @app.route('/api/cookie-consent', methods=['POST'])
    def api_cookie_consent():
        data = request.get_json(silent=True) or {}
        choice = str(data.get('choice') or '').strip().lower()
        if choice not in ('accepted', 'essential'):
            return jsonify({'success': False, 'message': 'Invalid consent choice'}), 400
        resp = jsonify({'success': True, 'choice': choice})
        resp.set_cookie(
            'ats_cookie_consent',
            choice,
            max_age=60 * 60 * 24 * 180,
            samesite='Lax',
            secure=bool(current_app.config.get('SESSION_COOKIE_SECURE')),
            httponly=False,
        )
        return resp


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


    @app.route('/favicon.ico')
    def favicon():
        return send_from_directory(
            os.path.join(current_app.root_path, 'static', 'images'),
            'favicon.png', 
            mimetype='image/vnd.microsoft.icon'
        )


    @app.route('/manifest.json')
    def manifest():
        return app.send_static_file('manifest.json')


    @app.route('/sw.js')
    def sw():
        return app.send_static_file('sw.js')
