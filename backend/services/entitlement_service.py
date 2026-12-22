"""User entitlements, template catalog enrichment, pricing tiers, and live purchase metrics."""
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
from backend.database.connection import (
    cached_template_rows as _cached_template_rows,
    ensure_default_template_row,
    get_db_connection,
    get_safe_cursor,
    is_default_template_ensured,
    normalize_template_name,
)
from backend.extensions import templates_cache, user_ent_cache
from backend.security.auth_helpers import is_pro_reward_active
from backend.services.cover_template_service import all_specs as cover_all_specs, list_templates as cover_list_templates
from backend.services.demo_sandbox import apply_demo_user_overlay, demo_unlocked_template_names, payments_sandbox_enabled
from backend.services.razorpay_security import inr_to_default_usd, is_pro_plan
from backend.services.template_service import all_specs, list_templates as resume_list_templates
from backend.utils.media_helpers import template_image_src


def _cached_user_snapshot(user_id, existing_cursor=None):
    """Return cached raw DB (plan_type, reward_active, purchased_list_lowercase) for user_id."""
    if not user_id:
        return 'Free', False, []
    key = f"u:{user_id}"
    cached = user_ent_cache.peek(key)
    if cached is not None:
        return cached[0], cached[1], list(cached[2])

    conn = None
    cur = existing_cursor
    raw_plan = 'Free'
    reward_active = False
    purchased = []
    try:
        if cur is None:
            conn = get_db_connection()
            cur = get_safe_cursor(conn)
        cur.execute("SELECT plan_type, pro_reward_until FROM users WHERE id = %s", (user_id,))
        u = cur.fetchone()
        if u:
            raw_plan = (u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free'
            reward_active = bool(is_pro_reward_active(u))
        cur.execute(
            "SELECT LOWER(template_name) as tpl_key FROM user_purchases WHERE user_id = %s ORDER BY purchase_date DESC",
            (user_id,),
        )
        seen = set()
        for r in (cur.fetchall() or []):
            k = ((r.get('tpl_key') if isinstance(r, dict) else r[0]) or '').strip().lower()
            if k and k not in seen:
                seen.add(k)
                purchased.append(k)
        user_ent_cache.set(key, (raw_plan, reward_active, tuple(purchased)), ttl=20)
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass
    return raw_plan, reward_active, purchased


def _effective_user_entitlements(user_id, existing_cursor=None):
    """Return (effective_plan, is_pro_effective, ordered_purchased_keys) including sandbox demo overlay."""
    if not user_id:
        return 'Free', False, []
    raw_plan, reward_active, db_keys = _cached_user_snapshot(user_id, existing_cursor=existing_cursor)
    if payments_sandbox_enabled():
        raw_plan, _, _ = apply_demo_user_overlay(user_id, raw_plan)
        for dk in sorted(demo_unlocked_template_names(user_id)):
            if dk and dk not in db_keys:
                db_keys.append(dk)
    eff_plan = str(raw_plan or 'Free').strip().capitalize()
    return eff_plan, bool(is_pro_plan(eff_plan) or reward_active), db_keys


def _cached_community_purchases(existing_cursor=None):
    """Aggregate site-wide premium template purchase counts, cached for 25s."""
    cached = templates_cache.peek('community_purchases')
    if cached is not None:
        return list(cached)
    conn = None
    cur = existing_cursor
    out = []
    try:
        if cur is None:
            conn = get_db_connection()
            cur = get_safe_cursor(conn)
        cur.execute("""
            SELECT LOWER(template_name) as tpl_key, COUNT(*) as sold_count
            FROM user_purchases
            GROUP BY LOWER(template_name)
            ORDER BY sold_count DESC, MAX(purchase_date) DESC
            LIMIT 24
        """)
        for r in (cur.fetchall() or []):
            tkey = ((r.get('tpl_key') if isinstance(r, dict) else r[0]) or '').strip()
            cnt = int((r.get('sold_count') if isinstance(r, dict) else r[1]) or 0)
            if tkey and cnt > 0:
                out.append((tkey, cnt))
        templates_cache.set('community_purchases', tuple(out), ttl=25)
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass
    return out


def _load_enriched_templates(user_id=None, existing_cursor=None):
    """Return (enriched_templates_list, user_plan) using cached metadata + zero duplicate DB hits."""
    need_tpl_db = (not is_default_template_ensured()) or (templates_cache.peek('templates_all') is None)
    need_user_db = bool(user_id) and (user_ent_cache.peek(f"u:{user_id}") is None)

    conn = None
    cursor = existing_cursor
    try:
        if cursor is None and (need_tpl_db or need_user_db):
            conn = get_db_connection()
            cursor = get_safe_cursor(conn)
        if need_tpl_db and cursor is not None:
            ensure_default_template_row(cursor, conn)
        templates = _cached_template_rows(cursor) if (cursor is not None or not need_tpl_db) else []
        user_plan, pro, purchased_list = _effective_user_entitlements(user_id, existing_cursor=cursor)
        purchased_templates = set(purchased_list)
    finally:
        if conn is not None:
            if cursor is not None:
                try: cursor.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass

    specs_map = all_specs()
    seen_keys = set()
    synced_templates = []
    for t in templates:
        tkey = normalize_template_name(t.get('name'), default='')
        if not tkey or tkey in seen_keys or tkey not in specs_map:
            continue
        seen_keys.add(tkey)
        spec = specs_map[tkey]
        img = t.get('image_file') or spec.get('preview') or f"{tkey}.webp"
        if str(img).startswith('images/template-previews/'):
            img = str(img).split('images/template-previews/', 1)[1]
        t['name'] = tkey
        t['image_src'] = template_image_src(img, thumb=False)
        t['thumb_src'] = template_image_src(img, thumb=True)
        t['price'] = int(float(t.get('price') if t.get('price') is not None else spec.get('price', 0)))
        t['price_usd'] = inr_to_default_usd(t.get('price'), t.get('price_usd') if t.get('price_usd') is not None else spec.get('price_usd'))
        t['user_has_access'] = bool(
            not t['is_premium']
            or tkey in purchased_templates
            or t['name'] in purchased_templates
            or pro
            or (user_plan == 'Basic' and t.get('plan_level') == 'Basic')
        )
        synced_templates.append(t)

    # Guarantee every builder JSON template also appears on /templates even if missing from DB
    for tkey, spec in specs_map.items():
        if tkey in seen_keys:
            continue
        seen_keys.add(tkey)
        img = spec.get('preview') or f"{tkey}.webp"
        if str(img).startswith('images/template-previews/'):
            img = str(img).split('images/template-previews/', 1)[1]
        is_prem = bool(spec.get('premium'))
        price_val = int(float(spec.get('price') or 0))
        price_usd_val = inr_to_default_usd(price_val, spec.get('price_usd'))
        synced_templates.append({
            'id': 0,
            'name': tkey,
            'display_name': spec.get('name') or tkey.title(),
            'category': 'modern',
            'description': spec.get('description') or '',
            'image_file': img,
            'image_src': template_image_src(img, thumb=False),
            'thumb_src': template_image_src(img, thumb=True),
            'badge': 'Premium' if is_prem else None,
            'is_premium': 1 if is_prem else 0,
            'downloads': 0,
            'sort_order': 0,
            'price': price_val,
            'price_usd': price_usd_val,
            'plan_level': 'Pro' if is_prem else 'Basic',
            'user_has_access': bool((not is_prem) or (tkey in purchased_templates) or pro),
        })
    return synced_templates, user_plan


def _format_live_template_entry(raw_key, count=0):
    key = str(raw_key or '').strip().lower()
    is_cover = key.startswith('cover:')
    slug = key.split(':', 1)[1] if is_cover else key
    if is_cover:
        spec = cover_all_specs().get(slug) or {}
        disp = spec.get('name') or slug.replace('_', ' ').replace('-', ' ').title()
        url = f"/cover-letter?template={slug}"
        kind = 'cover'
    else:
        spec = all_specs().get(slug) or {}
        disp = spec.get('name') or slug.replace('_', ' ').replace('-', ' ').title()
        url = f"/builder?template={slug}"
        kind = 'resume'
    return {
        'key': key,
        'id': slug,
        'name': disp,
        'kind': kind,
        'count': int(count or 0),
        'url': url,
    }


def _get_live_template_purchases(user_id=None, existing_cursor=None):
    """Aggregate real premium template purchases + logged-in viewer's unlocked list (cached fast path)."""
    items = []
    total_sold = 0
    viewer = {
        'logged_in': bool(user_id),
        'pro': False,
        'plan_type': 'Free',
        'unlocked_count': 0,
        'unlocked_keys': [],
        'unlocked': [],
    }
    need_names_db = templates_cache.peek('templates_all') is None
    need_comm_db = templates_cache.peek('community_purchases') is None
    need_user_db = bool(user_id) and (user_ent_cache.peek(f"u:{user_id}") is None)

    conn = None
    cur = existing_cursor
    try:
        if cur is None and (need_names_db or need_comm_db or need_user_db):
            conn = get_db_connection()
            cur = get_safe_cursor(conn)

        db_names = {}
        try:
            for row in _cached_template_rows(cur):
                k = str(row.get('name') or '').strip().lower()
                if k and row.get('display_name'):
                    db_names[k] = row['display_name']
        except Exception:
            pass

        for tkey, cnt in _cached_community_purchases(existing_cursor=cur):
            entry = _format_live_template_entry(tkey, cnt)
            if tkey in db_names:
                entry['name'] = db_names[tkey]
            items.append(entry)
            total_sold += cnt

        if user_id:
            eff_plan, is_pro, unlocked_keys = _effective_user_entitlements(user_id, existing_cursor=cur)
            viewer['plan_type'] = eff_plan
            viewer['pro'] = is_pro
            for k in unlocked_keys:
                e = _format_live_template_entry(k, 1)
                if k in db_names:
                    e['name'] = db_names[k]
                viewer['unlocked'].append(e)
                viewer['unlocked_keys'].append(k)
            viewer['unlocked_count'] = len(viewer['unlocked'])
    except Exception as exc:
        print(f"Live template purchases warning: {exc}")
    finally:
        if conn is not None:
            if cur is not None:
                try: cur.close()
                except Exception: pass
            try: conn.close()
            except Exception: pass

    return {
        'total_sold': total_sold,
        'unique_count': len(items),
        'items': items,
        'viewer': viewer,
    }


def _user_has_subscription(user_id):
    """Return True only when user has an active paid subscription plan (Monthly, Yearly, Lifetime, or active reward)."""
    if not user_id:
        return False
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute("SELECT plan_type, pro_reward_until FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        if not u:
            return False
        plan = u.get('plan_type') if isinstance(u, dict) else u[0]
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        reward_until = u.get('pro_reward_until') if isinstance(u, dict) else u[1]
        return is_pro_plan(plan) or bool(reward_until and datetime.now() <= reward_until)
    except Exception as exc:
        print(f"Subscription check warning: {exc}")
        return False
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _pricing_catalog_data():
    """Build dynamic plans, top-ups, and premium resume/cover letter templates for /pricing."""
    resume_items = {t['id']: dict(t) for t in resume_list_templates()}
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        for row in _cached_template_rows(cursor):
            tid = normalize_template_name(row.get('name'), default='')
            if tid in resume_items:
                resume_items[tid]['premium'] = bool(row.get('is_premium'))
                if row.get('price') is not None:
                    resume_items[tid]['price'] = int(float(row['price']))
                if row.get('price_usd') is not None:
                    try:
                        resume_items[tid]['price_usd'] = float(row['price_usd'])
                    except (TypeError, ValueError):
                        pass
                resume_items[tid]['price_usd'] = inr_to_default_usd(
                    resume_items[tid].get('price'),
                    resume_items[tid].get('price_usd'),
                )
                if row.get('image_file'):
                    resume_items[tid]['image_file'] = row['image_file']
                if row.get('display_name'):
                    resume_items[tid]['name'] = row['display_name']
    except Exception as exc:
        print(f"Pricing catalog DB warning: {exc}")
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    resume_tpls = []
    for t in resume_items.values():
        if t.get('premium') and int(t.get('price') or 0) > 0:
            t['price_usd'] = inr_to_default_usd(t.get('price'), t.get('price_usd'))
            img_url = template_image_src(t.get('image_file')) if t.get('image_file') else url_for('static', filename=t.get('preview') or f"images/template-previews/{t['id']}.webp")
            t['preview_url'] = img_url
            resume_tpls.append(t)

    cover_tpls = []
    for t in cover_list_templates():
        if t.get('premium') and int(t.get('price') or 0) > 0:
            t['price_usd'] = inr_to_default_usd(t.get('price'), t.get('price_usd'))
            t['preview_url'] = url_for('static', filename=t['preview']) if t.get('preview') else ''
            cover_tpls.append(t)

    fan_previews = [t['preview_url'] for t in resume_tpls[:3]]
    return resume_tpls, cover_tpls, fan_previews


def _pricing_overview():
    """Return user's current plan, credits, downloads, and unlocked templates for /pricing."""
    uid = session.get('user_id')
    if not uid:
        return None
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute(
            "SELECT COALESCE(plan_type, 'Free') as plan_type, COALESCE(ai_credits, 5) as ai_credits, COALESCE(resume_limit, 3) as resume_limit FROM users WHERE id = %s",
            (uid,),
        )
        u = cursor.fetchone()
        if not u:
            return None
        plan_type = str(u.get('plan_type') or 'Free').strip()
        ai_credits = int(u.get('ai_credits') or 0)
        downloads = int(u.get('resume_limit') or 0)
        if payments_sandbox_enabled():
            plan_type, ai_credits, downloads = apply_demo_user_overlay(uid, plan_type, ai_credits, downloads)
        pro = is_pro_plan(plan_type)
        cursor.execute("SELECT LOWER(template_name) as t_name FROM user_purchases WHERE user_id = %s", (uid,))
        owned_resume, owned_cover = [], []
        purchase_rows = list(cursor.fetchall() or [])
        if payments_sandbox_enabled():
            for name in demo_unlocked_template_names(uid):
                purchase_rows.append({'t_name': name})
        for r in purchase_rows:
            name = (r['t_name'] if isinstance(r, dict) else r[0]) or ''
            if name.startswith('cover:'):
                owned_cover.append(name.split(':', 1)[1])
            else:
                owned_resume.append(name)
        return {
            'plan_type': plan_type,
            'pro': pro,
            'ai_credits': ai_credits,
            'downloads': downloads,
            'owned': {'resume': owned_resume, 'cover': owned_cover},
        }
    except Exception as exc:
        print(f"Pricing overview warning: {exc}")
        return None
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _cover_entitlements():
    """Return user Pro status and unlocked cover template IDs without crashing when DB is offline."""
    user_id = session.get('user_id')
    if not user_id:
        return {'pro': False, 'cover': []}
    conn = None
    cursor = None
    try:
        conn = get_db_connection()
        cursor = get_safe_cursor(conn)
        cursor.execute("SELECT plan_type FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        plan = str((u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free').strip() if u else 'Free'
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        is_pro = is_pro_plan(plan)
        cursor.execute("SELECT LOWER(template_name) as t_name FROM user_purchases WHERE user_id = %s", (user_id,))
        rows = list(cursor.fetchall() or [])
        if payments_sandbox_enabled():
            for name in demo_unlocked_template_names(user_id):
                rows.append({'t_name': name})
        unlocked = []
        for row in rows:
            val = (row['t_name'] if isinstance(row, dict) else row[0]) or ''
            if val.startswith('cover:'):
                unlocked.append(val.split(':', 1)[1])
            elif val in cover_all_specs():
                unlocked.append(val)
        return {'pro': is_pro, 'cover': unlocked}
    except Exception as exc:
        print(f"Cover entitlements warning: {exc}")
        return {'pro': False, 'cover': []}
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def _check_cover_template_access(conn, tid):
    """Return (allowed, error_code) for a cover letter template ID."""
    spec = cover_all_specs().get(tid)
    if not spec or not spec.get('premium'):
        return True, None
    user_id = session.get('user_id')
    if not user_id:
        return False, 'login_required'
    cursor = get_safe_cursor(conn)
    try:
        cursor.execute("SELECT plan_type FROM users WHERE id = %s", (user_id,))
        u = cursor.fetchone()
        plan = str((u.get('plan_type') if isinstance(u, dict) else u[0]) or 'Free').strip() if u else 'Free'
        if payments_sandbox_enabled():
            plan, _, _ = apply_demo_user_overlay(user_id, plan)
        if is_pro_plan(plan):
            return True, None
        if payments_sandbox_enabled():
            unlocked = demo_unlocked_template_names(user_id)
            if f"cover:{tid}" in unlocked or tid in unlocked:
                return True, None
        cursor.execute(
            "SELECT id FROM user_purchases WHERE user_id = %s AND LOWER(template_name) IN (%s, %s) LIMIT 1",
            (user_id, f"cover:{tid}", tid),
        )
        if cursor.fetchone():
            return True, None
        return False, 'premium'
    finally:
        cursor.close()


def _resolve_template_pricing(cursor, template_name, kind='', currency='INR'):
    """Authoritative server-side price lookup (INR or USD) for both resume and cover letter templates."""
    cur = 'USD' if str(currency or 'INR').strip().upper() == 'USD' else 'INR'
    raw = normalize_template_name(template_name, default='')
    if not raw:
        return '', None, False
    if kind == 'cover' or raw.startswith('cover:'):
        base_id = raw.split(':', 1)[1] if raw.startswith('cover:') else raw
        spec = cover_all_specs().get(base_id)
        if not spec:
            return raw, None, False
        inr_p = float(spec.get('price') or 0)
        final_p = inr_to_default_usd(inr_p, spec.get('price_usd')) if cur == 'USD' else inr_p
        return f"cover:{base_id}", final_p, bool(spec.get('premium'))
    try:
        cursor.execute("SELECT price, price_usd, is_premium FROM templates WHERE LOWER(name) = %s LIMIT 1", (raw,))
        row = cursor.fetchone()
    except Exception:
        cursor.execute("SELECT price, is_premium FROM templates WHERE LOWER(name) = %s LIMIT 1", (raw,))
        row = cursor.fetchone()
    if row:
        inr_p = float((row.get('price') if isinstance(row, dict) else row[0]) or 0)
        if isinstance(row, dict):
            usd_raw = row.get('price_usd')
            is_prem = bool(row.get('is_premium'))
        elif len(row) >= 3:
            usd_raw = row[1]
            is_prem = bool(row[2])
        else:
            usd_raw = None
            is_prem = bool(row[1])
        spec = all_specs().get(raw) or {}
        final_p = inr_to_default_usd(inr_p, usd_raw if usd_raw is not None else spec.get('price_usd')) if cur == 'USD' else inr_p
        return raw, final_p, is_prem
    spec = all_specs().get(raw)
    if not spec:
        return raw, None, False
    inr_p = float(spec.get('price') or 0)
    final_p = inr_to_default_usd(inr_p, spec.get('price_usd')) if cur == 'USD' else inr_p
    return raw, final_p, bool(spec.get('premium'))
