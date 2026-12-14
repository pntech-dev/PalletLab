import zipfile

import pytest
from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QApplication

from palletlab.ui import update_dialog
from palletlab.ui.update_dialog import _extract_updater
from palletlab.update_service import Release


def test_legacy_update_dialog_download_error_and_close(monkeypatch):
    app = QApplication.instance() or QApplication([])

    class Worker(QObject):
        progress = pyqtSignal(int)
        done = pyqtSignal(object)
        failed = pyqtSignal(str)

        def __init__(self, _release):
            super().__init__()
            self.running = True

        def start(self):
            pass

        def isRunning(self):
            return self.running

    monkeypatch.setattr(update_dialog, "DownloadWorker", Worker)
    dialog = update_dialog.UpdateDialog(Release("9.9.9", "https://example.test/a", "https://example.test/b", ""))
    assert not dialog.close_icon.icon().isNull()
    dialog._download()
    dialog.worker.progress.emit(75)
    app.processEvents()
    assert dialog.percent.text() == "75%"
    assert not dialog.close_icon.isEnabled()
    dialog.worker.running = False
    dialog._failed("Ошибка сети")
    assert dialog.close_icon.isEnabled()
    assert dialog.install.isEnabled()
    assert "Ошибка сети" in dialog.label.text()


def test_extract_updater_uses_updater_from_update_package(tmp_path):
    package = tmp_path / "update.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("PalletLabUpdater/PalletLabUpdater.exe", b"updater")

    updater = _extract_updater(package)

    assert updater.read_bytes() == b"updater"


def test_extract_updater_rejects_path_outside_temporary_folder(tmp_path):
    package = tmp_path / "update.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("PalletLabUpdater/../../outside.exe", b"unsafe")

    with pytest.raises(RuntimeError, match="недопустимый путь"):
        _extract_updater(package)
