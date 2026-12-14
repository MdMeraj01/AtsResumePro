"""Public blog pages (/blog, /blog/<slug>) and admin article CRUD APIs."""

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



def register_blog_routes(app):

    @app.route('/blog')
    @guest_cached
    def blog():
        ensure_blog_slugs()
        where = " WHERE status = 'published'" if blog_seo_ready() else ""
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM blog_posts" + where + " ORDER BY created_at DESC")
            posts = cursor.fetchall()
        finally:
            conn.close()
        return render_template('company/blog.html', posts=posts)


    @app.route('/blog/<slug>')
    def blog_post(slug):
        ensure_blog_slugs()
        ready = blog_seo_ready()
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            post = None
            legacy = blog_seo.LEGACY_SLUG.fullmatch(slug)
            if legacy:
                cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (int(legacy.group(1)),))
                post = cursor.fetchone()
                if post and ready and post.get('slug'):
                    return redirect(f"/blog/{post['slug']}", code=301)
            elif ready:
                cursor.execute("SELECT * FROM blog_posts WHERE slug = %s", (slug,))
                post = cursor.fetchone()
                if not post and blog_redirects_ready():
                    cursor.execute("SELECT post_id FROM blog_redirects WHERE old_slug = %s", (slug,))
                    moved = cursor.fetchone()
                    if moved:
                        cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (moved['post_id'],))
                        target = cursor.fetchone()
                        if target and target.get('slug'):
                            return redirect(f"/blog/{target['slug']}", code=301)
            is_admin = bool(session.get('admin_id'))
            is_draft = bool(post) and ready and str(post.get('status') or 'published') != 'published'
            if not post or (is_draft and not is_admin):
                return render_template('404.html'), 404

            # count a view once per visitor session, never for bots / admin previews / drafts
            viewed = session.get('viewed_posts', [])
            if not is_draft and not is_admin and not _looks_like_bot() and post['id'] not in viewed:
                cursor.execute("UPDATE blog_posts SET views = views + 1 WHERE id = %s", (post['id'],))
                conn.commit()
                post['views'] = (post.get('views') or 0) + 1
                session['viewed_posts'] = (viewed + [post['id']])[-30:]

            cursor.execute("SELECT * FROM blog_posts WHERE id <> %s" + (" AND status = 'published'" if ready else "") + " ORDER BY created_at DESC LIMIT 12", (post['id'],))
            others = cursor.fetchall()
        finally:
            conn.close()

        cat = post.get('category')
        others.sort(key=lambda p: 0 if (cat and p.get('category') == cat) else 1)     # same category first (stable: newest first)
        related = others[:3]

        page_url = SITE_URL + blog_url(post)
        img = blog_img(post.get('image_file'), 1200)
        og_image = img if img.startswith('http') else SITE_URL + img
        desc = blog_seo.seo_description(post)
        return render_template('company/blog_post.html', post=post, related=related, is_draft=is_draft,
                               page_url=page_url, og_image=og_image, seo_desc=desc,
                               seo_title_text=blog_seo.seo_title(post), reading_minutes=blog_seo.reading_time(post.get('content')),
                               jsonld=blog_seo.build_jsonld(post, page_url, SITE_URL, og_image, desc))


    @app.route('/api/admin/blog/<int:id>', methods=['GET'])
    @admin_required(super_only=False)
    def get_blog_for_edit(id):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (id,))
            post = cursor.fetchone()
        finally:
            conn.close()
        if not post:
            return jsonify({'success': False, 'message': 'Post not found'}), 404
        out = {k: (v.isoformat() if hasattr(v, 'isoformat') else v) for k, v in post.items()}
        out['seo_ready'] = blog_seo_ready()
        return jsonify({'success': True, 'post': out})


    @app.route('/api/admin/blog/add', methods=['POST'])
    @admin_required(super_only=False)
    def add_blog():
        fields, err = _blog_payload()
        if err:
            return jsonify({'success': False, 'message': err}), 400
        ready = blog_seo_ready()
        conn = get_db_connection()
        try:
            cursor = get_safe_cursor(conn)
            now = datetime.now()
            cols = ['title', 'summary', 'content', 'image_file', 'author', 'views', 'created_at']
            vals = [fields['title'], fields['summary'], fields['content'], fields['image_url'] or 'default.jpg',
                    session.get('admin_name', 'ATS Pro Admin'), 0, now]
            slug = None
            if ready:
                slug = unique_blog_slug(cursor, fields['slug'] or blog_seo.slugify(fields['title']))
                cols += ['slug', 'meta_title', 'meta_description', 'category', 'status', 'updated_at']
                vals += [slug, fields['meta_title'] or None, fields['meta_description'] or None, fields['category'] or None, fields['status'], now]
            cursor.execute(f"INSERT INTO blog_posts ({', '.join(cols)}) VALUES ({', '.join(['%s'] * len(cols))})", vals)
            new_id = cursor.lastrowid
            conn.commit()
            msg = 'Saved as draft.' if (ready and fields['status'] == 'draft') else 'Blog published successfully!'
            return jsonify({'success': True, 'message': msg, 'id': new_id, 'url': f"/blog/{slug}" if slug else f"/blog/post-{new_id}"})
        except Exception as e:
            conn.rollback()
            print(f"❌ Blog add error: {type(e).__name__}: {e}")
            return jsonify({'success': False, 'message': 'Could not save the post. Check the server log.'}), 500
        finally:
            conn.close()


    @app.route('/api/admin/blog/update/<int:id>', methods=['POST'])
    @admin_required(super_only=False)
    def update_blog(id):
        fields, err = _blog_payload()
        if err:
            return jsonify({'success': False, 'message': err}), 400
        ready = blog_seo_ready()
        conn = get_db_connection()
        try:
            cursor = get_safe_cursor(conn)
            cursor.execute("SELECT * FROM blog_posts WHERE id = %s", (id,))
            old = cursor.fetchone()
            if not old:
                return jsonify({'success': False, 'message': 'Post not found'}), 404
            sets = ['title = %s', 'summary = %s', 'content = %s']
            vals = [fields['title'], fields['summary'], fields['content']]
            if fields['image_url']:
                sets.append('image_file = %s'); vals.append(fields['image_url'])
            slug = old.get('slug')
            if ready:
                wanted = fields['slug'] or old.get('slug') or blog_seo.slugify(fields['title'])
                if wanted != old.get('slug'):
                    slug = unique_blog_slug(cursor, wanted, exclude_id=id)
                    if old.get('slug') and slug != old['slug'] and blog_redirects_ready():
                        cursor.execute("INSERT IGNORE INTO blog_redirects (old_slug, post_id) VALUES (%s, %s)", (old['slug'], id))
                sets += ['slug = %s', 'meta_title = %s', 'meta_description = %s', 'category = %s', 'status = %s', 'updated_at = %s']
                vals += [slug, fields['meta_title'] or None, fields['meta_description'] or None, fields['category'] or None, fields['status'], datetime.now()]
            vals.append(id)
            cursor.execute(f"UPDATE blog_posts SET {', '.join(sets)} WHERE id = %s", vals)
            conn.commit()
            return jsonify({'success': True, 'message': 'Post updated.', 'id': id, 'url': f"/blog/{slug}" if slug else f"/blog/post-{id}"})
        except Exception as e:
            conn.rollback()
            print(f"❌ Blog update error: {type(e).__name__}: {e}")
            return jsonify({'success': False, 'message': 'Could not update the post. Check the server log.'}), 500
        finally:
            conn.close()


    @app.route('/api/admin/delete-blog/<int:id>', methods=['DELETE'])
    @admin_required(super_only=False)
    def delete_blog(id):
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM blog_posts WHERE id = %s", (id,))
            if blog_redirects_ready():
                cursor.execute("DELETE FROM blog_redirects WHERE post_id = %s", (id,))
            conn.commit()
        finally:
            conn.close()
        return jsonify({'success': True})
