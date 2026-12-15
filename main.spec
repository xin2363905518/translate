# -*- mode: python ; coding: utf-8 -*-
import os as _os

from PyInstaller.utils.hooks import collect_all, collect_data_files

_project_root = _os.path.dirname(SPEC)

# 本地翻译插件（plugins/local_translator）在运行时通过 importlib 动态加载，
# PyInstaller 无法静态发现其依赖，这里显式收集；插件缺失时不影响程序启动。
_plugin_hiddenimports = []
_plugin_datas = []
_plugin_binaries = []

for _pkg in (
    "ctranslate2",
    "tokenizers",
    "sentencepiece",
    "langdetect",
    "huggingface_hub",
    "google.protobuf",
):
    _datas, _binaries, _hidden = collect_all(_pkg)
    _plugin_datas += _datas
    _plugin_binaries += _binaries
    _plugin_hiddenimports += _hidden

# transformers 只收集 tokenizer 所需模块：NLLB tokenizer 通过 AutoTokenizer
# 动态导入，PyTorch 模型代码不需要（可避免打包 ~500MB 的 torch）。
_plugin_hiddenimports += [
    "transformers",
    "transformers.models.auto.tokenization_auto",
    "transformers.models.auto.configuration_auto",
    "transformers.models.auto.auto_mappings",
    "transformers.models.nllb.tokenization_nllb",
    "transformers.models.nllb.tokenization_nllb_fast",
    "transformers.models.nllb.configuration_nllb",
    "transformers.tokenization_utils",
    "transformers.tokenization_utils_base",
    "transformers.tokenization_utils_fast",
    "transformers.tokenization_utils_sentencepiece",
    "transformers.tokenization_utils_tokenizers",
    "transformers.tokenization_python",
    "transformers.convert_slow_tokenizer",
    "transformers.dynamic_module_utils",
    "transformers.utils.import_utils",
]
_plugin_datas += collect_data_files("transformers")

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=_plugin_binaries,
    datas=[('img/app.ico', 'img')] + _plugin_datas,
    hiddenimports=[
        'PySide6.QtCore',
        'PySide6.QtGui',
        'PySide6.QtWidgets',
        'mss',
        'pytesseract',
        'httpx',
        'PIL',
    ] + _plugin_hiddenimports,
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
        # 本地翻译只使用 ctranslate2 + tokenizer，不打包 PyTorch
        'torch',
        'torchvision',
        'torchaudio',
        'torchgen',
        'functorch',
        'triton',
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
