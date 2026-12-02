import logging
import os
from pathlib import Path
import subprocess
import sys

from palletlab import logging_setup
from palletlab.core import storage


def test_log_records_operations_and_survives_storage_clear(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("PALLETLAB_LOG_SESSION", "testsession")
    logger = logging.getLogger("palletlab")
    old_handlers, old_level, old_propagate = logger.handlers[:], logger.level, logger.propagate
    logger.handlers = []
    try:
        logging_setup.configure_logging("app")

        @logging_setup.log_operation("project.save")
        def save():
            return {"ok": True}

        assert save() == {"ok": True}
        log = next((tmp_path / "PalletLab" / "logs" / "testsession").glob("*.log"))
        assert "project.save.completed" in log.read_text(encoding="utf-8")
        storage.clear_storage("logs")
        assert not log.exists()
        save()
        assert "project.save.completed" in log.read_text(encoding="utf-8")
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers, logger.level, logger.propagate = old_handlers, old_level, old_propagate


def test_processes_share_the_session_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    environment = os.environ.copy()
    environment["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
    environment["PALLETLAB_LOG_SESSION"] = "sharedsession"
    script = "from palletlab.logging_setup import configure_logging; import sys; configure_logging(sys.argv[1])"
    for role in ("app", "step", "updater"):
        subprocess.run([sys.executable, "-c", script, role], env=environment, check=True)  # noqa: S603
    session_dir = tmp_path / "PalletLab" / "logs" / "sharedsession"
    names = [path.name for path in session_dir.glob("*.log")]
    assert len(names) == 3
    assert all(any(f"-{role}-" in name for name in names) for role in ("app", "step", "updater"))
    assert storage.storage_usage()["logs"] == sum(path.stat().st_size for path in session_dir.glob("*.log"))
    storage.clear_storage("logs")
    assert list(session_dir.glob("*.log")) == []


def test_new_app_launch_starts_a_new_session(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("PALLETLAB_LOG_SESSION", "previoussession")
    logger = logging.getLogger("palletlab")
    old_handlers, old_level, old_propagate = logger.handlers[:], logger.level, logger.propagate
    logger.handlers = []
    try:
        session = logging_setup.configure_logging("app", new_session=True)
        assert session != "previoussession"
        assert os.environ["PALLETLAB_LOG_SESSION"] == session
        assert list((tmp_path / "PalletLab" / "logs" / session).glob("*.log"))
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers, logger.level, logger.propagate = old_handlers, old_level, old_propagate


def test_logging_failure_does_not_break_application(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("PALLETLAB_LOG_SESSION", "testsession")
    logger = logging.getLogger("palletlab")
    old_handlers, old_level, old_propagate = logger.handlers[:], logger.level, logger.propagate
    logger.handlers = []
    try:
        logging_setup.configure_logging("app")
        handler = logger.handlers[0]
        monkeypatch.setattr(handler, "_open", lambda: (_ for _ in ()).throw(OSError("disk error")))
        logger.error("failure to write must be ignored")
    finally:
        for handler in logger.handlers:
            handler.close()
        logger.handlers, logger.level, logger.propagate = old_handlers, old_level, old_propagate


def test_rotated_files_are_counted_as_logs(tmp_path):
    path = tmp_path / "events.log"
    handler = logging_setup._FileHandler(path, maxBytes=80, backupCount=2, encoding="utf-8", delay=True)
    handler.namer = lambda name: name.replace(".log.", ".") + ".log"
    logger = logging.getLogger("rotation-test")
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        for _ in range(5):
            logger.info("a" * 50)
        assert sorted(p.name for p in tmp_path.glob("*.log")) == ["events.1.log", "events.2.log", "events.log"]
    finally:
        logger.removeHandler(handler)
        handler.close()
