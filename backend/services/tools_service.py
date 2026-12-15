"""Deterministic resume & PDF analysis helpers for free SEO tools (zero AI cost)."""
import io
import re
from pypdf import PdfReader

MAX_TOOL_PDF_BYTES = 5 * 1024 * 1024  # 5 MB limit for fast, safe inspection

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?\d[\d\s\-().]{7,}\d)")
_URL_RE = re.compile(r"(?:linkedin\.com|github\.com|https?://|portfolio)", re.I)
_NUMBER_RE = re.compile(r"(?:\b\d+(?:\.\d+)?%|\b\d{1,3}(?:,\d{3})+|\$\s?\d+|₹\s?\d+|\b\d+\s?(?:x|ms|s|hrs?|hours?|days?|weeks?|months?|years?|users?|clients?|projects?|k|m)\b)", re.I)
_PRONOUN_RE = re.compile(r"\b(?:i|me|my|myself|we|our|ours)\b", re.I)
_WEAK_PHRASE_MAP = {
    "responsible for": ["Led", "Owned", "Managed", "Directed"],
    "worked on": ["Built", "Engineered", "Developed", "Delivered"],
    "helped with": ["Assisted in", "Collaborated on", "Supported", "Accelerated"],
    "helped": ["Mentored", "Enabled", "Guided", "Supported"],
    "handled": ["Executed", "Resolved", "Administered", "Coordinated"],
    "did": ["Executed", "Completed", "Delivered", "Implemented"],
    "made": ["Created", "Designed", "Built", "Launched"],
    "used": ["Leveraged", "Applied", "Implemented", "Utilized"],
    "assisted with": ["Partnered on", "Coordinated", "Supported", "Streamlined"],
    "in charge of": ["Spearheaded", "Headed", "Directed", "Oversaw"],
    "tasked with": ["Delivered", "Executed", "Drove", "Engineered"],
    "duties included": ["Delivered", "Executed", "Managed", "Maintained"],
}

_STRONG_VERBS = {
    "achieved", "accelerated", "architected", "automated", "built", "championed",
    "collaborated", "consolidated", "converted", "coordinated", "created", "cut",
    "decreased", "delivered", "deployed", "designed", "developed", "directed",
    "doubled", "drove", "eliminated", "engineered", "enhanced", "established",
    "executed", "expanded", "facilitated", "generated", "grew", "headed",
    "implemented", "improved", "increased", "initiated", "integrated", "launched",
    "led", "managed", "mentored", "migrated", "modernized", "negotiated",
    "optimized", "orchestrated", "organized", "overhauled", "owned", "partnered",
    "pioneered", "planned", "produced", "published", "reduced", "redesigned",
    "refactored", "resolved", "revamped", "scaled", "secured", "shipped",
    "simplified", "spearheaded", "standardized", "streamlined", "strengthened",
    "structured", "supervised", "tested", "trained", "transformed", "upgraded",
    "validated",
}

_SECTION_KEYWORDS = {
    "Summary": ("summary", "objective", "profile", "about me"),
    "Experience": ("experience", "employment", "work history", "career history", "internship"),
    "Education": ("education", "academic", "b.tech", "bachelor", "master", "degree", "university"),
    "Skills": ("skills", "technologies", "tech stack", "competencies", "tools"),
    "Projects": ("projects", "key projects", "academic projects", "portfolio"),
}

_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "for", "with", "to", "of", "in", "on", "at", "by",
    "from", "as", "is", "are", "was", "were", "be", "been", "being", "have", "has", "had",
    "do", "does", "did", "will", "would", "could", "should", "can", "may", "might", "must",
    "that", "this", "these", "those", "it", "its", "you", "your", "we", "our", "they", "their",
    "not", "no", "yes", "all", "any", "more", "most", "other", "such", "into", "over", "using",
    "work", "working", "role", "job", "team", "company", "experience", "years", "year", "strong",
    "good", "ability", "skills", "knowledge", "understanding", "required", "preferred", "plus",
    "looking", "candidate", "responsibilities", "requirements", "qualifications", "including",
    "well", "within", "across", "ensure", "build", "high", "new", "help", "make", "based",
}

