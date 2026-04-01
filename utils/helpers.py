import re


def fmt(p: int) -> str:
    return f"{p:,}".replace(",", " ")


def stars(r) -> str:
    r = int(r)
    return "⭐" * r + "☆" * (5 - r)


def round50(x: int) -> int:
    return int(round(x / 50) * 50)


def is_admin(uid: int, admin_id: int) -> bool:
    return uid == admin_id


def stock_label(qty) -> str:
    raw = str(qty or "").strip()
    if not raw:
        return "⏳ Наличие уточняется"

    match = re.search(r"\d+", raw)
    if match:
        count = int(match.group())
        if count <= 0:
            return "⛔ Нет в наличии"
        if count <= 1:
            return f"🔥 Осталось: {raw}"
        if count <= 3:
            return f"⚡ Осталось: {raw}"

    if raw.lower() in {"нет", "нету", "ожидается", "out of stock", "sold out"}:
        return "⛔ Нет в наличии"
    if raw.lower() in {"есть", "в наличии"}:
        return "✅ В наличии"
    return f"✅ В наличии: {raw}"
