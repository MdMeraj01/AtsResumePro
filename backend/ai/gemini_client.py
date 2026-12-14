"""Gemini AI client wrappers, credit gating, PDF resume scanner, and resilient JSON parsing."""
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
from backend.config import API_KEY
from backend.database.connection import get_db_connection
from backend.services.demo_sandbox import consume_demo_ai_credit, payments_sandbox_enabled


def call_gemini_ai(prompt, max_tokens=4096, max_retries=3):
    """Call Gemini AI API using requests (REST API)."""
    
    if not API_KEY or API_KEY == "your-google-api-key-here" or len(API_KEY) < 10:
        print("❌ AI Error: GOOGLE_API_KEY missing or invalid.")
        return get_fallback_response(prompt)

    # url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash-preview-09-2025:generateContent?key={API_KEY}"
    # url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-1.5-flash:generateContent?key={API_KEY}"
    # ✅ EK DUM SAHI URL (Latest Gemini 2.5 Flash)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={API_KEY}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": prompt}
                ]
            }
        ],
        "generation_config": {
            "temperature": 0.7,
            "top_p": 0.8,
            "max_output_tokens": max_tokens  # Uses the increased limit
        },
        "safety_settings": [
            {
                "category": "HARM_CATEGORY_HARASSMENT",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_HATE_SPEECH",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_SEXUALLY_EXPLICIT",
                "threshold": "BLOCK_ONLY_HIGH"
            },
            {
                "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                "threshold": "BLOCK_ONLY_HIGH"
            }
        ]
    }
    
    for attempt in range(max_retries):
        try:
            response = requests.post(url, json=payload, timeout=30)
            
            if response.status_code != 200:
                print(f"AI Error (Status {response.status_code}): {response.text}")
                if attempt == max_retries - 1:
                    return get_fallback_response(prompt)
                continue

            result = response.json()
            
            candidates = result.get('candidates', [])
            if not candidates:
                feedback = result.get('promptFeedback', {})
                if feedback:
                    print(f"⚠️ Prompt Feedback: {feedback}")
                raise Exception('No response candidates received from API.')
            
            candidate = candidates[0]
            content = candidate.get('content', {})
            parts = content.get('parts', [])
            
            if not parts:
                finish_reason = candidate.get('finishReason', 'UNKNOWN')
                print(f"⚠️ Empty Response. Finish Reason: {finish_reason}")
                
                if finish_reason == 'SAFETY':
                    return get_fallback_response(prompt)
                
                # If finish reason is MAX_TOKENS, it might still have content in some API versions, 
                # but usually it's better to just error out or handle partial. 
                # Increasing limit solves this.
                raise Exception(f'No content parts. Finish Reason: {finish_reason}')
                
            response_text = parts[0].get('text', '').strip()
            
            if response_text:
                return response_text
            else:
                raise Exception('Empty text response.')

        except Exception as e:
            print(f"AI Error on attempt {attempt + 1}: {e}")
            if attempt < max_retries - 1:
                time.sleep(1)
                continue
            return get_fallback_response(prompt)
            
    return get_fallback_response(prompt)


