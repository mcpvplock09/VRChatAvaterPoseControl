# -*- mode: python ; coding: utf-8 -*-

a = Analysis(
    ['start.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('lang', 'lang'),
        ('VRM/8590256991748008892.vrm', 'VRM'),
        ('THIRD_PARTY_NOTICES.md', '.'),
        ('apc_logo.png', '.'),
    ],
    hiddenimports=[
        'PyQt6.QtOpenGL',
        'PyQt6.QtOpenGLWidgets',
        'apc.formats._legacy',
        'apc.rendering._legacy',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        'cupy',
        'IPython',
        'jupyter',
        'matplotlib',
        'notebook',
        'pandas',
        'PyQt5',
        'PySide6',
        'scipy',
        'torch',
        'torchaudio',
        'torchvision',
        'tkinter',
    ],
    noarchive=False,
    optimize=1,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='VRChatAvaterPoseControl',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['apc_logo.ico'],
    version='version_info.txt',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='VRChatAvaterPoseControl',
)