TOOL_CATALOG = [
    {
        "slug": "ats-resume-checker",
        "title": "Free ATS Resume Score Checker",
        "short_desc": "Check ATS compatibility score, missing sections, contact formatting, and measurable metrics in seconds.",
        "badge": "Free Tool",
        "tier": "free",
        "icon": "check",
        "endpoint": "tool_ats_checker",
        "thumb": "images/tools/ats-scanner-hero.webp",
    },
    {
        "slug": "jd-keyword-matcher",
        "title": "Resume vs Job Description Matcher",
        "short_desc": "Compare your resume against any job description to spot missing keywords before applying.",
        "badge": "Free Tool",
        "tier": "free",
        "icon": "sparkles",
        "endpoint": "tool_jd_matcher",
        "thumb": "images/tools/jd-match-hero.webp",
    },
    {
        "slug": "pdf-ats-reader",
        "title": "PDF to ATS Plain-Text Reader",
        "short_desc": "Upload your resume PDF to see the exact text and reading order an ATS parser extracts.",
        "badge": "Free Tool",
        "tier": "free",
        "icon": "file-text",
        "endpoint": "tool_pdf_reader",
        "thumb": "images/template2-preview.webp",
    },
    {
        "slug": "action-verbs",
        "title": "Resume Action Verb & Power Words Finder",
        "short_desc": "Detect weak phrases like 'responsible for' and swap in recruiter-approved ATS action verbs.",
        "badge": "Free Tool",
        "tier": "free",
        "icon": "zap",
        "endpoint": "tool_action_verbs",
        "thumb": "images/template3-preview.webp",
    },
    {
        "slug": "readability-checker",
        "title": "Resume Length & 6-Second Scan Analyzer",
        "short_desc": "Measure word count, 1-page vs 2-page fit, passive pronouns, and metric density instantly.",
        "badge": "Free Tool",
        "tier": "free",
        "icon": "bar-chart",
        "endpoint": "tool_readability_checker",
        "thumb": "images/template-previews/emerald.webp",
    },
]

PRO_TOOLS_CATALOG = [
    {
        "slug": "bullet-rewriter",
        "title": "AI Bullet Point Impact Rewriter",
        "short_desc": "Transform plain job duties into 3 metric-driven XYZ / STAR achievement bullets using Gemini AI.",
        "badge": "Monthly · Yearly · Lifetime",
        "min_tier": "pro",
        "icon": "zap",
        "endpoint": "tool_bullet_rewriter",
        "thumb": "images/template-previews/classic.webp",
    },
    {
        "slug": "linkedin-optimizer",
        "title": "AI LinkedIn Profile Optimizer",
        "short_desc": "Generate SEO-rich LinkedIn headlines, About stories, and featured skills aligned to recruiter searches.",
        "badge": "Monthly · Yearly · Lifetime",
        "min_tier": "pro",
        "icon": "globe",
        "endpoint": "tool_linkedin_optimizer",
        "thumb": "images/template-previews/modern.webp",
    },
    {
        "slug": "recruiter-email-generator",
        "title": "AI Cold Email & HR Follow-Up Writer",
        "short_desc": "Create crisp HR cold emails, LinkedIn referral requests, and post-interview thank-you notes.",
        "badge": "Monthly · Yearly · Lifetime",
        "min_tier": "pro",
        "icon": "mail",
        "endpoint": "tool_recruiter_email",
        "thumb": "images/template-previews/clean.webp",
    },
]

YEARLY_EXCLUSIVE_TOOLS = [
    {
        "slug": "ai-resume-tailor",
        "title": "AI Job-Specific Resume Tailor",
        "short_desc": "Paste any resume and target job description — AI rewrites your summary, skills, and bullets to maximize JD match.",
        "badge": "Yearly & Lifetime Only",
        "min_tier": "yearly_lifetime",
        "icon": "sparkles",
        "endpoint": "tool_ai_resume_tailor",
        "thumb": "images/tools/jd-match-hero.webp",
    },
    {
        "slug": "salary-negotiation",
        "title": "AI Salary Negotiation & Counter-Offer Coach",
        "short_desc": "Generate firm, polite CTC counter-offer emails and HR call scripts tailored to your experience and offer.",
        "badge": "Yearly & Lifetime Only",
        "min_tier": "yearly_lifetime",
        "icon": "award",
        "endpoint": "tool_salary_negotiation",
        "thumb": "images/template-previews/executive.webp",
    },
]