def get_fallback_response(prompt):
    """Fallback responses when AI fails or Key is missing"""
    prompt_lower = prompt.lower()
    
    if 'summary' in prompt_lower or 'professional' in prompt_lower:
        return "Experienced professional with strong technical skills and proven track record of delivering high-quality solutions. Excellent problem-solving abilities and effective communication skills."
    
    elif 'education' in prompt_lower or 'school' in prompt_lower:
        return "Comprehensive academic background with focus on practical application of theoretical concepts. Developed strong foundation through rigorous coursework and hands-on projects."
    
    elif 'experience' in prompt_lower or 'work' in prompt_lower:
        return "Responsible for key deliverables and contributed significantly to team success. Demonstrated technical expertise and achieved project objectives through effective collaboration."
    
    elif 'project' in prompt_lower:
        return "Successfully planned and executed project deliverables using industry best practices. Collaborated with team members to achieve project goals and deliver valuable solutions."
    
    elif 'keyword' in prompt_lower or 'analyze' in prompt_lower or 'ats' in prompt_lower:
        return json.dumps({
            "matching_keywords": ["JavaScript", "Python", "React", "Node.js", "Git"],
            "missing_keywords": ["TypeScript", "AWS", "Docker", "MongoDB"],
            "score": 78,
            "suggestions": [
                "Add cloud platform experience",
                "Include database management skills",
                "Highlight project leadership experience"
            ],
            "overall_score": 78,
            "breakdown": {'content': 75, 'keywords': 80, 'format': 85, 'completeness': 70},
            "strengths": ["Clear sections", "Quantified achievements", "Strong summary"],
            "improvements": ["Need more action verbs", "Expand technical skills", "Tailor to job description"],
            "keyword_analysis": {'matched': ["Python", "React"], 'missing': ["AWS", "Kubernetes"]}
        })
    
    elif 'interview' in prompt_lower or 'question' in prompt_lower:
        # Fallback for interview questions
        return json.dumps([
            {
                "id": 1,
                "question": "Tell me about yourself and your professional background.",
                "type": "behavioral",
                "difficulty": "easy",
                "category": "Introduction"
            },
            {
                "id": 2,
                "question": "What are your greatest strengths and weaknesses?",
                "type": "behavioral", 
                "difficulty": "medium",
                "category": "Self-Assessment"
            },
            {
                "id": 3,
                "question": "Why do you want to work for our company?",
                "type": "hr",
                "difficulty": "easy",
                "category": "Motivation"
            },
            {
                "id": 4,
                "question": "Describe a challenging project and how you overcame obstacles.",
                "type": "behavioral",
                "difficulty": "hard",
                "category": "Problem Solving"
            },
            {
                "id": 5,
                "question": "Where do you see yourself in 5 years?",
                "type": "hr",
                "difficulty": "easy",
                "category": "Career Goals"
            }
        ])
    
    else:
        return "Professional experience and contributions demonstrating strong capabilities and commitment to delivering quality results."


