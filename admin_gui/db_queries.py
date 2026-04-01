import sqlite3
import re
import logging
from datetime import datetime, timedelta
from pathlib import Path

log = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent.parent / "techhub.db"
AUTO_RULE_KEYS = ("cancel", "remind", "hidestock", "notify", "segment")


def _conn():
    c = sqlite3.connect(str(DB_PATH))
    c.row_factory = sqlite3.Row
    return c


def _now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _ensure_admin_tables():
    try:
        with _conn() as c:
            c.executescript("""
                CREATE TABLE IF NOT EXISTS client_notes (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    tg_id      INTEGER NOT NULL,
                    text       TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS admin_expenses (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    description TEXT NOT NULL,
                    amount     INTEGER NOT NULL,
                    category   TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS price_log (
                    id         INTEGER PRIMARY KEY AUTOINCREMENT,
                    pid        TEXT,
                    product    TEXT,
                    field      TEXT NOT NULL,
                    old_value  TEXT,
                    new_value  TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS automation_rules (
                    rule       TEXT PRIMARY KEY,
                    enabled    INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS automation_marks (
                    order_id    INTEGER PRIMARY KEY,
                    reminded_at TEXT
                );
            """)
    except Exception as e:
        log.error(f"_ensure_admin_tables: {e}")


def _parse_qty_limit(raw):
    text = str(raw or "").strip().lower()
    if not text:
        return None
    match = re.search(r"\d+", text)
    if match:
        return max(int(match.group()), 0)
    if text in {"нет", "нету", "0", "out", "out of stock", "sold out", "ожидается", "под заказ"}:
        return 0
    return None


def _log_value(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "Вкл" if value else "Выкл"
    return str(value)


def _log_admin_change(pid, product, field, old_value, new_value):
    _ensure_admin_tables()
    old_text = _log_value(old_value)
    new_text = _log_value(new_value)
    if old_text == new_text:
        return
    try:
        with _conn() as c:
            c.execute(
                "INSERT INTO price_log(pid,product,field,old_value,new_value,created_at) VALUES(?,?,?,?,?,?)",
                (pid, product, field, old_text, new_text, _now_str()),
            )
    except Exception as e:
        log.error(f"_log_admin_change: {e}")


def db_stats():
    try:
        with _conn() as c:
            ot = c.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            on = c.execute("SELECT COUNT(*) FROM orders WHERE status='new'").fetchone()[0]
            op = c.execute("SELECT COUNT(*) FROM orders WHERE status='pending_payment'").fetchone()[0]
            od = c.execute("SELECT COUNT(*) FROM orders WHERE status='delivery'").fetchone()[0]
            rv = c.execute("SELECT COALESCE(SUM(total_price),0) FROM orders WHERE status='done'").fetchone()[0]
            ut = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
            pt = c.execute("SELECT COUNT(*) FROM products WHERE available=1").fetchone()[0]
            vp = c.execute("SELECT COUNT(*) FROM vip_payments WHERE status='pending'").fetchone()[0]
            ra = c.execute("SELECT COALESCE(AVG(rating),0), COUNT(*) FROM reviews").fetchone()
            td = datetime.now().strftime("%Y-%m-%d")
            to = c.execute("SELECT COUNT(*), COALESCE(SUM(total_price),0) FROM orders WHERE created_at LIKE ?", (f"{td}%",)).fetchone()
        return {
            "orders_total": ot, "orders_new": on, "orders_pending": op, "orders_delivery": od,
            "revenue": int(rv), "users_total": ut, "products_total": pt,
            "vip_pending": vp, "reviews_avg": round(float(ra[0]), 1),
            "reviews_count": ra[1], "today_orders": to[0], "today_revenue": int(to[1]),
        }
    except Exception as e:
        log.error(f"db_stats: {e}")
        return {}


def db_orders():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT id,tg_id,username,full_name,phone,total_price,status,created_at,"
                "items_json,address "
                "FROM orders ORDER BY id DESC LIMIT 200"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_orders: {e}"); return []


def db_users():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT u.tg_id,u.username,u.first_name,u.last_name,u.phone,u.joined_at,"
                "CASE WHEN v.active=1 THEN 1 ELSE 0 END as is_vip,"
                "CASE WHEN b.tg_id IS NOT NULL THEN 1 ELSE 0 END as is_banned "
                "FROM users u "
                "LEFT JOIN vip_users v ON u.tg_id=v.tg_id AND v.active=1 "
                "LEFT JOIN bans b ON u.tg_id=b.tg_id "
                "ORDER BY u.id DESC"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_users: {e}"); return []


def db_products():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT pid,name,category,price,qty,available FROM products ORDER BY category,name"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_products: {e}"); return []


