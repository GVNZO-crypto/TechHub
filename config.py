# ============================================================
#  TechHub KG — config.py
#  Читает настройки из .env файла
# ============================================================

import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN       = os.getenv("BOT_TOKEN", "")
ADMIN_ID        = int(os.getenv("ADMIN_ID", "0"))
ADMIN_USERNAME  = os.getenv("ADMIN_USERNAME", "@admin")
CHANNEL_ID      = os.getenv("CHANNEL_ID", "")
VIP_CHANNEL     = os.getenv("VIP_CHANNEL", "")
VIP_QR_CODE     = os.getenv("VIP_QR_CODE", "")
VIP_CARD        = os.getenv("VIP_CARD", "")
VIP_CARD_NAME   = os.getenv("VIP_CARD_NAME", "TechHub KG")
VIP_BANK        = os.getenv("VIP_BANK", "Bakai Bank")
VIP_PRICE_1M    = int(os.getenv("VIP_PRICE_1M", "500"))
VIP_PRICE_3M    = int(os.getenv("VIP_PRICE_3M", "1200"))
VIP_PRICE_12M   = int(os.getenv("VIP_PRICE_12M", "3500"))
VIP_DISCOUNT    = int(os.getenv("VIP_DISCOUNT", "7"))
REFERRAL_BONUS  = int(os.getenv("REFERRAL_BONUS", "500"))
MAX_FLASH_DISCOUNT = int(os.getenv("MAX_FLASH_DISCOUNT", "50"))
