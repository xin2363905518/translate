# RealTimeTranslate

Windows 桌面实时翻译工具 — 框选屏幕区域 → OCR 识别 → 翻译 → 悬浮窗显示结果。

## 技术栈

| 组件 | 技术 |
|------|------|
| UI 框架 | PySide6 |
| OCR 引擎 | Tesseract 5.5.0 + pytesseract |
| 翻译服务 | 有道 / 百度 / 阿里 / 腾讯 / 小牛 |
| 截图 | mss |
| 打包 | PyInstaller |
| 语言 | Python 3.12 |

## 功能

- **区域框选** — 拖拽框选屏幕任意区域进行实时翻译
- **OCR 识别** — 中英文混合识别，支持图像预处理
- **多翻译渠道** — 5 个翻译服务，自动故障切换
- **全局热键** — 一键开始/停止、重新框选
- **悬浮窗** — 半透明无边框结果窗口，始终置顶
- **系统托盘** — 最小化到托盘，后台运行
- **LRU 缓存** — 200 条翻译缓存，避免重复请求

## 项目结构

```
translate/
├── main.py                  # 入口
├── main.spec                # PyInstaller 打包配置
├── build.bat                # 构建脚本
├── requirements.txt
├── img/
│   └── app.ico
├── ui/                      # 界面层
│   ├── main_window.py       # 主窗口（无边框、内嵌设置页）
│   ├── result_window.py     # 翻译结果悬浮窗
│   ├── region_selector.py   # 屏幕区域框选
│   └── region_overlay.py    # 选区遮罩
├── core/                    # 核心逻辑
│   ├── app_controller.py    # 主控制器
│   ├── pipeline_worker.py   # 截图→OCR→翻译流水线
│   ├── capture.py           # 屏幕截图
│   └── ocr_engine.py        # OCR 识别引擎
├── translators/             # 翻译服务
│   ├── translator.py        # 基类 + 工厂函数
│   ├── translation_worker.py
│   ├── translation_cache.py # LRU 缓存
│   └── *_translator.py      # 5 个渠道实现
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

# 打包
build.bat
```

## License

MIT