def db_reviews():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT r.id,r.tg_id,r.order_id,r.rating,r.text,r.created_at,"
                "u.first_name,u.username FROM reviews r "
                "LEFT JOIN users u ON r.tg_id=u.tg_id ORDER BY r.id DESC LIMIT 50"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_reviews: {e}"); return []


def db_referrals():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT r.referrer_id,u.first_name,u.username,"
                "COUNT(*) as total,SUM(r.bonus_given) as bonused "
                "FROM referrals r LEFT JOIN users u ON r.referrer_id=u.tg_id "
                "GROUP BY r.referrer_id ORDER BY total DESC LIMIT 20"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_referrals: {e}"); return []


def db_events():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT event,COUNT(*) as cnt FROM events GROUP BY event ORDER BY cnt DESC LIMIT 20"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_events: {e}"); return []


def db_flash():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT f.id,f.pid,p.name,f.old_price,f.sale_price,"
                "f.discount_pct,f.ends_at,f.active "
                "FROM flash_sales f LEFT JOIN products p ON f.pid=p.pid "
                "ORDER BY f.id DESC LIMIT 20"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_flash: {e}"); return []


def db_vip_payments():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT vp.id,vp.tg_id,u.first_name,u.username,"
                "vp.months,vp.amount,vp.status,vp.created_at "
                "FROM vip_payments vp LEFT JOIN users u ON vp.tg_id=u.tg_id "
                "ORDER BY vp.id DESC LIMIT 30"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_vip_payments: {e}"); return []


def db_vip_active():
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT v.tg_id,u.first_name,u.username,v.expires_at,v.started_at "
                "FROM vip_users v LEFT JOIN users u ON v.tg_id=u.tg_id "
                "WHERE v.active=1 ORDER BY v.expires_at"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_vip_active: {e}"); return []


def db_client_notes():
    _ensure_admin_tables()
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT id,tg_id,text,created_at AS time "
                "FROM client_notes ORDER BY id DESC LIMIT 300"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_client_notes: {e}"); return []


def db_expenses():
    _ensure_admin_tables()
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT id,description AS desc,amount,category AS cat,created_at AS date "
                "FROM admin_expenses ORDER BY id DESC LIMIT 200"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_expenses: {e}"); return []


def db_price_log():
    _ensure_admin_tables()
    try:
        with _conn() as c:
            rows = c.execute(
                "SELECT pid,product,field,old_value,new_value,created_at AS date "
                "FROM price_log ORDER BY id DESC LIMIT 80"
            ).fetchall()
        return [dict(r) for r in rows]
    except Exception as e:
        log.error(f"db_price_log: {e}"); return []


def db_automation_rules():
    _ensure_admin_tables()
    state = {key: False for key in AUTO_RULE_KEYS}
    try:
        with _conn() as c:
            rows = c.execute("SELECT rule,enabled FROM automation_rules").fetchall()
        for row in rows:
            rule = row["rule"]
            if rule in state:
                state[rule] = bool(row["enabled"])
        return state
    except Exception as e:
        log.error(f"db_automation_rules: {e}")
        return state
