# -*- mode: python ; coding: utf-8 -*-
from runpy import run_path

third_party_notices = run_path("tools/collect_third_party_notices.py")["generate"]()
a = Analysis(["src/updater_main.py"], pathex=["src"], binaries=[], datas=[("LICENSE", "."), ("docs/DISTRIBUTION_NOTICES.md", "."), (str(third_party_notices), "."), ("src/palletlab/ui/assets/updater_icon.ico", "palletlab/ui/assets"), ("VERSION", "."), ("src/palletlab/ui/assets/update-close.svg", "palletlab/ui/assets")], hiddenimports=[], hookspath=[], runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PalletLabUpdater", console=False, icon="src/palletlab/ui/assets/updater_icon.ico")
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="PalletLabUpdater")
