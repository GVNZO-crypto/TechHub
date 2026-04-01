# ============================================================
#  TechHub KG — database/db.py
#  Единый слой работы с БД
# ============================================================

import aiosqlite
import json
import logging
import re
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = str(Path(__file__).parent.parent / "techhub.db")
log = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════
#  ИНИЦИАЛИЗАЦИЯ
# ════════════════════════════════════════════════════════════
async def init():
    async with aiosqlite.connect(DB_PATH) as c:
        await c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id         INTEGER PRIMARY KEY,
                tg_id      INTEGER UNIQUE NOT NULL,
                username   TEXT,
                first_name TEXT,
                last_name  TEXT,
                phone      TEXT,
                joined_at  TEXT
            );
            CREATE TABLE IF NOT EXISTS products (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                pid       TEXT UNIQUE NOT NULL,
                name      TEXT NOT NULL,
                category  TEXT NOT NULL,
                price     INTEGER NOT NULL,
                specs     TEXT,
                qty       TEXT DEFAULT '1',
                photo     TEXT,
                available INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS orders (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id       INTEGER NOT NULL,
                username    TEXT,
                full_name   TEXT,
                phone       TEXT,
                items_json  TEXT NOT NULL,
                total_price INTEGER NOT NULL,
                address     TEXT,
                lat         REAL,
                lon         REAL,
                status      TEXT DEFAULT 'new',
                created_at  TEXT,
                discount_id INTEGER,
                payment_submitted_at TEXT,
                discount_amount INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS cart (
                id    INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id INTEGER NOT NULL,
                pid   TEXT NOT NULL,
                qty   INTEGER DEFAULT 1,
                UNIQUE(tg_id, pid)
            );
            CREATE TABLE IF NOT EXISTS price_watches (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                pid        TEXT NOT NULL,
                price_at   INTEGER NOT NULL,
                created_at TEXT,
                UNIQUE(tg_id, pid)
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                order_id   INTEGER NOT NULL UNIQUE,
                rating     INTEGER NOT NULL,
                text       TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS referrals (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referred_id INTEGER NOT NULL UNIQUE,
                bonus_given INTEGER DEFAULT 0,
                created_at  TEXT
            );
            CREATE TABLE IF NOT EXISTS discounts (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                amount     INTEGER NOT NULL,
                reason     TEXT,
                used       INTEGER DEFAULT 0,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS flash_sales (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                pid          TEXT NOT NULL,
                old_price    INTEGER NOT NULL,
                sale_price   INTEGER NOT NULL,
                discount_pct INTEGER NOT NULL,
                ends_at      TEXT NOT NULL,
                active       INTEGER DEFAULT 1,
                channel_msg_id INTEGER
            );
            CREATE TABLE IF NOT EXISTS autopost_queue (
                id      INTEGER PRIMARY KEY AUTOINCREMENT,
                pid     TEXT NOT NULL,
                post_at TEXT,
                posted  INTEGER DEFAULT 0,
                msg_id  INTEGER
            );
            CREATE TABLE IF NOT EXISTS vip_users (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER UNIQUE NOT NULL,
                granted_by TEXT DEFAULT 'manual',
                started_at TEXT,
                expires_at TEXT,
                active     INTEGER DEFAULT 1
            );
            CREATE TABLE IF NOT EXISTS vip_payments (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                months     INTEGER NOT NULL,
                amount     INTEGER NOT NULL,
                status     TEXT DEFAULT 'pending',
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS bot_settings (
                key   TEXT PRIMARY KEY,
                value TEXT
            );
            CREATE TABLE IF NOT EXISTS media_assets (
                key            TEXT PRIMARY KEY,
                file_id        TEXT NOT NULL,
                file_unique_id TEXT,
                source         TEXT DEFAULT 'telegram',
                file_name      TEXT,
                mime_type      TEXT,
                file_bytes     BLOB,
                updated_at     TEXT
            );
            CREATE TABLE IF NOT EXISTS vip_early_posts (
                id        INTEGER PRIMARY KEY AUTOINCREMENT,
                pid       TEXT NOT NULL,
                post_at   TEXT NOT NULL,
                public_at TEXT NOT NULL,
                sent      INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS events (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                tg_id      INTEGER NOT NULL,
                event      TEXT NOT NULL,
                data       TEXT,
                created_at TEXT
            );
            CREATE TABLE IF NOT EXISTS bans (
                tg_id      INTEGER PRIMARY KEY,
                reason     TEXT,
                until      TEXT,
                permanent  INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS violations (
                tg_id      INTEGER PRIMARY KEY,
                count      INTEGER DEFAULT 0
            );
        """)
        await c.commit()
    await _migrate_orders_schema()
    await _migrate_media_assets_schema()
    await _migrate_media_assets()
    await _seed()


# ════════════════════════════════════════════════════════════
#  ПОЛЬЗОВАТЕЛИ
# ════════════════════════════════════════════════════════════
async def user_save(tg_id, username, first_name, last_name, phone=None):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO users (tg_id,username,first_name,last_name,phone,joined_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(tg_id) DO UPDATE SET
                username=excluded.username,
                first_name=excluded.first_name,
                last_name=excluded.last_name,
                phone=COALESCE(excluded.phone, users.phone)
        """, (tg_id, username, first_name, last_name, phone,
              _now()))
        await c.commit()


async def user_get(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM users WHERE tg_id=?", (tg_id,)) as cur:
            return await cur.fetchone()


async def user_set_phone(tg_id, phone):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE users SET phone=? WHERE tg_id=?", (phone, tg_id))
        await c.commit()


async def users_count():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("SELECT COUNT(*) FROM users") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def users_all():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT tg_id,username,first_name,last_name,phone,joined_at "
            "FROM users ORDER BY id DESC") as cur:
            return await cur.fetchall()


async def users_new_today():
    async with aiosqlite.connect(DB_PATH) as c:
        today = datetime.now().strftime("%Y-%m-%d")
        async with c.execute(
            "SELECT COUNT(*) FROM users WHERE joined_at LIKE ?",
            (f"{today}%",)) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


# ════════════════════════════════════════════════════════════
#  ТОВАРЫ + КЭШ
# ════════════════════════════════════════════════════════════
_product_cache: dict = {}


async def product_get(pid: str):
    if pid in _product_cache:
        return _product_cache[pid]
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM products WHERE pid=?", (pid,)) as cur:
            row = await cur.fetchone()
    if row:
        _product_cache[pid] = row
    return row


async def products_all(category=None, available_only=True):
    async with aiosqlite.connect(DB_PATH) as c:
        if category:
            q = "SELECT * FROM products WHERE category=?"
            p = [category]
        else:
            q = "SELECT * FROM products"
            p = []
        if available_only:
            q += (" AND" if "WHERE" in q else " WHERE") + " available=1"
        async with c.execute(q, p) as cur:
            return await cur.fetchall()


async def products_search(query: str):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM products WHERE available=1 AND LOWER(name) LIKE ?",
            (f"%{query.lower()}%",)) as cur:
            return await cur.fetchall()


async def products_count():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*) FROM products WHERE available=1") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def products_low_stock(threshold=1):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM products WHERE available=1") as cur:
            rows = await cur.fetchall()
    return [r for r in rows if _is_low(r[6], threshold)]


async def product_add(pid, name, category, price, specs, qty, photo=None):
    _product_cache.pop(pid, None)
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO products (pid,name,category,price,specs,qty,photo,available)
            VALUES (?,?,?,?,?,?,?,1)
            ON CONFLICT(pid) DO UPDATE SET
                name=excluded.name, category=excluded.category,
                price=excluded.price, specs=excluded.specs,
                qty=excluded.qty, photo=excluded.photo
        """, (pid, name, category, price, specs, qty, photo))
        await c.commit()


async def product_update_price(pid, price):
    _product_cache.pop(pid, None)
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE products SET price=? WHERE pid=?", (price, pid))
        await c.commit()


async def product_update_qty(pid, qty):
    _product_cache.pop(pid, None)
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE products SET qty=? WHERE pid=?", (qty, pid))
        await c.commit()


async def product_toggle(pid, available: bool):
    _product_cache.pop(pid, None)
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE products SET available=? WHERE pid=?",
            (1 if available else 0, pid))
        await c.commit()


async def products_by_budget(budget: int):
    rows = await products_all()
    needed = ["motherboards","processors","ram","storage","psu","cases"]
    selected, spent = {}, 0
    for cat in needed:
        rem = budget - spent
        cands = [p for p in rows if p[3] == cat and p[4] <= rem]
        if cands:
            best = max(cands, key=lambda x: x[4])
            selected[cat] = best
            spent += best[4]
    rem = budget - spent
    gpus = [p for p in rows if p[3] == "videocards" and p[4] <= rem]
    if gpus:
        best = max(gpus, key=lambda x: x[4])
        selected["videocards"] = best
        spent += best[4]
    return selected, spent


# ════════════════════════════════════════════════════════════
#  КОРЗИНА
# ════════════════════════════════════════════════════════════
async def cart_add(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO cart (tg_id,pid,qty) VALUES (?,?,1)
            ON CONFLICT(tg_id,pid) DO UPDATE SET qty=qty+1
        """, (tg_id, pid))
        await c.commit()


async def cart_dec(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT qty FROM cart WHERE tg_id=? AND pid=?",
            (tg_id, pid)) as cur:
            row = await cur.fetchone()
        if row and row[0] > 1:
            await c.execute(
                "UPDATE cart SET qty=qty-1 WHERE tg_id=? AND pid=?",
                (tg_id, pid))
        else:
            await c.execute(
                "DELETE FROM cart WHERE tg_id=? AND pid=?",
                (tg_id, pid))
        await c.commit()


async def cart_remove(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "DELETE FROM cart WHERE tg_id=? AND pid=?", (tg_id, pid))
        await c.commit()


async def cart_clear(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("DELETE FROM cart WHERE tg_id=?", (tg_id,))
        await c.commit()


async def cart_get(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT pid,qty FROM cart WHERE tg_id=?", (tg_id,)) as cur:
            items = await cur.fetchall()
    result = []
    for pid, qty in items:
        p = await product_get(pid)
        if p:
            result.append((pid, qty, p))
    return result


async def cart_count(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*) FROM cart WHERE tg_id=?", (tg_id,)) as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def cart_item_qty(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT qty FROM cart WHERE tg_id=? AND pid=?",
            (tg_id, pid)) as cur:
            row = await cur.fetchone()
    return int(row[0]) if row else 0


async def cart_has_item(tg_id):
    """True если корзина не пустая"""
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*) FROM cart WHERE tg_id=?", (tg_id,)) as cur:
            row = await cur.fetchone()
            return (row[0] > 0) if row else False


# ════════════════════════════════════════════════════════════
#  ЗАКАЗЫ
# ════════════════════════════════════════════════════════════
async def order_create(tg_id, username, full_name, phone,
                       items_json, total_price,
                       address=None, lat=None, lon=None,
                       status="new", discount_id=None,
                       discount_amount=0):
    async with aiosqlite.connect(DB_PATH) as c:
        cur = await c.execute("""
            INSERT INTO orders
            (tg_id,username,full_name,phone,items_json,total_price,
             address,lat,lon,status,created_at,discount_id,payment_submitted_at,
             discount_amount)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        """, (tg_id, username, full_name, phone,
              items_json, total_price,
              address, lat, lon, status, _now(), discount_id, None,
              max(int(discount_amount or 0), 0)))
        await c.commit()
        return cur.lastrowid


async def order_get(order_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM orders WHERE id=?", (order_id,)) as cur:
            return await cur.fetchone()


async def orders_get(status=None, limit=20):
    async with aiosqlite.connect(DB_PATH) as c:
        if status:
            q = "SELECT * FROM orders WHERE status=? ORDER BY id DESC LIMIT ?"
            p = (status, limit)
        else:
            q = "SELECT * FROM orders ORDER BY id DESC LIMIT ?"
            p = (limit,)
        async with c.execute(q, p) as cur:
            return await cur.fetchall()


async def orders_by_user(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM orders WHERE tg_id=? ORDER BY id DESC LIMIT 10",
            (tg_id,)) as cur:
            return await cur.fetchall()


async def orders_count():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("SELECT COUNT(*) FROM orders") as cur:
            row = await cur.fetchone()
            return row[0] if row else 0


async def orders_today():
    today = datetime.now().strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*), COALESCE(SUM(total_price),0) "
            "FROM orders "
            "WHERE created_at LIKE ? AND status IN ('new','delivery','done')",
            (f"{today}%",)) as cur:
            row = await cur.fetchone()
            return row or (0, 0)


async def order_set_status(order_id, status):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE orders SET status=? WHERE id=?", (status, order_id))
        await c.commit()


async def order_submit_payment(order_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT status FROM orders WHERE id=?", (order_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            return "missing"
        if row[0] != "pending_payment":
            return row[0]
        await c.execute(
            "UPDATE orders SET status='new', payment_submitted_at=? WHERE id=?",
            (_now(), order_id))
        await c.commit()
    return "submitted"


async def order_confirm(order_id, final_status="done"):
    final_status = final_status if final_status in {"delivery", "done"} else "done"
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT tg_id,items_json,discount_id,COALESCE(discount_amount,0),status "
            "FROM orders WHERE id=?",
            (order_id,)) as cur:
            row = await cur.fetchone()
        if not row:
            return {"ok": False, "reason": "missing"}
        if row[4] == "done":
            return {"ok": False, "reason": "already_done"}
        if row[4] == "delivery":
            return {"ok": False, "reason": "already_delivery"}
        if row[4] == "cancelled":
            return {"ok": False, "reason": "cancelled"}
        if row[4] != "new":
            return {"ok": False, "reason": row[4]}

        items = _load_order_items(row[1])
        if not items:
            return {"ok": False, "reason": "bad_items"}

        stock_updates = []
        issues = []
        for item in items:
            pid = item.get("pid")
            qty = int(item.get("qty", 0) or 0)
            async with c.execute(
                "SELECT * FROM products WHERE pid=?",
                (pid,)) as cur:
                product = await cur.fetchone()
            issue = product_stock_issue(product, qty)
            if issue:
                issues.append(issue)
                continue
            limit = product_stock_limit(product)
            if limit is not None:
                stock_updates.append((limit - qty, pid))

        if issues:
            return {"ok": False, "reason": "stock", "issues": issues}

        await c.execute(
            "UPDATE orders SET status=? WHERE id=?", (final_status, order_id))
        if row[3] > 0:
            await _discount_consume(c, row[0], row[3])
        elif row[2]:
            await c.execute(
                "UPDATE discounts SET used=1 WHERE id=? AND used=0",
                (row[2],))
        for new_qty, pid in stock_updates:
            _product_cache.pop(pid, None)
            await c.execute(
                "UPDATE products SET qty=? WHERE pid=?",
                (str(new_qty), pid))
        await c.commit()
    return {"ok": True, "discount_applied": row[3], "updated_items": len(stock_updates)}


async def order_start_delivery(order_id):
    result = await order_confirm(order_id, final_status="delivery")
    if isinstance(result, dict) and result.get("reason") == "already_delivery":
        return {"ok": False, "reason": "already_delivery"}
    return result


async def order_complete(order_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT status FROM orders WHERE id=?",
            (order_id,)) as cur:
            row = await cur.fetchone()

        if not row:
            return {"ok": False, "reason": "missing"}

        status = row[0]
        if status == "done":
            return {"ok": False, "reason": "already_done"}
        if status == "cancelled":
            return {"ok": False, "reason": "cancelled"}
        if status == "pending_payment":
            return {"ok": False, "reason": "pending_payment"}
        if status == "new":
            return await order_confirm(order_id, final_status="done")
        if status == "delivery":
            await c.execute(
                "UPDATE orders SET status='done' WHERE id=?",
                (order_id,))
            await c.commit()
            return {"ok": True, "completed_from": "delivery"}

    return {"ok": False, "reason": status}


async def orders_confirmed_count(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*) FROM orders WHERE tg_id=? AND status='done'",
            (tg_id,)) as cur:
            return (await cur.fetchone())[0]


