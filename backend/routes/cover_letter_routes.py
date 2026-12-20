"""AI cover letter workspace, template gallery, persistence, and PDF/DOCX/TXT exports."""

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



def register_cover_letter_routes(app):

    @app.route('/cover-letter')
    @guest_cached
    def cover_letter_builder():
        user_id = session.get('user_id')
        raw_lid = (request.args.get('id') or request.args.get('letter_id') or '').strip()
        lid = request.args.get('id', type=int) or request.args.get('letter_id', type=int)
        if raw_lid:
            if not user_id:
                return redirect(url_for('login_page'))
            if not lid or lid <= 0:
                return redirect(url_for('cover_letter_builder'))
            conn = None
            cursor = None
            not_owned = False
            try:
                conn = get_db_connection()
                cursor = get_safe_cursor(conn)
                ensure_cover_letters_table(cursor, conn)
                cursor.execute(
                    "SELECT id FROM saved_cover_letters WHERE id = %s AND user_id = %s LIMIT 1",
                    (lid, user_id),
                )
                if not cursor.fetchone():
                    not_owned = True
            except Exception as exc:
                print(f"Cover letter ownership check warning: {exc}")
                not_owned = True
            finally:
                if cursor: cursor.close()
                if conn: conn.close()
            if not_owned:
                return redirect(url_for('cover_letter_builder'))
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
