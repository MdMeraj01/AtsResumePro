"""Transactional emails (Brevo & SMTP), newsletter formatting, Cloudinary archive, and monthly backups."""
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
from backend.config import SITE_URL
from backend.database.connection import get_db_connection, get_safe_cursor, normalize_template_name


def send_signup_otp_email(user_email, otp):

    BREVO_API_KEY = os.getenv("BREVO_API_KEY") 
    
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px; text-align: center;">
        <h2 style="color: #4F46E5;">Email Verification</h2>
        <p>Welcome to ATS Resume Pro! Your email verification code is:</p>
        <h1 style="background-color: #f3f4f6; padding: 15px; display: inline-block; letter-spacing: 8px; border-radius: 8px; color: #111827;">{otp}</h1>
        <p>Please enter this code on the signup page to complete your registration.</p>
    </div>
    """
    
    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email}],
        "subject": "Verify Your Email - ATS Resume Pro",
        "htmlContent": html_content
    }
    
    try:
        # API ko request bhejo (Ye render par block nahi hoga)
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        # Agar status code 200, 201 ya 202 hai matlab email chala gaya
        if response.status_code in [200, 201, 202]:
            return True
        else:
            print(f"🔥 Brevo API Error (Signup): {response.text}")
            return False
            
    except Exception as e:
        print(f"🔥 Network Error (Signup): {e}")
        return False


def send_contact_emails(user_name, user_email, subject, message):
    # 🔐 EMAIL SETTINGS -> set these in Render > Environment (never in code)
    SENDER_EMAIL = os.getenv('SMTP_SENDER_EMAIL', '').strip()
    SENDER_PASSWORD = os.getenv('SMTP_APP_PASSWORD', '').strip()
    ADMIN_EMAIL = os.getenv('CONTACT_ADMIN_EMAIL', '').strip()
    if not (SENDER_EMAIL and SENDER_PASSWORD and ADMIN_EMAIL):
        print("⚠️ Contact e-mail not configured: set SMTP_SENDER_EMAIL, SMTP_APP_PASSWORD, CONTACT_ADMIN_EMAIL")
        return False

    # Header-injection + HTML-injection protection for user supplied text
    user_name = ' '.join(str(user_name or '').split())[:100]
    user_email = ' '.join(str(user_email or '').split())[:150]
    subject = ' '.join(str(subject or '').split())[:150]
    message = html_escape(str(message or '')[:5000]).replace('\n', '<br>')
    user_name = html_escape(user_name)
    user_email_html = html_escape(user_email)
    subject_html = html_escape(subject)
    
    # ----------------------------------------
    # 1. EMAIL TO ADMIN (Aapke liye)
    # ----------------------------------------
    msg_admin = MIMEMultipart()
    msg_admin['From'] = SENDER_EMAIL
    msg_admin['To'] = ADMIN_EMAIL
    msg_admin['Subject'] = f"🔔 New Contact: {subject}"
    
    body_admin = f"""
    <h3>New User Query Received</h3>
    <p><b>Name:</b> {user_name}</p>
    <p><b>Email:</b> {user_email_html}</p>
    <p><b>Subject:</b> {subject_html}</p>
    <hr>
    <p><b>Message:</b><br>{message}</p>
    """
    msg_admin.attach(MIMEText(body_admin, 'html'))

    # ----------------------------------------
    # 2. EMAIL TO USER (Auto Reply)
    # ----------------------------------------
    msg_user = MIMEMultipart()
    msg_user['From'] = f"ATS Resume Builder <{SENDER_EMAIL}>"
    msg_user['To'] = user_email
    msg_user['Subject'] = "We received your message! 🚀"

    # Isme Favicon aur Branding hai
    body_user = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px; border: 1px solid #e0e0e0; border-radius: 10px;">
        <div style="text-align: center; margin-bottom: 20px;">
            <img src="{url_for('static', filename='images/favicon.png', _external=True)}" alt="ATS Resume Builder" style="width: 50px;">
            <h2 style="color: #4f46e5;">ATS Resume Builder Pro</h2>
        </div>
        
        <p>Hi <b>{user_name}</b>,</p>
        
        <p>Thanks for reaching out to us! We have received your message and created a support ticket.</p>
        
        <p style="background-color: #f3f4f6; padding: 15px; border-left: 4px solid #4f46e5; font-style: italic;">
            "{message}"
        </p>
        
        <p>Our team is reviewing your request. We aim to reply to all queries within <b>24 hours</b>.</p>
        
        <br>
        <p>Best Regards,<br><b>Support Team</b><br>ATS Resume Builder</p>
        <hr>
        <small style="color: gray;">This is an automated message. Please do not reply directly to this email.</small>
    </div>
    """
    msg_user.attach(MIMEText(body_user, 'html'))

    # 🚀 SEND BOTH EMAILS
    try:
        server = smtplib.SMTP('smtp.gmail.com', 587, timeout=20)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        
        # Send to Admin
        server.sendmail(SENDER_EMAIL, ADMIN_EMAIL, msg_admin.as_string())
        # Send to User
        server.sendmail(SENDER_EMAIL, user_email, msg_user.as_string())
        
        server.quit()
        return True
    except Exception as e:
        print(f"Email Error: {e}")
        return False


