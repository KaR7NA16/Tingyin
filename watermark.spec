# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

root = Path(SPECPATH)

a = Analysis(
    [str(root / "watermark" / "__main__.py")],
    pathex=[str(root)],
    binaries=[],
    datas=[(str(root / "watermark" / "static"), "watermark/static")],
    hiddenimports=["tkinter", "tkinter.filedialog"],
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
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="Tingyin",
)
