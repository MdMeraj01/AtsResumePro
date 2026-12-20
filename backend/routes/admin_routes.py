"""Admin login/dashboard, user/template/review/gallery management, newsletter blast, analytics, and backups."""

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
    DEFAULT_USD_SETTINGS,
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
    inr_to_default_usd,
    invalidate_usd_pricing_cache,
    is_pro_plan,
    validate_payment_entity,
    verify_payment_signature_strict,
    verify_webhook_signature_strict,
)
from backend.services.receipt_service import receipt_number, receipt_pdf_for_tx
from backend.services.resume_service import clean_resume
from backend.services.template_service import all_specs, browser_specs, get_spec, list_templates as resume_list_templates
from backend.utils.media_helpers import blog_img, cld_optimize, template_image_src



def _scan_referenced_html_image_stems():
    """Collect image filenames/stems statically referenced in Jinja templates (e.g. home.html, logos)."""
    refs = {'favicon', 'logo', 'default'}
    tpl_dir = os.path.join(current_app.root_path, 'templates')
    img_re = re.compile(r'images/(?:template-previews/|cover-previews/|blog/)?([A-Za-z0-9._-]+?\.(?:png|jpe?g|webp|svg|gif))', re.I)
    for root, _dirs, files in os.walk(tpl_dir):
        for fname in files:
            if not fname.endswith('.html'):
                continue
            try:
                with open(os.path.join(root, fname), 'r', encoding='utf-8', errors='ignore') as f:
                    txt = f.read()
                for m in img_re.findall(txt):
                    low = m.lower()
                    refs.add(low)
                    refs.add(low.rsplit('.', 1)[0])
            except Exception:
                continue
    return refs