# ════════════════════════════════════════════════════════════
#  ПОДПИСКИ НА ЦЕНУ
# ════════════════════════════════════════════════════════════
async def watch_add(tg_id, pid, price):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO price_watches (tg_id,pid,price_at,created_at)
            VALUES (?,?,?,?)
            ON CONFLICT(tg_id,pid) DO UPDATE SET price_at=excluded.price_at
        """, (tg_id, pid, price, _now()))
        await c.commit()


async def watch_remove(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "DELETE FROM price_watches WHERE tg_id=? AND pid=?",
            (tg_id, pid))
        await c.commit()


async def watch_exists(tg_id, pid):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT id FROM price_watches WHERE tg_id=? AND pid=?",
            (tg_id, pid)) as cur:
            return await cur.fetchone() is not None


async def watch_get_notifiable(pid):
    p = await product_get(pid)
    if not p:
        return []
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT tg_id,price_at FROM price_watches "
            "WHERE pid=? AND price_at > ?",
            (pid, p[4])) as cur:
            return await cur.fetchall()


# ════════════════════════════════════════════════════════════
#  ОТЗЫВЫ
# ════════════════════════════════════════════════════════════
async def review_add(tg_id, order_id, rating, text=""):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT OR IGNORE INTO reviews
            (tg_id,order_id,rating,text,created_at)
            VALUES (?,?,?,?,?)
        """, (tg_id, order_id, rating, text, _now()))
        await c.commit()


