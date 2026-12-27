# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_all, collect_data_files, collect_submodules

datas = [
    ("static", "static"),
    ("icon.ico", "."),
]
binaries = []
hiddenimports = [
    "clr",
    "pythonnet",
    "clr_loader",
    "webview.platforms.winforms",
    "webview.platforms.edgechromium",
    "webview.platforms.mshtml",
    "lxml.etree",
    "lxml._elementpath",
    "_cffi_backend",
    "music_service",
]

for pkg in ("webview", "clr_loader", "pythonnet", "curl_cffi"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

for pkg in ("fake_useragent", "puremagic", "certifi", "ytmusicapi", "musicdl"):
    datas += collect_data_files(pkg)

hiddenimports += collect_submodules("musicdl")

excludes = [
    "numpy",
    "scipy",
    "pandas",
    "matplotlib",
    "PIL",
    "Pillow",
    "av",
    "nodejs_wheel",
    "nodejs_wheel_binaries",
    "torch",
    "tensorflow",
    "cv2",
    "sklearn",
    "tkinter",
    "_tkinter",
    "PyQt5",
    "PyQt6",
    "PySide6",
    "PySide2",
    "qtpy",
    "wx",
    "IPython",
    "jupyter",
    "notebook",
    "pytest",
    "faster_whisper",
    "ctranslate2",
    "webview.platforms.cocoa",
    "webview.platforms.gtk",
    "webview.platforms.qt",
    "webview.platforms.android",
]

a = Analysis(
    ["app.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=list(dict.fromkeys(hiddenimports)),
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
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
    name="音乐搜索工具 2.0",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="icon.ico",
)
