"""Routes and lightweight JSON APIs for Free & Premium Resume Tools (/tools/...)."""
from flask import jsonify, render_template, request, session

from backend.ai.gemini_client import check_and_deduct_credits
from backend.config import SITE_URL
from backend.middleware.request_middleware import guest_cached
from backend.services.tool_seo_content import get_tool_seo
from backend.services.tools_service import (
    PRO_TOOLS_CATALOG,
    TOOL_CATALOG,
    YEARLY_EXCLUSIVE_TOOLS,
    analyze_ats_resume,
    extract_pdf_text_for_tool,
    generate_bullet_rewrites,
    generate_jd_resume_tailor,
    generate_linkedin_profile,
    generate_recruiter_emails,
    generate_salary_negotiation,
    match_resume_to_jd,
    resolve_user_tool_access,
)


def _tool_breadcrumbs(name, slug):
    url = f"{SITE_URL}/tools/{slug}"
    return {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE_URL},
            {"@type": "ListItem", "position": 2, "name": "Free Resume Tools", "item": f"{SITE_URL}/tools"},
            {"@type": "ListItem", "position": 3, "name": name, "item": url},
        ],
    }


def _tool_app_jsonld(name, desc, slug, price="0"):
    return {
        "@context": "https://schema.org",
        "@type": "SoftwareApplication",
        "name": name,
        "applicationCategory": "BusinessApplication",
        "operatingSystem": "Web Browser",
        "url": f"{SITE_URL}/tools/{slug}",
        "description": desc,
        "offers": {
            "@type": "Offer",
            "price": str(price),
            "priceCurrency": "INR",
            "availability": "https://schema.org/InStock",
        },
    }


def _faq_jsonld(tool_seo):
    faqs = (tool_seo or {}).get("faqs") or []
    if not faqs:
        return None
    return {
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {
                "@type": "Question",
                "name": fq["q"],
                "acceptedAnswer": {"@type": "Answer", "text": fq["a"]},
            }
            for fq in faqs
        ],
    }


def _render_free_tool(template_name, title, desc, slug, **extra):
    seo = get_tool_seo(slug)
    return render_template(
        template_name,
        canonical_url=f"{SITE_URL}/tools/{slug}",
        jsonld_app=_tool_app_jsonld(title, desc, slug, price="0"),
        jsonld_breadcrumb=_tool_breadcrumbs(title, slug),
        tool_seo=seo,
        jsonld_faq=_faq_jsonld(seo),
        **extra,
    )


def _render_pro_tool(template_name, title, desc, slug, min_tier="pro"):
    user_id = session.get("user_id")
    allowed, plan_name, denial_reason = resolve_user_tool_access(user_id, min_tier)
    seo = get_tool_seo(slug)
    price = "799" if min_tier == "yearly_lifetime" else "149"
    return render_template(
        template_name,
        canonical_url=f"{SITE_URL}/tools/{slug}",
        jsonld_app=_tool_app_jsonld(title, desc, slug, price=price),
        jsonld_breadcrumb=_tool_breadcrumbs(title, slug),
        has_access=allowed,
        user_plan=plan_name,
        denial_reason=denial_reason,
        min_tier=min_tier,
        tool_seo=seo,
        jsonld_faq=_faq_jsonld(seo),
    )


def _execute_pro_tool_api(min_tier, generator_fn):
    user_id = session.get("user_id")
    if not user_id:
        return jsonify({
            "success": False,
            "code": "LOGIN_REQUIRED",
            "message": "Please log in with an active plan to use this Premium tool.",
        }), 401

    allowed, plan_name, denial_reason = resolve_user_tool_access(user_id, min_tier)
    if not allowed:
        msg = (
            "This exclusive feature requires a Pro Yearly (₹799) or Lifetime Pro (₹1,999) plan."
            if min_tier == "yearly_lifetime"
            else "This AI tool requires a Pro Monthly (₹149), Yearly (₹799), or Lifetime Pro (₹1,999) plan."
        )
        return jsonify({
            "success": False,
            "code": denial_reason,
            "required_tier": min_tier,
            "current_plan": plan_name,
            "message": msg,
        }), 403

    data = request.get_json(silent=True) or {}
    try:
        result = generator_fn(data)
    except ValueError as ve:
        return jsonify({"success": False, "message": str(ve)}), 400

    ok_credit, credits_left = check_and_deduct_credits(user_id)
    if not ok_credit:
        return jsonify({
            "success": False,
            "code": "NO_AI_CREDITS",
            "message": "You have used your available AI credits. Top up a credit pack or upgrade on Pricing.",
        }), 402

    return jsonify({"success": True, "credits_left": credits_left, **result})