async def review_exists(order_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT id FROM reviews WHERE order_id=?", (order_id,)) as cur:
            return await cur.fetchone() is not None


async def reviews_all(limit=20):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT r.id,r.tg_id,r.order_id,r.rating,r.text,r.created_at,
                   u.first_name,u.username
            FROM reviews r
            LEFT JOIN users u ON r.tg_id=u.tg_id
            ORDER BY r.id DESC LIMIT ?
        """, (limit,)) as cur:
            return await cur.fetchall()


async def reviews_avg():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT AVG(rating), COUNT(*) FROM reviews") as cur:
            return await cur.fetchone()


# ════════════════════════════════════════════════════════════
#  РЕФЕРАЛЫ + СКИДКИ
# ════════════════════════════════════════════════════════════
async def referral_add(referrer_id, referred_id):
    try:
        async with aiosqlite.connect(DB_PATH) as c:
            cur = await c.execute("""
                INSERT OR IGNORE INTO referrals
                (referrer_id,referred_id,created_at)
                VALUES (?,?,?)
            """, (referrer_id, referred_id, _now()))
            await c.commit()
        return bool(cur.rowcount)
    except Exception:
        return False


async def referral_give_bonus(referrer_id, referred_id, amount,
                              reason="Реферальный бонус"):
    async with aiosqlite.connect(DB_PATH) as c:
        cur = await c.execute(
            "UPDATE referrals SET bonus_given=1 "
            "WHERE referrer_id=? AND referred_id=? AND bonus_given=0",
            (referrer_id, referred_id))
        if not cur.rowcount:
            await c.rollback()
            return False
        await c.execute("""
            INSERT INTO discounts (tg_id,amount,reason,used,created_at)
            VALUES (?,?,?,0,?)
        """, (referrer_id, amount, reason, _now()))
        await c.commit()
    return True


async def referral_stats(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT COUNT(*) FROM referrals WHERE referrer_id=?",
            (tg_id,)) as cur:
            row = await cur.fetchone()
            total = row[0] if row else 0
        async with c.execute(
            "SELECT COUNT(*) FROM referrals "
            "WHERE referrer_id=? AND bonus_given=1",
            (tg_id,)) as cur:
            row = await cur.fetchone()
            bonused = row[0] if row else 0
    return total, bonused


async def referral_top():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT r.referrer_id,u.first_name,u.username,
                   COUNT(*) as cnt, SUM(r.bonus_given) as bonused
            FROM referrals r
            LEFT JOIN users u ON r.referrer_id=u.tg_id
            GROUP BY r.referrer_id ORDER BY cnt DESC LIMIT 20
        """) as cur:
            return await cur.fetchall()