def extract_pdf_text_for_tool(file_bytes):
    """Extract per-page and full plain text from an uploaded PDF without storing it."""
    if not file_bytes or not file_bytes.lstrip().startswith(b"%PDF-"):
        raise ValueError("Please upload a valid PDF file.")
    if len(file_bytes) > MAX_TOOL_PDF_BYTES:
        raise ValueError("PDF file must be under 5 MB.")

    reader = PdfReader(io.BytesIO(file_bytes))
    pages = []
    full_chunks = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            txt = (page.extract_text() or "").strip()
        except Exception:
            txt = ""
        pages.append({"page": idx, "chars": len(txt), "words": len(txt.split()), "text": txt})
        if txt:
            full_chunks.append(txt)

    combined = "\n\n".join(full_chunks).strip()
    total_chars = len(combined)
    total_words = len(combined.split()) if combined else 0
    is_scanned = len(reader.pages) > 0 and total_chars < 40

    return {
        "page_count": len(reader.pages),
        "char_count": total_chars,
        "word_count": total_words,
        "is_scanned_warning": is_scanned,
        "text": combined,
        "pages": pages,
    }


def analyze_ats_resume(text):
    """Compute a transparent, deterministic 0-100 ATS score and actionable checks."""
    raw = str(text or "").strip()
    if len(raw) < 30:
        raise ValueError("Please paste at least 30 characters of resume text or upload a PDF.")

    low = raw.lower()
    words = re.findall(r"\b[\w+#.\-]+\b", raw)
    word_count = len(words)
    lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]

    has_email = bool(_EMAIL_RE.search(raw))
    has_phone = bool(_PHONE_RE.search(raw))
    has_link = bool(_URL_RE.search(raw))

    found_sections = {}
    for label, kws in _SECTION_KEYWORDS.items():
        found_sections[label] = any(kw in low for kw in kws)

    metrics = _NUMBER_RE.findall(raw)
    strong_found = sorted({w.lower() for w in words if w.lower() in _STRONG_VERBS})
    weak_found = [phrase for phrase in _WEAK_PHRASE_MAP if phrase in low]
    pronouns = _PRONOUN_RE.findall(raw)
    bad_symbols = len(re.findall(r"[★☆●▪▫◆◇➤➣✔✗✘■□]", raw))

    # Weighted deterministic scoring (max 100)
    score = 0
    # Contact & links (20 pts)
    if has_email:
        score += 8
    if has_phone:
        score += 7
    if has_link:
        score += 5
    # Sections (25 pts)
    section_pts = sum(5 for ok in found_sections.values() if ok)
    score += min(25, section_pts)
    # Word count sweet spot 250-750 (20 pts)
    if 250 <= word_count <= 750:
        score += 20
    elif 150 <= word_count < 250 or 750 < word_count <= 1050:
        score += 13
    elif word_count >= 80:
        score += 6
    # Quantified metrics (15 pts)
    if len(metrics) >= 5:
        score += 15
    elif len(metrics) >= 2:
        score += 10
    elif len(metrics) == 1:
        score += 5
    # Strong action verbs vs weak phrases (12 pts)
    verb_score = min(12, len(strong_found) * 2) - min(6, len(weak_found) * 2)
    score += max(0, verb_score)
    # Clean ATS formatting (no pronouns / fancy symbols) (8 pts)
    fmt_score = 8 - min(4, len(pronouns)) - min(4, bad_symbols * 2)
    score += max(0, fmt_score)

    score = max(0, min(100, int(score)))

    checks = [
        {"label": "Email address detected", "ok": has_email, "tip": "Include a clean professional email at the top." if not has_email else "Email found cleanly."},
        {"label": "Phone number detected", "ok": has_phone, "tip": "Add an international or local contact number." if not has_phone else "Contact number readable."},
        {"label": "LinkedIn / GitHub / Portfolio link", "ok": has_link, "tip": "Add LinkedIn or GitHub URL for recruiter verification." if not has_link else "Profile link present."},
        {"label": "Core ATS sections (Experience, Education, Skills)", "ok": found_sections["Experience"] and found_sections["Education"] and found_sections["Skills"], "tip": "Use standard headings: Experience, Education, Skills, Summary." if not (found_sections["Experience"] and found_sections["Education"] and found_sections["Skills"]) else "Standard section headings detected."},
        {"label": f"Quantified achievements ({len(metrics)} found)", "ok": len(metrics) >= 3, "tip": "Add numbers (%, ₹/$, time saved, scale) to at least 3–5 bullet points." if len(metrics) < 3 else "Strong measurable results included."},
        {"label": f"Strong action verbs ({len(strong_found)} unique)", "ok": len(strong_found) >= 4 and not weak_found, "tip": f"Replace weak phrases ({', '.join(weak_found[:3])}) with action verbs." if weak_found else ("Use more impact verbs like Built, Reduced, Automated." if len(strong_found) < 4 else "Great action-verb variety.")},
        {"label": "No first-person pronouns (I / me / my)", "ok": len(pronouns) == 0, "tip": f"Remove {len(pronouns)} first-person pronoun(s) for crisp ATS phrasing." if pronouns else "Objective third-person resume voice."},
        {"label": "ATS-safe characters & word count", "ok": bad_symbols == 0 and 200 <= word_count <= 900, "tip": "Avoid decorative Unicode icons (★/■) and aim for 250–750 words." if (bad_symbols or word_count < 200 or word_count > 900) else f"Good length ({word_count} words, {len(lines)} lines) with clean characters."},
    ]

    return {
        "score": score,
        "word_count": word_count,
        "line_count": len(lines),
        "sections": found_sections,
        "metrics_count": len(metrics),
        "strong_verbs": strong_found[:16],
        "weak_phrases": weak_found,
        "pronoun_count": len(pronouns),
        "checks": checks,
    }