def register_tools_routes(app):
    @app.route("/tools")
    @guest_cached
    def tools_hub():
        user_id = session.get("user_id")
        has_pro, user_plan, _ = resolve_user_tool_access(user_id, "pro")
        has_yearly, _, _ = resolve_user_tool_access(user_id, "yearly_lifetime")
        canonical_url = f"{SITE_URL}/tools"
        jsonld_collection = {
            "@context": "https://schema.org",
            "@type": "CollectionPage",
            "name": "Free & Premium ATS Resume Tools | ATS Resume Pro",
            "url": canonical_url,
            "description": "Free ATS resume tools plus Pro and Yearly/Lifetime exclusive AI career optimization tools.",
        }
        hub_seo = get_tool_seo("tools-hub")
        return render_template(
            "tools/tools_hub.html",
            tools=TOOL_CATALOG,
            pro_tools=PRO_TOOLS_CATALOG,
            yearly_tools=YEARLY_EXCLUSIVE_TOOLS,
            has_pro=has_pro,
            has_yearly=has_yearly,
            user_plan=user_plan,
            canonical_url=canonical_url,
            jsonld_collection=jsonld_collection,
            tool_seo=hub_seo,
            jsonld_faq=_faq_jsonld(hub_seo),
        )

    @app.route("/tools/ats-resume-checker")
    @guest_cached
    def tool_ats_checker():
        return _render_free_tool(
            "tools/ats_checker.html",
            "Free ATS Resume Score Checker",
            "Scan your resume PDF or text for ATS compatibility, missing sections, action verbs, and quantified impact metrics.",
            "ats-resume-checker",
            tools=TOOL_CATALOG,
        )

    @app.route("/tools/jd-keyword-matcher")
    @guest_cached
    def tool_jd_matcher():
        return _render_free_tool(
            "tools/jd_keyword_matcher.html" if False else "tools/jd_matcher.html",
            "Resume vs Job Description Keyword Matcher",
            "Compare your resume against a job description to see matched vs missing keywords and improve your shortlist rate.",
            "jd-keyword-matcher",
            tools=TOOL_CATALOG,
        )

    @app.route("/tools/pdf-ats-reader")
    @guest_cached
    def tool_pdf_reader():
        return _render_free_tool(
            "tools/pdf_reader.html",
            "PDF to ATS Plain-Text Extractor",
            "Upload any resume PDF to inspect the exact text order parsed by Applicant Tracking Systems and detect image-only scans.",
            "pdf-ats-reader",
            tools=TOOL_CATALOG,
        )

    @app.route("/tools/action-verbs")
    @guest_cached
    def tool_action_verbs():
        return _render_free_tool(
            "tools/action_verbs.html",
            "Resume Action Verb & Power Words Finder",
            "Detect weak resume phrases and swap them for strong recruiter-approved ATS action verbs.",
            "action-verbs",
            tools=TOOL_CATALOG,
        )

    @app.route("/tools/readability-checker")
    @guest_cached
    def tool_readability_checker():
        return _render_free_tool(
            "tools/readability_checker.html",
            "Resume Length, Word Count & 6-Second Scan Checker",
            "Analyze resume word count, 1-page vs 2-page fit, passive pronouns, and recruiter skim speed.",
            "readability-checker",
            tools=TOOL_CATALOG,
        )

    @app.route("/api/tools/extract-pdf", methods=["POST"])
    def api_tool_extract_pdf():
        f = request.files.get("file")
        if not f:
            return jsonify({"success": False, "message": "Please select a PDF file."}), 400
        try:
            raw = f.read()
            result = extract_pdf_text_for_tool(raw)
            return jsonify({"success": True, **result})
        except ValueError as ve:
            return jsonify({"success": False, "message": str(ve)}), 400
        except Exception as e:
            print(f"Tool PDF extract error: {e}")
            return jsonify({"success": False, "message": "Could not read this PDF file. Please ensure it is not password-protected or corrupted."}), 400

    @app.route("/api/tools/ats-check", methods=["POST"])
    def api_tool_ats_check():
        data = request.get_json(silent=True) or {}
        try:
            res = analyze_ats_resume(data.get("text", ""))
            return jsonify({"success": True, **res})
        except ValueError as ve:
            return jsonify({"success": False, "message": str(ve)}), 400

    @app.route("/api/tools/jd-match", methods=["POST"])
    def api_tool_jd_match():
        data = request.get_json(silent=True) or {}
        try:
            res = match_resume_to_jd(data.get("resume_text", ""), data.get("jd_text", ""))
            return jsonify({"success": True, **res})
        except ValueError as ve:
            return jsonify({"success": False, "message": str(ve)}), 400

    # --- Premium Tools (Monthly, Yearly & Lifetime) ---
    @app.route("/tools/bullet-rewriter")
    def tool_bullet_rewriter():
        return _render_pro_tool(
            "tools/bullet_rewriter.html",
            "AI Bullet Point Impact Rewriter",
            "Rewrite weak resume lines into metric-driven STAR and XYZ bullets for Pro Monthly, Yearly, and Lifetime subscribers.",
            "bullet-rewriter",
            min_tier="pro",
        )

    @app.route("/tools/linkedin-optimizer")
    def tool_linkedin_optimizer():
        return _render_pro_tool(
            "tools/linkedin_optimizer.html",
            "AI LinkedIn Profile Optimizer",
            "Turn your resume into a recruiter-searchable LinkedIn headline, About section, and skill keywords.",
            "linkedin-optimizer",
            min_tier="pro",
        )

    @app.route("/tools/recruiter-email-generator")
    def tool_recruiter_email():
        return _render_pro_tool(
            "tools/recruiter_email.html",
            "AI Cold Email & HR Follow-Up Writer",
            "Generate cold outreach emails, LinkedIn referral messages, and post-interview follow-ups.",
            "recruiter-email-generator",
            min_tier="pro",
        )

    # --- Exclusive Tools (Yearly & Lifetime ONLY) ---
    @app.route("/tools/ai-resume-tailor")
    def tool_ai_resume_tailor():
        return _render_pro_tool(
            "tools/ai_resume_tailor.html",
            "AI Job-Specific Resume Tailor (Yearly & Lifetime Exclusive)",
            "Tailor your resume summary, priority skills, and impact bullets to any target job description.",
            "ai-resume-tailor",
            min_tier="yearly_lifetime",
        )

    @app.route("/tools/salary-negotiation")
    def tool_salary_negotiation():
        return _render_pro_tool(
            "tools/salary_negotiation.html",
            "AI Salary Negotiation & Counter-Offer Coach (Yearly & Lifetime Exclusive)",
            "Generate counter-offer emails, HR negotiation call scripts, and CTC anchoring strategies.",
            "salary-negotiation",
            min_tier="yearly_lifetime",
        )

    @app.route("/api/tools/pro/bullet-rewriter", methods=["POST"])
    def api_pro_bullet_rewriter():
        return _execute_pro_tool_api("pro", lambda d: generate_bullet_rewrites(d.get("bullet", ""), d.get("role", "")))

    @app.route("/api/tools/pro/linkedin-optimizer", methods=["POST"])
    def api_pro_linkedin_optimizer():
        return _execute_pro_tool_api("pro", lambda d: generate_linkedin_profile(d.get("resume_text", ""), d.get("role", "")))

    @app.route("/api/tools/pro/recruiter-email", methods=["POST"])
    def api_pro_recruiter_email():
        return _execute_pro_tool_api(
            "pro",
            lambda d: generate_recruiter_emails(d.get("role", ""), d.get("company", ""), d.get("summary", ""), d.get("email_kind", "cold_email")),
        )

    @app.route("/api/tools/pro/resume-tailor", methods=["POST"])
    def api_pro_resume_tailor():
        return _execute_pro_tool_api("yearly_lifetime", lambda d: generate_jd_resume_tailor(d.get("resume_text", ""), d.get("jd_text", "")))

    @app.route("/api/tools/pro/salary-negotiation", methods=["POST"])
    def api_pro_salary_negotiation():
        return _execute_pro_tool_api(
            "yearly_lifetime",
            lambda d: generate_salary_negotiation(d.get("role", ""), d.get("current_ctc", ""), d.get("target_ctc", ""), d.get("strengths", "")),
        )
