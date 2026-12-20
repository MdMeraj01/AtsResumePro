"""Resume AI generation endpoints, save/load, PDF/DOCX/TXT export, resume import/audit, and template APIs."""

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



def register_builder_routes(app):

    @app.route('/api/ai/summary', methods=['POST'])
    def generate_ai_summary():
        """Generate professional summary or interview questions using AI"""
        
        # 1. Login Check
        if 'user_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401

        data = request.get_json(silent=True) or {}
        full_name = str(data.get('full_name') or '')
        custom_prompt = str(data.get('custom_prompt') or '')
        is_interview_req = (
            str(data.get('source') or '').strip().lower() == 'interview_prep'
            or full_name.strip().lower() in ('interview questions', 'interview answer')
            or 'interview question' in custom_prompt.lower()
        )
        if is_interview_req and not _user_has_subscription(session['user_id']):
            return jsonify({
                'success': False,
                'error': 'SUBSCRIPTION_REQUIRED',
                'message': 'AI Interview Prep is available exclusively for paid plan subscribers. Upgrade to unlock!',
                'url': '/pricing#plans',
                'label': 'View Plans',
            }), 403

        # 2. Credits Check & Deduct (-1)
        has_credits, remaining_credits = check_and_deduct_credits(session['user_id'])
        
        if not has_credits:
            return jsonify({
                'success': False, 
                'error': 'NO_CREDITS', 
                'message': 'No credits left! Please upgrade.'
            }), 403

        try:
            job_title = data.get('job_title', '')
            technical_skills = data.get('technical_skills', '')
            experience_count = data.get('experience_count', 0)
            
            # If custom prompt is provided, use it
            if custom_prompt:
                prompt = custom_prompt
            else:
                # 🟢 UPDATED PROMPT FOR STRICT 4-5 LINES
                prompt = f"""Generate a compelling professional resume summary for {full_name} who is a {job_title}. 
                
                Technical Skills: {technical_skills}. 
                Experience: {experience_count} positions. 
                
                Requirements:
                - Create a short professional summary of strictly 4 to 5 lines maximum.
                - Highlight key technical skills.
                - Show experience level briefly.
                - Make it ATS-friendly with relevant keywords.
                - Sound professional and achievement-oriented.
                - Tailor specifically for a {job_title} role.
                - Do not exceed 5 lines under any circumstances.
                
                Return only the summary text without any additional explanations or intro."""

            # Call AI
            summary = call_gemini_ai(prompt, 4096)
            
            # 3. Return Summary AND New Credit Balance
            return jsonify({
                'success': True,
                'summary': summary,
                'credits_left': remaining_credits 
            })
            
        except Exception as e:
            return jsonify({'error': str(e)}), 500


    @app.route('/api/ai/description', methods=['POST'])
    def generate_ai_description():
        """Generate description for education/experience/projects"""
        
        # 1. Login Check
        if 'user_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401

        # 2. Credits Check & Deduct (-1)
        has_credits, remaining_credits = check_and_deduct_credits(session['user_id'])
        
        if not has_credits:
            return jsonify({
                'success': False, 
                'error': 'NO_CREDITS', 
                'message': 'No credits left! Please upgrade.'
            }), 403

        try:
            data = request.json
            section_type = data.get('section_type')
            content = data.get('content', {})
            
            # 🟢 UPDATED PROMPTS FOR STRICTLY 2 LINES ONLY
            if section_type == 'education':
                prompt = f"""Generate a professional description for education entry.
                Degree: {content.get('degree')}
                Field: {content.get('field')}
                School: {content.get('school')}
                Requirements:
                - Strictly limit the entire response to exactly 2 lines/sentences.
                - Keep it short, clean, and highly impactful.
                Return only the description text without numbers, bullets, or extra words."""

            elif section_type == 'experience':
                prompt = f"""Generate a professional work experience description.
                Position: {content.get('position')}
                Company: {content.get('company')}
                Requirements:
                - Strictly limit the entire response to exactly 2 lines/sentences.
                - Highlight core responsibilities and skills in those 2 lines.
                Return only the description text without numbers, bullets, or extra words."""

            elif section_type == 'project':
                prompt = f"""Generate a professional project description.
                Project: {content.get('name')}
                Requirements:
                - Strictly limit the entire response to exactly 2 lines/sentences.
                - Explain the goal and technology stack used briefly in those 2 lines.
                Return only the description text without numbers, bullets, or extra words."""

            else:
                return jsonify({'error': 'Invalid section type'}), 400
            
            # Call AI
            description = call_gemini_ai(prompt, 4096)
            
            return jsonify({
                'success': True,
                'description': description,
                'credits_left': remaining_credits
            })
            
        except Exception as e:
            return jsonify({'error': str(e)}), 500


    @app.route('/api/ai/suggestions', methods=['POST'])
    @rate_limit(15, 600, key_func=user_or_ip_key)
    def get_ai_suggestions():
        if not session.get('user_id'):
            return jsonify({'success': False, 'error': 'LOGIN_REQUIRED',
                            'message': 'Please login to use AI suggestions.'}), 401
        try:
            data = request.get_json(silent=True) or {}
            step = data.get('step')
            resume_data = data.get('resume_data')
            
            prompt = f"""Suggest improvements for the {step} section of this resume.
            Resume Data: {json.dumps(resume_data)}
            Return valid JSON array."""

            # --- CHANGED: Increased token limit to 4096 ---
            suggestions_result = call_gemini_ai(prompt, 4096)
            
            try:
                suggestions_result = suggestions_result.strip()
                if suggestions_result.startswith('```json'):
                    suggestions_result = suggestions_result[7:]
                if suggestions_result.endswith('```'):
                    suggestions_result = suggestions_result[:-3]
                
                suggestions = json.loads(suggestions_result)
                return jsonify({'suggestions': suggestions})
            except:
                return jsonify({'suggestions': get_fallback_suggestions(step)})
                
        except Exception as e:
            return jsonify({'error': str(e)}), 500


    @app.route('/api/save-resume', methods=['POST'])
    def save_resume():
        if 'user_id' not in session: return jsonify({'error': 'Unauthorized'}), 401
        
        data = request.get_json(silent=True) or {}
        resume_data = data.get('data') or {}
        design_tpl = (resume_data.get('design') or {}).get('template') if isinstance(resume_data, dict) else None
        template_name = normalize_template_name(data.get('template_name') or design_tpl, default='default')
        resume_id = data.get('resume_id') or data.get('id')
        
        # 👇 NEW: Check if this is an auto-save (e.g. before download)
        is_auto_save = data.get('is_auto_save', False)

        personal = resume_data.get('personal', {}) if isinstance(resume_data, dict) else {}
        full_name = (personal.get('name') or personal.get('fullName') or personal.get('firstName') or '').strip()
        role_title = (personal.get('title') or personal.get('jobTitle') or '').strip()
        title = (f"{full_name} {role_title}".strip() or "Untitled Resume")[:150]

        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            if resume_id:
                cursor.execute(
                    "SELECT id FROM saved_resumes WHERE id = %s AND user_id = %s LIMIT 1",
                    (resume_id, session['user_id']),
                )
                if not cursor.fetchone():
                    return jsonify({'success': False, 'message': 'Saved resume not found.'}), 404
                # Update Existing (No Count Increase)
                cursor.execute("""
                    UPDATE saved_resumes 
                    SET resume_data = %s, template_name = %s, title = %s, updated_at = NOW()
                    WHERE id = %s AND user_id = %s
                """, (json.dumps(resume_data), template_name, title, resume_id, session['user_id']))
            else:
                # Insert New
                cursor.execute("""
                    INSERT INTO saved_resumes (user_id, template_name, title, resume_data) 
                    VALUES (%s, %s, %s, %s)
                """, (session['user_id'], template_name, title, json.dumps(resume_data)))
                resume_id = cursor.lastrowid
                
                # 👇 FIX: Log 'created' ONLY if it's a Manual Save (Not Auto-Save)
                # This prevents double counting when user downloads a new resume
                if not is_auto_save:
                    cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details) VALUES (%s, 'created', %s)", 
                                   (session['user_id'], template_name))

            conn.commit()
            return jsonify({'success': True, 'id': int(resume_id), 'resume_id': int(resume_id), 'title': title, 'message': 'Resume saved successfully!'})
            
        except Exception as e:
            print(f"Save Error: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            conn.close()


    @app.route('/api/get-resume/<int:resume_id>')
    def get_resume(resume_id):
        # Security: strictly require an authenticated user and verify ownership
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'error': 'Unauthorized'}), 401

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            cursor.execute(
                "SELECT * FROM saved_resumes WHERE id = %s AND user_id = %s LIMIT 1",
                (resume_id, user_id),
            )
            resume = cursor.fetchone()
        finally:
            cursor.close()
            conn.close()

        if resume:
            # JSON string ko wapas Object banao
            if isinstance(resume['resume_data'], str):
                resume['resume_data'] = json.loads(resume['resume_data'])
            return jsonify({'success': True, 'resume': resume, 'data': resume['resume_data']})
        else:
            return jsonify({'success': False, 'message': 'Resume not found'}), 404


    @app.route('/api/export/pdf', methods=['POST'])
    def export_pdf():
        if 'user_id' not in session:
            return jsonify({'error': 'Unauthorized'}), 401

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        
        try:
            cursor.execute("SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s", (session['user_id'],))
            user = cursor.fetchone()

            db_plan = str(user['plan_type']).strip().capitalize() if user else 'Free'
            current_limit = int(user['resume_limit']) if user else 3
            current_plan = db_plan
            if payments_sandbox_enabled():
                current_plan, _, current_limit = apply_demo_user_overlay(session['user_id'], db_plan, 0, current_limit)

            if str(current_plan).lower() == 'free' and current_limit <= 0:
                return jsonify({'success': False, 'error': 'LIMIT_REACHED', 'message': 'Free limit over'}), 403

            data = request.get_json(silent=True) or {}
            # 🟢 Clean accurate template name (never fall back to 'modern' for default design)
            template_name = normalize_template_name(data.get('template_name'), default='default')
            ensure_default_template_row(cursor, conn)

            # 🔒 Premium templates need an unlocked plan/purchase (same rule as /api/check-template-access)
            has_access, _is_premium, _reason, _display = check_user_template_access(conn, template_name)
            if not has_access:
                return jsonify({'success': False, 'error': 'PREMIUM_REQUIRED',
                                'message': 'This template is premium. Please upgrade or unlock it to download.'}), 403

            resume_data = data.get('resume_data')
            full_html = data.get('full_html', '')
            candidate_name = data.get('candidate_name', 'Resume')

            if not resume_data and not full_html:
                return jsonify({'success': False, 'message': 'Resume data missing'}), 400

            # Fast Vector Text PDF (ReportLab Engine)
            pdf_bytes = render_resume_pdf(
                template_name=template_name,
                resume_data=resume_data,
                full_html=full_html,
                candidate_name=candidate_name,
            )

            if not pdf_bytes:
                return jsonify({'success': False, 'message': 'PDF generation failed on server.'}), 500

            # Limit deduction
            if payments_sandbox_enabled() and consume_demo_download(session['user_id'], db_plan):
                pass
            elif current_plan == 'Free':
                cursor.execute("UPDATE users SET resume_limit = %s WHERE id = %s", (current_limit - 1, session['user_id']))

            # 🟢 SIRF WOHI TEMPLATE INCREMENT HOGA JO CHUNA GAYA HAI
            cursor.execute("""
                UPDATE templates 
                SET downloads = COALESCE(downloads, 0) + 1 
                WHERE LOWER(name) = %s
            """, (template_name,))

            # 🟢 RESUME ACTIVITY ME BHI WOHI ACTUAL TEMPLATE NAME JAYEGA
            cursor.execute("""
                INSERT INTO resume_activity (user_id, activity_type, details, created_at) 
                VALUES (%s, 'downloaded_pdf', %s, NOW())
            """, (session['user_id'], template_name))

            cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))
            conn.commit()

            print(f"✅ Success Download Count: {template_name} for User {session['user_id']}")

            return send_file(
                io.BytesIO(pdf_bytes),
                mimetype='application/pdf',
                as_attachment=True,
                download_name=f"{candidate_name}.pdf"
            )

        except Exception as e:
            print(f"❌ PDF Export Error: {e}")
            return jsonify({'success': False, 'message': str(e)}), 500
        finally:
            if cursor: cursor.close()
            if conn: conn.close()


    @app.route('/api/builder/export/<fmt>', methods=['POST'])
    def builder_export(fmt):
        exporters = {
            'pdf': (render_pdf, 'application/pdf', 'downloaded_pdf'),
            'docx': (render_docx, 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'downloaded_docx'),
            'txt': (render_txt, 'text/plain; charset=utf-8', 'downloaded_txt'),
        }
        if fmt not in exporters:
            return jsonify({'error': 'not_found', 'message': 'Unsupported export format.'}), 404
        if 'user_id' not in session:
            return jsonify({'error': 'login_required', 'message': 'Log in to download your resume.',
                            'url': '/login?tab=signup', 'label': 'Log in'}), 401

        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        try:
            body = request.get_json(silent=True) or {}
            resume = clean_resume(body.get('data'))
            template_name = normalize_template_name(resume['design']['template'], default='default')
            ensure_default_template_row(cursor, conn)

            has_access, _is_prem, _reason, _disp = check_user_template_access(conn, template_name)
            if not has_access:
                return jsonify({'error': 'premium',
                                'message': f"The {template_name.title()} template is premium. Unlock it or get Pro to download.",
                                'url': '/pricing', 'label': 'See pricing'}), 403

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
            out_bytes = render_fn(resume)
            if not out_bytes:
                return jsonify({'error': 'failed', 'message': 'Could not generate file.'}), 500

            if payments_sandbox_enabled() and consume_demo_download(session['user_id'], db_plan):
                pass
            elif current_plan == 'Free':
                cursor.execute("UPDATE users SET resume_limit = %s WHERE id = %s", (current_limit - 1, session['user_id']))
            cursor.execute("UPDATE templates SET downloads = COALESCE(downloads, 0) + 1 WHERE LOWER(name) = %s", (template_name,))
            cursor.execute("INSERT INTO resume_activity (user_id, activity_type, details, created_at) VALUES (%s, %s, %s, NOW())",
                           (session['user_id'], activity_type, template_name))
            cursor.execute("UPDATE users SET last_active = NOW() WHERE id = %s", (session['user_id'],))
            conn.commit()

            if fmt == 'pdf':
                person_name = (resume['personal'].get('name') or '').strip()
                archive_title = f"{person_name} Resume" if person_name else "My Resume"
                threading.Thread(
                    target=_archive_pdf_async,
                    args=(session['user_id'], bytes(out_bytes), archive_title, template_name),
                    daemon=True,
                ).start()

            safe_name = re.sub(r"[^A-Za-z0-9]+", "_", resume['personal'].get('name') or '').strip("_") or "My"
            return send_file(io.BytesIO(out_bytes), mimetype=mime, as_attachment=True, download_name=f"{safe_name}_Resume.{fmt}")
        except Exception as e:
            print(f"Builder export error ({fmt}): {e}")
            return jsonify({'error': 'server_error', 'message': 'Download failed on server. Please try again.'}), 500
        finally:
            if cursor: cursor.close()
            if conn: conn.close()


    @app.route('/api/ai/generate', methods=['POST'])
    @rate_limit(30, 600, key_func=user_or_ip_key)
    def api_ai_generate():
        if 'user_id' not in session:
            return jsonify({'success': False, 'error': 'login_required', 'message': 'Log in to use AI writing.',
                            'url': '/login?tab=signup', 'label': 'Log in'}), 401
        body = request.get_json(silent=True) or {}
        is_structured = isinstance(body, dict) and str(body.get('kind', '')) in AI_TASKS
        legacy_prompt = str(body.get('prompt', '') or '').strip()[:4000] if isinstance(body, dict) else ''
        if not is_structured and not legacy_prompt:
            return jsonify({'success': False, 'error': 'bad_request', 'message': 'Invalid request.'}), 400

        uid = session['user_id']
        ok, credits_left = check_and_deduct_credits(uid)
        if not ok:
            return jsonify({'success': False, 'error': 'no_credits', 'message': 'You have used all your AI credits. Upgrade to get more.',
                            'url': '/pricing', 'label': 'Get AI credits'}), 402

        def _refund_credit():
            if credits_left == 'Unlimited':
                return
            rconn = get_db_connection()
            try:
                rcur = rconn.cursor()
                rcur.execute("UPDATE users SET ai_credits = COALESCE(ai_credits, 0) + 1 WHERE id = %s", (uid,))
                rconn.commit()
            finally:
                rconn.close()

        try:
            if is_structured:
                kind = str(body['kind'])
                html = ai_service.generate(kind, body.get('context'), str(body.get('text', ''))[:6000])
                resp = {'html': html}
                if isinstance(credits_left, int):
                    resp['credits_left'] = credits_left
                return jsonify(resp)
            content = call_gemini_ai(legacy_prompt)
            return jsonify({'success': True, 'content': content, 'credits_left': credits_left})
        except ai_service.AIUnavailable as exc:
            _refund_credit()
            return jsonify({'success': False, 'error': 'unavailable', 'message': str(exc)}), 503
        except ai_service.AIError as exc:
            _refund_credit()
            return jsonify({'success': False, 'error': 'ai_error', 'message': str(exc)}), 502
        except Exception as exc:
            _refund_credit()
            print(f"AI generate error: {exc}")
            return jsonify({'success': False, 'error': 'ai_error', 'message': 'AI could not write this right now. Please try again.'}), 502


    @app.route('/api/export/docx', methods=['POST'])
    def export_docx():
        # ... (Keep existing DOCX export logic) ...
        return jsonify({'error': 'Use previous working DOCX code here'}) # Re-paste previous logic if needed


    @app.route('/api/resume/history', methods=['GET'])
    def get_resume_history():
        return jsonify({'success': True, 'resumes': []})


    @app.route('/api/health/ai', methods=['GET'])
    def ai_health_check():
        api_ready = False
        if API_KEY and API_KEY != 'your-google-api-key-here':
            api_ready = True
        return jsonify({
            'gemini_available': api_ready,
            'model_used':'gemini-2.5-flash',
            'status': 'operational' if api_ready else 'configured_but_not_verified'
        })


    @app.route('/api/templates', methods=['GET'])
    def get_templates():
        templates, user_plan = _load_enriched_templates(session.get('user_id'))
        return jsonify({
            'templates': templates,
            'user_plan': user_plan
        })


    @app.route('/api/check-download-limit', methods=['POST'])
    def check_download_limit():
        data = request.get_json(silent=True) or {}
        template_name = normalize_template_name(data.get('template_name'), default='default')

        if 'user_id' not in session:
            return jsonify({'success': True, 'message': 'Guest download allowed'})

        user_id = session['user_id']
        conn = None
        try:
            conn = get_db_connection()
            # 🟢 FIX: get_safe_cursor use karo taaki 'dictionary' keyword error na aaye
            cursor = get_safe_cursor(conn)

            cursor.execute("SELECT plan_type, resume_limit FROM users WHERE id = %s", (user_id,))
            user = cursor.fetchone()

            plan = (user.get('plan_type') or 'Free').capitalize() if user else 'Free'
            limits_left = user.get('resume_limit', 3) if user else 3
            if payments_sandbox_enabled():
                plan, _, limits_left = apply_demo_user_overlay(user_id, plan, 0, limits_left)

            if str(plan).lower() == 'free' and limits_left <= 0:
                return jsonify({
                    'success': False, 
                    'error': 'LIMIT_REACHED', 
                    'message': 'Your free download limit is over.'
                })

            return jsonify({'success': True, 'downloads_left': limits_left})

        except Exception as e:
            print(f"Limit Check Error: {e}")
            return jsonify({'success': True})
        finally:
            if conn:
                conn.close()


    @app.route('/api/check-template-access', methods=['POST'])
    def check_template_access():
        data = request.json or {}
        template_name = str(data.get('template_name', '')).strip().lower()

        if not template_name:
            return jsonify({'has_access': True, 'is_premium': False})

        conn = get_db_connection()
        try:
            has_access, is_premium, reason, display_name = check_user_template_access(conn, template_name)
            
            return jsonify({
                'has_access': has_access,
                'is_premium': is_premium,
                'reason': reason,
                'template_name': display_name
            })
        except Exception as e:
            print(f"Access Check Error: {e}")
            return jsonify({'has_access': False, 'error': str(e)}), 500
        finally:
            conn.close()


    @app.route('/api/upload-downloaded-pdf', methods=['POST'])
    @rate_limit(15, 600, key_func=user_or_ip_key)
    def upload_downloaded_pdf():
        user_id = session.get('user_id')
        if not user_id:
            return jsonify({'success': False, 'message': 'User not authenticated'}), 401
        
        data = request.get_json(silent=True) or {}
        pdf_base64 = data.get('pdf_base64')
        template_name = normalize_template_name(data.get('template_name'), default='default')
        resume_title = re.sub(r'[<>]', '', str(data.get('title') or 'My Resume'))[:120]

        if not pdf_base64 or not isinstance(pdf_base64, str):
            return jsonify({'success': False, 'message': 'PDF payload missing'}), 400

        try:
            if 'base64,' in pdf_base64:
                pdf_base64 = pdf_base64.split('base64,', 1)[1]

            pdf_bytes = base64.b64decode(pdf_base64.strip(), validate=True)
            if len(pdf_bytes) > 5 * 1024 * 1024 or not pdf_bytes.startswith(b'%PDF-'):
                return jsonify({'success': False, 'message': 'Invalid or oversized PDF payload.'}), 400

            archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name)
            return jsonify({'success': True, 'message': 'Archived successfully'})

        except Exception as e:
            print(f"❌ EXACT PDF STORAGE CRASH: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'message': str(e)}), 500


    @app.route('/api/import-and-audit-resume', methods=['POST'])
    @rate_limit(6, 600)   # free tool stays open to guests, but limited per visitor
    def import_and_audit_resume():
        if 'resume_file' not in request.files:
            return jsonify({'success': False, 'message': 'No file uploaded'}), 400

        file = request.files['resume_file']
        filename = file.filename.lower()
        extracted_text = ""
        extracted_photo_base64 = ""

        try:
            # 1. Text & Profile Photo Extraction
            if filename.endswith('.pdf'):
                reader = PdfReader(file)
                for page in reader.pages:
                    t = page.extract_text()
                    if t:
                        extracted_text += t + "\n"

                # Profile Photo Extraction
                try:
                    if len(reader.pages) > 0:
                        first_page = reader.pages[0]
                        if hasattr(first_page, 'images') and first_page.images:
                            for img in first_page.images:
                                img_bytes = img.data
                                if len(img_bytes) > 3072:
                                    mime_ext = "png" if img.name.lower().endswith('.png') else "jpeg"
                                    b64_str = base64.b64encode(img_bytes).decode('utf-8')
                                    extracted_photo_base64 = f"data:image/{mime_ext};base64,{b64_str}"
                                    print(f"✅ Extracted profile image ({len(img_bytes)} bytes)")
                                    break
                except Exception as img_err:
                    print(f"⚠️ Image extraction note: {img_err}")

            elif filename.endswith('.docx'):
                doc = Document(file)
                extracted_text = "\n".join([p.text for p in doc.paragraphs if p.text])
            else:
                return jsonify({'success': False, 'message': 'Please upload PDF or DOCX format'}), 400

            extracted_text = extracted_text.strip()
            if not extracted_text:
                return jsonify({'success': False, 'message': 'Could not extract readable text.'}), 400

            clean_text = extracted_text[:8000].replace('"', "'").replace('\\', ' ')

            # 2. Optimized Prompt (Short & concise mistakes to prevent token cut-off)
            prompt = f"""You are an ATS Resume Parser and Auditor.
    Extract resume content into JSON and provide an ATS score (0-100) and top 3 short mistake descriptions.

    RESUME CONTENT:
    {clean_text}

    Return strictly a valid JSON matching this schema:
    {{
        "ats_score": 75,
        "is_ats_friendly": true,
        "mistakes": [
            "Short mistake 1",
            "Short mistake 2",
            "Short mistake 3"
        ],
        "raw_data": {{
            "personal": {{
                "fullName": "",
                "jobTitle": "",
                "email": "",
                "phone": "",
                "location": "",
                "linkedin": "",
                "github": "",
                "portfolio": "",
                "summary": ""
            }},
            "education": [
                {{"school": "", "degree": "", "field": "", "year": "", "desc": ""}}
            ],
            "experience": [
                {{"company": "", "position": "", "start": "", "end": "", "desc": ""}}
            ],
            "projects": [
                {{"name": "", "tech": "", "desc": ""}}
            ],
            "skills": {{
                "technical": "",
                "soft": "",
                "tools": ""
            }},
            "certifications": [
                {{"name": "", "org": "", "date": "", "id": ""}}
            ]
        }}
    }}"""

            # 3. AI Execution with 8192 Tokens
            raw_response = call_gemini_json(prompt, max_tokens=8192)
            parsed_data = repair_and_parse_json(raw_response)

            # 4. Fallback if AI fails
            if not parsed_data or not isinstance(parsed_data, dict) or not parsed_data.get('raw_data'):
                print("⚠️ Running Regex fallback extractor...")
                email_match = re.search(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', extracted_text)
                phone_match = re.search(r'(?:\+?\d[\d\s().-]{8,}\d)', extracted_text)
                lines = [l.strip() for l in extracted_text.splitlines() if l.strip()]
                
                cand_name = lines[0] if lines and len(lines[0].split()) <= 4 else "Candidate Name"
                cand_title = lines[1] if len(lines) > 1 and len(lines[1].split()) <= 5 else "Software Professional"

                parsed_data = {
                    "ats_score": 70,
                    "is_ats_friendly": True,
                    "mistakes": [
                        "Resume bullet points lack quantifiable impact metrics.",
                        "Skills section needs to include more targeted technical keywords.",
                        "Summary should be specifically tailored to the target role."
                    ],
                    "raw_data": {
                        "personal": {
                            "fullName": cand_name,
                            "jobTitle": cand_title,
                            "email": email_match.group(0) if email_match else "",
                            "phone": phone_match.group(0) if phone_match else "",
                            "location": "",
                            "linkedin": "",
                            "github": "",
                            "portfolio": "",
                            "summary": extracted_text[:350]
                        },
                        "education": [],
                        "experience": [],
                        "projects": [],
                        "skills": {"technical": "", "soft": "", "tools": ""},
                        "certifications": []
                    }
                }

            # 5. Build AI Improved Data
            raw = parsed_data.get("raw_data", {})
            improved = json.loads(json.dumps(raw))
            job_t = improved.get("personal", {}).get("jobTitle") or "Software Professional"
            improved["personal"]["summary"] = f"Results-driven {job_t} with demonstrated experience in designing scalable architectures, streamlining development workflows, and delivering high-impact solutions."
            
            # Mirror sections
            for sec in ['education', 'experience', 'projects', 'certifications']:
                if not improved.get(sec) and raw.get(sec):
                    improved[sec] = raw[sec]
            if not improved.get("skills", {}).get("technical") and raw.get("skills", {}).get("technical"):
                improved["skills"] = raw["skills"]

            # Attach Photo
            if extracted_photo_base64:
                if "raw_data" in parsed_data and "personal" in parsed_data["raw_data"]:
                    parsed_data["raw_data"]["personal"]["profilePhoto"] = extracted_photo_base64
                if "personal" in improved:
                    improved["personal"]["profilePhoto"] = extracted_photo_base64

            parsed_data["improved_data"] = improved

            return jsonify({
                'success': True, 
                'data': parsed_data,
                'extracted_photo': extracted_photo_base64
            })

        except Exception as e:
            print(f"❌ Resume import error: {e}")
            import traceback
            traceback.print_exc()
            return jsonify({'success': False, 'message': str(e)}), 500
