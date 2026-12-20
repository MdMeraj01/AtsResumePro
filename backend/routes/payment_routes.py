"""Razorpay orders, signature verification, webhooks, demo sandbox checkouts, and user reviews."""

import base64
import csv
from datetime import datetime, timedelta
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
    ensure_currency_columns,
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
    currency_symbol,
    expected_pack_amount,
    expected_plan_amount,
    expected_plan_amount_rupees,
    format_amount_value,
    fulfill_pack_payment,
    fulfill_subscription_payment,
    fulfill_template_payment,
    get_effective_plan_catalog,
    get_effective_topup_packs,
    is_pro_plan,
    normalize_currency,
    validate_payment_entity,
    verify_payment_signature_strict,
    verify_webhook_signature_strict,
)
from backend.services.receipt_service import receipt_number, receipt_pdf_for_tx
from backend.services.resume_service import clean_resume
from backend.services.template_service import all_specs, browser_specs, get_spec, list_templates as resume_list_templates
from backend.utils.media_helpers import blog_img, cld_optimize, template_image_src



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


def register_payment_routes(app):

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
            currency = normalize_currency(data.get('currency') or 'INR')
            if plan_type not in ('single', 'lifetime'):
                return jsonify({'success': False, 'message': 'Invalid template or purchase type.'}), 400
        
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            try:
                # 1. Server-side authoritative price lookup (INR or USD)
                stored_name, base_price, is_premium = _resolve_template_pricing(cursor, data.get('template_name'), kind=kind, currency=currency)
                if not stored_name or base_price is None:
                    return jsonify({'success': False, 'message': 'Template not found'}), 404
                if not is_premium:
                    return jsonify({'success': False, 'message': 'This template is already free.'}), 400
                if base_price <= 0:
                    return jsonify({'success': False, 'message': 'Invalid template price configured.'}), 400
                
                final_price = base_price if plan_type == 'single' else (base_price * 3)
                amount_minor = int(round(final_price * 100)) # Razorpay needs paise (INR) or cents (USD)

                if payments_sandbox_enabled():
                    return jsonify({
                        'success': True,
                        'demo': True,
                        'order_id': f"demo_tpl_{session['user_id']}_{secrets.token_hex(4)}",
                        'amount': amount_minor,
                        'currency': currency,
                        'plan_type': plan_type,
                        'template_name': stored_name,
                        'kind': kind,
                    })
                
                receipt_id = f"tpl_{session['user_id']}_{secrets.token_hex(4)}"
                
                order_data = {
                    "amount": amount_minor,
                    "currency": currency,
                    "receipt": receipt_id,
                    "notes": {
                        "template": stored_name, 
                        "user": str(session['user_id']),
                        "access_type": plan_type,
                        "currency": currency
                    }
                }
                
                # 3. Create order via Razorpay client
                order = razorpay_client.order.create(data=order_data)
                
                return jsonify({
                    'success': True, 
                    'order_id': order['id'], 
                    'amount': order['amount'], 
                    'currency': order.get('currency', currency),
                    'key_id': RAZORPAY_KEY_ID,
                    'plan_type': plan_type
                })
            finally:
                cursor.close()
                conn.close()
        except Exception as e:
            print(f"Order Error: {e}")
            return jsonify({'success': False, 'message': 'Unable to create template order.'}), 500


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
                currency = normalize_currency(data.get('currency') or 'INR')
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
                        resolved_name, resolved_price, _ = _resolve_template_pricing(cursor, raw_tpl, kind=kind, currency=currency)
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
                    currency=currency,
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
                    'message': f'Demo Template Unlocked ({plan_type}, {currency}) & Receipt Ready! (Not saved to Admin/DB)',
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
            order_currency = normalize_currency(order.get('currency') or notes.get('currency') or 'INR')

            if str(notes.get('user')) != str(user_id):
                return jsonify({'success': False, 'message': 'Payment order does not belong to this account.'}), 403
            if plan_type not in ('single', 'lifetime') or not template_name:
                return jsonify({'success': False, 'message': 'Invalid purchase order.'}), 400

            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            stored_name, base_price, _is_prem = _resolve_template_pricing(cursor, template_name, currency=order_currency)
            if not stored_name or base_price is None:
                return jsonify({'success': False, 'message': 'Template not found.'}), 404

            final_price = base_price if plan_type == 'single' else base_price * 3
            expected_minor = int(round(final_price * 100))

            if str(order.get('currency') or '').upper() != order_currency or int(order.get('amount', 0)) != expected_minor:
                return jsonify({'success': False, 'message': 'Payment amount mismatch.'}), 400

            ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity and str(payment.get('status') or '').strip().lower() == 'created':
                time.sleep(1.2)
                payment = razorpay_client.payment.fetch(payment_id)
                ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity:
                return jsonify({'success': False, 'message': err_msg}), 400

            newly_done = fulfill_template_payment(conn, cursor, user_id, stored_name, plan_type, final_price, payment_id, currency=order_currency)
            if newly_done:
                _invalidate_user_ent_cache(user_id)
                templates_cache.clear()
            return jsonify({
                'success': True,
                'payment_id': payment_id,
                'redirect_url': url_for('payment_success', tx=payment_id),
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


    @app.route('/checkout')
    def checkout():
        if 'user_id' not in session:
            return redirect(url_for('login_page'))

        plan = str(request.args.get('plan') or 'monthly').strip().lower()
        default_cycle = 'one_time' if plan == 'lifetime' else ('yearly' if plan in ('yearly', 'pro_yearly') else 'monthly')
        cycle = str(request.args.get('cycle') or default_cycle).strip().lower()
        currency = normalize_currency(request.args.get('currency') or 'INR')
        amount = expected_plan_amount(plan, cycle, currency=currency)
        if not amount:
            return redirect(url_for('pricing'))

        db_plan = canonical_plan_name(plan, cycle)
        cat = get_effective_plan_catalog()
        meta = cat.get(db_plan.lower(), {'title': f'{db_plan} Plan', 'short': cycle.replace('_', ' '), 'ai': 150, 'price': expected_plan_amount_rupees(plan, cycle), 'price_usd': amount})
        return render_template(
            'payment/checkout.html',
            plan=plan,
            cycle=cycle,
            currency=currency,
            currency_sym=currency_symbol(currency),
            amount=format_amount_value(amount),
            amount_inr=format_amount_value(expected_plan_amount(plan, cycle, currency='INR')),
            amount_usd=format_amount_value(expected_plan_amount(plan, cycle, currency='USD')),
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


    @app.route('/api/create-razorpay-order', methods=['POST'])
    @rate_limit(10, 60, key_func=user_or_ip_key)
    def create_razorpay_order():
        if 'user_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401

        try:
            data = request.get_json(silent=True) or {}
            plan = str(data.get('plan', 'Premium')).strip().lower()
            cycle = str(data.get('cycle', 'monthly')).strip().lower()
            currency = normalize_currency(data.get('currency') or 'INR')
            amount = expected_plan_amount(plan, cycle, currency=currency)
            if amount is None:
                return jsonify({'success': False, 'message': 'Invalid plan or billing cycle.'}), 400

            minor_amount = int(round(float(amount) * 100))
            if payments_sandbox_enabled():
                return jsonify({
                    'success': True,
                    'demo': True,
                    'order_id': f"demo_order_{session['user_id']}_{secrets.token_hex(4)}",
                    'amount': minor_amount,
                    'currency': currency,
                    'plan': plan,
                    'cycle': cycle,
                })

            if not razorpay_client:
                return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503

            order_data = {
                'amount': minor_amount,
                'currency': currency,
                'receipt': f"receipt_{session['user_id']}_{secrets.token_hex(6)}",
                'notes': {'plan': plan, 'cycle': cycle, 'currency': currency, 'user_id': str(session['user_id'])}
            }
            order = razorpay_client.order.create(data=order_data)
            return jsonify({
                'success': True, 'order_id': order['id'], 'amount': order['amount'],
                'currency': order.get('currency', currency), 'key_id': RAZORPAY_KEY_ID,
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
                currency = normalize_currency(data.get('currency') or 'INR')
                expected_amount = expected_plan_amount(plan_name, cycle, currency=currency)
                if expected_amount is None:
                    return jsonify({'success': False, 'message': 'Invalid demo plan.'}), 400
                demo_tx = record_demo_subscription(
                    session['user_id'],
                    plan_name,
                    cycle,
                    expected_amount,
                    payment_id or f"demo_pay_{secrets.token_hex(4)}",
                    currency=currency,
                )
                dispatch_demo_receipt_email(get_db_connection, get_safe_cursor, session['user_id'], demo_tx)
                return jsonify({
                    'success': True,
                    'demo': True,
                    'saved_to_db': False,
                    'saved_to_admin': False,
                    'plan_type': demo_tx['plan_name'],
                    'currency': currency,
                    'receipt_no': demo_tx['receipt_no'],
                    'receipt_url': url_for('dashboard_receipt', tx_id=demo_tx['id']),
                    'redirect_url': '/dashboard/billing',
                    'message': f"Demo Plan Activated ({demo_tx['plan_name']}, {currency}) & Receipt Ready! (Not saved to Admin/DB)",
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
            order_currency = normalize_currency(order.get('currency') or notes.get('currency') or 'INR')
            expected_amount = expected_plan_amount(plan_name, cycle, currency=order_currency)
            expected_minor = int(round(float(expected_amount) * 100)) if expected_amount is not None else -1
            if expected_amount is None or str(order.get('currency') or '').upper() != order_currency or int(order.get('amount', 0)) != expected_minor:
                return jsonify({'success': False, 'message': 'Payment amount/order mismatch.'}), 400

            ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity and str(payment.get('status') or '').strip().lower() == 'created':
                time.sleep(1.2)
                payment = razorpay_client.payment.fetch(payment_id)
                ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity:
                return jsonify({'success': False, 'message': err_msg}), 400

            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            newly_done = fulfill_subscription_payment(conn, cursor, user_id, plan_name, cycle, expected_amount, payment_id, currency=order_currency)
            if newly_done:
                _invalidate_user_ent_cache(user_id)
            return jsonify({
                'success': True,
                'payment_id': payment_id,
                'redirect_url': url_for('payment_success', tx=payment_id),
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
            order_currency = normalize_currency((order or {}).get('currency') or payment_entity.get('currency') or notes.get('currency') or 'INR')
            require_cap = (event_name == 'payment.captured')

            # Case 1: Subscription Plan purchase (notes.plan + notes.user_id)
            if notes.get('plan') and notes.get('user_id'):
                user_id = int(notes['user_id'])
                plan_name = str(notes['plan']).strip().lower()
                cycle = str(notes.get('cycle', 'monthly')).strip().lower()
                expected_amount = expected_plan_amount(plan_name, cycle, currency=order_currency)
                if expected_amount is None:
                    return '', 200
                expected_minor = int(round(float(expected_amount) * 100))
                ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_minor, require_captured=require_cap, expected_currency=order_currency)
                if not ok_entity:
                    return '', 200
                conn = get_db_connection()
                cursor = get_safe_cursor(conn)
                fulfill_subscription_payment(conn, cursor, user_id, plan_name, cycle, expected_amount, payment_id, currency=order_currency)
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
                stored_name, base_price, _is_prem = _resolve_template_pricing(cursor, template_name, currency=order_currency)
                if not stored_name or base_price is None:
                    return '', 200
                final_price = base_price if plan_type == 'single' else base_price * 3
                expected_minor = int(round(final_price * 100))
                ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_minor, require_captured=require_cap, expected_currency=order_currency)
                if not ok_entity:
                    return '', 200
                fulfill_template_payment(conn, cursor, user_id, stored_name, plan_type, final_price, payment_id, currency=order_currency)
                _invalidate_user_ent_cache(user_id)
                templates_cache.clear()

            # Case 3: Top-Up Pack purchase (notes.pack + notes.user_id)
            elif notes.get('pack') and notes.get('user_id'):
                user_id = int(notes['user_id'])
                pack_id = str(notes['pack']).strip().lower()
                pack_amount = expected_pack_amount(pack_id, currency=order_currency)
                if pack_amount is None:
                    return '', 200
                expected_minor = int(round(float(pack_amount) * 100))
                ok_entity, _ = validate_payment_entity(payment_entity, order_id, expected_minor, require_captured=require_cap, expected_currency=order_currency)
                if not ok_entity:
                    return '', 200
                conn = get_db_connection()
                cursor = get_safe_cursor(conn)
                fulfill_pack_payment(conn, cursor, user_id, pack_id, pack_amount, payment_id, currency=order_currency)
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
            currency = normalize_currency(data.get('currency') or 'INR')
            packs = get_effective_topup_packs()
            pack = packs.get(pack_id)
            if not pack:
                return jsonify({'success': False, 'message': 'Invalid top-up pack.'}), 400
            pack_amount = pack['price_usd'] if currency == 'USD' else pack['price']
            amount_minor = int(round(float(pack_amount) * 100))
            if payments_sandbox_enabled():
                return jsonify({
                    'success': True,
                    'demo': True,
                    'order_id': f"demo_pack_{session['user_id']}_{secrets.token_hex(4)}",
                    'amount': amount_minor,
                    'currency': currency,
                    'pack_id': pack_id,
                    'title': pack['title'],
                })
            if not razorpay_client:
                return jsonify({'success': False, 'message': 'Payment service is not configured.'}), 503
            order = razorpay_client.order.create(data={
                'amount': amount_minor,
                'currency': currency,
                'receipt': f"pack_{session['user_id']}_{secrets.token_hex(4)}",
                'notes': {'pack': pack_id, 'currency': currency, 'user_id': str(session['user_id'])},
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
                currency = normalize_currency(data.get('currency') or 'INR')
                packs = get_effective_topup_packs()
                pack = packs.get(pack_id)
                if not pack:
                    return jsonify({'success': False, 'message': 'Invalid demo top-up order.'}), 400
                pack_amount = pack['price_usd'] if currency == 'USD' else pack['price']
                demo_tx = record_demo_pack(
                    session['user_id'],
                    pack_id,
                    pack_amount,
                    payment_id or f"demo_pay_{secrets.token_hex(4)}",
                    currency=currency,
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
                    'message': f"Demo Top-Up Added ({pack['title']}, {currency}) & Receipt Ready! (Not saved to Admin/DB)",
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
            order_currency = normalize_currency(order.get('currency') or notes.get('currency') or 'INR')
            packs = get_effective_topup_packs()
            pack = packs.get(pack_id)
            if not pack:
                return jsonify({'success': False, 'message': 'Invalid top-up order.'}), 400
            pack_amount = pack['price_usd'] if order_currency == 'USD' else pack['price']
            expected_minor = int(round(float(pack_amount) * 100))
            if str(order.get('currency') or '').upper() != order_currency or int(order.get('amount', 0)) != expected_minor:
                return jsonify({'success': False, 'message': 'Payment amount mismatch.'}), 400
            ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity and str(payment.get('status') or '').strip().lower() == 'created':
                time.sleep(1.2)
                payment = razorpay_client.payment.fetch(payment_id)
                ok_entity, err_msg = validate_payment_entity(payment, order_id, expected_minor, require_captured=False, expected_currency=order_currency)
            if not ok_entity:
                return jsonify({'success': False, 'message': err_msg}), 400

            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            newly_done = fulfill_pack_payment(conn, cursor, user_id, pack_id, pack_amount, payment_id, currency=order_currency)
            if newly_done:
                _invalidate_user_ent_cache(user_id)
            return jsonify({
                'success': True,
                'payment_id': payment_id,
                'redirect_url': url_for('payment_success', tx=payment_id),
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

    @app.route('/payment/success')
    def payment_success():
        if 'user_id' not in session:
            return redirect(url_for('login_page', next=request.full_path.rstrip('?')))

        uid = session['user_id']
        tx_param = str(request.args.get('tx') or '').strip()
        tx_row = None

        if payments_sandbox_enabled() and tx_param:
            demo_match = find_demo_order(uid, tx_param)
            if demo_match:
                tx_row = demo_match

        if not tx_row:
            conn = None
            cursor = None
            try:
                conn = get_db_connection()
                cursor = get_safe_cursor(conn)
                ensure_currency_columns(cursor, conn)
                if tx_param:
                    cursor.execute(
                        """
                        SELECT id, plan_name, amount, currency, transaction_id, created_at
                        FROM transactions
                        WHERE user_id = %s AND transaction_id = %s
                        ORDER BY id DESC LIMIT 1
                        """,
                        (uid, tx_param),
                    )
                else:
                    cursor.execute(
                        """
                        SELECT id, plan_name, amount, currency, transaction_id, created_at
                        FROM transactions
                        WHERE user_id = %s
                        ORDER BY id DESC LIMIT 1
                        """,
                        (uid,),
                    )
                tx_row = cursor.fetchone()
            except Exception as exc:
                print(f"Payment success lookup warning: {exc}")
            finally:
                if cursor:
                    cursor.close()
                if conn:
                    conn.close()

        tx_id_display = tx_param or 'Verified'
        amount_display = 'Paid'
        tx_currency = 'INR'
        plan_label = 'ATS Pro Plan'
        valid_until_label = 'Active'
        receipt_url = ''

        if tx_row:
            if isinstance(tx_row, dict):
                db_id = tx_row.get('id')
                plan_raw = str(tx_row.get('plan_name') or 'ATS Pro').strip()
                amt_raw = tx_row.get('amount')
                tx_currency = normalize_currency(tx_row.get('currency') or 'INR')
                tx_id_display = str(tx_row.get('transaction_id') or tx_param or db_id or 'Verified')
                created_dt = tx_row.get('created_at')
            else:
                db_id, plan_raw, amt_raw, tx_cur_raw, tx_num, created_dt = tx_row
                plan_raw = str(plan_raw or 'ATS Pro').strip()
                tx_currency = normalize_currency(tx_cur_raw or 'INR')
                tx_id_display = str(tx_num or tx_param or db_id or 'Verified')

            plan_label = plan_raw
            amount_display = format_amount_value(amt_raw)

            low_plan = plan_raw.lower()
            base_dt = created_dt if isinstance(created_dt, datetime) else datetime.now()
            if low_plan == 'monthly':
                valid_until_label = (base_dt + timedelta(days=30)).strftime('%d %b %Y').lstrip('0')
            elif low_plan == 'yearly':
                valid_until_label = (base_dt + timedelta(days=365)).strftime('%d %b %Y').lstrip('0')
            elif low_plan == 'lifetime':
                valid_until_label = 'Lifetime'
            elif low_plan.startswith('top-up:'):
                valid_until_label = 'Never Expires'
            elif low_plan.startswith('template'):
                valid_until_label = 'Unlocked'

            if db_id:
                try:
                    receipt_url = url_for('dashboard_receipt', tx_id=db_id)
                except Exception:
                    receipt_url = ''

        return render_template(
            'payment/success.html',
            tx_id=tx_id_display,
            amount=amount_display,
            currency=tx_currency,
            currency_sym=currency_symbol(tx_currency),
            plan_label=plan_label,
            valid_until_label=valid_until_label,
            receipt_url=receipt_url,
        )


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


    @app.route('/api/reviews/all', methods=['GET'])
    def get_all_reviews():
        reviews = _fetch_approved_reviews()
        return jsonify({'success': True, 'reviews': reviews})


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