async def discount_get(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT id,amount,reason FROM discounts
            WHERE tg_id=? AND used=0 ORDER BY id DESC LIMIT 1
        """, (tg_id,)) as cur:
            return await cur.fetchone()


async def discount_balance(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT COALESCE(SUM(amount),0)
            FROM discounts
            WHERE tg_id=? AND used=0
        """, (tg_id,)) as cur:
            row = await cur.fetchone()
    return int(row[0]) if row and row[0] is not None else 0


async def discount_use(discount_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE discounts SET used=1 WHERE id=?", (discount_id,))
        await c.commit()


async def discount_add(tg_id, amount, reason="Скидка"):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO discounts (tg_id,amount,reason,used,created_at)
            VALUES (?,?,?,0,?)
        """, (tg_id, amount, reason, _now()))
        await c.commit()


# ════════════════════════════════════════════════════════════
#  ФЛЭШ-РАСПРОДАЖИ
# ════════════════════════════════════════════════════════════
async def flash_create(pid, sale_price, discount_pct, hours):
    p = await product_get(pid)
    if not p:
        return None
    old_price = p[4]
    ends_at = (datetime.now() + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
    async with aiosqlite.connect(DB_PATH) as c:
        cur = await c.execute("""
            INSERT INTO flash_sales
            (pid,old_price,sale_price,discount_pct,ends_at,active)
            VALUES (?,?,?,?,?,1)
        """, (pid, old_price, sale_price, discount_pct, ends_at))
        flash_id = cur.lastrowid
        await c.commit()
    await product_update_price(pid, sale_price)
    return flash_id, old_price, ends_at


async def flash_active():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM flash_sales WHERE active=1 ORDER BY id DESC") as cur:
            return await cur.fetchall()


async def flash_expired():
    now = _now()
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM flash_sales WHERE active=1 AND ends_at<=?",
            (now,)) as cur:
            return await cur.fetchall()


async def flash_end(flash_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT pid,old_price FROM flash_sales WHERE id=?",
            (flash_id,)) as cur:
            row = await cur.fetchone()
        if row:
            await c.execute(
                "UPDATE flash_sales SET active=0 WHERE id=?", (flash_id,))
            await c.commit()
    return row


async def flash_set_msg(flash_id, msg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE flash_sales SET channel_msg_id=? WHERE id=?",
            (msg_id, flash_id))
        await c.commit()


# ════════════════════════════════════════════════════════════
#  АВТОПОСТИНГ
# ════════════════════════════════════════════════════════════
async def autopost_add(pid, post_at=None):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO autopost_queue (pid,post_at,posted)
            VALUES (?,?,0)
        """, (pid, post_at))
        await c.commit()


