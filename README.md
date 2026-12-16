# RealTimeTranslate

Windows 桌面实时翻译工具 — 框选屏幕区域 → OCR 识别 → 翻译 → 悬浮窗显示结果。

## 技术栈

| 组件 | 技术 |
|------|------|
| UI 框架 | PySide6 |
| OCR 引擎 | Tesseract 5.5.0 + pytesseract |
| 翻译服务 | 有道 / 百度 / 阿里 / 腾讯 / 小牛 |
| 本地翻译 | NLLB-200-distilled-600M（INT8 量化，可选插件） |
| 截图 | mss |
| 打包 | PyInstaller |
| 安装包 | Inno Setup |
| 语言 | Python 3.12 |

## 功能

- **区域框选** — 拖拽框选屏幕任意区域进行实时翻译，启动时自动恢复上次选区
- **OCR 识别** — 中英文混合识别，支持图像预处理，后台预热降低首次识别延迟
- **多翻译渠道** — 5 个在线翻译服务，连续失败自动切换，渠道不可用时回退有道
- **本地翻译（可选插件）** — 离线翻译，模型后台预热；加载期间禁用开始按钮并显示加载动画
- **全局热键** — 一键开始/停止、重新框选
- **悬浮窗** — 半透明无边框结果窗口，始终置顶；固定高度，新条目淡入、超出上限时整体上滚
- **结果去重** — 相似度过滤，同一条目不会重复展示
- **系统托盘** — 最小化到托盘，后台运行
- **单实例运行** — 重复启动不会打开多个窗口，只恢复并激活已运行的窗口
- **LRU 缓存** — 200 条翻译缓存，避免重复请求

## 项目结构

```
translate/
├── main.py                  # 入口
├── main.spec                # PyInstaller 打包配置
├── build.bat                # 构建脚本（PyInstaller + Tesseract + 插件）
├── build_installer.bat      # 构建安装包（主安装包 + 可选模型安装包）
├── installer/               # Inno Setup 安装脚本
│   ├── RealTimeTranslate.iss
│   ├── RealTimeTranslateModel.iss
│   └── ChineseSimplified.isl
├── requirements.txt
├── img/
│   └── app.ico
├── ui/                      # 界面层
│   ├── main_window.py       # 主窗口（无边框、内嵌设置页）
│   ├── result_window.py     # 翻译结果悬浮窗（滚动 + 动画）
│   ├── result_entry.py      # 单条翻译结果气泡
│   ├── spinner_widget.py    # 加载中旋转指示器
│   ├── region_selector.py   # 屏幕区域框选
│   └── region_overlay.py    # 选区遮罩
├── core/                    # 核心逻辑
│   ├── app_controller.py    # 主控制器
│   ├── pipeline_worker.py   # OCR 工作线程
│   ├── capture.py           # 屏幕截图
│   └── ocr_engine.py        # OCR 识别引擎
├── translators/             # 翻译服务
│   ├── translator.py        # 基类 + 工厂函数
│   ├── translation_worker.py
│   ├── translation_cache.py # LRU 缓存
│   └── *_translator.py      # 在线渠道实现
├── plugins/                 # 插件（独立分发）
│   └── local_translator/    # 本地翻译 (NLLB)
│       ├── plugin.py
│       └── model/           # 模型文件（gitignore）
└── utils/                   # 工具
    ├── constants.py         # 常量与 resource_path()
    ├── settings_manager.py  # JSON 配置读写
    ├── hotkey_manager.py    # 全局热键
    └── ...
```

## 快速开始

```bash
# 安装依赖
pip install -r requirements.txt

# 运行
python main.py

# 打包（需 PYTHON_VENV / TESSERACT_SRC，默认使用 ../../tools/ 下的环境）
build.bat

# 构建安装包（需 Inno Setup 6.7+，默认使用 ../../tools/InnoSetup）
build_installer.bat
```

### 安装包

`dist_installer\` 下会生成：

- `RealTimeTranslate-Setup-<version>-x64.exe` — 主安装包（不含本地翻译模型）
- `RealTimeTranslate-Model-Setup-<version>-x64.exe` — 可选的本地翻译模型安装包；只有本地存在 `plugins\local_translator\model\model.bin` 时才会生成

主安装包默认选择“为所有用户安装”，默认路径为 `C:\Program Files\RealTimeTranslate`（需要管理员）；
启动时也可以改选“仅为我安装”（无需管理员，默认装到 `%LocalAppData%\Programs`）。
已安装旧版本时，安装程序会沿用旧版的安装范围和目录；如需切换到新的默认路径，请先卸载旧版本。
模型安装包需在安装主程序后运行，会自动沿用主程序的安装范围和安装目录；主程序卸载时会一并清理模型。
配置和日志仍保存在 `%AppData%\TranslateTool`，卸载主程序不会删除。
覆盖安装时如果检测到 RealTimeTranslate 正在运行，安装程序会先提示确认，确认后关闭旧实例并继续安装。

构建时默认查找 `..\..\tools\InnoSetup\ISCC.exe`，可用环境变量 `INNO_SETUP_DIR` 指定其他位置。`build_installer.bat nopyi` 会复用已有的 `dist_pkg`，跳过 PyInstaller 步骤。

### 本地翻译插件（可选）

模型文件较大，不在仓库内，可通过本地翻译模型安装包装到主程序目录下的 `plugins/local_translator/model/`，
也可以手动放到 `dist_pkg/RealTimeTranslate/plugins/local_translator/model/`。未放置模型时自动回退在线渠道；
主界面的渠道切换菜单只有在本地模型已安装时才会显示本地翻译，设置页仍保留该渠道；
打包版设置页的“获取模型”按钮会提示使用独立模型安装包。下载/转换脚本见 `plugins/local_translator/download_model.py`。

## License

MIT
