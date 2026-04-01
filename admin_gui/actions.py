import asyncio
import time
import logging
import requests as _req
from datetime import datetime, timedelta

from config import BOT_TOKEN
from database import db
from .db_queries import (
    _conn, _now_str, _ensure_admin_tables, _parse_qty_limit,
    _log_admin_change, AUTO_RULE_KEYS,
)

log = logging.getLogger(__name__)


# ── Telegram API helpers ──────────────────────────────────────

def _tg_send_message(tg_id, text, reply_markup=None):
    try:
        payload = {"chat_id": tg_id, "text": text, "parse_mode": "HTML"}
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        r = _req.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json=payload,
            timeout=5,
        )
        return bool(r.ok and r.json().get("ok", True))
    except Exception as e:
        log.warning(f"tg_send: {e}")
        return False


def _tg_send(tg_id, text):
    return _tg_send_message(tg_id, text)


def _tg_send_review_prompt(tg_id, order_id):
    try:
        already_exists = asyncio.run(db.review_exists(order_id))
        if already_exists:
            return True
        keyboard = {
            "inline_keyboard": [[
                {"text": "⭐", "callback_data": f"rev_stars:{order_id}:1"},
                {"text": "⭐⭐", "callback_data": f"rev_stars:{order_id}:2"},
                {"text": "⭐⭐⭐", "callback_data": f"rev_stars:{order_id}:3"},
                {"text": "⭐⭐⭐⭐", "callback_data": f"rev_stars:{order_id}:4"},
                {"text": "⭐⭐⭐⭐⭐", "callback_data": f"rev_stars:{order_id}:5"},
            ]]
        }
        return _tg_send_message(
            tg_id,
            "🙏 Как тебе заказ из TechHub?\n\nОставь короткий отзыв, это займёт меньше минуты:",
            reply_markup=keyboard,
        )
    except Exception as e:
        log.warning(f"_tg_send_review_prompt: {e}")
        return False


def act_send_message(tg_id, text):
    try:
        r = _req.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={"chat_id": tg_id, "text": text},
            timeout=5,
        )
        return bool(r.ok and r.json().get("ok", True))
    except Exception as e:
        log.error(f"act_send_message: {e}")
        return False


# ── Действия ─────────────────────────────────────────────────

def act_order_status(order_id, status):
    try:
        if status == "delivery":
            result = asyncio.run(db.order_start_delivery(order_id))
            if not isinstance(result, dict):
                log.warning(f"act_order_status: order #{order_id} delivery blocked: unexpected result")
                return {"ok": False, "error": "Не удалось передать заказ в доставку", "reason": "unknown"}
            if not result.get("ok"):
                reason = result.get("reason", "unknown")
                issues = [str(item).strip() for item in result.get("issues", []) if str(item).strip()]
                reason_map = {
                    "missing": "Заказ не найден",
                    "already_done": "Заказ уже завершён",
                    "already_delivery": "Заказ уже находится в доставке",
                    "cancelled": "Заказ уже отменён",
                    "bad_items": "В заказе пустой или повреждённый состав товаров",
                    "pending_payment": "Заказ ещё ожидает подтверждения оплаты клиентом",
                    "stock": "Не хватает остатка для передачи заказа в доставку",
                }
                detail = ", ".join(issues) if issues else reason_map.get(reason, reason)
                return {"ok": False, "error": detail, "reason": reason, "issues": issues}
            with _conn() as c:
                row = c.execute("SELECT tg_id FROM orders WHERE id=?", (order_id,)).fetchone()
        elif status == "done":
            result = asyncio.run(db.order_complete(order_id))
            if not isinstance(result, dict):
                log.warning(f"act_order_status: order #{order_id} confirm blocked: unexpected result")
                return {"ok": False, "error": "Не удалось подтвердить заказ", "reason": "unknown"}
            if not result.get("ok"):
                reason = result.get("reason", "unknown")
                issues = [str(item).strip() for item in result.get("issues", []) if str(item).strip()]
                reason_map = {
                    "missing": "Заказ не найден",
                    "already_done": "Заказ уже завершён",
                    "cancelled": "Заказ уже отменён",
                    "bad_items": "В заказе пустой или повреждённый состав товаров",
                    "pending_payment": "Заказ ещё ожидает подтверждения оплаты клиентом",
                    "stock": "Не хватает остатка для завершения заказа",
                }
                detail = ", ".join(issues) if issues else reason_map.get(reason, reason)
                return {"ok": False, "error": detail, "reason": reason, "issues": issues}
            with _conn() as c:
                row = c.execute("SELECT tg_id FROM orders WHERE id=?", (order_id,)).fetchone()
        else:
            with _conn() as c:
                current = c.execute("SELECT status,tg_id FROM orders WHERE id=?", (order_id,)).fetchone()
                if not current:
                    return {"ok": False, "error": "Заказ не найден", "reason": "missing"}
                if current["status"] == "done" and status == "cancelled":
                    return {"ok": False, "error": "Нельзя отменить уже завершённый заказ", "reason": "already_done"}
                if current["status"] == "delivery" and status == "cancelled":
                    return {"ok": False, "error": "Нельзя отменить заказ после передачи в доставку без ручного возврата остатков", "reason": "delivery_locked"}
                c.execute("UPDATE orders SET status=? WHERE id=?", (status, order_id))
                row = current
        msgs = {
            "delivery": f"🚚 Заказ #{order_id} передан в доставку.",
            "done": f"✅ Ваш заказ #{order_id} завершён! Спасибо.",
            "cancelled": f"❌ Заказ #{order_id} отменён.",
            "new": f"🔄 Заказ #{order_id} принят в обработку.",
            "pending_payment": f"💳 Ожидаем оплату по заказу #{order_id}.",
        }
        if row:
            _tg_send(row["tg_id"], msgs.get(status, f"Статус заказа #{order_id}: {status}"))
            if status == "done":
                _tg_send_review_prompt(row["tg_id"], order_id)
        return {"ok": True}
    except Exception as e:
        log.error(f"act_order_status: {e}")
        return {"ok": False, "error": str(e)}