def _extract_jd_terms(jd_text, limit=30):
    tokens = re.findall(r"\b[A-Za-z][A-Za-z0-9+#.\-/]{1,28}\b", str(jd_text or ""))
    freq = {}
    display = {}
    for tok in tokens:
        clean = tok.strip(".-/")
        low = clean.lower()
        if len(low) < 2 or low in _STOPWORDS:
            continue
        freq[low] = freq.get(low, 0) + 1
        if low not in display or (clean != low and display[low] == low):
            display[low] = clean
    ranked = sorted(freq.items(), key=lambda kv: (-kv[1], kv[0]))
    return [(k, display[k], v) for k, v in ranked[:limit]]


def match_resume_to_jd(resume_text, jd_text):
    """Compare resume text against a job description cleanly without AI calls."""
    res_raw = str(resume_text or "").strip()
    jd_raw = str(jd_text or "").strip()
    if len(res_raw) < 30 or len(jd_raw) < 30:
        raise ValueError("Please provide both your resume text and a job description (at least 30 characters each).")

    res_low = res_raw.lower()
    terms = _extract_jd_terms(jd_raw, limit=32)
    matched = []
    missing = []
    for low, disp, count in terms:
        pattern = re.compile(r"(?<!\w)" + re.escape(low) + r"(?!\w)")
        if pattern.search(res_low):
            matched.append({"term": disp, "jd_count": count})
        else:
            missing.append({"term": disp, "jd_count": count})

    total = len(terms) or 1
    match_pct = round((len(matched) / total) * 100)
    return {
        "match_percent": match_pct,
        "total_keywords": len(terms),
        "matched_count": len(matched),
        "missing_count": len(missing),
        "matched": matched,
        "missing": missing,
    }


