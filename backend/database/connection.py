"""MySQL connection pooling, cursor helpers, and schema bootstrap utilities."""
import os
import threading
import pymysql

from backend.extensions import templates_cache, user_ent_cache
from backend.utils import perf_utils

pymysql.install_as_MySQLdb()

CLEAN_ACTIVITY_FILTER = "COALESCE(details, '') != 'Resume PDF' AND LEFT(COALESCE(details, ''), 2) != '? '"

_default_template_ensured = False
_default_template_lock = threading.Lock()
_cover_table_ensured = False
_cover_table_lock = threading.Lock()
_currency_cols_ensured = False
_currency_cols_lock = threading.Lock()


def _new_db_connection():
    host = os.getenv("DB_HOST")
    user = os.getenv("DB_USER")
    passwd = os.getenv("DB_PASSWORD")
    db_name = os.getenv("DB_NAME")
    port = int(os.getenv("DB_PORT", 3306))

    cfg = {
        "host": host,
        "user": user,
        "password": passwd,
        "database": db_name,
        "port": port,
        "charset": "utf8mb4",
        "cursorclass": pymysql.cursors.DictCursor,
        "connect_timeout": 10,
        "read_timeout": 60,
        "write_timeout": 60,
    }
    if host and host not in ("127.0.0.1", "localhost"):
        ca_path = (os.getenv("DB_SSL_CA") or "").strip()
        verify_tidb = "tidbcloud.com" in host.lower() or os.getenv("DB_SSL_VERIFY") == "1"
        if verify_tidb and not ca_path:
            try:
                import certifi
                ca_path = certifi.where()
            except Exception:
                ca_path = ""
        if ca_path and os.path.exists(ca_path):
            cfg["ssl_ca"] = ca_path
            cfg["ssl_verify_cert"] = True
            cfg["ssl_verify_identity"] = True
        else:
            cfg["ssl"] = {"ssl": {}}
    return pymysql.connect(**cfg)


_db_pool = perf_utils.ConnectionPool(_new_db_connection, max_idle=int(os.getenv("DB_POOL_SIZE", "6")))


def get_db_connection():
    if os.getenv("DB_POOL", "1") == "0":
        return _new_db_connection()
    return _db_pool.acquire()


def get_safe_cursor(conn):
    try:
        import pymysql.cursors
        return conn.cursor(pymysql.cursors.DictCursor)
    except Exception:
        try:
            return conn.cursor(dictionary=True)
        except Exception:
            return conn.cursor()


def invalidate_user_ent_cache(user_id=None):
    if user_id is None:
        user_ent_cache.clear()
    else:
        user_ent_cache.delete(f"u:{user_id}")


def normalize_template_name(name, default="default"):
    val = str(name or "").strip().lower()
    if not val or val in ("none", "undefined", "null"):
        return default
    return val


def ensure_default_template_row(cursor, conn=None):
    """Ensure the built-in 'default' template has its own row in the templates table."""
    global _default_template_ensured
    if _default_template_ensured:
        return
    with _default_template_lock:
        if _default_template_ensured:
            return
        try:
            cursor.execute("SELECT id FROM templates WHERE LOWER(name) = 'default' LIMIT 1")
            if not cursor.fetchone():
                cursor.execute("""
                    INSERT IGNORE INTO templates
                    (name, display_name, category, description, image_file, badge, is_premium, downloads, sort_order, price, plan_level)
                    VALUES ('default', 'Default Classic ATS', 'professional', 'Built-in clean ATS-friendly default resume layout', 'classic.png', 'Default', 0, 0, 0, 0, 'Basic')
                """)
                if conn:
                    conn.commit()
                templates_cache.clear()
            _default_template_ensured = True
        except Exception as e:
            print(f"ensure_default_template_row warning: {e}")


def is_default_template_ensured():
    return _default_template_ensured


def ensure_cover_letters_table(cursor, conn=None):
    """Create saved_cover_letters table on first use if it does not already exist."""
    global _cover_table_ensured
    if _cover_table_ensured:
        return
    with _cover_table_lock:
        if _cover_table_ensured:
            return
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS saved_cover_letters (
                id INT AUTO_INCREMENT PRIMARY KEY,
                user_id INT NOT NULL,
                title VARCHAR(160) NOT NULL DEFAULT 'Untitled cover letter',
                template_name VARCHAR(64) NOT NULL DEFAULT 'classic',
                data LONGTEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
                INDEX idx_cover_user_updated (user_id, updated_at)
            )
        """)
        if conn:
            conn.commit()
        _cover_table_ensured = True


def ensure_currency_columns(cursor, conn=None):
    """Add price_usd to templates and currency to transactions once per boot."""
    global _currency_cols_ensured
    if _currency_cols_ensured:
        return
    with _currency_cols_lock:
        if _currency_cols_ensured:
            return
        stmts = [
            "ALTER TABLE templates ADD COLUMN price_usd DECIMAL(10,2) NULL DEFAULT NULL",
            "ALTER TABLE transactions ADD COLUMN currency VARCHAR(8) NOT NULL DEFAULT 'INR'",
        ]
        for sql in stmts:
            try:
                cursor.execute(sql)
                if conn:
                    conn.commit()
            except Exception as exc:
                # 1060 = Duplicate column name (already migrated)
                code = getattr(exc, "args", [None])[0]
                if code != 1060 and "Duplicate column" not in str(exc):
                    print(f"ensure_currency_columns warning: {exc}")
        _currency_cols_ensured = True


def cached_template_rows(cursor):
    def load():
        cursor.execute("SELECT * FROM templates ORDER BY sort_order DESC, is_premium DESC")
        return list(cursor.fetchall())
    return [dict(r) for r in templates_cache.get("templates_all", load)]


def cached_premium_names(cursor):
    def load():
        cursor.execute("SELECT LOWER(name) as name FROM templates WHERE is_premium = 1")
        rows = cursor.fetchall()
        return [r["name"] if isinstance(r, dict) else r[0].lower() for r in rows]
    return list(templates_cache.get("premium_names", load))
