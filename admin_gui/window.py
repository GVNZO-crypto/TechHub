import logging
from pathlib import Path

from PyQt6.QtWidgets import QMainWindow, QSystemTrayIcon, QMenu, QApplication
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWebEngineCore import QWebEngineSettings
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor, QAction

from .bridge import Bridge, Monitor

log = logging.getLogger(__name__)

_STATIC_DIR = Path(__file__).parent / "static"
_INDEX_PATH = _STATIC_DIR / "index.html"


class AdminWindow(QMainWindow):
    def __init__(self, bridge: Bridge):
        super().__init__()
        self.setWindowTitle("TechHub KG Admin Panel v5.0")
        self.resize(1380, 860)
        self.setMinimumSize(1100, 700)
        self._bridge = bridge

        self._view = QWebEngineView()
        settings = self._view.settings()
        assert settings is not None
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(
            QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls,
            True,
        )

        self._channel = QWebChannel()
        self._channel.registerObject("bridge", bridge)
        page = self._view.page()
        assert page is not None
        page.setWebChannel(self._channel)

        self._view.setUrl(QUrl.fromLocalFile(str(_INDEX_PATH)))
        self.setCentralWidget(self._view)

        self._setup_tray()

        self._monitor = Monitor()
        self._monitor.new_order.connect(self._on_new_order)
        self._monitor.new_user.connect(self._on_new_user)
        self._monitor.start()

    def _setup_tray(self):
        pix = QPixmap(32, 32)
        pix.fill(QColor(0, 0, 0, 0))
        p = QPainter(pix)
        p.setBrush(QColor("#00D4FF"))
        p.setPen(QColor("#00D4FF"))
        p.drawRoundedRect(2, 2, 28, 28, 5, 5)
        p.end()
        self._tray = QSystemTrayIcon(QIcon(pix), self)
        menu = QMenu()
        show_act = QAction("Показать", self)
        show_act.triggered.connect(self.show)
        quit_act = QAction("Выход", self)
        quit_act.triggered.connect(QApplication.quit)
        menu.addAction(show_act)
        menu.addSeparator()
        menu.addAction(quit_act)
        self._tray.setContextMenu(menu)
        self._tray.activated.connect(
            lambda r: self.show() if r == QSystemTrayIcon.ActivationReason.DoubleClick else None
        )
        self._tray.show()

    def _on_new_order(self, data):
        self._bridge.notify.emit(
            f"Новый заказ #{data.get('id')}",
            f"@{data.get('username', '')} — {data.get('total_price', 0):,} сом · {data.get('status', '')}",
            "var(--accent)"
        )
        self._tray.showMessage(
            "TechHub KG — Новый заказ",
            f"#{data.get('id')} от @{data.get('username', '')} — {data.get('total_price', 0):,} сом",
            QSystemTrayIcon.MessageIcon.Information, 4000
        )

    def _on_new_user(self, data):
        self._bridge.notify.emit(
            "Новый пользователь",
            f"{data.get('first_name', '')} @{data.get('username', '')}",
            "var(--green)"
        )
        self._tray.showMessage(
            "TechHub KG", f"{data.get('first_name', '')} подключился к боту",
            QSystemTrayIcon.MessageIcon.Information, 3000
        )

    def closeEvent(self, event):
        event.ignore()
        self.hide()
        self._tray.showMessage("TechHub KG Admin", "Работает в фоне", QSystemTrayIcon.MessageIcon.Information, 2000)

    def cleanup(self):
        self._monitor.stop()
        self._monitor.wait(2000)
