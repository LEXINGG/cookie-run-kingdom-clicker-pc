# -*- mode: python ; coding: utf-8 -*-


a = Analysis(
    ['crk_gui.py'],
    pathex=[],
    binaries=[],
    datas=[('arrow.png', '.'), ('arrow_fill.png', '.'), ('arrow_mask.png', '.'), ('battle.png', '.'), ('clear.png', '.'), ('defeat.png', '.'), ('next_stage.png', '.'), ('ok.png', '.'), ('ready.png', '.'), ('stage_3-1.png', '.'), ('stage_pad.png', '.'), ('to_episode.png', '.'), ('victory.png', '.')],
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
    name='CRK_Clicker',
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
