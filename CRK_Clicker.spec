# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path

project_dir = Path(SPECPATH)
png_files = sorted(project_dir.glob("*.png"))
required_pngs = {
    "battle.png",
    "clear.png",
    "defeat.png",
    "next_stage.png",
    "ok!.png",
    "ready.png",
    "to_episode.png",
    "victory.png",
}
available_pngs = {path.name for path in png_files}
missing_pngs = required_pngs - available_pngs
if missing_pngs:
    raise SystemExit(f"Missing required PNG templates: {', '.join(sorted(missing_pngs))}")
if not any(path.name.startswith("stage_") for path in png_files):
    raise SystemExit("Missing required stage_*.png template")

a = Analysis(
    [str(project_dir / "crk_gui.py")],
    pathex=[str(project_dir)],
    binaries=[],
    datas=[(str(path), ".") for path in png_files],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="CRK_Clicker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
