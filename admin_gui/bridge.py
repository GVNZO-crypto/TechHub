import json
import logging
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal, QObject, pyqtSlot

from .db_queries import (
    DB_PATH, _conn,
    db_stats, db_orders, db_users, db_products, db_reviews,
    db_referrals, db_events, db_flash, db_vip_payments, db_vip_active,
    db_client_notes, db_expenses, db_price_log, db_automation_rules,
)
from .actions import (
    act_order_status, act_ban, act_unban, act_grant_vip, act_revoke_vip,
    act_confirm_vip_payment, act_flash_create, act_flash_stop,
    act_product_toggle, act_product_price, act_product_qty, act_add_product,
    act_client_note_add, act_client_note_delete, act_send_message,
    act_expense_add, act_expense_delete, act_auto_rule_toggle,
    act_auto_cancel_stale, act_auto_remind_payment, act_auto_hide_zero_stock,
    act_broadcast, _tg_send,
)
from config import BOT_TOKEN
import requests as _req

log = logging.getLogger(__name__)


class Bridge(QObject):
    notify = pyqtSignal(str, str, str)

    @pyqtSlot(str, result="QString")
    def getData(self, key):
        try:
            dispatch = {
                "stats": db_stats, "orders": db_orders, "users": db_users,
                "products": db_products, "products_all": db_products,
                "reviews": db_reviews, "referrals": db_referrals,
                "events": db_events, "flash": db_flash,
                "vip_payments": db_vip_payments, "vip_active": db_vip_active,
                "client_notes": db_client_notes, "expenses": db_expenses,
                "price_log": db_price_log, "automation_rules": db_automation_rules,
            }
            fn = dispatch.get(key)
            return json.dumps(fn() if fn else [])
        except Exception as e:
            log.error(f"Bridge.getData({key}): {e}")
            return "[]"

    @pyqtSlot(str, result="QString")
    def doAction(self, payload_str):
        try:
            p = json.loads(payload_str)
            a = p.get("action")
            ok = False

            if a == "order_status":
                result = act_order_status(p["order_id"], p["status"])
                if not result.get("ok"):
                    order_id = p.get("order_id")
                    status = p.get("status")
                    title = (
                        f"Заказ #{order_id} не подтверждён"
                        if status in {"delivery", "done"}
                        else f"Не удалось обновить заказ #{order_id}"
                    )
                    body = result.get("error") or "Проверьте данные заказа."
                    self.notify.emit(title, body, "var(--red)")
                    result["notified"] = True
                return json.dumps(result)
            elif a == "ban":
                ok = act_ban(p["tg_id"], p.get("reason", "нарушение"), int(p.get("days", 0)))
            elif a == "unban":
                ok = act_unban(p["tg_id"])
            elif a == "grant_vip":
                ok = act_grant_vip(p["tg_id"], int(p.get("months", 1)))
            elif a == "revoke_vip":
                ok = act_revoke_vip(p["tg_id"])
            elif a == "confirm_vip_payment":
                ok = act_confirm_vip_payment(p["payment_id"])
            elif a == "reject_vip_payment":
                with _conn() as c:
                    row = c.execute("SELECT tg_id FROM vip_payments WHERE id=?", (p["payment_id"],)).fetchone()
                    c.execute("UPDATE vip_payments SET status='rejected' WHERE id=?", (p["payment_id"],))
                if row:
                    _tg_send(row["tg_id"], "❌ VIP платёж отклонён. Обратитесь в поддержку.")
                ok = True
            elif a == "product_toggle":
                ok = act_product_toggle(p["pid"], bool(p["available"]))
            elif a == "product_price":
                ok = act_product_price(p["pid"], p["price"])
            elif a == "product_qty":
                ok = act_product_qty(p["pid"], p["qty"])
            elif a == "add_product":
                ok = act_add_product(
                    p["pid"], p["name"], p["category"], int(p["price"]),
                    p.get("specs", ""), p.get("qty", "1")
                )
            elif a == "flash_create":
                ok = act_flash_create(p["pid"], p["sale_price"], p["discount_pct"], p["old_price"], p["ends_at"])
            elif a == "flash_stop":
                ok = act_flash_stop(p["flash_id"])
            elif a == "broadcast":
                result = act_broadcast(p["text"], p.get("audience", "all"))
                return json.dumps(result)
            elif a == "client_note_add":
                note = act_client_note_add(p["tg_id"], p.get("text", ""))
                return json.dumps({"ok": bool(note), "note": note})
            elif a == "client_note_delete":
                ok = act_client_note_delete(p["note_id"])
            elif a == "send_message":
                ok = act_send_message(p["tg_id"], p.get("text", ""))
            elif a == "expense_add":
                expense = act_expense_add(p.get("desc", ""), p.get("amount", 0), p.get("category", "Прочее"))
                return json.dumps({"ok": bool(expense), "expense": expense})
            elif a == "expense_delete":
                ok = act_expense_delete(p["expense_id"])
            elif a == "auto_rule_toggle":
                ok = act_auto_rule_toggle(p.get("rule"), bool(p.get("enabled")))
            elif a == "auto_cancel_stale":
                result = act_auto_cancel_stale(p.get("hours", 48))
                result["ok"] = True
                return json.dumps(result)
            elif a == "auto_remind_payment":
                result = act_auto_remind_payment(p.get("hours", 12))
                result["ok"] = True
                return json.dumps(result)
            elif a == "auto_hide_zero_stock":
                result = act_auto_hide_zero_stock()
                result["ok"] = True
                return json.dumps(result)
            elif a == "check_bot":
                try:
                    r = _req.get(f"https://api.telegram.org/bot{BOT_TOKEN}/getMe", timeout=4)
                    if r.ok and r.json().get("ok"):
                        return json.dumps({"ok": True, "username": r.json()["result"]["username"]})
                except Exception:
                    pass
                return json.dumps({"ok": False})

            return json.dumps({"ok": ok})
        except Exception as e:
            log.error(f"Bridge.doAction: {e}")
            return json.dumps({"ok": False, "error": str(e)})


class Monitor(QThread):
    new_order = pyqtSignal(dict)
    new_user = pyqtSignal(dict)

    def __init__(self):
        super().__init__()
        self._last_order = 0
        self._last_user_id = 0
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        try:
            with _conn() as c:
                r = c.execute("SELECT MAX(id) FROM orders").fetchone()
                self._last_order = r[0] or 0
                r = c.execute("SELECT MAX(id) FROM users").fetchone()
                self._last_user_id = r[0] or 0
        except Exception:
            pass

        while self._running:
            self.msleep(3000)
            if not DB_PATH.exists():
                continue
            try:
                with _conn() as c:
                    for r in c.execute("SELECT id,tg_id,username,total_price,status FROM orders WHERE id>?", (self._last_order,)).fetchall():
                        self._last_order = max(self._last_order, r["id"])
                        self.new_order.emit(dict(r))
                    for r in c.execute("SELECT id,tg_id,first_name,username FROM users WHERE id>?", (self._last_user_id,)).fetchall():
                        self._last_user_id = max(self._last_user_id, r["id"])
                        self.new_user.emit(dict(r))
            except Exception as e:
                log.warning(f"Monitor: {e}")