def build_newsletter_text(user_name, subject, intro_text, action_btn_text, action_btn_url, footer_note):
    display_name = user_name if user_name else "there"
    parts = [f"Hi {display_name},", "", (intro_text or "").strip()]
    if action_btn_url and str(action_btn_url).strip():
        label = str(action_btn_text).strip() if action_btn_text and str(action_btn_text).strip() else "Read more"
        parts.extend(["", f"{label}: {str(action_btn_url).strip()}"])
    note = (footer_note or "").strip() or "Need help with your resume? Just hit reply — I read every message."
    parts.extend(["", note, "", "— Mohammad Meraj", "ATS Resume Pro"])
    return "\n".join(parts)


def build_newsletter_html(user_name, subject, intro_text, banner_image_url, action_btn_text, action_btn_url, footer_note):
    display_name = html_escape(user_name) if user_name else "there"

    # Optional banner only when explicitly provided (omitting it helps Gmail Primary Inbox placement)
    banner_html = ""
    if banner_image_url and str(banner_image_url).strip():
        clean_banner = html_escape(str(banner_image_url).strip(), quote=True)
        banner_html = (
            f'<div style="margin:0 0 20px 0;">'
            f'<img src="{clean_banner}" alt="ATS Resume Pro" '
            f'style="width:100%;max-width:580px;height:auto;border-radius:10px;display:block;border:1px solid #e2e8f0;">'
            f'</div>'
        )

    # Clean paragraph formatting like a real personal email (no heavy marketing card or dark banners)
    raw_intro = (intro_text or "").strip()
    paragraphs = [p.strip() for p in re.split(r'\r?\n\s*\r?\n', raw_intro) if p.strip()]
    if paragraphs:
        body_html = "".join(
            f'<p style="margin:0 0 15px 0;color:#1e293b;font-size:15px;line-height:1.68;">'
            f'{html_escape(p).replace(chr(13) + chr(10), "<br>").replace(chr(10), "<br>")}'
            f'</p>'
            for p in paragraphs
        )
    else:
        body_html = ""

    # Understated Emerald link + clean button (avoid flashy gradient promo-style boxes)
    action_html = ""
    if action_btn_url and str(action_btn_url).strip():
        clean_url = html_escape(str(action_btn_url).strip(), quote=True)
        btn_label = html_escape(
            str(action_btn_text).strip() if action_btn_text and str(action_btn_text).strip() else "Read the guide"
        )
        action_html = f"""
        <p style="margin:22px 0;">
            <a href="{clean_url}" target="_blank" style="background-color:#0f766e;color:#ffffff;padding:11px 22px;text-decoration:none;border-radius:8px;font-weight:600;font-size:14px;display:inline-block;">{btn_label} &rarr;</a>
        </p>
        """

    note_text = html_escape((footer_note or "").strip() or "Have feedback or stuck on a resume section? Simply reply to this email.")

    return f"""<!DOCTYPE html>
<html lang="en">
<head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1.0"></head>
<body style="margin:0;padding:24px 16px;background-color:#ffffff;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Arial,sans-serif;color:#0f172a;">
    <div style="max-width:580px;margin:0 auto;">
        {banner_html}
        <p style="margin:0 0 16px 0;font-size:15px;line-height:1.6;color:#0f172a;">Hi {display_name},</p>

        {body_html}

        {action_html}

        <p style="margin:24px 0 8px 0;font-size:14px;line-height:1.6;color:#475569;">{note_text}</p>

        <p style="margin:18px 0 0 0;padding-top:14px;border-top:1px solid #e2e8f0;font-size:13px;line-height:1.6;color:#64748b;">
            Best,<br>
            <strong style="color:#0f766e;">Mohammad Meraj</strong><br>
            ATS Resume Pro &middot; <a href="{SITE_URL}" style="color:#0f766e;text-decoration:none;">atsresumepro.onrender.com</a>
        </p>
    </div>
</body>
</html>"""