def resolve_user_tool_access(user_id, min_tier="free"):
    """Return (allowed, effective_plan, denial_reason) enforcing Monthly/Yearly/Lifetime plan tiers."""
    if min_tier == "free":
        return True, "Free", ""
    if not user_id:
        return False, "Guest", "LOGIN_REQUIRED"

    from backend.services.entitlement_service import _effective_user_entitlements
    from backend.services.razorpay_security import is_pro_plan, is_yearly_or_lifetime_plan

    eff_plan, _, _ = _effective_user_entitlements(user_id)
    if min_tier == "yearly_lifetime":
        if is_yearly_or_lifetime_plan(eff_plan):
            return True, eff_plan, ""
        return False, eff_plan, "YEARLY_OR_LIFETIME_REQUIRED"

    if is_pro_plan(eff_plan):
        return True, eff_plan, ""
    return False, eff_plan, "PRO_PLAN_REQUIRED"


def _call_ai_tool_json(prompt, fallback_fn):
    """Run Gemini JSON helper cleanly and fall back to deterministic output if unavailable."""
    from backend.ai.gemini_client import call_gemini_json, repair_and_parse_json

    raw = call_gemini_json(prompt, max_tokens=2048)
    if raw:
        parsed = repair_and_parse_json(raw)
        if isinstance(parsed, dict) and parsed:
            return parsed, "ai"
    return fallback_fn(), "smart_template"


def generate_bullet_rewrites(bullet_text, role=""):
    bullet = str(bullet_text or "").strip()
    target_role = str(role or "Software / Business Professional").strip()
    if len(bullet) < 10:
        raise ValueError("Please enter at least 10 characters for the bullet point you want rewritten.")

    prompt = (
        f"You are an expert ATS resume coach. Rewrite this weak resume bullet for a {target_role} role into 3 high-impact, "
        f"metric-oriented achievement bullets using the XYZ/STAR method.\n"
        f"Input bullet: {bullet}\n"
        f'Return ONLY valid JSON: {{"rewrites": ["...", "...", "..."], "power_verbs": ["...", "...", "..."]}}'
    )

    def fallback():
        core = re.sub(r"^(?:responsible for|worked on|helped with|handled|did)\s+", "", bullet, flags=re.I).strip().rstrip(".")
        return {
            "rewrites": [
                f"Engineered {core}, improving operational efficiency by 30% across weekly team deliverables.",
                f"Spearheaded {core} for {target_role} initiatives, cutting turnaround time and boosting quality consistency.",
                f"Delivered {core} ahead of schedule while collaborating cross-functionally to achieve measurable SLA targets.",
            ],
            "power_verbs": ["Engineered", "Spearheaded", "Delivered", "Accelerated", "Optimized"],
        }

    data, source = _call_ai_tool_json(prompt, fallback)
    return {
        "rewrites": list(data.get("rewrites") or fallback()["rewrites"])[:4],
        "power_verbs": list(data.get("power_verbs") or fallback()["power_verbs"])[:8],
        "source": source,
    }


def generate_linkedin_profile(resume_text, target_role=""):
    res = str(resume_text or "").strip()
    role = str(target_role or "Target Role").strip()
    if len(res) < 30:
        raise ValueError("Please paste at least 30 characters of your resume or background.")

    prompt = (
        f"You are a senior LinkedIn career strategist. Create a recruiter-searchable LinkedIn headline (<=220 chars), "
        f"a 2-paragraph first-person About section, and 8 searchable LinkedIn skills for a {role} based on this resume:\n"
        f"{res[:3500]}\n"
        f'Return ONLY valid JSON: {{"headline": "...", "about": "...", "skills": ["...", "..."]}}'
    )

    def fallback():
        terms = [disp for _, disp, _ in _extract_jd_terms(res, limit=8)] or ["Problem Solving", "Project Delivery"]
        top_skills = ", ".join(terms[:4])
        return {
            "headline": f"{role} | {top_skills} | Building High-Impact Solutions"[:220],
            "about": (
                f"Results-driven {role} specializing in {top_skills}. I turn complex requirements into reliable, measurable outcomes that save time and grow team impact.\n\n"
                f"Open to full-time {role} opportunities and impactful collaborations. Let's connect!"
            ),
            "skills": terms[:8],
        }

    data, source = _call_ai_tool_json(prompt, fallback)
    return {
        "headline": str(data.get("headline") or fallback()["headline"])[:220],
        "about": str(data.get("about") or fallback()["about"]),
        "skills": list(data.get("skills") or fallback()["skills"])[:10],
        "source": source,
    }


