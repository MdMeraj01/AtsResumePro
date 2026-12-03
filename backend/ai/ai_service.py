"""Writing assistant behind the "Generate with AI" buttons. Uses Google Gemini."""
import json
import logging
import os
import re
import urllib.error
import urllib.request

from flask import current_app

from backend.ai.prompt_templates import CONTEXT, SYSTEM, TASKS
from backend.utils.rich_text import sanitize_html, to_plain

log = logging.getLogger(__name__)
URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class AIUnavailable(Exception):
    pass


class AIError(Exception):
    pass


def build_user_message(kind, context, text):
    ctx = context if isinstance(context, dict) else {}
    lines = [f"{label}: {' '.join(str(ctx[k]).split())[:limit]}" for k, (label, limit) in CONTEXT.items() if ctx.get(k)]
    existing = to_plain(text)[:2000]
    return (f"Task: {TASKS[kind]}\n<user_data>\n" + "\n".join(lines) +
            (f"\nExisting text to improve:\n{existing}" if existing else "") + "\n</user_data>")


def _call_model(message):
    cfg = current_app.config
    api_key = cfg.get("GOOGLE_API_KEY") or os.getenv("GOOGLE_API_KEY") or ""
    if not api_key or api_key == "your-google-api-key-here" or len(api_key) < 10:
        raise AIUnavailable("AI is not set up yet. Add GOOGLE_API_KEY to the .env file.")
    ai_model = cfg.get("AI_MODEL") or os.getenv("AI_MODEL") or "gemini-2.5-flash"
    ai_timeout = float(cfg.get("AI_TIMEOUT") or 20)
    body = json.dumps({
        "systemInstruction": {"parts": [{"text": SYSTEM}]},
        "contents": [{"role": "user", "parts": [{"text": message}]}],
        # thinkingBudget 0: Gemini 2.5 would otherwise spend the output limit on hidden reasoning
        "generationConfig": {"maxOutputTokens": 1024, "temperature": 0.6, "thinkingConfig": {"thinkingBudget": 0}},
    }).encode()
    # the key goes in a header, never in the URL, so it cannot end up in logs or error messages
    req = urllib.request.Request(URL.format(model=ai_model), data=body, method="POST", headers={
        "Content-Type": "application/json", "x-goog-api-key": api_key})
    try:
        with urllib.request.urlopen(req, timeout=ai_timeout) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        log.error("Gemini request failed: %s %s", exc.code, exc.read()[:300])
        raise AIError("The AI service rejected the request. Check GOOGLE_API_KEY and AI_MODEL in .env.") from exc
    except Exception as exc:
        log.exception("Gemini request failed")
        raise AIError("The AI service did not respond. Please try again.") from exc
    candidates = payload.get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts", []) if candidates else []
    text = "".join(p.get("text", "") for p in parts)
    if not text.strip():
        log.warning("Gemini returned no text: %s", payload.get("promptFeedback") or payload.get("candidates"))
        raise AIError("The AI could not write this. Try adding more details and click again.")
    return text


def generate(kind, context, text):
    if kind not in TASKS:
        raise AIError("Unknown content type.")
    raw = re.sub(r"^```[a-z]*|```$", "", _call_model(build_user_message(kind, context, text)).strip()).strip()
    result = sanitize_html(raw)
    if not result:
        raise AIError("The AI returned nothing usable. Please try again.")
    return result
