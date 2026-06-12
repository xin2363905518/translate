# -*- mode: python ; coding: utf-8 -*-
import os as _os

_project_root = _os.path.dirname(SPEC)

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=[('img/app.ico', 'img')],
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'mss',
        'pytesseract',
        'httpx',
        'PIL',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 未使用的 Qt 模块 —— 减小 ~30 MB
        'PySide6.QtQuick',
        'PySide6.QtQml',
        'PySide6.QtOpenGL',
        'PySide6.QtOpenGLWidgets',
        'PySide6.QtSvg',
        'PySide6.QtSvgWidgets',
        'PySide6.QtNetwork',
        'PySide6.QtSql',
        'PySide6.QtTest',
        'PySide6.QtXml',
        'PySide6.QtPrintSupport',
        # 未使用的 PIL 插件
        'PIL._avif',
        'PIL._imagingcms',
        'PIL._imagingmath',
        'PIL._imagingmorph',
        # 不参与运行的 Python 标准库（安全排除）
        'unittest',
        'test',
        'tkinter',
        'pydoc',
        'doctest',
        'distutils',
        'turtle',
        'webbrowser',
        'http.server',
        'xmlrpc',
        'ensurepip',
        'idlelib',
        'curses',
        'venv',
    ],
    noarchive=False,
)

pyz = PYZ(a.pure, optimize=2)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='RealTimeTranslate',
    debug=False,
    bootloader_ignore_signals=False,
    strip=True,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=_os.path.join(_project_root, 'img', 'app.ico'),
)

# 过滤掉用不到的 DLL：opengl32sw（软渲染 20MB）、QtQuick/QML（11MB）
_EXCLUDE_DLLS = {'opengl32sw.dll', 'Qt6Quick.dll', 'Qt6Qml.dll', 'Qt6QmlMeta.dll',
                 'Qt6QmlModels.dll', 'Qt6QmlWorkerScript.dll', 'Qt6QmlBuiltins.dll',
                 'Qt6QuickControls2.dll', 'Qt6QuickControls2Impl.dll', 'Qt6QuickLayouts.dll',
                 'Qt6QuickTemplates2.dll', 'Qt6QuickTest.dll', 'Qt6QuickWidgets.dll',
                 'Qt6OpenGL.dll', 'Qt6OpenGLWidgets.dll', 'Qt6Svg.dll', 'Qt6SvgWidgets.dll',
                 'Qt6Network.dll', 'Qt6Sql.dll', 'Qt6Test.dll', 'Qt6Xml.dll',
                 'Qt6PrintSupport.dll', 'Qt6Pdf.dll', 'Qt6VirtualKeyboard.dll'}
a.binaries = [(n, p, t) for (n, p, t) in a.binaries
              if not any(n.endswith(d) for d in _EXCLUDE_DLLS) and '_avif' not in n]

# 过滤掉 PySide6 翻译文件（~60MB）—— 应用不使用 Qt 内置 i18n
a.datas = [(n, p, t) for (n, p, t) in a.datas
           if 'translations' not in n or not n.endswith('.qm')]

# 过滤掉无用 Qt 插件（~5MB）
_EXCLUDE_PLUGINS = {'sqldrivers', 'tls', 'geoservices', 'canbus', 'designer',
                    'sensors', 'webview', 'multimedia', 'renderers', 'sceneparsers',
                    'texttospeech', 'position', 'networkinformation', 'qmllint',
                    'qmltooling', 'assetimporters', 'geometryloaders', 'renderplugins',
                    'scxmldatamodel', 'vectorimageformats'}
a.binaries = [(n, p, t) for (n, p, t) in a.binaries
              if not any(f'plugins/{d}/' in n for d in _EXCLUDE_PLUGINS)]

# 过滤掉 imageformats 中多余的格式（保留 ico 和 svg 即可）
_EXCLUDE_IMG_FORMATS = {'qgif', 'qicns', 'qjp2', 'qjpeg', 'qmng', 'qpdf', 'qtga',
                        'qtiff', 'qwbmp', 'qwebp'}
a.binaries = [(n, p, t) for (n, p, t) in a.binaries
              if not any(n.endswith(f'{f}.dll') for f in _EXCLUDE_IMG_FORMATS)]

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=True,
    upx=True,
    upx_exclude=[],
    name='RealTimeTranslate',
)
