# ============================================================
#  TechHub KG — utils/__init__.py
# ============================================================

from .helpers import fmt, stars, round50


def fmt(p: int) -> str:
    return f"{p:,}".replace(",", " ")


def stars(r) -> str:
    r = int(r)
    return "⭐" * r + "☆" * (5 - r)


def round50(x: int) -> int:
    return int(round(x / 50) * 50)
