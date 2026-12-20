"""Authenticated user dashboard, saved resumes/letters, billing receipts, profile updates, and activity tracking."""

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
            WHERE user_id = %s AND {CLEAN_ACTIVITY_FILTER}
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
            WHERE user_id = %s AND {CLEAN_ACTIVITY_FILTER}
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
            from backend.database.connection import ensure_currency_columns
            from backend.services.razorpay_security import currency_symbol, format_amount_value, normalize_currency
            ensure_currency_columns(cursor, conn)
            cursor.execute("""
                SELECT id, plan_name, amount, COALESCE(currency, 'INR') as currency, transaction_id, payment_method, status,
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
                    cur_code = normalize_currency(row.get('currency') or 'INR')
                    row['currency'] = cur_code
                    row['currency_sym'] = currency_symbol(cur_code)
                    row['amount_fmt'] = format_amount_value(row.get('amount'))
                    row['receipt_no'] = receipt_number(row) if st_low in ('success', 'paid') else None
                orders.append(row)
        except Exception as tx_err:
            print(f"Transactions fetch warning: {tx_err}")
        if payments_sandbox_enabled():
            from backend.services.razorpay_security import currency_symbol, format_amount_value, normalize_currency
            demo_orders = []
            for d_row in demo_orders_for_user(user_id):
                d_cur = normalize_currency(d_row.get('currency') or 'INR')
                d_row['currency'] = d_cur
                d_row['currency_sym'] = currency_symbol(d_cur)
                d_row['amount_fmt'] = format_amount_value(d_row.get('amount'))
                demo_orders.append(d_row)
            orders = demo_orders + list(orders)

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


def register_dashboard_routes(app):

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
                from backend.database.connection import ensure_currency_columns
                ensure_currency_columns(cursor, conn)
                cursor.execute(
                    """
                    SELECT id, user_id, plan_name, amount, COALESCE(currency, 'INR') as currency, transaction_id, payment_method, status,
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


    @app.route('/api/live-template-purchases')
    def api_live_template_purchases():
        data = _get_live_template_purchases(session.get('user_id'))
        resp = jsonify({'success': True, **data})
        resp.headers['Cache-Control'] = 'no-store'
        return resp
