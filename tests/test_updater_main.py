import os
import zipfile

import pytest
from PyQt5.QtCore import QObject, pyqtSignal
from PyQt5.QtWidgets import QApplication

import updater_main
from palletlab.ui import update_style
from updater_main import _install_application_files, _running, _safe_extract_update


def test_whats_new_opens_the_project_repository(monkeypatch):
    opened = []
    monkeypatch.setattr(update_style.QDesktopServices, "openUrl", lambda url: opened.append(url.toString()))
    update_style.open_repository()
    assert opened == ["https://github.com/pntech-dev/PalletLab"]


def test_update_dialog_progress_and_closing_while_installing(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])

    class Worker(QObject):
        progress = pyqtSignal(int, str)
        finished_install = pyqtSignal(str)
        failed = pyqtSignal(str)

        def __init__(self, *_args):
            super().__init__()
            self.running = True

        def start(self):
            pass

        def isRunning(self):
            return self.running

    monkeypatch.setattr(updater_main, "InstallWorker", Worker)
    dialog = updater_main.UpdaterDialog(tmp_path / "update.zip", tmp_path, 0)
    assert not dialog.close_icon.icon().isNull()
    dialog.worker.progress.emit(75, "Распаковка обновления…")
    app.processEvents()
    assert dialog.percent.text() == "75%"
    assert dialog.bar.value() == 75
    assert not dialog.close_button.isEnabled()
    dialog.setResult(42)
    dialog.reject()
    assert dialog.result() == 42
    dialog.worker.running = False
    dialog._done(str(tmp_path / "PalletLab.exe"))
    assert dialog.open_button.isEnabled()
    assert dialog.close_button.isEnabled()
    dialog.reject()
    assert dialog.result() == 0


def test_running_recognizes_current_process():
    assert _running(os.getpid())


def test_worker_removes_staging_before_announcing_success(tmp_path, monkeypatch):
    app = tmp_path / "App"
    app.mkdir()
    package = tmp_path / "update.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("PalletLab/PalletLab.exe", b"application")
    monkeypatch.setattr(updater_main, "_running", lambda _pid: False)
    worker = updater_main.InstallWorker(package, app, 0)
    observed = []
    worker.finished_install.connect(lambda _path: observed.append(list(tmp_path.glob("palletlab-update-*"))))

    worker.run()

    assert observed == [[]]
    assert (app / "PalletLab.exe").read_bytes() == b"application"


def test_install_application_files_overlays_build_without_renaming_root(tmp_path):
    current = tmp_path / "App"
    current.mkdir()
    (current / "old.txt").write_text("old", encoding="utf-8")
    incoming = tmp_path / "PalletLab"
    (incoming / "nested").mkdir(parents=True)
    (incoming / "old.txt").write_text("new", encoding="utf-8")
    (incoming / "nested" / "new.txt").write_text("content", encoding="utf-8")

    _install_application_files(current, incoming)

    assert (current / "old.txt").read_text(encoding="utf-8") == "new"
    assert (current / "nested" / "new.txt").read_text(encoding="utf-8") == "content"


def test_safe_extract_rejects_path_escape_and_preserves_destination(tmp_path):
    package = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("PalletLab/../../outside.exe", b"unsafe")

    with zipfile.ZipFile(package) as archive, pytest.raises(RuntimeError, match="недопустимый"):
        _safe_extract_update(archive, tmp_path / "staging")

    assert not (tmp_path / "outside.exe").exists()


def test_install_restores_replaced_files_if_a_later_copy_fails(tmp_path, monkeypatch):
    current = tmp_path / "App"
    current.mkdir()
    (current / "old.txt").write_text("old", encoding="utf-8")
    incoming = tmp_path / "PalletLab"
    incoming.mkdir()
    (incoming / "old.txt").write_text("new", encoding="utf-8")
    (incoming / "later.txt").write_text("later", encoding="utf-8")
    original = updater_main._replace_file

    def fail_on_later(source, destination):
        if source.name == "later.txt":
            raise OSError("simulated copy failure")
        original(source, destination)

    monkeypatch.setattr(updater_main, "_replace_file", fail_on_later)

    with pytest.raises(OSError, match="simulated"):
        _install_application_files(current, incoming)

    assert (current / "old.txt").read_text(encoding="utf-8") == "old"
    assert not (current / "later.txt").exists()


def test_install_restores_file_after_partial_failed_replacement(tmp_path, monkeypatch):
    current = tmp_path / "App"
    incoming = tmp_path / "PalletLab"
    current.mkdir()
    incoming.mkdir()
    (current / "app.exe").write_text("original", encoding="utf-8")
    (incoming / "app.exe").write_text("new", encoding="utf-8")

    def fail_after_partial_write(_source, destination):
        destination.write_text("partial", encoding="utf-8")
        raise OSError("copy failed")

    monkeypatch.setattr(updater_main, "_replace_file", fail_after_partial_write)
    with pytest.raises(OSError, match="copy failed"):
        _install_application_files(current, incoming)
    assert (current / "app.exe").read_text(encoding="utf-8") == "original"


def test_install_keeps_backup_if_rollback_fails_and_continues_restoring(tmp_path, monkeypatch):
    current = tmp_path / "App"
    incoming = tmp_path / "PalletLab"
    current.mkdir()
    incoming.mkdir()
    for name in ("a-first.txt", "b-locked.txt", "c-last.txt"):
        (current / name).write_text(f"old {name}", encoding="utf-8")
        (incoming / name).write_text(f"new {name}", encoding="utf-8")

    original_replace = updater_main._replace_file
    original_copy = updater_main.shutil.copy2

    def fail_install(source, destination):
        if source.name == "c-last.txt":
            raise OSError("simulated installation failure")
        original_replace(source, destination)

    def fail_rollback(source, destination, *args, **kwargs):
        if source.name == "b-locked.txt" and "palletlab-backup-" in str(source):
            raise PermissionError("simulated locked file")
        return original_copy(source, destination, *args, **kwargs)

    monkeypatch.setattr(updater_main, "_replace_file", fail_install)
    monkeypatch.setattr(updater_main.shutil, "copy2", fail_rollback)

    with pytest.raises(RuntimeError, match="Резервная копия сохранена"):
        _install_application_files(current, incoming)

    assert (current / "a-first.txt").read_text(encoding="utf-8") == "old a-first.txt"
    backups = list(tmp_path.glob("palletlab-backup-*"))
    assert len(backups) == 1
    assert (backups[0] / "b-locked.txt").read_text(encoding="utf-8") == "old b-locked.txt"