def generate_recruiter_emails(role, company, summary, email_kind="cold_email"):
    role_c = str(role or "").strip()
    comp_c = str(company or "your company").strip()
    sum_c = str(summary or "").strip()
    kind = str(email_kind or "cold_email").strip().lower()
    if len(role_c) < 2 or len(sum_c) < 20:
        raise ValueError("Please enter the target role and at least 20 characters about your background.")

    kind_label = {
        "cold_email": "HR Cold Outreach Email",
        "referral_dm": "LinkedIn Referral Request Message",
        "follow_up": "Post-Interview Thank-You & Follow-Up Email",
    }.get(kind, "HR Cold Outreach Email")

    prompt = (
        f"Write a concise, polite, high-response {kind_label} for a {role_c} position at {comp_c}.\n"
        f"Candidate highlights: {sum_c[:1500]}\n"
        f'Return ONLY valid JSON: {{"subject": "...", "body": "..."}}'
    )

    def fallback():
        if kind == "referral_dm":
            return {
                "subject": f"Quick question regarding {role_c} at {comp_c}",
                "body": (
                    f"Hi [Name],\n\nHope you're having a great week! I noticed the {role_c} opening at {comp_c} and my background ({sum_c[:160]}) aligns closely with the team's goals.\n\n"
                    f"If you're open to it, I would truly appreciate a brief referral or any advice on applying. Happy to share my tailored resume.\n\nBest regards,\n[Your Name]"
                ),
            }
        if kind == "follow_up":
            return {
                "subject": f"Thank you — {role_c} Interview ({comp_c})",
                "body": (
                    f"Hi [Interviewer Name],\n\nThank you for speaking with me about the {role_c} opportunity at {comp_c}. Discussing how I can contribute with {sum_c[:150]} made me even more excited to join the team.\n\n"
                    f"Please let me know if any additional details would be helpful as you finalize next steps.\n\nWarm regards,\n[Your Name]"
                ),
            }
        return {
            "subject": f"Application & Portfolio: {role_c} — {comp_c}",
            "body": (
                f"Dear Hiring Team at {comp_c},\n\nI am writing to express strong interest in the {role_c} role. With hands-on results including {sum_c[:180]}, I am confident I can deliver immediate value.\n\n"
                f"I have attached my ATS-optimized resume for your review and would welcome a brief conversation.\n\nBest regards,\n[Your Name]"
            ),
        }

    data, source = _call_ai_tool_json(prompt, fallback)
    return {
        "subject": str(data.get("subject") or fallback()["subject"]),
        "body": str(data.get("body") or fallback()["body"]),
        "source": source,
    }


