"""OAuth login flows (Google/GitHub), email OTP signup, password login, and password reset."""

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



def register_auth_routes(app):

    @app.route('/login/google')
    def login_google():
        # URL parameter se referral code pakdo aur session me save karo
        ref_code = request.args.get('ref')
        if ref_code:
            session['pending_ref_code'] = ref_code.strip()
            
        redirect_uri = url_for('google_auth', _external=True)
        return ext.google.authorize_redirect(redirect_uri)


    @app.route('/auth/google/callback')
    def google_auth():
        try:
            token = ext.google.authorize_access_token()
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


    @app.route('/login/github')
    def login_github():
        ref_code = request.args.get('ref')
        if ref_code:
            session['pending_ref_code'] = ref_code.strip()
        redirect_uri = url_for('callback_github', _external=True)
        return ext.oauth.github.authorize_redirect(redirect_uri)


    @app.route('/callback/github')
    def callback_github():
        try:
            token = ext.oauth.github.authorize_access_token()
            resp = ext.oauth.github.get('user', token=token)
            user_info = resp.json()
            
            email = user_info.get('email')
            if not email:
                resp_emails = ext.oauth.github.get('user/emails', token=token)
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
        session['signup_otp_hash'] = otp_guard.digest(current_app.config['SECRET_KEY'], email, otp)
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
                                   otp_guard.digest(current_app.config['SECRET_KEY'], email, user_otp))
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
