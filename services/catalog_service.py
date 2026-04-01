from database.seed import CATEGORIES
from utils.helpers import fmt, stock_label


def format_card(row) -> str:
    cat = CATEGORIES.get(row[3], row[3])
    stock = "🚫 Временно недоступно" if not row[8] else stock_label(row[6])
    return (
        f"🖥 <b>{row[2]}</b>\n\n"
        f"🏷 Категория: {cat}\n"
        f"⚙️ Характеристики: {row[5]}\n"
        f"{stock}\n\n"
        f"💰 Цена сегодня: <b>{fmt(row[4])} сом</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"🛡 Гарантия на товар\n"
        f"🚚 Доставка по Бишкеку и по КР\n"
        f"🤝 Поможем с подбором и совместимостью"
    )