def act_ban(tg_id, reason, days):
    try:
        until = "2099-12-31 00:00" if days == 0 else (datetime.now() + timedelta(days=days)).strftime("%Y-%m-%d %H:%M")
        perm = 1 if days == 0 else 0
        with _conn() as c:
            c.execute(
                "INSERT INTO bans(tg_id,reason,until,permanent) VALUES(?,?,?,?) "
                "ON CONFLICT(tg_id) DO UPDATE SET reason=excluded.reason,until=excluded.until,permanent=excluded.permanent",
                (tg_id, reason, until, perm)
            )
        _tg_send(tg_id, f"🚫 Вы заблокированы. Причина: {reason}")
        return True
    except Exception as e:
        log.error(f"act_ban: {e}"); return False


def act_unban(tg_id):
    try:
        with _conn() as c:
            c.execute("DELETE FROM bans WHERE tg_id=?", (tg_id,))
        _tg_send(tg_id, "✅ Вы разблокированы.")
        return True
    except Exception as e:
        log.error(f"act_unban: {e}"); return False


def act_grant_vip(tg_id, months):
    try:
        now = datetime.now()
        expires = (now + timedelta(days=30 * months)).strftime("%Y-%m-%d %H:%M")
        with _conn() as c:
            c.execute(
                "INSERT INTO vip_users(tg_id,granted_by,started_at,expires_at,active) VALUES(?,?,?,?,1) "
                "ON CONFLICT(tg_id) DO UPDATE SET expires_at=excluded.expires_at,active=1,granted_by='admin'",
                (tg_id, "admin", now.strftime("%Y-%m-%d %H:%M"), expires)
            )
        _tg_send(tg_id, f"💎 Вам выдан VIP на {months} мес.! До: {expires[:10]}")
        return True
    except Exception as e:
        log.error(f"act_grant_vip: {e}"); return False


def act_revoke_vip(tg_id):
    try:
        with _conn() as c:
            c.execute("UPDATE vip_users SET active=0 WHERE tg_id=?", (tg_id,))
        _tg_send(tg_id, "ℹ️ Ваш VIP доступ был остановлен администратором.")
        return True
    except Exception as e:
        log.error(f"act_revoke_vip: {e}"); return False


def act_confirm_vip_payment(payment_id):
    try:
        with _conn() as c:
            row = c.execute("SELECT tg_id,months FROM vip_payments WHERE id=?", (payment_id,)).fetchone()
            if not row:
                return False
            c.execute("UPDATE vip_payments SET status='confirmed' WHERE id=?", (payment_id,))
        act_grant_vip(row["tg_id"], row["months"])
        return True
    except Exception as e:
        log.error(f"act_confirm_vip_payment: {e}"); return False


def act_flash_create(pid, sale_price, discount_pct, old_price, ends_at):
    try:
        with _conn() as c:
            row = c.execute("SELECT name,price FROM products WHERE pid=?", (pid,)).fetchone()
        if not row:
            return False
        with _conn() as c:
            c.execute(
                "INSERT INTO flash_sales(pid,old_price,sale_price,discount_pct,ends_at,active) VALUES(?,?,?,?,?,1)",
                (pid, old_price, sale_price, discount_pct, ends_at)
            )
        asyncio.run(db.product_update_price(pid, int(sale_price)))
        _log_admin_change(pid, row["name"], "Флэш-цена", row["price"], sale_price)
        return True
    except Exception as e:
        log.error(f"act_flash_create: {e}"); return False