async def autopost_pending():
    now = _now()
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT * FROM autopost_queue
            WHERE posted=0 AND (post_at IS NULL OR post_at<=?)
            ORDER BY id LIMIT 1
        """, (now,)) as cur:
            return await cur.fetchall()


async def autopost_done(post_id, msg_id=None):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE autopost_queue SET posted=1,msg_id=? WHERE id=?",
            (msg_id, post_id))
        await c.commit()


# ════════════════════════════════════════════════════════════
#  VIP
# ════════════════════════════════════════════════════════════
async def vip_get(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM vip_users WHERE tg_id=?", (tg_id,)) as cur:
            row = await cur.fetchone()
    if not row:
        return None
    return {
        "id": row[0], "tg_id": row[1], "granted_by": row[2],
        "started_at": row[3], "expires_at": row[4], "active": row[5]
    }


async def vip_is_active(tg_id):
    v = await vip_get(tg_id)
    if not v or not v["active"]:
        return False
    try:
        return datetime.now() < datetime.strptime(v["expires_at"], "%Y-%m-%d %H:%M")
    except Exception:
        return False


async def vip_grant(tg_id, months, granted_by="manual"):
    now = datetime.now()
    existing = await vip_get(tg_id)
    if existing and existing["active"]:
        try:
            cur_exp = datetime.strptime(existing["expires_at"], "%Y-%m-%d %H:%M")
            new_exp = cur_exp + timedelta(days=30 * months)
        except Exception:
            new_exp = now + timedelta(days=30 * months)
    else:
        new_exp = now + timedelta(days=30 * months)
    if months >= 9999:
        new_exp = datetime(2099, 12, 31)
    exp_str = new_exp.strftime("%Y-%m-%d %H:%M")
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO vip_users (tg_id,granted_by,started_at,expires_at,active)
            VALUES (?,?,?,?,1)
            ON CONFLICT(tg_id) DO UPDATE SET
                granted_by=excluded.granted_by,
                expires_at=?,
                active=1
        """, (tg_id, granted_by, now.strftime("%Y-%m-%d %H:%M"),
              exp_str, exp_str))
        await c.commit()
    return new_exp


