# ============================================================
#  TechHub KG — services/catalog.py
# ============================================================

from database.seed import CATEGORIES
from utils.helpers import fmt


def format_card(row) -> str:
    cat = CATEGORIES.get(row[3], row[3])
    return (
        f"<b>{row[2]}</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📦 {cat}\n"
        f"⚙️ {row[5]}\n"
        f"📊 В наличии: {row[6]} шт.\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"💰 Цена: <b>{fmt(row[4])} сом</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"✅ Гарантия · 🚚 Доставка по КР"
    )