def act_flash_stop(flash_id):
    try:
        with _conn() as c:
            row = c.execute(
                "SELECT f.pid,f.old_price,p.name,p.price "
                "FROM flash_sales f LEFT JOIN products p ON p.pid=f.pid "
                "WHERE f.id=?",
                (flash_id,),
            ).fetchone()
            if not row:
                return False
            c.execute("UPDATE flash_sales SET active=0 WHERE id=?", (flash_id,))
        asyncio.run(db.product_update_price(row["pid"], int(row["old_price"])))
        _log_admin_change(row["pid"], row["name"], "Флэш-цена", row["price"], row["old_price"])
        return True
    except Exception as e:
        log.error(f"act_flash_stop: {e}"); return False


def act_product_toggle(pid, available):
    try:
        with _conn() as c:
            row = c.execute("SELECT name,available FROM products WHERE pid=?", (pid,)).fetchone()
        if not row:
            return False
        next_state = bool(available)
        asyncio.run(db.product_toggle(pid, next_state))
        _log_admin_change(pid, row["name"], "Доступность", bool(row["available"]), next_state)
        return True
    except Exception as e:
        log.error(f"act_product_toggle: {e}")
        return False


def act_product_price(pid, price):
    try:
        price = int(price)
        with _conn() as c:
            row = c.execute("SELECT name,price FROM products WHERE pid=?", (pid,)).fetchone()
        if not row:
            return False
        asyncio.run(db.product_update_price(pid, price))
        _log_admin_change(pid, row["name"], "Цена", row["price"], price)
        return True
    except Exception as e:
        log.error(f"act_product_price: {e}")
        return False


def act_product_qty(pid, qty):
    try:
        qty = str(qty).strip()
        with _conn() as c:
            row = c.execute("SELECT name,qty FROM products WHERE pid=?", (pid,)).fetchone()
        if not row:
            return False
        asyncio.run(db.product_update_qty(pid, qty))
        _log_admin_change(pid, row["name"], "Остаток", row["qty"], qty)
        return True
    except Exception as e:
        log.error(f"act_product_qty: {e}")
        return False


def act_add_product(pid, name, category, price, specs, qty):
    try:
        with _conn() as c:
            row = c.execute(
                "SELECT name,price,qty FROM products WHERE pid=?",
                (pid,),
            ).fetchone()
        asyncio.run(db.product_add(pid, name, category, int(price), specs, qty))
        if row:
            _log_admin_change(pid, name, "Цена", row["price"], int(price))
            _log_admin_change(pid, name, "Остаток", row["qty"], qty)
        else:
            _log_admin_change(pid, name, "Карточка", "—", f"Создана · {int(price):,} сом · qty {qty}")
        return True
    except Exception as e:
        log.error(f"act_add_product: {e}")
        return False


def act_client_note_add(tg_id, text):
    _ensure_admin_tables()
    text = str(text or "").strip()
    if not text:
        return None
    try:
        with _conn() as c:
            cur = c.execute(
                "INSERT INTO client_notes(tg_id,text,created_at) VALUES(?,?,?)",
                (tg_id, text, _now_str()),
            )
            row = c.execute(
                "SELECT id,tg_id,text,created_at AS time FROM client_notes WHERE id=?",
                (cur.lastrowid,),
            ).fetchone()
        return dict(row) if row else None
    except Exception as e:
        log.error(f"act_client_note_add: {e}")
        return None


def act_client_note_delete(note_id):
    _ensure_admin_tables()
    try:
        with _conn() as c:
            c.execute("DELETE FROM client_notes WHERE id=?", (note_id,))
        return True
    except Exception as e:
        log.error(f"act_client_note_delete: {e}")
        return False


def act_expense_add(desc, amount, category):
    _ensure_admin_tables()
    desc = str(desc or "").strip()
    amount = int(amount or 0)
    if not desc or amount <= 0:
        return None
    try:
        with _conn() as c:
            cur = c.execute(
                "INSERT INTO admin_expenses(description,amount,category,created_at) VALUES(?,?,?,?)",
                (desc, amount, category or "Прочее", _now_str()),
            )
            row = c.execute(
                "SELECT id,description AS desc,amount,category AS cat,created_at AS date "
                "FROM admin_expenses WHERE id=?",
                (cur.lastrowid,),
            ).fetchone()
        return dict(row) if row else None
    except Exception as e:
        log.error(f"act_expense_add: {e}")
        return None