def register_admin_routes(app):

    @app.route('/furqan/login')
    def admin_login_page():
        # Agar Admin pehle se logged in hai (admin_id check karo)
        if 'admin_id' in session:
            return redirect(url_for('admin_dashboard'))
        return render_template('admin_login.html')


    @app.route('/api/admin/gallery-scan')
    @admin_required(super_only=False)
    def scan_gallery():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        blog_folder = os.path.join(current_app.root_path, 'static/images/blog')
        tpl_folder = os.path.join(current_app.root_path, 'static/images/template-previews')
        root_img_folder = os.path.join(current_app.root_path, 'static/images')
        os.makedirs(blog_folder, exist_ok=True)
        os.makedirs(tpl_folder, exist_ok=True)

        # 1. Fetch active DB image references from BOTH blog_posts and templates tables
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        used_blog = set()
        used_tpl = set()
        try:
            try:
                cursor.execute("SELECT image_file, content FROM blog_posts")
                for row in (cursor.fetchall() or []):
                    img = str((row.get('image_file') if isinstance(row, dict) else row[0]) or '').strip()
                    if img and not img.startswith(('http://', 'https://')):
                        low = os.path.basename(img).lower()
                        used_blog.add(low)
                        used_blog.add(low.rsplit('.', 1)[0])
                    body = str((row.get('content') if isinstance(row, dict) else row[1]) or '')
                    for m in re.findall(r'/static/images/blog/([A-Za-z0-9._-]+)', body, re.I):
                        low = m.lower()
                        used_blog.add(low)
                        used_blog.add(low.rsplit('.', 1)[0])
            except Exception as blog_err:
                print(f"Gallery scan blog warning: {blog_err}")

            try:
                cursor.execute("SELECT image_file FROM templates")
                for row in (cursor.fetchall() or []):
                    img = str((row.get('image_file') if isinstance(row, dict) else row[0]) or '').strip()
                    if not img or img.startswith(('http://', 'https://')):
                        continue
                    low = os.path.basename(img).lower()
                    used_tpl.add(low)
                    used_tpl.add(low.rsplit('.', 1)[0])
            except Exception as tpl_err:
                print(f"Gallery scan templates warning: {tpl_err}")
        finally:
            cursor.close()
            conn.close()

        html_refs = _scan_referenced_html_image_stems()
        gallery_data = []
        img_exts = ('.png', '.jpg', '.jpeg', '.webp', '.gif', '.svg')

        def _add_entry(folder_key, full_path, rel_static, is_used, extra_size_bytes=0):
            fname = os.path.basename(full_path)
            size_kb = round((os.path.getsize(full_path) + extra_size_bytes) / 1024, 2)
            gallery_data.append({
                'name': fname,
                'folder': folder_key,
                'url': url_for('static', filename=rel_static),
                'status': 'used' if is_used else 'garbage',
                'size': size_kb,
            })

        # 2. Scan static/images/blog
        for fname in sorted(os.listdir(blog_folder)):
            fpath = os.path.join(blog_folder, fname)
            if fname.startswith('.') or not os.path.isfile(fpath):
                continue
            low = fname.lower()
            stem = low.rsplit('.', 1)[0]
            _add_entry('blog', fpath, f'images/blog/{fname}', (low in used_blog or stem in used_blog))

        # 3. Scan static/images/template-previews (DB-backed template previews replaced by Cloudinary show as garbage!)
        thumb_dir = os.path.join(tpl_folder, 'thumb')
        for fname in sorted(os.listdir(tpl_folder)):
            fpath = os.path.join(tpl_folder, fname)
            if fname.startswith('.') or not os.path.isfile(fpath) or not fname.lower().endswith(img_exts):
                continue
            low = fname.lower()
            stem = low.rsplit('.', 1)[0]
            is_used = (low in used_tpl or stem in used_tpl)
            thumb_bytes = 0
            thumb_path = os.path.join(thumb_dir, f"{stem}.webp")
            if os.path.isfile(thumb_path):
                thumb_bytes = os.path.getsize(thumb_path)
            _add_entry('template-previews', fpath, f'images/template-previews/{fname}', is_used, extra_size_bytes=thumb_bytes)

        # 4. Scan top-level static/images files (excluding core logo/favicon unless unused)
        for fname in sorted(os.listdir(root_img_folder)):
            fpath = os.path.join(root_img_folder, fname)
            if fname.startswith('.') or not os.path.isfile(fpath) or not fname.lower().endswith(img_exts):
                continue
            low = fname.lower()
            stem = low.rsplit('.', 1)[0]
            is_used = (low in html_refs or stem in html_refs)
            _add_entry('images', fpath, f'images/{fname}', is_used)

        # Garbage (unused) first so admin spots them immediately
        gallery_data.sort(key=lambda item: (0 if item['status'] == 'garbage' else 1, item['folder'], item['name'].lower()))
        return jsonify(gallery_data)


    @app.route('/api/admin/delete-image', methods=['POST'])
    @admin_required(super_only=True)
    def delete_image():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        filename = data.get('filename')
        folder_key = str(data.get('folder') or 'blog').strip().lower()
        folder_map = {
            'blog': os.path.join(current_app.root_path, 'static/images/blog'),
            'template-previews': os.path.join(current_app.root_path, 'static/images/template-previews'),
            'images': os.path.join(current_app.root_path, 'static/images'),
        }
        target_dir = folder_map.get(folder_key)
        if not target_dir:
            return jsonify({'error': 'Invalid folder'}), 400
        if not filename: 
            return jsonify({'error': 'Filename missing'}), 400
        
        filename = secure_filename(filename)
        if folder_key == 'images' and filename.lower() in ('favicon.png', 'logo.svg'):
            return jsonify({'error': 'Core brand assets cannot be deleted.'}), 400

        file_path = os.path.join(target_dir, filename)
        
        try:
            if os.path.isfile(file_path):
                os.remove(file_path)
                if folder_key == 'template-previews':
                    stem = filename.rsplit('.', 1)[0]
                    thumb_path = os.path.join(target_dir, 'thumb', f"{stem}.webp")
                    if os.path.isfile(thumb_path):
                        os.remove(thumb_path)
                return jsonify({'success': True, 'message': 'Image deleted permanently'})
            else:
                return jsonify({'error': 'File not found'}), 404
        except Exception as e:
            return jsonify({'error': str(e)}), 500


    @app.route('/api/admin/login', methods=['POST'])
    @rate_limit(limit=10, window_seconds=300)
    def admin_login():
        try:
            data = request.get_json(silent=True) or {}
            email = str(data.get('email') or '').strip()
            password = str(data.get('password') or '').strip()

            if not email or not password:
                return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

            conn = get_db_connection()
            try:
                cursor = conn.cursor()
                cursor.execute("SELECT * FROM admins WHERE email = %s", (email,))
                admin = cursor.fetchone()

                ok, needs_upgrade = (False, False)
                if admin:
                    ok, needs_upgrade = verify_admin_password(admin.get('password'), password)

                # Same message for "no such admin" and "wrong password" (no user enumeration)
                if not admin or not ok:
                    return jsonify({'success': False, 'message': 'Invalid email or password'}), 401

                # Status is checked only AFTER the password is correct
                if str(admin.get('status') or '').strip().lower() == 'suspended':
                    return jsonify({'success': False, 'message': '🚫 Account Suspended. Contact Super Admin.'}), 403

                # Silent upgrade: plain-text -> bcrypt
                if needs_upgrade:
                    try:
                        cursor.execute("UPDATE admins SET password = %s WHERE id = %s",
                                       (hash_admin_password(password), admin['id']))
                        conn.commit()
                    except Exception as upg_err:
                        conn.rollback()
                        print(f"⚠️ Admin password upgrade skipped (is admins.password VARCHAR(255)?): {upg_err}")
            finally:
                conn.close()

            session.clear()
            session['admin_id'] = admin['id']
            session['admin_name'] = admin['full_name']
            session['admin_role'] = admin.get('role', 'Admin')
            session['admin_verified_at'] = time.time()
            return jsonify({'success': True, 'redirect': url_for('admin_dashboard')})

        except Exception as e:
            print(f"🔥 Admin login error: {type(e).__name__}")
            return jsonify({'success': False, 'message': 'Server error. Please try again.'}), 500


    @app.route('/furqan')
    def admin_dashboard():
        if 'admin_id' not in session:
            return redirect(url_for('admin_login_page'))
        
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        ensure_default_template_row(cursor, conn)
        
        # 1. Fetch Stats
        cursor.execute("SELECT COUNT(*) as count FROM users")
        total_users = int(cursor.fetchone()['count'] or 0)
        
        # 🟢 FIX: Ab ye seedha 'saved_resumes' table se count karega (Sahi ginti)
        cursor.execute("SELECT COUNT(*) as count FROM saved_resumes")
        total_resumes = int(cursor.fetchone()['count'] or 0)
        
        cursor.execute("SELECT COUNT(*) as count FROM resume_activity WHERE activity_type = 'ai_usage'")
        ai_usage_count = int(cursor.fetchone()['count'] or 0)
        
        cursor.execute("SELECT COUNT(*) as count FROM users WHERE DATE(created_at) = CURDATE()")
        today_signups = int(cursor.fetchone()['count'] or 0)

        cursor.execute(f"""
            SELECT COUNT(*) as count FROM resume_activity
            WHERE activity_type IN ('downloaded_pdf', 'downloaded_docx')
              AND {CLEAN_ACTIVITY_FILTER}
              AND DATE(created_at) = CURDATE()
        """)
        today_downloads = int(cursor.fetchone()['count'] or 0)

        # 2. Fetch ALL Users
        cursor.execute("SELECT * FROM users ORDER BY created_at DESC")
        raw_users = cursor.fetchall()

        if raw_users and not isinstance(raw_users[0], dict):
         col_names = [desc[0] for desc in cursor.description]
         all_users = [dict(zip(col_names, row)) for row in raw_users]
        else:
         all_users = raw_users
        
        # 3. Fetch ALL Templates
        ensure_currency_columns(cursor, conn)
        cursor.execute("SELECT * FROM templates ORDER BY downloads DESC, created_at DESC")
        all_templates = cursor.fetchall()
        for t in all_templates:
            u_val = inr_to_default_usd(t.get('price'), t.get('price_usd'))
            t['price_usd_disp'] = format_amount_value(u_val)
        
        # 4. Fetch TOP 3 Templates for Analytics (Most Used)
        cursor.execute("SELECT * FROM templates ORDER BY downloads DESC LIMIT 3")
        top_templates = cursor.fetchall()

        # Calculate Real Total Downloads & Percentages
        cursor.execute("SELECT COALESCE(SUM(downloads), 0) as total FROM templates")
        res = cursor.fetchone()
        total_downloads = int(res['total']) if res and res['total'] else 0
        denom = total_downloads if total_downloads > 0 else 1

        # Har template mein 'percent' field add karo
        for t in top_templates:
            dl = int(t.get('downloads') or 0)
            t['downloads'] = dl
            t['percent'] = round((dl / denom) * 100) if total_downloads > 0 else 0

        cursor.execute("SELECT * FROM blog_posts ORDER BY created_at DESC")
        all_blogs = cursor.fetchall()
        
        # 5. FETCH ALL ADMINS
        cursor.execute("SELECT * FROM admins")
        all_admins = cursor.fetchall()
        
        cursor.execute("SELECT * FROM support_tickets ORDER BY created_at DESC LIMIT 10")
        support_tickets = cursor.fetchall()
        
       # 6. 🟢 NEW: FETCH ALL TRANSACTIONS (Payments) - CRASH PROOF
        try:
            cursor.execute("""
                SELECT t.transaction_id, 
                       t.transaction_id as razorpay_order_id, 
                       t.amount,
                       COALESCE(t.currency, 'INR') as currency,
                       t.status, 
                       t.created_at as timestamp, 
                       u.full_name, 
                       u.email
                FROM transactions t
                JOIN users u ON t.user_id = u.id
                ORDER BY t.created_at DESC
                LIMIT 100
            """)
            all_transactions = cursor.fetchall()
        except Exception as e:
            print(f"⚠️ Transaction fetch warning: {e}")
            all_transactions = []
        
        # 7. 🟢 NEW: REVENUE & PREMIUM TEMPLATES STATS (INR + USD Breakdown)
        total_revenue = 0
        total_revenue_usd = 0
        try:
            cursor.execute("SELECT COALESCE(currency, 'INR') as cur, SUM(amount) as total FROM transactions WHERE status = 'Success' GROUP BY COALESCE(currency, 'INR')")
            for rev_row in (cursor.fetchall() or []):
                cur_k = str((rev_row['cur'] if isinstance(rev_row, dict) else rev_row[0]) or 'INR').upper()
                amt_v = float((rev_row['total'] if isinstance(rev_row, dict) else rev_row[1]) or 0)
                if cur_k == 'USD':
                    total_revenue_usd = format_amount_value(amt_v)
                else:
                    total_revenue = format_amount_value(amt_v)

            # 7B: Top Selling Premium Templates (Asli Sales user_purchases se)
            cursor.execute("""
                SELECT template_name as display_name, COUNT(id) as sold_count 
                FROM user_purchases 
                GROUP BY template_name 
                ORDER BY sold_count DESC 
                LIMIT 3
            """)
            top_premium = cursor.fetchall()
            
            # HTML template ko 'downloads' variable chahiye hota hai, isliye map kar diya
            for t in top_premium:
                t['downloads'] = t['sold_count']

            # 7C: Total Premium Templates Sold (Asli Count user_purchases se)
            cursor.execute("SELECT COUNT(id) as total FROM user_purchases")
            prem_data = cursor.fetchone()
            total_premium_sales = prem_data['total'] if prem_data and prem_data['total'] else 0

        except Exception as e:
            print(f"⚠️ Revenue fetch warning: {e}")
            total_revenue, total_revenue_usd, total_premium_sales, top_premium = 0, 0, 0, []
            
        conn.close()

        # Return Template
        return render_template('admin.html', 
                               admin_name=session.get('admin_name', 'Admin'),
                               total_users=total_users,
                               total_resumes=total_resumes, 
                               total_downloads=total_downloads,
                               today_downloads=today_downloads,
                               ai_usage_count=ai_usage_count,
                               today_signups=today_signups,
                               active_templates=len(all_templates),
                               all_users=all_users,
                               all_templates=all_templates, 
                               total_templates_count=len(all_templates),
                               top_templates=top_templates,
                               all_blogs=all_blogs,
                               all_admins=all_admins,
                               support_tickets=support_tickets,
                               all_transactions=all_transactions,
                               total_revenue=total_revenue,
                               total_revenue_usd=total_revenue_usd,
                               total_premium_sales=total_premium_sales,
                               top_premium=top_premium)# <-- 🟢 Pass variable to HTML


    @app.route('/api/admin/add-user', methods=['POST'])
    @admin_required(super_only=True)
    def admin_add_user():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json or {}
        valid_pw, pw_err = validate_password(str(data.get('password', '')))
        if not valid_pw:
            return jsonify({'success': False, 'message': pw_err}), 400
        hashed_pw = bcrypt.generate_password_hash(data['password']).decode('utf-8')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute(
                "INSERT INTO users (full_name, email, password_hash, plan_type) VALUES (%s, %s, %s, 'Free')",
                (data['name'], data['email'], hashed_pw)
            )
            conn.commit()
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)})
        finally:
            conn.close()


    @app.route('/api/admin/settings', methods=['GET'])
    @admin_required(super_only=True)
    def get_settings():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS system_settings (
                    setting_key VARCHAR(100) PRIMARY KEY,
                    setting_value TEXT
                )
            """)
            cursor.execute("SELECT * FROM system_settings")
            settings = {row['setting_key']: row['setting_value'] for row in cursor.fetchall()}
        except Exception:
            settings = {}
        finally:
            conn.close()
        for k, v in DEFAULT_USD_SETTINGS.items():
            if not settings.get(k):
                settings[k] = format_amount_value(v)
        return jsonify(settings)


    @app.route('/api/admin/update-settings', methods=['POST'])
    @admin_required(super_only=True)
    def update_settings():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS system_settings (
                    setting_key VARCHAR(100) PRIMARY KEY,
                    setting_value TEXT
                )
            """)
            for key, value in data.items():
                cursor.execute("""
                    INSERT INTO system_settings (setting_key, setting_value) 
                    VALUES (%s, %s) 
                    ON DUPLICATE KEY UPDATE setting_value = %s
                """, (key, str(value), str(value)))
                
            conn.commit()
            if any(str(k).startswith('usd_') for k in data.keys()):
                invalidate_usd_pricing_cache()
                page_cache.clear()
            if 'maintenance_mode' in data:
                is_maint = str(data['maintenance_mode']).strip().lower() in ('true', '1', 'yes', 'on')
                set_maintenance_cache(is_maint)
                page_cache.clear()
            else:
                is_maint = is_maintenance_mode()
            return jsonify({
                'success': True,
                'message': 'Settings saved successfully!',
                'maintenance_mode': is_maint,
            })
        except Exception as e:
            return jsonify({'error': str(e)}), 500
        finally:
            conn.close()


    @app.route('/api/admin/delete-user/<int:user_id>', methods=['DELETE'])
    @admin_required(super_only=True)
    def admin_delete_user(user_id):
        # 🟢 EXACT MATCH: Aapka admin session 'admin_id' use karta hai
        if not session.get('admin_id'):
            return jsonify({'success': False, 'message': 'Unauthorized - Admin login required'}), 403

        conn = None
        cursor = None
        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # 1. Child tables clean karo (Foreign key error rokne ke liye)
            tables_to_clean = [
                ("user_purchases", "user_id"),
                ("reviews", "user_id"),
                ("resumes", "user_id"),
                ("activity_logs", "user_id"),
                ("ai_cover_letters", "user_id"),
                ("user_downloads", "user_id")
            ]

            for table, col in tables_to_clean:
                try:
                    cursor.execute(f"DELETE FROM {table} WHERE {col} = %s", (user_id,))
                except Exception:
                    pass

            # 2. Main users table se delete karo
            cursor.execute("DELETE FROM users WHERE id = %s", (user_id,))
            conn.commit()

            return jsonify({'success': True, 'message': 'User deleted successfully'})

        except Exception as e:
            if conn:
                conn.rollback()
            print(f"Delete Error: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            if cursor:
                cursor.close()
            if conn:
                conn.close()


    @app.route('/api/admin/reset-password', methods=['POST'])
    @admin_required(super_only=True)
    def admin_reset_password():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        new_hash = bcrypt.generate_password_hash(data['new_password']).decode('utf-8')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, data['user_id']))
        conn.commit()
        conn.close()
        return jsonify({'success': True})


    @app.route('/api/admin/edit-user', methods=['POST'])
    @admin_required(super_only=False)
    def admin_edit_user():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                UPDATE users 
                SET full_name = %s, email = %s, plan_type = %s 
                WHERE id = %s
            """, (data['name'], data['email'], data['plan'], data['user_id']))
            
            conn.commit()
            return jsonify({'success': True})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)})
        finally:
            conn.close()


    @app.route('/api/admin/toggle-user-status/<int:user_id>', methods=['POST']) 
    @admin_required(super_only=False)
    def admin_toggle_status(user_id):
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM users WHERE id = %s", (user_id,))
        user = cursor.fetchone()
        
        if user:
            new_status = 'Suspended' if user['status'] == 'Active' else 'Active'
            cursor.execute("UPDATE users SET status = %s WHERE id = %s", (new_status, user_id))
            conn.commit()
            conn.close()
            return jsonify({'success': True, 'new_status': new_status})
        
        conn.close()
        return jsonify({'success': False, 'message': 'User ID not found'})


    @app.route('/api/admin/analytics')
    @admin_required(super_only=False)
    def admin_analytics():
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        ensure_default_template_row(cursor, conn)

        # 1. User Growth
        cursor.execute("""
            SELECT DATE_FORMAT(created_at, '%d %b') as date_label, COUNT(*) as count 
            FROM users 
            WHERE created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
            GROUP BY DATE(created_at), date_label 
            ORDER BY DATE(created_at) ASC
        """)
        growth_data = cursor.fetchall()
        
        # 2. Downloads Trend (exclude legacy duplicate 'Resume PDF' / '? ...' rows)
        cursor.execute(f"""
            SELECT DATE_FORMAT(created_at, '%d %b') as date_label, COUNT(*) as count 
            FROM resume_activity 
            WHERE activity_type IN ('downloaded_pdf', 'downloaded_docx') 
            AND {CLEAN_ACTIVITY_FILTER}
            AND created_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
            GROUP BY DATE(created_at), date_label 
            ORDER BY DATE(created_at) ASC
        """)
        download_data = cursor.fetchall()

        # 3. Template Usage (Direct DB Template Count)
        cursor.execute("SELECT display_name, COALESCE(downloads, 0) as downloads FROM templates ORDER BY downloads DESC")
        templates_data = cursor.fetchall()
        conn.close()

        labels = [t['display_name'] for t in templates_data if (t['downloads'] or 0) > 0]
        counts = [int(t['downloads']) for t in templates_data if (t['downloads'] or 0) > 0]
        total_downloads = sum(int(t['downloads'] or 0) for t in templates_data)

        # Agar kisi template ka download abhi 0 ho toh default list handle karo
        if not labels:
            labels = [t['display_name'] for t in templates_data]
            counts = [0 for _ in templates_data]

        return jsonify({
            'total_downloads': total_downloads,
            'user_growth': {
                'labels': [row['date_label'] for row in growth_data],
                'data': [int(row['count']) for row in growth_data]
            },
            'downloads_trend': {
                'labels': [row['date_label'] for row in download_data],
                'data': [int(row['count']) for row in download_data]
            },
            'template_usage': {
                'labels': labels,
                'data': counts
            }
        })    


    @app.route('/api/admin/upload-image', methods=['POST'])
    @admin_required(super_only=False)
    def admin_upload_webp_image():
        """Compress any uploaded photo to WebP KB and upload rapidly to Cloudinary."""
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401

        file = request.files.get('file')
        if not file or not getattr(file, 'filename', ''):
            return jsonify({'success': False, 'message': 'Please choose an image file.'}), 400

        folder = (request.form.get('folder') or 'general').strip().lower()
        try:
            from backend.services.cloudinary_upload import MAX_RAW_IMAGE_BYTES, upload_webp_to_cloudinary
            file.stream.seek(0)
            raw_bytes = file.stream.read(MAX_RAW_IMAGE_BYTES + 1)
            result = upload_webp_to_cloudinary(raw_bytes, preset_key=folder)
            return jsonify({'success': True, **result})
        except ValueError as err:
            return jsonify({'success': False, 'message': str(err)}), 400
        except Exception as err:
            print(f"Admin WebP Upload Error: {err}")
            return jsonify({'success': False, 'message': str(err) or 'Image upload failed.'}), 500


    @app.route('/api/admin/add-template', methods=['POST'])
    @admin_required(super_only=False)
    def add_template():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        try:
            name = (request.form.get('name') or '').strip().lower()
            display_name = (request.form.get('display_name') or '').strip()
            category = (request.form.get('category') or 'professional').strip().lower()
            description = (request.form.get('description') or '').strip()
            badge = (request.form.get('badge') or '').strip()
            is_premium = str(request.form.get('is_premium') or '').strip().lower() in ('true', '1', 'yes', 'on')
            try:
                price_val = max(0, int(float(request.form.get('price') or 0)))
            except (TypeError, ValueError):
                price_val = 0
            try:
                raw_usd = request.form.get('price_usd')
                price_usd_val = max(0.0, round(float(raw_usd), 2)) if raw_usd not in (None, '') else 0.0
            except (TypeError, ValueError):
                price_usd_val = 0.0
            if price_usd_val == 0.0 and is_premium and price_val > 0:
                price_usd_val = inr_to_default_usd(price_val)
            position = request.form.get('position')
            
            json_spec = (request.form.get('json_spec') or request.form.get('spec_json') or '').strip()

            # 🛡️ name becomes a file name -> allow only safe characters (blocks ../ tricks)
            if not re.fullmatch(r"[a-z0-9][a-z0-9_-]{1,39}", name):
                return jsonify({'success': False,
                                'message': 'Invalid template name. Use only a-z, 0-9, - and _ (2-40 chars).'}), 400
            if json_spec and len(json_spec) > 200_000:
                return jsonify({'success': False, 'message': 'Template file too large.'}), 400
            
            # Keep Cloudinary / external HTTPS URLs untouched; only normalize local 127.0.0.1/localhost dev paths
            raw_img_url = (request.form.get('image_url') or '').strip()
            if ('127.0.0.1' in raw_img_url or 'localhost' in raw_img_url) and '/static/images/template-previews/' in raw_img_url:
                raw_img_url = raw_img_url.split('/static/images/template-previews/', 1)[1].lstrip('/')
            image_url = raw_img_url or f"{name}.png"

            # Save JSON template spec (cloned from default if not supplied)
            json_path = os.path.join(current_app.root_path, 'templates/resume_templates', f"{name}.json")
            if json_spec:
                try:
                    spec_obj = json.loads(json_spec)
                except ValueError:
                    return jsonify({'success': False, 'message': 'Invalid JSON spec syntax.'}), 400
                if not isinstance(spec_obj, dict):
                    return jsonify({'success': False, 'message': 'JSON spec must be a JSON object.'}), 400
            elif os.path.exists(json_path):
                with open(json_path, "r", encoding="utf-8") as f:
                    spec_obj = json.load(f)
            else:
                spec_obj = dict(get_spec('default'))

            spec_obj['id'] = name
            spec_obj['name'] = display_name or spec_obj.get('name') or name.title()
            spec_obj['label'] = display_name or spec_obj.get('label') or name.title()
            if description:
                spec_obj['description'] = description
            spec_obj['premium'] = bool(is_premium)
            spec_obj['price'] = int(price_val)
            spec_obj['price_usd'] = float(price_usd_val)
            if raw_img_url.startswith(('http://', 'https://')):
                spec_obj['preview'] = raw_img_url
            elif not spec_obj.get('preview') and raw_img_url:
                spec_obj['preview'] = f"images/template-previews/{raw_img_url}"
            with open(json_path, "w", encoding="utf-8") as f:
                json.dump(spec_obj, f, indent=2)

            # Database Insertion
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
            try:
                ensure_currency_columns(cursor, conn)
                sort_order = 0
                if position == 'start':
                    cursor.execute("SELECT MAX(sort_order) as max_val FROM templates")
                    result = cursor.fetchone()
                    max_val = result['max_val'] if result and result['max_val'] else 0
                    sort_order = max_val + 10

                insert_sql = """
                    INSERT INTO templates
                    (name, display_name, category, description, image_file, badge, is_premium, price, price_usd, sort_order)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """
                insert_vals = (name, display_name or name.title(), category, description, image_url, badge, is_premium, price_val, price_usd_val, sort_order)
                try:
                    cursor.execute(insert_sql, insert_vals)
                except pymysql.err.DataError as data_err:
                    if getattr(data_err, 'args', [None])[0] == 1406:
                        cursor.execute("ALTER TABLE templates MODIFY COLUMN image_file TEXT NULL")
                        cursor.execute(insert_sql, insert_vals)
                    else:
                        raise

                conn.commit()
                templates_cache.clear()
                page_cache.clear()
            finally:
                cursor.close()
                conn.close()
            
            return jsonify({'success': True, 'message': 'Template published with Cloudinary preview & pricing!'})

        except Exception as e:
            print(f"Add Template Error: {e}")
            return jsonify({'success': False, 'message': 'Could not create template.'}), 500


    @app.route('/api/admin/template/<int:tpl_id>', methods=['GET'])
    @admin_required(super_only=False)
    def get_admin_template_detail(tpl_id):
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            cursor.execute("SELECT * FROM templates WHERE id = %s LIMIT 1", (tpl_id,))
            row = cursor.fetchone()
            if not row:
                return jsonify({'success': False, 'message': 'Template not found'}), 404
            name = str(row.get('name') or '').strip().lower()
            json_path = os.path.join(current_app.root_path, 'templates/resume_templates', f"{name}.json")
            json_spec_str = ''
            if name and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", name) and os.path.exists(json_path):
                try:
                    with open(json_path, 'r', encoding='utf-8') as f:
                        json_spec_str = f.read()
                except Exception:
                    json_spec_str = ''
            return jsonify({
                'success': True,
                'template': {
                    'id': row['id'],
                    'name': name,
                    'display_name': row.get('display_name') or '',
                    'category': row.get('category') or 'professional',
                    'description': row.get('description') or '',
                    'image_file': row.get('image_file') or '',
                    'badge': row.get('badge') or '',
                    'is_premium': bool(row.get('is_premium')),
                    'price': int(float(row.get('price') or 0)),
                    'price_usd': inr_to_default_usd(row.get('price'), row.get('price_usd')),
                },
                'json_spec': json_spec_str,
            })
        finally:
            cursor.close()
            conn.close()


    @app.route('/api/admin/update-template', methods=['POST'])
    @admin_required(super_only=False)
    def update_template():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        tpl_id = data.get('id')
        if not tpl_id:
            return jsonify({'success': False, 'message': 'Template ID required.'}), 400

        display_name = str(data.get('display_name') or '').strip()
        category = str(data.get('category') or '').strip().lower()
        description = str(data.get('description') or '').strip()
        badge = str(data.get('badge') or '').strip()
        is_premium = bool(data.get('is_premium'))
        try:
            price_val = max(0, int(float(data.get('price') if data.get('price') is not None else 0)))
        except (TypeError, ValueError):
            price_val = None
        try:
            price_usd_val = max(0.0, round(float(data.get('price_usd')), 2)) if data.get('price_usd') not in (None, '') else None
        except (TypeError, ValueError):
            price_usd_val = None
        raw_img_url = str(data.get('image_url') or '').strip()
        if ('127.0.0.1' in raw_img_url or 'localhost' in raw_img_url) and '/static/images/template-previews/' in raw_img_url:
            raw_img_url = raw_img_url.split('/static/images/template-previews/', 1)[1].lstrip('/')

        json_spec = str(data.get('json_spec') or '').strip()
        spec_obj = None
        if json_spec:
            if len(json_spec) > 200_000:
                return jsonify({'success': False, 'message': 'Template JSON too large.'}), 400
            try:
                spec_obj = json.loads(json_spec)
            except ValueError:
                return jsonify({'success': False, 'message': 'Invalid JSON spec syntax.'}), 400
            if not isinstance(spec_obj, dict):
                return jsonify({'success': False, 'message': 'JSON spec must be a JSON object.'}), 400

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            ensure_currency_columns(cursor, conn)
            cursor.execute("SELECT name, display_name, category, description, image_file, price, price_usd FROM templates WHERE id = %s LIMIT 1", (tpl_id,))
            existing = cursor.fetchone()
            if not existing:
                return jsonify({'success': False, 'message': 'Template not found.'}), 404

            tpl_name = str(existing.get('name') or '').strip().lower()
            final_display = display_name or existing.get('display_name') or tpl_name.title()
            final_category = category or existing.get('category') or 'professional'
            final_desc = description if 'description' in data else (existing.get('description') or '')
            final_img = raw_img_url if 'image_url' in data and raw_img_url else (existing.get('image_file') or f"{tpl_name}.png")
            final_price = price_val if price_val is not None else int(float(existing.get('price') or 0))
            final_price_usd = price_usd_val if price_usd_val is not None else inr_to_default_usd(final_price, existing.get('price_usd'))
            if final_price_usd == 0.0 and is_premium and final_price > 0:
                final_price_usd = inr_to_default_usd(final_price)

            update_sql = """
                UPDATE templates
                SET display_name=%s,
                    category=%s,
                    description=%s,
                    image_file=%s,
                    is_premium=%s,
                    price=%s,
                    price_usd=%s,
                    badge=%s
                WHERE id=%s
            """
            update_vals = (final_display, final_category, final_desc, final_img, is_premium, final_price, final_price_usd, badge, tpl_id)
            try:
                cursor.execute(update_sql, update_vals)
            except pymysql.err.DataError as data_err:
                if getattr(data_err, 'args', [None])[0] == 1406:
                    cursor.execute("ALTER TABLE templates MODIFY COLUMN image_file TEXT NULL")
                    cursor.execute(update_sql, update_vals)
                else:
                    raise

            if tpl_name and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", tpl_name):
                json_path = os.path.join(current_app.root_path, 'templates/resume_templates', f"{tpl_name}.json")
                if spec_obj is None and os.path.exists(json_path):
                    try:
                        with open(json_path, 'r', encoding='utf-8') as f:
                            spec_obj = json.load(f)
                    except Exception:
                        spec_obj = None
                if isinstance(spec_obj, dict):
                    spec_obj['id'] = tpl_name
                    spec_obj['name'] = final_display
                    spec_obj['label'] = final_display
                    spec_obj['description'] = final_desc
                    spec_obj['premium'] = bool(is_premium)
                    spec_obj['price'] = int(final_price)
                    spec_obj['price_usd'] = float(final_price_usd)
                    if str(final_img).startswith(('http://', 'https://')):
                        spec_obj['preview'] = final_img
                    with open(json_path, 'w', encoding='utf-8') as f:
                        json.dump(spec_obj, f, indent=2)

            conn.commit()
            templates_cache.clear()
            page_cache.clear()
            return jsonify({'success': True, 'message': 'Template updated completely!'})
        finally:
            cursor.close()
            conn.close()


    @app.route('/api/admin/delete-template/<int:id>', methods=['DELETE'])
    @admin_required(super_only=True)
    def delete_template(id):
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("DELETE FROM templates WHERE id = %s", (id,))
        conn.commit()
        conn.close()
        return jsonify({'success': True})    


    @app.route('/api/admin/export/csv')
    @admin_required(super_only=True)
    def admin_export_csv(): # <--- Renamed
        if 'admin_id' not in session: return redirect(url_for('admin_login_page'))
        
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT id, full_name, email, plan_type, status, created_at FROM users")
        users = cursor.fetchall()
        conn.close()

        output = io.StringIO()
        writer = csv.writer(output)
        
        # Header
        writer.writerow(['User ID', 'Full Name', 'Email', 'Plan', 'Status', 'Join Date'])
        
        # Rows
        for user in users:
            writer.writerow([user['id'], user['full_name'], user['email'], user['plan_type'], user['status'], user['created_at']])
        
        output.seek(0)
        
        return Response(
            output,
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment;filename=users_report.csv"}
        )


    @app.route('/api/admin/export/pdf')
    @admin_required(super_only=True)
    def admin_export_pdf(): # <--- 🔴 NAME CHANGED HERE (Error Solved)
        if 'admin_id' not in session: return redirect(url_for('admin_login_page'))
        
        pdf = FPDF()
        pdf.add_page()
        pdf.set_font("Arial", size=12)
        
        pdf.cell(200, 10, txt="ATS Resume Builder - Admin Report", ln=1, align='C')
        pdf.cell(200, 10, txt=f"Generated on: {datetime.now().strftime('%Y-%m-%d %H:%M')}", ln=1, align='C')
        pdf.ln(10)
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) as count FROM users")
        users_count = int(cursor.fetchone()['count'] or 0)
        
        cursor.execute("SELECT COUNT(*) as count FROM saved_resumes")
        resumes_count = int(cursor.fetchone()['count'] or 0)

        cursor.execute("SELECT COALESCE(SUM(downloads), 0) as count FROM templates")
        downloads_count = int(cursor.fetchone()['count'] or 0)
        
        conn.close()

        pdf.cell(200, 10, txt=f"Total Users: {users_count}", ln=1)
        pdf.cell(200, 10, txt=f"Total Resumes Created: {resumes_count}", ln=1)
        pdf.cell(200, 10, txt=f"Total Resume Downloads: {downloads_count}", ln=1)
        
        raw_pdf = pdf.output(dest='S')
        pdf_bytes = raw_pdf.encode('latin-1') if isinstance(raw_pdf, str) else bytes(raw_pdf)
        response = make_response(pdf_bytes)
        response.headers['Content-Type'] = 'application/pdf'
        response.headers['Content-Disposition'] = 'attachment; filename=analytics_report.pdf'
        return response


    @app.route('/furqan/logout')
    def admin_logout():
        session.pop('admin_id', None)
        session.pop('admin_name', None)
        session.pop('is_admin_logged_in', None)
        return redirect(url_for('admin_login_page'))


    @app.route('/admin')
    @app.route('/admin-login')
    @app.route('/admin/<path:subpath>')
    def trap_admin_route(subpath=None):
        custom_html = """
        <!DOCTYPE html>
        <html lang="en">
        <head>
            <meta charset="UTF-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Access Denied</title>
            <script src="https://cdn.tailwindcss.com"></script>
            <link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.4.0/css/all.min.css">
        </head>
        <body class="bg-slate-950 text-white min-h-screen flex items-center justify-center p-4">
            <div class="max-w-md w-full text-center bg-slate-900/90 backdrop-blur-xl border border-red-500/40 p-6 sm:p-8 rounded-3xl shadow-2xl relative overflow-hidden">
                
                <!-- Glow background -->
                <div class="absolute -top-12 -left-12 w-36 h-36 bg-red-600/20 rounded-full blur-3xl pointer-events-none"></div>
                <div class="absolute -bottom-12 -right-12 w-36 h-36 bg-purple-600/20 rounded-full blur-3xl pointer-events-none"></div>

                <!-- Full Meme Image Box (No Cropping) -->
                <div class="w-full rounded-2xl overflow-hidden mb-6 border border-white/10 shadow-lg bg-black flex items-center justify-center">
                    <img src="https://res.cloudinary.com/lvdqyicr/image/upload/v1787843362/Gemini_Generated_Image_h0kw0qh0kw0qh0kw.png" 
                         alt="Chala Ja" 
                         class="w-full h-auto max-h-[380px] object-contain block">
                </div>

                <h1 class="text-2xl font-black text-white mb-2 tracking-wide flex items-center justify-center gap-2">
                    <span>Looking For Something?</span> 😉
                </h1>
                <p class="text-gray-400 text-sm mb-6 leading-relaxed">
                    Yahan kuch nahi hai bhai! Galat raste par aa gaye ho.
                </p>

                <a href="/" class="inline-flex items-center justify-center gap-2 bg-gradient-to-r from-blue-600 to-indigo-600 hover:from-blue-500 hover:to-indigo-500 text-white text-sm font-bold px-6 py-3.5 rounded-xl transition-all shadow-lg shadow-blue-600/30 hover:scale-[1.02] active:scale-95 w-full">
                    <i class="fas fa-arrow-left"></i> Chala ja home pag par BSDK 🫵🏻😂
                </a>
            </div>
        </body>
        </html>
        """
        return render_template_string(custom_html), 403


    @app.route('/api/admin/change-password', methods=['POST'])
    @admin_required(super_only=False)
    def change_admin_password():
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        new_password = str(data.get('new_password') or '').strip()
        
        if len(new_password) < ADMIN_PW_MIN_LEN or len(new_password) > ADMIN_PW_MAX_LEN:
            msg = f'Password must be {ADMIN_PW_MIN_LEN}-{ADMIN_PW_MAX_LEN} characters'
            return jsonify({'success': False, 'error': msg, 'message': msg}), 400
        
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("UPDATE admins SET password = %s WHERE id = %s",
                           (hash_admin_password(new_password), session['admin_id']))
            conn.commit()
        finally:
            conn.close()
        
        return jsonify({'success': True, 'message': 'Password updated successfully!'})


    @app.route('/api/admin/add-admin', methods=['POST'])
    @admin_required(super_only=True)
    def add_new_admin():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401

        # 👇 SIRF SUPER ADMIN ALLOWED
        if session.get('admin_role') != 'Super Admin':
            return jsonify({'success': False, 'message': 'Permission Denied! Only Super Admin can add users.'}), 403

        data = request.get_json(silent=True) or {}
        full_name = str(data.get('full_name') or '').strip()[:100]
        email = str(data.get('email') or '').strip()[:150]
        password = str(data.get('password') or '').strip()
        role = str(data.get('role') or 'Admin').strip()

        if not full_name or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            return jsonify({'success': False, 'message': 'Valid name and email are required'}), 400
        if role not in ('Admin', 'Super Admin'):
            return jsonify({'success': False, 'message': 'Invalid role'}), 400
        if len(password) < ADMIN_PW_MIN_LEN or len(password) > ADMIN_PW_MAX_LEN:
            return jsonify({'success': False,
                            'message': f'Password must be {ADMIN_PW_MIN_LEN}-{ADMIN_PW_MAX_LEN} characters'}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("INSERT INTO admins (full_name, email, password, role) VALUES (%s, %s, %s, %s)",
                           (full_name, email, hash_admin_password(password), role))
            conn.commit()
            return jsonify({'success': True})
        except Exception as e:
            conn.rollback()
            print(f"Add admin error: {type(e).__name__}: {e}")
            return jsonify({'success': False, 'message': 'Could not add admin (email may already exist).'}), 500
        finally:
            conn.close()


    @app.route('/api/admin/send-newsletter', methods=['POST'])
    @admin_required(super_only=True)
    def send_newsletter():
        if 'admin_id' not in session:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401

        data = request.json or {}
        send_type = data.get('send_type', 'blast')
        test_email = data.get('test_email', '').strip()
        
        subject = data.get('subject', '').strip()
        message_body = data.get('message', '').strip()
        banner_image = data.get('banner_image', '').strip()
        action_btn_text = data.get('action_btn_text', '').strip()
        action_btn_url = data.get('action_btn_url', '').strip()
        footer_note = data.get('footer_note', '').strip()

        if not subject or not message_body:
            return jsonify({'success': False, 'message': 'Subject and message are required!'}), 400

        BREVO_API_KEY = os.getenv("BREVO_API_KEY")
        if not BREVO_API_KEY:
            return jsonify({'success': False, 'message': 'BREVO_API_KEY missing in .env file!'}), 500

        url = "https://api.brevo.com/v3/smtp/email"
        headers = {
            "accept": "application/json",
            "api-key": BREVO_API_KEY,
            "content-type": "application/json"
        }

        # --- MODE 1: SINGLE TEST EMAIL ---
        if send_type == 'test':
            if not test_email:
                return jsonify({'success': False, 'message': 'Please provide a test email address!'}), 400

            test_html = build_newsletter_html("Admin Tester", subject, message_body, banner_image, action_btn_text, action_btn_url, footer_note)
            test_text = build_newsletter_text("Admin Tester", subject, message_body, action_btn_text, action_btn_url, footer_note)
            payload = {
                "sender": {"name": "Mohammad Meraj | ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
                "replyTo": {"name": "Mohammad Meraj", "email": "atsresumepro01@gmail.com"},
                "to": [{"email": test_email, "name": "Admin Tester"}],
                "subject": subject,
                "htmlContent": test_html,
                "textContent": test_text
            }

            try:
                res = requests.post(url, json=payload, headers=headers, timeout=15)
                if res.status_code in [200, 201, 202]:
                    return jsonify({'success': True, 'message': f'✅ Test email sent successfully to {test_email}!'})
                else:
                    return jsonify({'success': False, 'message': f'Brevo API Error ({res.status_code}): {res.text}'}), 500
            except Exception as e:
                return jsonify({'success': False, 'message': f"Request Error: {str(e)}"}), 500

        # --- MODE 2: BLAST TO ALL REGISTERED USERS ---
        conn = get_db_connection()
        try:
            try:
                import pymysql
                cursor = conn.cursor(pymysql.cursors.DictCursor)
            except Exception:
                cursor = conn.cursor()

            cursor.execute("SELECT email, full_name FROM users WHERE email IS NOT NULL AND email != ''")
            users = cursor.fetchall()

            if not users:
                return jsonify({'success': False, 'message': 'No registered users found!'}), 404

            sent_count = 0
            for u in users:
                if isinstance(u, dict):
                    u_email = u.get('email')
                    u_name = u.get('full_name') or 'User'
                else:
                    u_email = u[0]
                    u_name = u[1] if len(u) > 1 and u[1] else 'User'

                if not u_email:
                    continue

                user_html = build_newsletter_html(u_name, subject, message_body, banner_image, action_btn_text, action_btn_url, footer_note)
                user_text = build_newsletter_text(u_name, subject, message_body, action_btn_text, action_btn_url, footer_note)
                payload = {
                    "sender": {"name": "Mohammad Meraj | ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
                    "replyTo": {"name": "Mohammad Meraj", "email": "atsresumepro01@gmail.com"},
                    "to": [{"email": u_email, "name": u_name}],
                    "subject": subject,
                    "htmlContent": user_html,
                    "textContent": user_text
                }
                try:
                    res = requests.post(url, json=payload, headers=headers, timeout=10)
                    if res.status_code in [200, 201, 202]:
                        sent_count += 1
                except Exception as mail_err:
                    print(f"Failed sending to {u_email}: {mail_err}")

            return jsonify({'success': True, 'message': f'🎉 Newsletter successfully blasted to {sent_count} users!'})

        except Exception as e:
            print(f"🔥 Newsletter DB Exception: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            if conn:
                conn.close()


    @app.route('/api/admin/toggle-admin-status/<int:id>', methods=['POST']) 
    @admin_required(super_only=True)
    def toggle_admin_status(id):
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        # Super Admin Check
        if session.get('admin_role') != 'Super Admin':
            return jsonify({'success': False, 'message': 'Permission Denied!'}), 403
            
        if id == session['admin_id']:
            return jsonify({'success': False, 'message': "You cannot suspend yourself!"}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT status FROM admins WHERE id = %s", (id,))
        admin = cursor.fetchone()
        
        if not admin:
            conn.close()
            return jsonify({'success': False, 'message': 'Admin ID not found'}), 404
            
        new_status = 'suspended' if admin['status'] == 'active' else 'active'
        cursor.execute("UPDATE admins SET status = %s WHERE id = %s", (new_status, id))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True, 'new_status': new_status})


    @app.route('/api/admin/delete-admin/<int:id>', methods=['DELETE'])
    @admin_required(super_only=True)
    def delete_admin(id):
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        if session.get('admin_role') != 'Super Admin':
            return jsonify({'success': False, 'message': 'Permission Denied!'}), 403
        
        if id == session['admin_id']:
            return jsonify({'success': False, 'message': "You cannot delete yourself!"}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        
        # 👇 FIX: Query 'admins' table
        cursor.execute("DELETE FROM admins WHERE id = %s", (id,))
        conn.commit()
        conn.close()
        
        return jsonify({'success': True})


    @app.route('/api/admin/user-details/<int:user_id>', methods=['GET'])
    @admin_required(super_only=False)
    def get_user_details(user_id):
        if 'admin_id' not in session: 
            return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        
        try:
            # 1. User Basic Info (IST formatted)
            cursor.execute("""
                SELECT 
                    id, full_name, email, plan_type, status, ai_credits, profile_pic,
                    DATE_FORMAT(DATE_ADD(joined_at, INTERVAL 330 MINUTE), '%%b %%d, %%Y') as joined_date,
                    DATE_FORMAT(DATE_ADD(COALESCE(last_active, joined_at), INTERVAL 330 MINUTE), '%%b %%d, %%Y - %%h:%%i %%p') as formatted_last_active
                FROM users 
                WHERE id = %s
            """, (user_id,))
            user = cursor.fetchone()

            if not user:
                return jsonify({'success': False, 'message': 'User not found'}), 404

            joined_at_str = user.get('joined_date') or 'N/A'
            last_active_str = user.get('formatted_last_active') or joined_at_str

            # 2. Resumes Created Count & Real Download Count
            cursor.execute("SELECT COUNT(*) as count FROM saved_resumes WHERE user_id = %s", (user_id,))
            res_count_row = cursor.fetchone()
            resume_count = res_count_row['count'] if isinstance(res_count_row, dict) else res_count_row[0]

            cursor.execute(f"""
                SELECT COUNT(*) as count FROM resume_activity
                WHERE user_id = %s
                  AND activity_type IN ('downloaded_pdf', 'downloaded_docx')
                  AND {CLEAN_ACTIVITY_FILTER}
            """, (user_id,))
            dl_count_row = cursor.fetchone()
            download_count = dl_count_row['count'] if isinstance(dl_count_row, dict) else dl_count_row[0]

            # 3. Saved Documents
            cursor.execute("""
                SELECT id, title, template_name, 
                       DATE_FORMAT(DATE_ADD(updated_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_updated_at
                FROM saved_resumes 
                WHERE user_id = %s 
                ORDER BY updated_at DESC
            """, (user_id,))
            saved_docs_raw = cursor.fetchall() or []
            saved_docs = []
            for d in saved_docs_raw:
                saved_docs.append({
                    'id': d['id'],
                    'title': d['title'] or 'Untitled Resume',
                    'template_name': d['template_name'] or 'default',
                    'updated_at': d.get('formatted_updated_at') or 'Recently'
                })

            # 4. Downloaded PDFs
            cursor.execute("""
                SELECT id, resume_title, template_name, pdf_url, 
                       DATE_FORMAT(DATE_ADD(downloaded_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_downloaded_at
                FROM user_downloaded_resumes 
                WHERE user_id = %s 
                ORDER BY downloaded_at DESC
            """, (user_id,))
            downloaded_pdfs_raw = cursor.fetchall() or []
            downloaded_pdfs = []
            for p in downloaded_pdfs_raw:
                downloaded_pdfs.append({
                    'id': p['id'],
                    'resume_title': p['resume_title'] or 'Generated Resume',
                    'template_name': p['template_name'] or 'default',
                    'pdf_url': p['pdf_url'],
                    'downloaded_at': p.get('formatted_downloaded_at') or 'Recently'
                })

            # 5. Purchased Premium Templates
            purchases = []
            try:
                cursor.execute("""
                    SELECT template_name, access_type, 
                           DATE_FORMAT(DATE_ADD(purchase_date, INTERVAL 330 MINUTE), '%%d %%b %%Y') as purchase_date 
                    FROM user_purchases 
                    WHERE user_id = %s 
                    ORDER BY purchase_date DESC
                """, (user_id,))
                purchases = cursor.fetchall() or []
            except Exception:
                purchases = []

            # 6. Active Dates for Calendar
            active_dates = []
            try:
                cursor.execute("""
                    SELECT DISTINCT DATE_FORMAT(activity_date, '%%Y-%%m-%%d') as act_date 
                    FROM user_login_history 
                    WHERE user_id = %s
                """, (user_id,))
                date_rows = cursor.fetchall() or []
                active_dates = [d['act_date'] if isinstance(d, dict) else d[0] for d in date_rows]
            except Exception as e:
                print("Error fetching active dates:", e)
                active_dates = []

            return jsonify({
                'success': True,
                'user': {
                    'id': user['id'],
                    'full_name': user['full_name'],
                    'email': user['email'],
                    'plan_type': user['plan_type'] or 'Free',
                    'ai_credits': user['ai_credits'] if user['ai_credits'] is not None else 0,
                    'status': user['status'] or 'Active',
                    'joined_at': joined_at_str,
                    'last_active': last_active_str,
                    'resume_count': resume_count,
                    'download_count': download_count,
                    'saved_docs': saved_docs,
                    'downloaded_pdfs': downloaded_pdfs,
                    'purchases': purchases,
                    'active_dates': active_dates
                }
            })
        except Exception as e:
            print("Error fetching details:", e)
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            cursor.close()
            conn.close()


    @app.route('/api/admin/update-user-resources', methods=['POST'])
    @admin_required(super_only=True)
    def update_user_resources():
        if 'admin_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.json
        user_id = data.get('user_id')
        new_plan = data.get('plan_type')
        new_credits = data.get('ai_credits')
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            cursor.execute("""
                UPDATE users 
                SET plan_type = %s, ai_credits = %s 
                WHERE id = %s
            """, (new_plan, new_credits, user_id))
            
            conn.commit()
            return jsonify({'success': True, 'message': 'User resources updated successfully!'})
        except Exception as e:
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            conn.close()


    @app.route('/fix-template-images', methods=['POST'])
    @admin_required(super_only=True)
    def fix_template_images():
        if 'admin_id' not in session: return "Admin login required", 403
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Magic Query: Har template ka image_file wahi kar do jo uska naam hai + .png
            # Example: Agar naam 'modern' hai to image ho jayegi 'modern.png'
            
            sql = "UPDATE templates SET image_file = CONCAT(name, '.png')"
            cursor.execute(sql)
            conn.commit()
            
            return jsonify({
                'success': True, 
                'message': 'All template images updated to match their names! (e.g. modern -> modern.png)'
            })
            
        except Exception as e:
            return f"Error: {e}"
        finally:
            conn.close()


    @app.route('/clean-old-templates', methods=['POST'])
    @admin_required(super_only=True)
    def clean_old_templates():
        if 'admin_id' not in session: return "Admin login required", 403
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Jin templates ka naam 'temp' se shuru hota hai unhe uda do
            # Kyunki humne naye naam (modern, classic) rakh liye hain
            sql = "DELETE FROM templates WHERE name LIKE 'temp%'"
            cursor.execute(sql)
            conn.commit()
            
            deleted_count = cursor.rowcount
            return jsonify({
                'success': True, 
                'message': f'Deleted {deleted_count} old garbage templates (temp1, temp2, etc.)'
            })
            
        except Exception as e:
            return f"Error: {e}"
        finally:
            conn.close()


    @app.route('/fix-missing-names', methods=['POST'])
    @admin_required(super_only=True)
    def fix_missing_names():
        if 'admin_id' not in session: return "Admin login required", 403
        
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Magic Query: Jiska naam khali hai, use 'luxury' set kar do
            cursor.execute("UPDATE saved_resumes SET template_name = 'luxury' WHERE template_name = '' OR template_name IS NULL")
            conn.commit()
            
            return jsonify({
                'success': True, 
                'message': 'Fixed! Empty resumes are now named "luxury".'
            })
            
        except Exception as e:
            return f"Error: {e}"
        finally:
            conn.close()


    @app.route('/api/admin/reviews/toggle', methods=['POST'])
    @admin_required(super_only=False)
    def admin_toggle_review():
        # (Old check `session.get('is_admin')` never matched: that key is never set anywhere,
        #  so approving/hiding reviews always failed. @admin_required above does the real check.)
        data = request.get_json(silent=True) or {}
        review_id = data.get('review_id')
        status = 1 if data.get('status') in (True, 1, '1', 'true', 'True') else 0
        try:
            review_id = int(review_id)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': 'Invalid review id'}), 400

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("UPDATE reviews SET is_approved = %s WHERE id = %s", (status, review_id))
            conn.commit()
            return jsonify({'success': True, 'message': 'Review status updated instantly'})
        finally:
            conn.close()


    @app.route('/api/admin/reviews/all', methods=['GET'])
    @admin_required(super_only=False)
    def admin_get_all_reviews():
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            cursor.execute("""
                SELECT r.id, r.user_id, r.user_name, r.rating, r.comment, r.is_approved, 
                       DATE_FORMAT(DATE_ADD(r.created_at, INTERVAL 330 MINUTE), '%%d %%b %%Y, %%h:%%i %%p') as formatted_date,
                       u.email
                FROM reviews r
                LEFT JOIN users u ON r.user_id = u.id
                ORDER BY r.id DESC
            """)
            reviews = cursor.fetchall() or []
            return jsonify({'success': True, 'reviews': reviews})
        except Exception as e:
            print(f"Error fetching admin reviews: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            cursor.close()
            conn.close()


    @app.route('/api/admin/reviews/delete/<int:review_id>', methods=['POST'])
    @admin_required(super_only=False)
    def admin_delete_review_with_warning(review_id):
        if 'admin_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        send_warning = data.get('send_warning', False)
        warning_reason = data.get('reason', 'Violation of community guidelines and vulgar content.').strip()

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        
        try:
            # 1. Fetch user & review details before deletion
            cursor.execute("""
                SELECT r.id, r.comment, r.user_name, u.email 
                FROM reviews r
                LEFT JOIN users u ON r.user_id = u.id
                WHERE r.id = %s
            """, (review_id,))
            review_item = cursor.fetchone()

            if not review_item:
                return jsonify({'success': False, 'message': 'Review not found'}), 404

            target_email = review_item.get('email')
            target_name = review_item.get('user_name') or 'User'
            flagged_comment = review_item.get('comment')

            # 2. Warning Email via Brevo (agar checkbox checked ho aur email valid ho)
            if send_warning and target_email:
                BREVO_API_KEY = os.getenv("BREVO_API_KEY")
                if BREVO_API_KEY:
                    mail_payload = {
                        "sender": {"name": "ATS Resume Pro Trust & Safety", "email": "atsresumepro01@gmail.com"},
                        "to": [{"email": target_email, "name": target_name}],
                        "subject": "⚠️ Policy Violation Warning: Your Review Has Been Removed",
                        "htmlContent": f"""
                            <div style="font-family: Arial, sans-serif; padding: 24px; color: #1e293b; max-width: 600px; border: 1px solid #e2e8f0; border-radius: 12px;">
                                <h2 style="color: #dc2626;">Content Removal Notice</h2>
                                <p>Hi <b>{target_name}</b>,</p>
                                <p>Your recent review submitted on <b>ATS Resume Pro</b> has been deleted by our moderation team due to a violation of our community standards.</p>
                                
                                <div style="background-color: #fef2f2; border-left: 4px solid #ef4444; padding: 12px; margin: 16px 0;">
                                    <p style="margin: 0; font-size: 13px; color: #991b1b;"><b>Removed Content:</b><br>"{flagged_comment}"</p>
                                </div>
                                
                                <p><b>Reason for Action:</b><br>{warning_reason}</p>
                                <p style="font-size: 13px; color: #64748b; margin-top: 20px;">Continued violations may result in account suspension or loss of access to premium services.</p>
                            </div>
                        """
                    }
                    headers = {
                        "accept": "application/json",
                        "api-key": BREVO_API_KEY,
                        "content-type": "application/json"
                    }
                    try:
                        requests.post("https://api.brevo.com/v3/smtp/email", json=mail_payload, headers=headers, timeout=10)
                    except Exception as mail_err:
                        print(f"Warning email dispatch failed: {mail_err}")

            # 3. Delete from reviews table
            cursor.execute("DELETE FROM reviews WHERE id = %s", (review_id,))
            conn.commit()

            return jsonify({'success': True, 'message': 'Review deleted successfully and user notified.'})

        except Exception as e:
            if conn: conn.rollback()
            print(f"Review delete error: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            cursor.close()
            conn.close()


    @app.route('/api/admin/trigger-monthly-backup', methods=['POST'])
    @admin_required(super_only=True)
    def trigger_monthly_backup():
        if 'admin_id' not in session:
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401
            
        success = generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com")
        if success:
            return jsonify({'success': True, 'message': 'ZIP archive sent to merajmohammed00123@gmail.com successfully!'})
        else:
            return jsonify({'success': False, 'message': 'Backup failed or no records in last 30 days.'}), 500
