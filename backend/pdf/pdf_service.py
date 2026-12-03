"""Service bridge connecting RESume00's export API to ATSResumePro's ReportLab PDF engine."""
import html
import re
from html.parser import HTMLParser

from backend.pdf.pdf_renderer import render_pdf
from backend.services.resume_service import clean_resume
from backend.services.template_service import get_spec


def _text_to_html(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if re.search(r"<(p|ul|ol|li|b|strong|i|em|u|br|div)\b", text, re.I):
        return text
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return ""
    bullet_lines = [re.sub(r"^[•\-\*]\s+", "", ln) for ln in lines if re.match(r"^[•\-\*]\s+", ln)]
    if len(bullet_lines) == len(lines):
        return "<ul>" + "".join(f"<li>{html.escape(ln)}</li>" for ln in bullet_lines) + "</ul>"
    return "".join(f"<p>{html.escape(ln)}</p>" for ln in lines)


def _join_list(val):
    if isinstance(val, list):
        return ", ".join(str(x).strip() for x in val if str(x).strip())
    return str(val or "").strip()


class _HtmlTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip = 0
        self.lines = []
        self._buf = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t in ("style", "script", "head"):
            self._skip += 1
        elif t in ("p", "div", "li", "h1", "h2", "h3", "h4", "br", "tr"):
            self._flush()

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("style", "script", "head") and self._skip > 0:
            self._skip -= 1
        elif t in ("p", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self._flush()

    def handle_data(self, data):
        if self._skip == 0 and data:
            self._buf.append(data)

    def _flush(self):
        txt = " ".join("".join(self._buf).split()).strip()
        if txt:
            self.lines.append(txt)
        self._buf = []


def _payload_from_html(full_html, candidate_name=""):
    extractor = _HtmlTextExtractor()
    extractor.feed(str(full_html or ""))
    extractor.close()
    extractor._flush()
    lines = extractor.lines
    name = (lines[0] if lines else "") or candidate_name or "Candidate"
    body_lines = lines[1:] if len(lines) > 1 else []
    return {
        "personal": {"fullName": name},
        "additional": "".join(f"<p>{html.escape(ln)}</p>" for ln in body_lines[:80]),
    }


def adapt_resume_payload(template_name, raw_data, candidate_name=""):
    """Translate RESume00's builder JSON shape into ATSResumePro's resume_service schema."""
    d = raw_data if isinstance(raw_data, dict) else {}
    if isinstance(d.get("data"), dict):
        d = d["data"]
    elif isinstance(d.get("resume_data"), dict):
        d = d["resume_data"]

    spec = get_spec(template_name)
    raw_design = d.get("design") if isinstance(d.get("design"), dict) else {}
    design = {
        "template": spec["id"],
        "accent": raw_design.get("accent") or spec.get("defaults", {}).get("accent") or "#1D3557",
        "font": raw_design.get("font") or spec.get("defaults", {}).get("font") or "arial",
        "size": raw_design.get("size") or "md",
        "spacing": raw_design.get("spacing") or "normal",
    }

    p = d.get("personal") if isinstance(d.get("personal"), dict) else {}
    links = p.get("links") if isinstance(p.get("links"), dict) else {}
    full_name = (
        p.get("name")
        or p.get("fullName")
        or f"{p.get('firstName', '')} {p.get('lastName', '')}".strip()
        or candidate_name
        or "Candidate"
    )
    personal = {
        "name": full_name,
        "title": p.get("title") or p.get("jobTitle") or "",
        "email": p.get("email") or "",
        "phone": p.get("phone") or "",
        "location": p.get("location") or p.get("city") or "",
        "linkedin": p.get("linkedin") or links.get("linkedin") or "",
        "website": p.get("website") or p.get("portfolio") or p.get("github") or links.get("portfolio") or links.get("github") or "",
        "summary": _text_to_html(p.get("summary")),
        "photo": p.get("photo") or p.get("profilePhoto") or d.get("photo") or "",
    }

    experience = []
    for item in (d.get("experience") or []):
        if not isinstance(item, dict):
            continue
        end = item.get("end") or item.get("endDate") or ""
        experience.append({
            "id": item.get("id", ""),
            "title": item.get("title") or item.get("position") or "",
            "company": item.get("company") or "",
            "location": item.get("location") or "",
            "start": item.get("start") or item.get("startDate") or "",
            "end": end,
            "current": bool(item.get("current")) or str(end).strip().lower() == "present",
            "desc": _text_to_html(item.get("desc") or item.get("description")),
        })

    education = []
    for item in (d.get("education") or []):
        if not isinstance(item, dict):
            continue
        degree = str(item.get("degree") or "").strip()
        field = str(item.get("field") or "").strip()
        if field and field.lower() not in degree.lower():
            degree = f"{degree} in {field}".strip(" in") if degree else field
        education.append({
            "id": item.get("id", ""),
            "degree": degree,
            "school": item.get("school") or "",
            "location": item.get("location") or "",
            "start": item.get("start") or "",
            "end": item.get("end") or item.get("year") or item.get("gradYear") or "",
            "cgpa": item.get("cgpa") or "",
            "percentage": item.get("percentage") or "",
            "desc": _text_to_html(item.get("desc") or item.get("description")),
        })

    raw_skills = d.get("skills")
    skills = []
    languages = _join_list(d.get("languages"))
    hobbies = _join_list(d.get("hobbies"))
    if isinstance(raw_skills, list):
        skills = raw_skills
    elif isinstance(raw_skills, dict):
        if raw_skills.get("technical"):
            skills.append({"label": "Technical Skills", "items": _join_list(raw_skills.get("technical"))})
        if raw_skills.get("tools"):
            skills.append({"label": "Tools & Technologies", "items": _join_list(raw_skills.get("tools"))})
        if raw_skills.get("soft"):
            skills.append({"label": "Soft Skills", "items": _join_list(raw_skills.get("soft"))})
        if not languages and raw_skills.get("languages"):
            languages = _join_list(raw_skills.get("languages"))
        if not hobbies and raw_skills.get("hobbies"):
            hobbies = _join_list(raw_skills.get("hobbies"))

    projects = []
    for item in (d.get("projects") or []):
        if not isinstance(item, dict):
            continue
        projects.append({
            "id": item.get("id", ""),
            "name": item.get("name") or "",
            "link": item.get("link") or "",
            "tech": item.get("tech") or item.get("techStack") or "",
            "desc": _text_to_html(item.get("desc") or item.get("description")),
        })

    certs = []
    for item in (d.get("certs") or d.get("certifications") or []):
        if not isinstance(item, dict):
            continue
        issuer = item.get("issuer") or item.get("org") or ""
        cert_id = item.get("id") or ""
        if cert_id and not str(cert_id).startswith("cert-"):
            issuer = f"{issuer} (ID: {cert_id})".strip() if issuer else f"ID: {cert_id}"
        certs.append({
            "id": cert_id,
            "name": item.get("name") or "",
            "issuer": issuer,
            "year": item.get("year") or item.get("date") or "",
        })

    extra_parts = []
    if d.get("additional"):
        extra_parts.append(_text_to_html(d.get("additional")))
    for item in (d.get("extraInfo") or []):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("category") or "").strip()
        desc = str(item.get("desc") or "").strip()
        if title and desc:
            extra_parts.append(f"<p><b>{html.escape(title)}:</b> {html.escape(desc)}</p>")
        elif title or desc:
            extra_parts.append(f"<p>{html.escape(title or desc)}</p>")
    if hobbies:
        extra_parts.append(f"<p><b>Hobbies &amp; Interests:</b> {html.escape(hobbies)}</p>")

    return clean_resume({
        "design": design,
        "personal": personal,
        "experience": experience,
        "education": education,
        "skills": skills,
        "projects": projects,
        "certs": certs,
        "languages": languages,
        "additional": "".join(extra_parts),
    })


def render_resume_pdf(template_name, resume_data=None, full_html="", candidate_name=""):
    """Generate a text-based PDF using the ReportLab PDF engine."""
    payload = resume_data if isinstance(resume_data, dict) and resume_data else _payload_from_html(full_html, candidate_name)
    cleaned = adapt_resume_payload(template_name, payload, candidate_name=candidate_name)
    return render_pdf(cleaned)
