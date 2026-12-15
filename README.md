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
- **LRU 缓存** — 200 条翻译缓存，避免重复请求

## 项目结构

```
translate/
├── main.py                  # 入口
├── main.spec                # PyInstaller 打包配置
├── build.bat                # 构建脚本（PyInstaller + Tesseract + 插件）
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
```

### 本地翻译插件（可选）

模型文件较大，不在仓库内。将模型放到 `plugins/local_translator/model/` 即可启用本地翻译，
打包后对应 `dist_pkg/RealTimeTranslate/plugins/local_translator/model/`。
下载/转换脚本见 `plugins/local_translator/download_model.py`；未放置模型时使用在线渠道。

## License

MIT