async def vip_revoke(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE vip_users SET active=0 WHERE tg_id=?", (tg_id,))
        await c.commit()


async def media_asset_set(key, file_id, file_unique_id=None, source="telegram",
                          file_name=None, mime_type=None, file_bytes=None):
    if file_id is None and file_bytes is None:
        return
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO media_assets
            (key,file_id,file_unique_id,source,file_name,mime_type,file_bytes,updated_at)
            VALUES (?,?,?,?,?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
                file_id=excluded.file_id,
                file_unique_id=excluded.file_unique_id,
                source=excluded.source,
                file_name=excluded.file_name,
                mime_type=excluded.mime_type,
                file_bytes=excluded.file_bytes,
                updated_at=excluded.updated_at
        """, (key, file_id or "", file_unique_id, source,
              file_name, mime_type, file_bytes, _now()))
        await c.commit()


async def media_asset_get(key):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT key,file_id,file_unique_id,source,file_name,mime_type,file_bytes,updated_at "
            "FROM media_assets WHERE key=?",
            (key,)) as cur:
            row = await cur.fetchone()
    if not row:
        return None
    return {
        "key": row[0],
        "file_id": row[1],
        "file_unique_id": row[2],
        "source": row[3],
        "file_name": row[4],
        "mime_type": row[5],
        "file_bytes": row[6],
        "updated_at": row[7],
    }


async def media_asset_mark_broken(key, source="invalid_remote_id"):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            UPDATE media_assets
            SET file_id='',
                source=?,
                updated_at=?
            WHERE key=? AND (file_bytes IS NULL OR length(file_bytes)=0)
        """, (source, _now(), key))
        await c.commit()


async def vip_qr_set(file_id, file_unique_id=None, source="telegram",
                     file_name=None, mime_type=None, file_bytes=None):
    await media_asset_set(
        "vip_qr",
        file_id,
        file_unique_id=file_unique_id,
        source=source,
        file_name=file_name,
        mime_type=mime_type,
        file_bytes=file_bytes,
    )
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "INSERT INTO bot_settings (key,value) VALUES ('vip_qr_code',?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (file_id or "",))
        await c.commit()


async def vip_qr_mark_broken():
    await media_asset_mark_broken("vip_qr")
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "INSERT INTO bot_settings (key,value) VALUES ('vip_qr_code','') "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value"
        )
        await c.commit()


async def vip_qr_seed_from_env(file_id, overwrite=False):
    if not _looks_like_telegram_file_id(file_id):
        return False

    current = await media_asset_get("vip_qr")
    if current and not overwrite:
        if current["file_bytes"]:
            return False
        if current["file_id"] and current["source"] == "telegram":
            return False

    await vip_qr_set(file_id, source="env_seed")
    return True


async def vip_qr_get_meta():
    media = await media_asset_get("vip_qr")
    if media and (media["file_bytes"] or media["file_id"]):
        return media

    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT value FROM bot_settings WHERE key='vip_qr_code'"
        ) as cur:
            row = await cur.fetchone()

    if row and _looks_like_telegram_file_id(row[0]):
        await vip_qr_set(row[0], source="legacy_bot_settings")
        return await media_asset_get("vip_qr")
    return None


async def vip_qr_get():
    meta = await vip_qr_get_meta()
    return meta["file_id"] if meta else None