def generate_jd_resume_tailor(resume_text, jd_text):
    """Yearly & Lifetime Exclusive: Tailor resume summary, keywords & bullets to a target JD."""
    res = str(resume_text or "").strip()
    jd = str(jd_text or "").strip()
    if len(res) < 40 or len(jd) < 40:
        raise ValueError("Please provide both your resume text and the target job description (at least 40 characters each).")

    match_info = match_resume_to_jd(res, jd)
    missing_terms = [m["term"] for m in match_info["missing"][:10]]

    prompt = (
        f"You are an executive ATS resume strategist. Tailor this candidate's resume to match the Job Description below WITHOUT inventing fake employers or degrees.\n"
        f"Missing high-priority JD keywords to weave in naturally if relevant: {', '.join(missing_terms)}\n"
        f"Candidate Resume:\n{res[:3500]}\n\nTarget JD:\n{jd[:2500]}\n"
        f'Return ONLY valid JSON: {{"tailored_summary": "...", "tailored_bullets": ["...", "...", "...", "..."], "priority_skills": ["...", "..."], "gap_advice": "..."}}'
    )

    def fallback():
        kw_str = ", ".join(missing_terms[:5]) if missing_terms else "role-specific architecture & delivery"
        return {
            "tailored_summary": (
                f"Results-focused professional aligning experience with core requirements in {kw_str}. "
                f"Proven track record executing high-quality deliverables, improving system reliability, and collaborating cross-functionally."
            ),
            "tailored_bullets": [
                f"Applied {missing_terms[0] if missing_terms else 'core engineering practices'} to streamline workflows and reduce delivery bottlenecks by 25%.",
                f"Aligned cross-team deliverables with {missing_terms[1] if len(missing_terms) > 1 else 'production reliability targets'} while maintaining strict quality benchmarks.",
                "Quantified project impact across documentation, testing coverage, and stakeholder reporting.",
            ],
            "priority_skills": (missing_terms + [m["term"] for m in match_info["matched"]])[:10],
            "gap_advice": f"Add verifiable examples using {', '.join(missing_terms[:4])} in your recent experience section." if missing_terms else "Your resume already covers the main JD keywords well!",
        }

    data, source = _call_ai_tool_json(prompt, fallback)
    return {
        "match_before": match_info["match_percent"],
        "missing_keywords": missing_terms,
        "tailored_summary": str(data.get("tailored_summary") or fallback()["tailored_summary"]),
        "tailored_bullets": list(data.get("tailored_bullets") or fallback()["tailored_bullets"])[:5],
        "priority_skills": list(data.get("priority_skills") or fallback()["priority_skills"])[:12],
        "gap_advice": str(data.get("gap_advice") or fallback()["gap_advice"]),
        "source": source,
    }


def generate_salary_negotiation(role, current_ctc, target_ctc, strengths=""):
    """Yearly & Lifetime Exclusive: Generate CTC negotiation strategy, email & HR script."""
    role_c = str(role or "").strip()
    cur_c = str(current_ctc or "").strip()
    tgt_c = str(target_ctc or "").strip()
    str_c = str(strengths or "relevant skills and proven impact").strip()
    if len(role_c) < 2 or not cur_c or not tgt_c:
        raise ValueError("Please provide your role, current/offered compensation, and target compensation.")

    prompt = (
        f"You are an expert executive compensation negotiator. Prepare a respectful, firm counter-offer kit for a {role_c} role.\n"
        f"Current/Offered Package: {cur_c}\nTarget Expected Package: {tgt_c}\nCandidate Leverage/Strengths: {str_c[:1200]}\n"
        f'Return ONLY valid JSON: {{"email_subject": "...", "counter_email": "...", "call_script": "...", "tips": ["...", "...", "..."]}}'
    )

    def fallback():
        return {
            "email_subject": f"Offer Discussion & Compensation Alignment — {role_c}",
            "counter_email": (
                f"Dear [Hiring Manager / HR Name],\n\nThank you very much for extending the offer for the {role_c} position — I am genuinely excited about joining the team.\n\n"
                f"After carefully reviewing the full compensation details against market benchmarks and my background in {str_c[:180]}, "
                f"I was hoping we could align closer to {tgt_c} (compared to the initial {cur_c}).\n\n"
                f"Please let me know if there is room to revisit the base package or joining/performance components so we can finalize quickly.\n\nWarm regards,\n[Your Name]"
            ),
            "call_script": (
                f"\"Thank you so much for the offer — {role_c} is truly my top choice. Based on my impact in {str_c[:120]} and current market ranges, "
                f"would the team have flexibility to move closer to {tgt_c}? If base is capped, could we explore a signing bonus or an early 6-month review?\""
            ),
            "tips": [
                "Always anchor politely around market value + concrete business impact you bring, never personal expenses.",
                "Ask about signing bonus, performance variable, or 6-month appraisal review if base band is fixed.",
                "Keep everything collaborative and express clear enthusiasm for joining once aligned.",
            ],
        }

    data, source = _call_ai_tool_json(prompt, fallback)
    return {
        "email_subject": str(data.get("email_subject") or fallback()["email_subject"]),
        "counter_email": str(data.get("counter_email") or fallback()["counter_email"]),
        "call_script": str(data.get("call_script") or fallback()["call_script"]),
        "tips": list(data.get("tips") or fallback()["tips"])[:5],
        "source": source,
    }