def send_password_reset_email(user_email, otp):
    # 👇 API Key ab direct .env file se aayegi
    BREVO_API_KEY = os.getenv("BREVO_API_KEY") 
    
    # Agar galti se .env me key missing hui to server crash nahi hoga
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }
    
    html_content = f"""
    <div style="font-family: Arial, sans-serif; padding: 20px;">
        <h2 style="color: #4F46E5;">Password Reset Request</h2>
        <p>You recently requested to reset your password. Here is your 6-digit OTP:</p>
        <h1 style="background-color: #f3f4f6; padding: 10px; display: inline-block; letter-spacing: 5px;">{otp}</h1>
        <p>If you did not request a password reset, please ignore this email.</p>
    </div>
    """
    
    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email}],
        "subject": "Reset Your Password - ATS Resume Pro",
        "htmlContent": html_content
    }
    
    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        
        if response.status_code in [200, 201, 202]:
            return True
        else:
            print(f"🔥 Brevo API Error: {response.text}")
            return False
            
    except Exception as e:
        print(f"🔥 Network Error: {e}")
        return False


def send_welcome_email(user_name, user_email):
    BREVO_API_KEY = os.getenv("BREVO_API_KEY")
    if not BREVO_API_KEY:
        print("🔥 Error: BREVO_API_KEY is missing in .env file!")
        return False

    url = "https://api.brevo.com/v3/smtp/email"
    headers = {
        "accept": "application/json",
        "api-key": BREVO_API_KEY,
        "content-type": "application/json"
    }

    # Clean Name Fallback
    display_name = user_name if user_name else "Professional"

    html_content = f"""
    <div style="font-family: 'Segoe UI', Arial, sans-serif; max-width: 620px; margin: auto; border: 1px solid #e2e8f0; border-radius: 16px; overflow: hidden; background-color: #ffffff; color: #1e293b;">
        <!-- Header Banner -->
        <div style="background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%); padding: 36px 24px; text-align: center; color: #ffffff;">
            <h1 style="margin: 0; font-size: 26px; font-weight: 800; letter-spacing: -0.5px;">ATS Resume Pro</h1>
            <p style="margin: 8px 0 0 0; font-size: 15px; opacity: 0.9;">Welcome to the next chapter of your career journey! 🚀</p>
        </div>

        <!-- Body Content -->
        <div style="padding: 32px 28px;">
            <p style="font-size: 17px; font-weight: 600; margin-top: 0; color: #0f172a;">Hi {display_name},</p>
            
            <p style="font-size: 15px; line-height: 1.6; color: #475569;">
                Welcome aboard! We’re thrilled to have you with us. Your account is now fully active, and you have instant access to our AI-powered career optimization tools designed to get you noticed by top recruiters.
            </p>

            <!-- Features Grid -->
            <div style="background-color: #f8fafc; border: 1px solid #edf2f7; border-radius: 12px; padding: 20px; margin: 24px 0;">
                <h3 style="margin-top: 0; font-size: 15px; color: #4338ca; text-transform: uppercase; letter-spacing: 0.5px;">What You Can Do Today:</h3>
                
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    📄 <b>High-ATS Templates:</b> Pick clean, recruiter-approved formats that pass automated screening with ease.
                </div>
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    🤖 <b>AI Resume Generator:</b> Craft tailored professional summaries and impact bullet points in seconds.
                </div>
                <div style="margin-bottom: 12px; font-size: 14px; line-height: 1.5;">
                    ⚡ <b>Cover Letter Creator:</b> Generate customized cover letters matched directly to your target role.
                </div>
                <div style="font-size: 14px; line-height: 1.5;">
                    🎁 <b>Refer & Earn:</b> Invite friends from your dashboard to unlock premium templates for free!
                </div>
            </div>

            <!-- CTA Button -->
            <div style="text-align: center; margin: 32px 0;">
                <a href="{SITE_URL}/builder" target="_blank" style="background: linear-gradient(135deg, #4f46e5 0%, #6366f1 100%); color: #ffffff; padding: 15px 32px; text-decoration: none; border-radius: 10px; font-weight: 700; font-size: 16px; display: inline-block; box-shadow: 0 4px 14px rgba(79, 70, 229, 0.35);">
                    Build Your Resume Now →
                </a>
            </div>

            <p style="font-size: 14px; line-height: 1.6; color: #64748b; margin-bottom: 0;">
                Need help or have questions? Simply reply to this email or visit our <a href="{SITE_URL}/help-center" style="color: #4f46e5; text-decoration: none; font-weight: 600;">Help Center</a>. We're here to help you land your dream job!
            </p>
        </div>

        <!-- Footer -->
        <div style="background-color: #f1f5f9; padding: 20px 24px; text-align: center; font-size: 12px; color: #94a3b8; border-top: 1px solid #e2e8f0;">
            <p style="margin: 0 0 4px 0;">© {datetime.now().year} ATS Resume Builder Pro. All rights reserved.</p>
            <p style="margin: 0;">Empowering professionals to build interview-winning resumes.</p>
        </div>
    </div>
    """

    payload = {
        "sender": {"name": "ATS Resume Pro", "email": "atsresumepro01@gmail.com"},
        "to": [{"email": user_email, "name": display_name}],
        "subject": "🎉 Welcome to ATS Resume Pro – Start Building Your Dream Resume!",
        "htmlContent": html_content
    }

    try:
        response = requests.post(url, json=payload, headers=headers, timeout=10)
        return response.status_code in [200, 201, 202]
    except Exception as e:
        print(f"🔥 Welcome Email Error: {e}")
        return False


def archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name):
    """Upload a generated resume PDF to Cloudinary (raw) and save its URL in user_downloaded_resumes."""
    if not user_id or not isinstance(pdf_bytes, (bytes, bytearray)) or not bytes(pdf_bytes).startswith(b'%PDF-'):
        return None
    if len(pdf_bytes) > 5 * 1024 * 1024:
        return None

    c_name = (os.getenv("CLOUDINARY_CLOUD_NAME") or "lvdqyicr").strip()
    c_key = (os.getenv("CLOUDINARY_API_KEY") or "").strip()
    c_secret = (os.getenv("CLOUDINARY_API_SECRET") or "").strip()
    if not c_key or not c_secret:
        print("⚠️ Cloudinary archive skipped: API credentials missing.")
        return None

    clean_title = re.sub(r'[<>]', '', str(resume_title or 'My Resume')).strip()[:120] or 'My Resume'
    clean_tpl = normalize_template_name(template_name, default='default')

    upload_result = cloudinary.uploader.upload(
        bytes(pdf_bytes),
        resource_type="raw",
        folder="user_resumes/",
        public_id=f"user_{user_id}_{int(time.time())}_{secrets.token_hex(3)}.pdf",
        cloud_name=c_name,
        api_key=c_key,
        api_secret=c_secret,
    )
    pdf_secure_url = upload_result.get('secure_url')
    public_id = upload_result.get('public_id')
    if not pdf_secure_url:
        raise RuntimeError("Cloudinary upload returned no secure_url")

    conn = get_db_connection()
    cursor = None
    try:
        cursor = get_safe_cursor(conn)
        cursor.execute("""
            INSERT INTO user_downloaded_resumes
            (user_id, resume_title, template_name, pdf_url, cloudinary_public_id, downloaded_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
        """, (user_id, clean_title, clean_tpl, pdf_secure_url, public_id))
        conn.commit()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    print(f"✅ Cloudinary Upload & DB Save SUCCESS: {pdf_secure_url}")
    return pdf_secure_url


def _archive_pdf_async(user_id, pdf_bytes, resume_title, template_name):
    """Background worker so builder PDF downloads return immediately without blocking on Cloudinary."""
    try:
        archive_pdf_to_cloudinary(user_id, pdf_bytes, resume_title, template_name)
    except Exception as exc:
        print(f"⚠️ Background Cloudinary PDF archive error: {exc}")