async def vip_active_list():
    now = _now()
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM vip_users WHERE active=1 AND expires_at>?",
            (now,)) as cur:
            return await cur.fetchall()


async def vip_expiring(days=3):
    now = datetime.now()
    soon = (now + timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
    now_str = now.strftime("%Y-%m-%d %H:%M")
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM vip_users "
            "WHERE active=1 AND expires_at<=? AND expires_at>=?",
            (soon, now_str)) as cur:
            return await cur.fetchall()


async def vip_payment_create(tg_id, months, amount):
    async with aiosqlite.connect(DB_PATH) as c:
        cur = await c.execute("""
            INSERT INTO vip_payments (tg_id,months,amount,status,created_at)
            VALUES (?,?,?,'pending',?)
        """, (tg_id, months, amount, _now()))
        await c.commit()
        return cur.lastrowid


async def vip_payment_confirm(payment_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT tg_id,months FROM vip_payments WHERE id=?",
            (payment_id,)) as cur:
            row = await cur.fetchone()
        if row:
            await c.execute(
                "UPDATE vip_payments SET status='confirmed' WHERE id=?",
                (payment_id,))
            await c.commit()
    return row


async def vip_early_add(pid, hours=24):
    now = datetime.now()
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO vip_early_posts (pid,post_at,public_at,sent)
            VALUES (?,?,?,0)
        """, (pid, _now(),
              (now + timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")))
        await c.commit()


async def vip_early_pending():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM vip_early_posts WHERE sent=0 AND post_at<=?",
            (_now(),)) as cur:
            return await cur.fetchall()


async def vip_early_sent(post_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute(
            "UPDATE vip_early_posts SET sent=1 WHERE id=?", (post_id,))
        await c.commit()


async def vip_apply_discount(tg_id, total, pct):
    if await vip_is_active(tg_id):
        disc = int(total * pct / 100)
        return total - disc, disc
    return total, 0


# ════════════════════════════════════════════════════════════
#  БАН-СИСТЕМА
# ════════════════════════════════════════════════════════════
async def ban_get(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT * FROM bans WHERE tg_id=?", (tg_id,)) as cur:
            return await cur.fetchone()


async def ban_is_active(tg_id):
    row = await ban_get(tg_id)
    if not row:
        return False
    if row[3]:  # permanent
        return True
    try:
        return datetime.now() < datetime.strptime(row[2], "%Y-%m-%d %H:%M")
    except Exception:
        return False


async def ban_set(tg_id, days=0, reason="нарушение"):
    if days == 0:
        until = "2099-12-31 00:00"
        perm = 1
    else:
        until = (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        perm = 0
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO bans (tg_id,reason,until,permanent)
            VALUES (?,?,?,?)
            ON CONFLICT(tg_id) DO UPDATE SET
                reason=excluded.reason,
                until=excluded.until,
                permanent=excluded.permanent
        """, (tg_id, reason, until, perm))
        await c.commit()


