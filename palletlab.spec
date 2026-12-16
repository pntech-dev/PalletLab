# -*- mode: python ; coding: utf-8 -*-
"""Windows build configuration for the React/pywebview PalletLab desktop app.

Build manually with ``pyinstaller palletlab.spec``. The ``onedir`` layout is
intentional: the React bundle and desktop integration resources stay beside
the executable instead of being unpacked into a temporary directory at every
application start.
"""

APP_NAME = "PalletLab"

from pathlib import Path
from runpy import run_path

THIRD_PARTY_NOTICES = run_path("tools/collect_third_party_notices.py")["generate"]()

HELPER_DIR = Path("build/SolidWorksDrawingHelper")
if not (HELPER_DIR / "SolidWorksDrawingHelper.exe").is_file():
    raise SystemExit("Build SolidWorksDrawingHelper before packaging; see docs/CAD_CHECKS.en.md")

# Portable debug symbols are build artifacts and are not needed to run the
# helper. Filter them even when a developer reuses a previous publish folder.
HELPER_FILES = [
    (str(path), str(Path("tools/SolidWorksDrawingHelper") / path.relative_to(HELPER_DIR).parent))
    for path in HELPER_DIR.rglob("*")
    if path.is_file() and path.suffix.casefold() != ".pdb"
]

# The web host imports pywebview lazily so that command and bridge tests can
# run without creating a desktop window.  PyInstaller cannot see that import
# through the entry point and therefore needs the Windows backend explicitly.
HIDDEN_IMPORTS = [
    "palletlab.importers.step_import_worker",
    "webview",
    "webview.platforms.winforms",
    "pythoncom",
    "pywintypes",
    "win32com",
    "win32com.client",
    "clr",
    "Python.Runtime",
]

# Qt is used by the separately packaged updater, not by the web desktop app.
EXCLUDES = [
    "IPython",
    "PIL.ImageQt",
    "pytest",
    # ``mypy`` is a development-only dependency.  Recent Windows wheels use
    # a hash-named mypyc bootstrap module, which PyInstaller cannot infer from
    # the extension modules.  The application never uses it at runtime.
    "mypy",
    "mypyc",
    "mypy_extensions",
    "PyQt5",
    # Avoid bundling the retired viewport or its Qt wrapper from old environments.
    "pyvistaqt",
    "qtpy",
]

a = Analysis(
    ["src/web_main.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("VERSION", "."),
        ("LICENSE", "."),
        ("docs/DISTRIBUTION_NOTICES.md", "."),
        (str(THIRD_PARTY_NOTICES), "."),
        ("icon.ico", "."),
        ("frontend/dist", "frontend/dist"),
    ] + HELPER_FILES,
    hiddenimports=HIDDEN_IMPORTS,
    hookspath=[],
    runtime_hooks=[],
    excludes=EXCLUDES,
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    icon="icon.ico",
    upx=False,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name=APP_NAME,
)
