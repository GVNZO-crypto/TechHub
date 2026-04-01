import sys
import asyncio
import logging
import threading

from PyQt6.QtWidgets import QApplication
from PyQt6.QtGui import QColor, QPalette

from database import db
from admin_gui.db_queries import _ensure_admin_tables
from admin_gui import Bridge, AdminWindow
from bot.runner import run_bot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
log = logging.getLogger(__name__)


if __name__ == "__main__":
    try:
        asyncio.run(db.init())
    except Exception as e:
        log.error(f"db.init on startup: {e}")
    _ensure_admin_tables()

    # Бот в фоне
    bot_thread = threading.Thread(target=run_bot, daemon=True)
    bot_thread.start()

    # GUI в главном потоке
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("TechHub KG Admin")

    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, QColor("#0A0E1A"))
    pal.setColor(QPalette.ColorRole.WindowText, QColor("#E2E8F0"))
    pal.setColor(QPalette.ColorRole.Base, QColor("#0F1523"))
    pal.setColor(QPalette.ColorRole.Text, QColor("#E2E8F0"))
    pal.setColor(QPalette.ColorRole.Button, QColor("#111827"))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor("#E2E8F0"))
    app.setPalette(pal)

    bridge = Bridge()
    window = AdminWindow(bridge)
    window.show()

    try:
        exit_code = app.exec()
    except KeyboardInterrupt:
        log.info("Остановка приложения по Ctrl+C")
        exit_code = 0
    finally:
        window.cleanup()
    sys.exit(exit_code)