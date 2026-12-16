# -*- mode: python ; coding: utf-8 -*-
a = Analysis(["src/updater_main.py"], pathex=["src"], binaries=[], datas=[("src/palletlab/ui/assets/updater_icon.ico", "palletlab/ui/assets"), ("VERSION", "."), ("src/palletlab/ui/assets/update-close.svg", "palletlab/ui/assets")], hiddenimports=[], hookspath=[], runtime_hooks=[], excludes=[], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PalletLabUpdater", console=False, icon="src/palletlab/ui/assets/updater_icon.ico")
coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name="PalletLabUpdater")
