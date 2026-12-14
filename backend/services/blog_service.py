"""Blog schema detection, permalink slugification, bot filtering, and payload validation."""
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
from backend.database.connection import get_db_connection
from backend.extensions import blog_cache, page_cache
from backend.services import blog_seo

_BOT_WORDS = (
    "bot", "crawl", "spider", "slurp", "lighthouse", "headless", "preview",
    "facebookexternalhit", "whatsapp", "curl", "wget", "python", "httpx",
    "requests", "werkzeug", "scrapy", "monitor", "uptime", "pingdom",
)


def blog_columns():
    def load():
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SHOW COLUMNS FROM blog_posts")
            return {(r['Field'] if isinstance(r, dict) else r[0]) for r in cur.fetchall()}
        except Exception as e:
            print(f"blog_columns: {type(e).__name__}")
            return set()
        finally:
            if conn:
                conn.close()
    return blog_cache.get('cols', load)


def blog_seo_ready():
    return {'slug', 'status'} <= blog_columns()


def blog_redirects_ready():
    def load():
        conn = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            cur.execute("SHOW TABLES LIKE 'blog_redirects'")
            return bool(cur.fetchall())
        except Exception:
            return False
        finally:
            if conn:
                conn.close()
    return blog_cache.get('redirects_table', load)


def blog_url(post):
    """Public path of a post: /blog/<slug>, or the old /blog/post-<id> while it has no slug yet."""
    slug = post.get('slug') if hasattr(post, 'get') else None
    return f"/blog/{slug}" if slug else f"/blog/post-{post['id']}"


def unique_blog_slug(cursor, base, exclude_id=None):
    slug, n = base, 2
    while True:
        if exclude_id is None:
            cursor.execute("SELECT id FROM blog_posts WHERE slug = %s", (slug,))
        else:
            cursor.execute("SELECT id FROM blog_posts WHERE slug = %s AND id <> %s", (slug, exclude_id))
        if not cursor.fetchone():
            return slug
        slug = f"{base[:110]}-{n}"
        n += 1


def ensure_blog_slugs():
    """Give every old post a slug made from its title (runs at most every 2 minutes, only when needed)."""
    if not blog_seo_ready():
        return
    def run():
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, title FROM blog_posts WHERE slug IS NULL OR slug = ''")
            rows = cur.fetchall()
            for r in rows:
                slug = unique_blog_slug(cur, blog_seo.slugify(r['title']), exclude_id=r['id'])
                cur.execute("UPDATE blog_posts SET slug = %s WHERE id = %s", (slug, r['id']))
            if rows:
                conn.commit()
                page_cache.clear()
                print(f"✅ blog slugs created for {len(rows)} post(s)")
        finally:
            conn.close()
        return True
    try:
        blog_cache.get('slugs_ok', run, ttl=120)
    except Exception as e:
        print(f"ensure_blog_slugs: {type(e).__name__}: {e}")


def _looks_like_bot():
    ua = (request.headers.get('User-Agent') or '').lower()
    return (not ua) or any(w in ua for w in _BOT_WORDS)


def _blog_payload():
    """Read + validate the blog form (JSON or multipart). Returns (fields, error_message)."""
    d = (request.get_json(silent=True) or {}) if request.is_json else request.form
    g = lambda k, n: str(d.get(k) or '').strip()[:n]
    f = {'title': g('title', 200), 'summary': g('summary', 500), 'content': str(d.get('content') or '').strip(),
         'image_url': g('image_url', 500), 'slug': g('slug', 120).lower(), 'meta_title': g('meta_title', 120),
         'meta_description': g('meta_description', 320), 'category': g('category', 60),
         'status': g('status', 12).lower() or 'published'}
    if not f['title'] or not f['content']:
        return None, 'Title and content are required!'
    if len(f['content']) > 500_000:
        return None, 'Content is too long (max 500 KB).'
    if f['status'] not in ('published', 'draft'):
        return None, 'Status must be published or draft.'
    if f['slug'] and not blog_seo.valid_slug(f['slug']):
        return None, 'Slug may contain only a-z, 0-9 and single hyphens (and cannot look like post-12).'
    if f['image_url'] and not re.match(r'^(https?://|/)', f['image_url']) and not re.fullmatch(r'[\w .-]+\.(jpg|jpeg|png|webp|gif|svg)', f['image_url'], re.I):
        return None, 'Cover image must be a full http(s) URL.'
    return f, None