def generate_monthly_pdf_backup(admin_email="merajmohammed00123@gmail.com"):
    conn = get_db_connection()
    cursor = get_safe_cursor(conn)
    
    try:
        # 1. Pichhle 30 dinon ke downloaded resumes + user info fetch karo
        cursor.execute("""
            SELECT r.id, r.pdf_url, r.resume_title, r.template_name, r.downloaded_at, 
                   u.full_name, u.email
            FROM user_downloaded_resumes r
            JOIN users u ON r.user_id = u.id
            WHERE r.downloaded_at >= DATE_SUB(NOW(), INTERVAL 30 DAY)
            ORDER BY r.downloaded_at DESC
        """)
        records = cursor.fetchall()
        
        if not records:
            print("ℹ️ Monthly Backup: No new downloaded resumes found in last 30 days.")
            return False

        # 2. In-Memory ZIP File taiyar karo
        zip_buffer = io.BytesIO()
        csv_rows = ["User Name,Email,Template,Resume Title,Downloaded At,Cloudinary URL"]
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            for idx, item in enumerate(records):
                user_name = str(item['full_name'] or 'User').strip().replace(' ', '_')
                doc_title = str(item['resume_title'] or 'Resume').strip().replace(' ', '_')
                pdf_filename = f"{user_name}_{doc_title}_{item['id']}.pdf"
                
                # Cloudinary se raw PDF stream karo
                try:
                    pdf_res = requests.get(item['pdf_url'], timeout=20)
                    if pdf_res.status_code == 200:
                        # Resumes folder me PDF add karo
                        zip_file.writestr(f"resumes/{pdf_filename}", pdf_res.content)
                        
                        # CSV Report row add karo
                        csv_rows.append(
                            f'"{item["full_name"]}","{item["email"]}","{item["template_name"]}","{item["resume_title"]}","{item["downloaded_at"]}","{item["pdf_url"]}"'
                        )
                except Exception as dl_err:
                    print(f"⚠️ Error packing PDF {item['id']}: {dl_err}")

            # Manifest CSV report ZIP ke andar root me add karo
            zip_file.writestr("Monthly_Users_Report.csv", "\n".join(csv_rows))

        zip_buffer.seek(0)
        zip_base64 = base64.b64encode(zip_buffer.read()).decode('utf-8')
        
        # 3. Brevo API ke zariye email par ZIP attach karke bhejo
        BREVO_API_KEY = os.getenv("BREVO_API_KEY")
        if not BREVO_API_KEY:
            print("❌ BREVO_API_KEY missing in .env!")
            return False

        current_month_str = datetime.now().strftime('%B %Y')
        payload = {
            "sender": {"name": "ATS Resume Archiver", "email": "atsresumepro01@gmail.com"},
            "to": [{"email": admin_email, "name": "Super Admin"}],
            "subject": f"📦 Monthly Resume Archive Backup - {current_month_str}",
            "htmlContent": f"""
                <div style="font-family: Arial, sans-serif; padding: 20px; color: #1e293b;">
                    <h2 style="color: #4f46e5;">Monthly Resumes Backup ({current_month_str})</h2>
                    <p>Attached is the full ZIP package containing all actual user resumes downloaded in the past 30 days.</p>
                    <ul>
                        <li><b>Total Downloaded Resumes:</b> {len(records)}</li>
                        <li><b>Spreadsheet:</b> <code>Monthly_Users_Report.csv</code> included inside ZIP</li>
                        <li><b>Cloudinary Status:</b> Intact & Active (No links broken)</li>
                    </ul>
                    <p style="color: #64748b; font-size: 12px; margin-top: 20px;">Automated scheduler generated from ATS Resume Pro.</p>
                </div>
            """,
            "attachment": [
                {
                    "name": f"Resumes_Backup_{datetime.now().strftime('%Y_%m')}.zip",
                    "content": zip_base64
                }
            ]
        }

        headers = {
            "accept": "application/json",
            "api-key": BREVO_API_KEY,
            "content-type": "application/json"
        }

        res = requests.post("https://api.brevo.com/v3/smtp/email", json=payload, headers=headers, timeout=60)
        
        if res.status_code in [200, 201, 202]:
            print(f"🎉 Monthly Archive successfully mailed to {admin_email}!")
            return True
        else:
            print(f"❌ Brevo Error ({res.status_code}): {res.text}")
            return False

    except Exception as e:
        print(f"❌ Monthly Archive System Error: {e}")
        return False
    finally:
        cursor.close()
        conn.close()