async def ban_remove(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("DELETE FROM bans WHERE tg_id=?", (tg_id,))
        await c.commit()


async def violation_add(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO violations (tg_id,count) VALUES (?,1)
            ON CONFLICT(tg_id) DO UPDATE SET count=count+1
        """, (tg_id,))
        await c.commit()
    return await violation_count(tg_id)


async def violation_count(tg_id):
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT count FROM violations WHERE tg_id=?", (tg_id,)) as cur:
            row = await cur.fetchone()
    return row[0] if row else 0


async def violations_all():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT tg_id,count FROM violations ORDER BY count DESC") as cur:
            return await cur.fetchall()


# ════════════════════════════════════════════════════════════
#  АНАЛИТИКА
# ════════════════════════════════════════════════════════════
async def event_log(tg_id, event, data=None):
    async with aiosqlite.connect(DB_PATH) as c:
        await c.execute("""
            INSERT INTO events (tg_id,event,data,created_at)
            VALUES (?,?,?,?)
        """, (tg_id, event, json.dumps(data) if data else None, _now()))
        await c.commit()


async def events_stats(days=7):
    since = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("""
            SELECT event, COUNT(*) as cnt
            FROM events
            WHERE created_at >= ?
            GROUP BY event ORDER BY cnt DESC
        """, (since,)) as cur:
            return await cur.fetchall()


# ════════════════════════════════════════════════════════════
#  SEED + HELPERS
# ════════════════════════════════════════════════════════════
def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _parse_qty_value(qty_value):
    raw = str(qty_value or "").strip()
    if not raw:
        return None
    match = re.search(r"\d+", raw)
    if match:
        return max(int(match.group()), 0)
    if raw.lower() in {
        "нет", "нету", "0", "out", "out of stock",
        "sold out", "ожидается", "под заказ",
    }:
        return 0
    return None


def product_stock_limit(row):
    if not row:
        return 0
    return _parse_qty_value(row[6])


def product_is_orderable(row):
    if not row or not row[8]:
        return False
    limit = product_stock_limit(row)
    return limit is None or limit > 0


def product_stock_issue(row, qty):
    qty = max(int(qty or 0), 0)
    if qty <= 0:
        return "Количество заказа должно быть больше нуля"
    if not row:
        return "Товар больше не найден в каталоге"
    if not row[8]:
        return f"{row[2]}: позиция временно скрыта из каталога"

    limit = product_stock_limit(row)
    if limit is None:
        return None
    if limit <= 0:
        return f"{row[2]}: товара сейчас нет в наличии"
    if qty > limit:
        return f"{row[2]}: доступно только {limit} шт."
    return None


def _load_order_items(items_json):
    try:
        items = json.loads(items_json or "[]")
    except Exception:
        return []
    return items if isinstance(items, list) else []


def _is_low(qty_str, threshold):
    parsed = _parse_qty_value(qty_str)
    return parsed is not None and parsed <= threshold


async def _seed():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("SELECT COUNT(*) FROM products") as cur:
            row = await cur.fetchone()
            count = row[0] if row else 0
    if count == 0:
        from database.seed import PRODUCTS
        for pid, p in PRODUCTS.items():
            await product_add(
                pid, p["name"], p["category"], p["price"],
                p["specs"], p["qty"], p.get("photo"))


async def _migrate_media_assets():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute(
            "SELECT file_id,file_bytes FROM media_assets WHERE key='vip_qr'"
        ) as cur:
            media_row = await cur.fetchone()

        if media_row and (media_row[0] or media_row[1]):
            return

        async with c.execute(
            "SELECT value FROM bot_settings WHERE key='vip_qr_code'"
        ) as cur:
            legacy_row = await cur.fetchone()

        if not legacy_row or not _looks_like_telegram_file_id(legacy_row[0]):
            return

        await c.execute("""
            INSERT INTO media_assets
            (key,file_id,file_unique_id,source,file_name,mime_type,file_bytes,updated_at)
            VALUES ('vip_qr', ?, NULL, 'legacy_bot_settings', NULL, NULL, NULL, ?)
            ON CONFLICT(key) DO UPDATE SET
                file_id=excluded.file_id,
                source=excluded.source,
                updated_at=excluded.updated_at
        """, (legacy_row[0], _now()))
        await c.commit()


async def _migrate_orders_schema():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("PRAGMA table_info(orders)") as cur:
            columns = {row[1] for row in await cur.fetchall()}

        if "discount_id" not in columns:
            await c.execute("ALTER TABLE orders ADD COLUMN discount_id INTEGER")
        if "payment_submitted_at" not in columns:
            await c.execute(
                "ALTER TABLE orders ADD COLUMN payment_submitted_at TEXT")
        if "discount_amount" not in columns:
            await c.execute(
                "ALTER TABLE orders ADD COLUMN discount_amount INTEGER DEFAULT 0")
        await c.commit()


async def _migrate_media_assets_schema():
    async with aiosqlite.connect(DB_PATH) as c:
        async with c.execute("PRAGMA table_info(media_assets)") as cur:
            columns = {row[1] for row in await cur.fetchall()}

        if "file_name" not in columns:
            await c.execute("ALTER TABLE media_assets ADD COLUMN file_name TEXT")
        if "mime_type" not in columns:
            await c.execute("ALTER TABLE media_assets ADD COLUMN mime_type TEXT")
        if "file_bytes" not in columns:
            await c.execute("ALTER TABLE media_assets ADD COLUMN file_bytes BLOB")
        await c.commit()


def _looks_like_telegram_file_id(value):
    if not value or not isinstance(value, str):
        return False
    if len(value.strip()) < 20 or any(ch.isspace() for ch in value):
        return False
    return all(ord(ch) < 128 for ch in value)


async def _discount_consume(c, tg_id, amount):
    remaining = max(int(amount or 0), 0)
    if remaining <= 0:
        return 0

    async with c.execute(
        "SELECT id,amount FROM discounts "
        "WHERE tg_id=? AND used=0 ORDER BY id",
        (tg_id,)) as cur:
        rows = await cur.fetchall()

    consumed = 0
    for discount_id, current_amount in rows:
        current_amount = max(int(current_amount or 0), 0)
        if current_amount <= 0:
            await c.execute(
                "UPDATE discounts SET amount=0, used=1 WHERE id=?",
                (discount_id,))
            continue

        take = min(current_amount, remaining)
        new_amount = current_amount - take
        await c.execute(
            "UPDATE discounts SET amount=?, used=? WHERE id=?",
            (new_amount, 1 if new_amount == 0 else 0, discount_id))
        remaining -= take
        consumed += take
        if remaining <= 0:
            break
    return consumed
