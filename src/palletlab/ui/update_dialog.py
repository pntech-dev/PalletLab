"""Non-blocking update prompt for installed PalletLab builds."""

from __future__ import annotations

import os
import subprocess
import sys
import zipfile
from pathlib import Path

from PyQt5.QtCore import Qt, QThread, pyqtSignal
from PyQt5.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QProgressBar, QVBoxLayout, QWidget

from palletlab.update_service import Release, download_verified, fetch_newer_release
from palletlab.version import __version__
from palletlab.ui.update_style import UPDATE_DIALOG_STYLE, UpdateDialogBase, close_button, open_repository


class CheckWorker(QThread):
    found = pyqtSignal(object)

    def run(self) -> None:
        try:
            self.found.emit(fetch_newer_release(__version__))
        except Exception:
            self.found.emit(None)


class DownloadWorker(QThread):
    progress = pyqtSignal(int)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, release: Release) -> None:
        super().__init__()
        self.release = release

    def run(self) -> None:
        try:
            path = download_verified(
                self.release, lambda received, total: self.progress.emit(int(received * 100 / total) if total else 0)
            )
            self.done.emit(path)
        except Exception as exc:
            self.failed.emit(str(exc))


class UpdateDialog(UpdateDialogBase):
    def __init__(self, release: Release, parent=None) -> None:
        super().__init__(parent)
        self.release = release
        self.setObjectName("updateDialog")
        self.setWindowTitle("Обновление Pallet Lab")
        self.setWindowFlags(Qt.Dialog | Qt.FramelessWindowHint)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedWidth(512)
        self.setStyleSheet(UPDATE_DIALOG_STYLE)
        title = QLabel("Обновление Pallet Lab")
        title.setObjectName("updateTitle")
        self.close_icon = close_button()
        self.close_icon.clicked.connect(self.reject)
        header = QHBoxLayout()
        header.addWidget(title, 1)
        header.addWidget(self.close_icon)
        self.label = QLabel(f"Доступна версия {release.version}.")
        self.label.setWordWrap(True)
        self.percent = QLabel("")
        self.percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        status = QHBoxLayout()
        status.addWidget(self.label, 1)
        status.addWidget(self.percent)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setAccessibleName("Загрузка обновления")
        self.progress.hide()
        self.install, self.later = QPushButton("Скачать"), QPushButton("Позже")
        self.later.setObjectName("secondary")
        self.install.clicked.connect(self._download)
        self.later.clicked.connect(self.reject)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        card = QWidget(self)
        card.setObjectName("updateCard")
        outer.addWidget(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(24)
        layout.addLayout(header)
        content = QVBoxLayout()
        content.setSpacing(8)
        content.addLayout(status)
        content.addWidget(self.progress)
        layout.addLayout(content)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.later, 1)
        buttons.addWidget(self.install, 1)
        layout.addLayout(buttons)
        repository = QPushButton("Что нового?")
        repository.setObjectName("repository")
        repository.clicked.connect(open_repository)
        layout.addWidget(repository)

    def _download(self) -> None:
        self.install.setEnabled(False)
        self.later.setEnabled(False)
        self.close_icon.setEnabled(False)
        self.progress.show()
        self.percent.setText("0%")
        self.label.setText("Скачивание обновления…")
        self.worker = DownloadWorker(self.release)
        self.worker.progress.connect(self._progress)
        self.worker.done.connect(self._launch_updater)
        self.worker.failed.connect(self._failed)
        self.worker.start()

    def _progress(self, value: int) -> None:
        self.progress.setValue(value)
        self.percent.setText(f"{value}%")

    def _launch_updater(self, package: Path) -> None:
        executable = Path(sys.executable)
        updater = _extract_updater(package)
        if not updater.exists():
            self._failed("Пакет обновления не содержит апдейтер. Установите новую версию через Setup.")
            return
        subprocess.Popen(  # noqa: S603 - updater path comes from the verified update archive.
            [str(updater), "--package", str(package), "--app-dir", str(executable.parent), "--pid", str(os.getpid())]
        )
        self.accept()
        if self.parentWidget() is not None:
            self.parentWidget().window().close()
        application = QApplication.instance()
        if application is not None:
            application.quit()

    def _failed(self, message: str) -> None:
        self.label.setText("Не удалось загрузить обновление: " + message)
        self.label.setWordWrap(True)
        self.install.setEnabled(True)
        self.later.setEnabled(True)
        self.close_icon.setEnabled(True)

    def reject(self) -> None:
        if hasattr(self, "worker") and self.worker.isRunning():
            return
        super().reject()

    def closeEvent(self, event) -> None:
        if hasattr(self, "worker") and self.worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)


def check_for_updates(parent) -> CheckWorker | None:
    if not getattr(sys, "frozen", False):
        return None
    worker = CheckWorker()
    worker.found.connect(lambda release: UpdateDialog(release, parent).exec_() if release else None)
    worker.start()
    return worker


def _extract_updater(package: Path) -> Path:
    """Run the updater delivered with this release, not a stale installed copy."""
    destination = package.parent / "PalletLabUpdater"
    with zipfile.ZipFile(package) as archive:
        members = [item for item in archive.infolist() if item.filename.startswith("PalletLabUpdater/")]
        if not members:
            return destination / "PalletLabUpdater.exe"
        root = package.parent.resolve()
        for member in members:
            target = (root / member.filename).resolve()
            if root not in target.parents and target != root:
                raise RuntimeError("Пакет обновления содержит недопустимый путь.")
            archive.extract(member, root)
    return destination / "PalletLabUpdater.exe"
