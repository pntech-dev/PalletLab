"""Shared visual language for the standalone and legacy update windows."""

from pathlib import Path

from PyQt5.QtCore import QSize, Qt, QUrl
from PyQt5.QtGui import QDesktopServices, QIcon, QPainter, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QDialog, QPushButton

REPOSITORY_URL = "https://github.com/pntech-dev/PalletLab"

UPDATE_DIALOG_STYLE = """
    QDialog#updateDialog { background: transparent; color: #404040;
                           font-family: 'Inter', 'Segoe UI'; font-size: 14px; }
    QWidget#updateCard { background: white; border-radius: 16px; }
    QLabel, QPushButton { font-family: 'Segoe UI'; font-size: 14px; }
    QLabel { color: #404040; background: transparent; }
    QLabel#updateTitle { color: #404040; font-size: 20px; font-weight: 600; }
    QProgressBar { background: #f5f5f5; border: 0; border-radius: 8px; height: 16px; }
    QProgressBar::chunk { background: #155dfc; border-radius: 8px; }
    QPushButton { min-height: 36px; border: 0; border-radius: 8px;
                  padding: 0 16px; background: #155dfc; color: white; font-weight: 500; }
    QPushButton:hover:!disabled { background: #1447e6; }
    QPushButton:disabled { background: #f5f5f5; color: #cad5e2; }
    QPushButton#secondary { background: #f5f5f5; color: #525252; }
    QPushButton#secondary:hover:!disabled { background: #e5e5e5; }
    QPushButton#secondary:disabled { color: #cad5e2; }
    QPushButton#closeIcon { min-width: 36px; max-width: 36px; min-height: 36px;
                            max-height: 36px; padding: 0; background: transparent;
                            color: #737373; font-size: 22px; font-weight: 400; }
    QPushButton#closeIcon:hover:!disabled { background: #f5f5f5; }
    QPushButton#closeIcon:disabled { color: #d4d4d4; }
    QPushButton#repository { background: transparent; color: #155dfc; }
    QPushButton#repository:hover { background: #eff6ff; }
"""


def open_repository() -> None:
    QDesktopServices.openUrl(QUrl(REPOSITORY_URL))


def close_button() -> QPushButton:
    button = QPushButton()
    button.setObjectName("closeIcon")
    button.setAccessibleName("Закрыть")
    renderer = QSvgRenderer(str(Path(__file__).parent / "assets" / "update-close.svg"))
    pixmap = QPixmap(16, 16)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    button.setIcon(QIcon(pixmap))
    button.setIconSize(QSize(16, 16))
    return button


class UpdateDialogBase(QDialog):
    """Keep the custom-framed update windows movable with the mouse."""

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton and hasattr(self, "_drag_offset"):
            self.move(event.globalPos() - self._drag_offset)
        super().mouseMoveEvent(event)
