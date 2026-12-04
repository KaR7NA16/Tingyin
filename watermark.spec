# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH)

a = Analysis(
    [str(root / "watermark" / "__main__.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "watermark" / "static"), "watermark/static")],
    hiddenimports=[],
    excludes=["tkinter", "webview", "pythonnet"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Tingyin",
    console=False,
    version=str(root / "installer" / "version.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="Tingyin",
)