def check_and_deduct_credits(user_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    
    # 1. Check Current Credits & Plan
    cursor.execute("SELECT ai_credits, plan_type FROM users WHERE id = %s", (user_id,))
    user = cursor.fetchone()
    
    if user:
        if payments_sandbox_enabled():
            handled, demo_ok, demo_left = consume_demo_ai_credit(user_id, user['plan_type'], user['ai_credits'])
            if handled:
                conn.close()
                return demo_ok, demo_left
        # 🟢 THE FIX: Agar plan Lifetime hai, toh credits kabhi kam nahi honge!
        if user['plan_type'] == 'Lifetime':
            conn.close()
            return True, "Unlimited"
            
        if user['ai_credits'] > 0:
            new_credits = user['ai_credits'] - 1
            
            # 2. Update Credits
            cursor.execute("UPDATE users SET ai_credits = %s WHERE id = %s", (new_credits, user_id))
            
            # 3. Activity Log
            cursor.execute(
                "INSERT INTO resume_activity (user_id, activity_type, details) VALUES (%s, %s, %s)",
                (user_id, 'ai_usage', 'Credit Used')
            )
            
            conn.commit()
            conn.close()
            return True, new_credits  # Success
    
    conn.close()
    return False, 0  # Fail


def get_fallback_suggestions(step):
    fallback_suggestions = {
        'personal': ["Ensure your contact information is professional", "Use a custom email"],
        'education': ["List education in reverse chronological order"],
        'experience': ["Use action verbs", "Quantify achievements"],
        'skills': ["Categorize skills into Technical and Soft"],
        'projects': ["Include GitHub links if available"]
    }
    return fallback_suggestions.get(step, ["Review this section for completeness"])


def build_resume_scan_fallback(extracted_text, target_role='', job_description='', score=20):
    text = extracted_text or ''
    lowered = text.lower()
    combined = f'{target_role} {job_description}'.lower()

    role_groups = {
        'Frontend Developer': ['html', 'css', 'javascript', 'react', 'vue', 'angular'],
        'Backend Developer': ['python', 'java', 'node.js', 'django', 'flask', 'api', 'sql'],
        'Data Analyst': ['python', 'sql', 'excel', 'tableau', 'power bi', 'statistics'],
        'DevOps Engineer': ['docker', 'kubernetes', 'aws', 'azure', 'jenkins', 'ci/cd'],
        'QA Engineer': ['selenium', 'testing', 'qa', 'test case', 'automation'],
        'UI/UX Designer': ['figma', 'user experience', 'wireframe', 'prototype', 'user interface']
    }
    role_scores = {
        role: sum(1 for keyword in keywords if keyword in lowered or keyword in combined)
        for role, keywords in role_groups.items()
    }
    inferred_role = target_role or max(role_scores, key=role_scores.get)
    if not target_role and not role_scores.get(inferred_role):
        inferred_role = 'Technology Professional'

    role_keywords = role_groups.get(inferred_role, [])
    matched = [keyword for keyword in role_keywords if keyword in lowered]
    missing = [keyword for keyword in role_keywords if keyword not in lowered]
    email = re.search(r'[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}', text)
    phone = re.search(r'(?:\+?\d[\d\s().-]{7,}\d)', text)
    first_lines = [line.strip() for line in text.splitlines() if line.strip()]
    full_name = first_lines[0] if first_lines and len(first_lines[0].split()) <= 5 else ''
    summary = (
        f'This resume shows evidence for {inferred_role} based on {len(matched)} relevant keyword(s). '
        f'It contains approximately {len(text)} extracted characters. '
        f'The strongest demonstrated areas are {", ".join(matched[:4]) or "not yet clear"}. '
        f'Add measurable achievements and verify the missing requirements before applying.'
    )
    recommendations = [
        f'Add verified {keyword} experience to Skills or Projects.' for keyword in missing[:4]
    ]
    if not recommendations:
        recommendations.append('Add measurable results to your experience bullets.')

    return {
        'ats_score': score,
        'summary_verdict': summary,
        'inferred_role': inferred_role,
        'job_fit_percent': min(95, max(15, score + len(matched) * 5)),
        'job_fit_verdict': f'{inferred_role} fit is estimated from the uploaded resume. {len(matched)} relevant skill(s) were found and {len(missing)} should be strengthened.',
        'matched_strengths': matched or ['Resume text was extracted, but role-specific strengths were not clear.'],
        'missing_requirements': missing or ['Quantified achievements and role-specific evidence'],
        'recommended_additions': recommendations,
        'application_advice': 'This is an evidence-based estimate, not a hiring guarantee. Apply after addressing the listed gaps.',
        'formatting_status': 'Needs review',
        'section_scores': {
            'contact': 80 if email else 25,
            'summary': 70 if len(text) > 400 else 30,
            'skills': min(95, 35 + len(matched) * 10),
            'experience': 75 if 'experience' in lowered or 'work' in lowered else 30,
            'education': 75 if any(word in lowered for word in ('education', 'university', 'degree')) else 30,
            'formatting': min(95, score)
        },
        'ats_checklist': [
            {'label': 'Contact information', 'status': 'pass' if email else 'fail', 'detail': 'Email detected.' if email else 'No email address was detected.'},
            {'label': 'Phone number', 'status': 'pass' if phone else 'warning', 'detail': 'Phone number detected.' if phone else 'Add a reachable phone number.'},
            {'label': 'Role keywords', 'status': 'pass' if matched else 'warning', 'detail': f'{len(matched)} relevant keyword(s) found for {inferred_role}.'},
            {'label': 'Quantified achievements', 'status': 'warning', 'detail': 'Add numbers, percentages, scale, or time saved to experience bullets.'}
        ],
        'critical_issues': [{'issue': 'Resume-specific improvements', 'suggestion': item} for item in recommendations[:3]],
        'missing_keywords': missing[:8],
        'keyword_evidence': [
            {'keyword': keyword, 'status': 'present', 'where': 'Extracted resume text', 'suggestion': 'Keep this evidence specific in the relevant section.'}
            for keyword in matched
        ] + [
            {'keyword': keyword, 'status': 'missing', 'where': 'Not detected', 'suggestion': f'Add {keyword} only if you have real experience.'}
            for keyword in missing[:8]
        ],
        'rewrite_suggestions': {
            'summary': summary,
            'skills': ', '.join(matched + missing[:4]) or 'Add verified role-specific skills.'
        },
        'resume_data': {
            'personal': {'fullName': full_name, 'jobTitle': inferred_role, 'email': email.group(0) if email else '', 'phone': phone.group(0) if phone else '', 'location': '', 'summary': summary, 'linkedin': '', 'github': '', 'portfolio': ''},
            'education': [], 'experience': [], 'projects': [], 'skills': {'technical': ', '.join(matched), 'soft': '', 'tools': ''},
            'extraInfo': ([{'title': 'Imported Resume Content', 'category': 'Other', 'desc': text[:12000]}] if text else []),
            'certifications': []
        },
        'bullet_improvements': []
    }


def scan_resume_pdf():
    if 'resume_pdf' not in request.files:
        return jsonify({'success': False, 'message': 'PDF file missing'}), 400
    
    file = request.files['resume_pdf']
    if not file or not file.filename.lower().endswith('.pdf'):
        return jsonify({'success': False, 'message': 'Only valid PDF files are allowed.'}), 400

    if not API_KEY or len(API_KEY) < 10:
        return jsonify({'success': False, 'message': 'API Key missing in environment.'}), 500

    try:
        pdf_bytes = file.read()
        if len(pdf_bytes) == 0:
            return jsonify({'success': False, 'message': 'Uploaded PDF file is empty.'}), 400

        target_role = request.form.get('target_role', '').strip()
        job_description = request.form.get('job_description', '').strip()

        # ⚡ 1. FAST ATTEMPT: Text Extraction First
        extracted_text = ""
        try:
            pdf_reader = PdfReader(io.BytesIO(pdf_bytes))
            for page in pdf_reader.pages:
                t = page.extract_text()
                if t:
                    extracted_text += t + "\n"
            extracted_text = extracted_text.strip()
        except Exception as read_err:
            print(f"Text extract warning: {read_err}")
            extracted_text = ""

        # Content-based fallback score used only when the AI response cannot be parsed.
        text_lower = extracted_text.lower()
        score_parts = [
            min(20, 5 if re.search(r'@[\w.-]+\.[a-z]{2,}', text_lower) else 0),
            min(20, 10 if any(word in text_lower for word in ('experience', 'work history')) else 0),
            min(20, 10 if 'skills' in text_lower else 0),
            min(20, 10 if any(word in text_lower for word in ('education', 'university', 'degree')) else 0),
            min(20, 10 if len(extracted_text) >= 1200 else 5 if len(extracted_text) >= 500 else 0)
        ]
        fallback_score = max(15, min(95, sum(score_parts) + (10 if len(extracted_text) >= 2000 else 0)))

        # Optimized Prompt Schema
        system_instruction = f"""
You are an expert ATS Auditor and Technical Recruiter.
Analyze this resume for the target role: "{target_role or 'No target role provided; infer the best-fit role or roles from the resume.'}".

Strictly return ONLY a valid, parseable JSON object with no trailing commas, no unescaped quotes, matching this exact structure:
{{
    "ats_score": 0,
    "summary_verdict": "A clear 4-6 sentence explanation of the resume quality, strongest evidence, main risks, and what the user should do next.",
    "inferred_role": "Best matching role inferred from the resume, or the provided target role.",
    "job_fit_percent": 78,
    "job_fit_verdict": "Good potential, but improve the listed gaps before applying.",
    "matched_strengths": ["Relevant experience", "Required technical skills"],
    "missing_requirements": ["A requirement not demonstrated in the resume"],
    "recommended_additions": ["Add a quantified achievement", "Add a relevant keyword only if truthful"],
    "application_advice": "Apply after addressing the highest-impact gaps.",
    "resume_data": {{
        "personal": {{"fullName": "", "jobTitle": "", "email": "", "phone": "", "location": "", "summary": "", "linkedin": "", "github": "", "portfolio": ""}},
        "education": [], "experience": [], "projects": [],
        "skills": {{"technical": "", "soft": "", "tools": ""}},
        "extraInfo": [], "certifications": []
    }},
    "formatting_status": "Pass",
    "section_scores": {{"contact": 90, "summary": 80, "skills": 85, "experience": 78, "education": 88, "formatting": 82}},
    "ats_checklist": [
        {{"label": "Contact information", "status": "pass", "detail": "Email and phone are easy to find."}},
        {{"label": "Standard headings", "status": "warning", "detail": "Use common headings such as Experience and Skills."}}
    ],
    "critical_issues": [
        {{"issue": "Brief issue title", "suggestion": "Clear action to fix"}}
    ],
    "missing_keywords": ["Keyword1", "Keyword2", "Tool1", "Framework1"],
    "keyword_evidence": [
        {{"keyword": "Docker", "status": "missing", "where": "Not found", "suggestion": "Add Docker to Skills or a relevant project bullet."}}
    ],
    "rewrite_suggestions": {{
        "summary": "An improved professional summary tailored to the target role.",
        "skills": "A prioritized skills line using the strongest relevant keywords."
    }},
    "bullet_improvements": [
        {{
            "original": "Weak bullet point from resume",
            "improved": "High impact quantified rewrite"
        }}
    ]
}}

Return 5-8 checklist items, one keyword_evidence item for every important missing or matched keyword, useful rewrite text, and a complete resume_data object populated from the uploaded resume. Calculate ats_score from the actual evidence in the resume; do not reuse the example values above.
If no target role or job description is provided, infer the best-fit role(s) from the resume and explain what skills or evidence would improve the user's chances. Never guarantee employment; describe the fit as an estimate based only on the supplied resume.
"""

        url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={API_KEY}"

        # ⚡ 2. Payload Construction
        job_context = f"\n\nTARGET JOB DESCRIPTION:\n{job_description[:5000]}" if job_description else ''

        if len(extracted_text) > 40:
            print("🚀 Using Fast Text-based Analysis (Super Fast)")
            # Clean text to prevent breaking strings in prompt
            safe_text = extracted_text[:4000].replace('"', "'")
            prompt_content = f"{system_instruction}\n\nRESUME CONTENT:\n{safe_text}{job_context}"
            payload = {
                "contents": [
                    {
                        "parts": [{"text": prompt_content}]
                    }
                ],
                "generation_config": {
                    "temperature": 0.2,
                    "max_output_tokens": 4096,
                    "response_mime_type": "application/json"
                }
            }
        else:
            print("🖼️ Using Vision PDF Analysis (Image/Canvas PDF fallback)")
            pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')
            payload = {
                "contents": [
                    {
                        "parts": [
                            {"text": system_instruction + job_context},
                            {
                                "inline_data": {
                                    "mime_type": "application/pdf",
                                    "data": pdf_base64
                                }
                            }
                        ]
                    }
                ],
                "generation_config": {
                    "temperature": 0.2,
                    "max_output_tokens": 4096,
                    "response_mime_type": "application/json"
                }
            }

        # ⚡ 3. Request execution
        response = requests.post(url, json=payload, timeout=60)

        if response.status_code != 200:
            print(f"Gemini API Error ({response.status_code}): {response.text}")
            return jsonify({'success': False, 'message': 'AI service busy. Please retry.'}), 500

        result = response.json()
        candidates = result.get('candidates', [])
        if not candidates:
            return jsonify({'success': False, 'message': 'No analysis generated.'}), 500

        raw_ai_text = candidates[0].get('content', {}).get('parts', [{}])[0].get('text', '').strip()

        # Clean JSON String safely
        cleaned = raw_ai_text
        if cleaned.startswith("```json"): 
            cleaned = cleaned[7:]
        elif cleaned.startswith("```"): 
            cleaned = cleaned[3:]
        if cleaned.endswith("```"): 
            cleaned = cleaned[:-3]
        cleaned = cleaned.strip()

        # JSON Extractor Regex
        match = re.search(r'\{.*\}', cleaned, re.DOTALL)
        if match:
            cleaned = match.group(0)

        # 🛡️ Safe JSON Parser with Fallback
        try:
            audit_data = json.loads(cleaned)
        except json.JSONDecodeError:
            # Fallback agar unescaped character ho
            cleaned_safe = re.sub(r'[\r\n\t]', ' ', cleaned)
            try:
                audit_data = json.loads(cleaned_safe)
            except Exception:
                audit_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)

        # Guard against the model returning the old example/demo response unchanged.
        generic_verdict = 'Your resume has been parsed successfully and shows strong core skills aligned with the target role.'
        summary_text = str(audit_data.get('summary_verdict') or '').lower()
        if audit_data.get('summary_verdict') == generic_verdict or audit_data.get('job_fit_percent') == 72 or ('parsed successfully' in summary_text and 'strong core skills' in summary_text):
            audit_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)

        resume_data = audit_data.get('resume_data')
        def has_resume_values(value):
            if isinstance(value, dict):
                return any(has_resume_values(item) for item in value.values())
            if isinstance(value, list):
                return any(has_resume_values(item) for item in value)
            return bool(str(value or '').strip())

        structured_sections = ('education', 'experience', 'projects', 'extraInfo', 'certifications')
        has_structured_content = isinstance(resume_data, dict) and (
            any(resume_data.get(section) for section in structured_sections)
            or has_resume_values(resume_data.get('skills', {}))
        )
        if not isinstance(resume_data, dict) or not has_resume_values(resume_data) or not has_structured_content:
            fallback_data = build_resume_scan_fallback(extracted_text, target_role, job_description, fallback_score)
            audit_data['resume_data'] = fallback_data['resume_data']

        return jsonify({'success': True, 'audit': audit_data})

    except requests.exceptions.Timeout:
        print("❌ Request Timed Out with Gemini")
        return jsonify({
            'success': False, 
            'message': 'AI analysis took longer than expected. Please retry.'
        }), 504

    except Exception as e:
        print(f"❌ Scan Error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def repair_and_parse_json(raw_text):
    if not raw_text:
        return None

    text = str(raw_text).strip()
    
    # 1. Clean Markdown
    if text.startswith("```json"): text = text[7:]
    elif text.startswith("```"): text = text[3:]
    if text.endswith("```"): text = text[:-3]
    text = text.strip()

    first_brace = text.find('{')
    if first_brace == -1:
        return None
    text = text[first_brace:]

    # 2. Direct parse attempt (strict=False)
    try:
        return json.loads(text, strict=False)
    except Exception:
        pass

    # 3. Handle Truncated JSON (Auto-Close Strings, Arrays & Objects)
    cleaned = text
    # Agar trailing unterminated quote ho
    quote_count = cleaned.count('"') - cleaned.count(r'\"')
    if quote_count % 2 != 0:
        cleaned += '"'

    # Auto balance brackets
    open_brackets = cleaned.count('[') - cleaned.count(']')
    open_braces = cleaned.count('{') - cleaned.count('}')

    cleaned += ']' * max(0, open_brackets)
    cleaned += '}' * max(0, open_braces)

    try:
        return json.loads(cleaned, strict=False)
    except Exception:
        pass

    # 4. Aggressive Regex Sanitization
    try:
        sanitized = re.sub(r'[\r\n\t]+', ' ', cleaned)
        sanitized = re.sub(r',\s*([\]}])', r'\1', sanitized) # Remove trailing commas
        return json.loads(sanitized, strict=False)
    except Exception as e:
        print(f"⚠️ JSON repair failed completely: {e}")
        return None


def call_gemini_json(prompt, max_tokens=8192):
    clean_key = str(API_KEY or '').strip()
    if not clean_key or len(clean_key) < 10:
        print("❌ API_KEY missing or invalid in call_gemini_json")
        return None

    # 🟢 DIRECT CLEAN URL (No markdown brackets or parentheses)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={clean_key}"

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generation_config": {
            "temperature": 0.1,
            "max_output_tokens": max_tokens,
            "response_mime_type": "application/json"
        }
    }
    headers = {"Content-Type": "application/json"}
    
    try:
        res = requests.post(url, json=payload, headers=headers, timeout=75)
        if res.status_code == 200:
            result = res.json()
            candidates = result.get('candidates', [])
            if candidates:
                return candidates[0].get('content', {}).get('parts', [{}])[0].get('text', '')
        else:
            print(f"Gemini API Error: {res.status_code} - {res.text}")
    except Exception as e:
        print(f"Gemini Call Failed: {e}")
    return None