def act_expense_delete(expense_id):
    _ensure_admin_tables()
    try:
        with _conn() as c:
            c.execute("DELETE FROM admin_expenses WHERE id=?", (expense_id,))
        return True
    except Exception as e:
        log.error(f"act_expense_delete: {e}")
        return False


def act_auto_rule_toggle(rule, enabled):
    _ensure_admin_tables()
    if rule not in AUTO_RULE_KEYS:
        return False
    try:
        with _conn() as c:
            c.execute(
                "INSERT INTO automation_rules(rule,enabled,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(rule) DO UPDATE SET enabled=excluded.enabled,updated_at=excluded.updated_at",
                (rule, 1 if enabled else 0, _now_str()),
            )
        return True
    except Exception as e:
        log.error(f"act_auto_rule_toggle: {e}")
        return False


def act_auto_cancel_stale(hours):
    _ensure_admin_tables()
    try:
        hours = max(int(hours or 0), 1)
        threshold = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
        with _conn() as c:
            rows = c.execute(
                "SELECT id,tg_id FROM orders "
                "WHERE status IN ('new','pending_payment') AND created_at<=?",
                (threshold,),
            ).fetchall()
            for row in rows:
                c.execute("UPDATE orders SET status='cancelled' WHERE id=?", (row["id"],))
        for row in rows:
            _tg_send(row["tg_id"], f"⌛ Заказ #{row['id']} отменён автоматически: оплата не поступила вовремя.")
        return {"cancelled": len(rows)}
    except Exception as e:
        log.error(f"act_auto_cancel_stale: {e}")
        return {"cancelled": 0}


def act_auto_remind_payment(hours):
    _ensure_admin_tables()
    try:
        hours = max(int(hours or 0), 1)
        threshold = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M")
        sent = 0
        now = _now_str()
        with _conn() as c:
            rows = c.execute(
                "SELECT o.id,o.tg_id FROM orders o "
                "LEFT JOIN automation_marks m ON m.order_id=o.id "
                "WHERE o.status IN ('new','pending_payment') AND o.created_at<=? "
                "AND m.reminded_at IS NULL "
                "ORDER BY o.id",
                (threshold,),
            ).fetchall()
            for row in rows:
                if act_send_message(
                    row["tg_id"],
                    f"Напоминание по заказу #{row['id']}: если вы уже оплатили, просто нажмите «Я оплатил» в чате с ботом."
                ):
                    c.execute(
                        "INSERT INTO automation_marks(order_id,reminded_at) VALUES(?,?) "
                        "ON CONFLICT(order_id) DO UPDATE SET reminded_at=excluded.reminded_at",
                        (row["id"], now),
                    )
                    sent += 1
        return {"sent": sent}
    except Exception as e:
        log.error(f"act_auto_remind_payment: {e}")
        return {"sent": 0}


def act_auto_hide_zero_stock():
    try:
        hidden = 0
        with _conn() as c:
            rows = c.execute(
                "SELECT pid,name,qty FROM products WHERE available=1"
            ).fetchall()
        for row in rows:
            limit = _parse_qty_limit(row["qty"])
            if limit is not None and limit <= 0:
                asyncio.run(db.product_toggle(row["pid"], False))
                _log_admin_change(row["pid"], row["name"], "Доступность", True, False)
                hidden += 1
        return {"hidden": hidden}
    except Exception as e:
        log.error(f"act_auto_hide_zero_stock: {e}")
        return {"hidden": 0}


def act_broadcast(text, audience):
    try:
        with _conn() as c:
            if audience == "vip":
                rows = c.execute("SELECT u.tg_id FROM users u JOIN vip_users v ON u.tg_id=v.tg_id WHERE v.active=1").fetchall()
            elif audience == "orders":
                rows = c.execute("SELECT DISTINCT tg_id FROM orders").fetchall()
            else:
                rows = c.execute("SELECT tg_id FROM users").fetchall()
        ok = fail = 0
        for row in rows:
            try:
                r = _req.post(
                    f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
                    json={"chat_id": row[0], "text": text, "parse_mode": "HTML"},
                    timeout=5,
                )
                if r.ok:
                    ok += 1
                else:
                    fail += 1
            except Exception:
                fail += 1
            time.sleep(0.05)
        return {"ok": ok, "fail": fail, "total": len(rows)}
    except Exception as e:
        log.error(f"act_broadcast: {e}"); return {"ok": 0, "fail": 0, "total": 0}
