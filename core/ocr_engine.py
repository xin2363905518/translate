import logging
import os as _os
import sys

from utils.constants import _PROJECT_ROOT

logger = logging.getLogger(__name__)

# ── 延迟导入 pytesseract / PIL ──────────────────────────
# 这两个库体量很大（合计 ~220MB），启动时加载会拖慢 3-4 秒。
# 延迟到首次 OCR 时才加载，让应用秒开。
_pytesseract = None


def _get_pytesseract():
    """延迟导入并配置 pytesseract，仅首次调用时加载。"""
    global _pytesseract
    if _pytesseract is None:
        import pytesseract
        if getattr(sys, "frozen", False):
            base = _os.path.dirname(sys.executable)
            pytesseract.pytesseract.tesseract_cmd = _os.path.join(
                base, "tesseract", "tesseract.exe"
            )
        else:
            # 开发模式：按优先级查找 tesseract
            # 1) TESSERACT_CMD 环境变量  2) 项目同级 tools 目录  3) 系统 PATH
            _tesseract_cmd = _os.environ.get("TESSERACT_CMD")
            if not _tesseract_cmd:
                _candidate = _os.path.normpath(
                    _os.path.join(_PROJECT_ROOT, "..", "..", "tools", "tesseract", "tesseract.exe")
                )
                if _os.path.isfile(_candidate):
                    _tesseract_cmd = _candidate
                else:
                    _tesseract_cmd = "tesseract"
            pytesseract.pytesseract.tesseract_cmd = _tesseract_cmd

        # 预填充 tesseract 版本缓存：pytesseract 内置的 get_tesseract_version()
        # 用 subprocess.check_output 调 --version，在 PyInstaller windowed
        # 模式下会弹出短暂的控制台窗口。这里我们自己跑一次，带上 SW_HIDE。
        _warm_tesseract_version_cache(pytesseract.pytesseract.tesseract_cmd)

        _pytesseract = pytesseract
    return _pytesseract


def _warm_tesseract_version_cache(tesseract_cmd: str) -> None:
    """以隐藏窗口方式调用 tesseract --version，填充 @run_once 缓存。"""
    import subprocess
    from packaging.version import parse as _parse
    from pytesseract.pytesseract import get_tesseract_version as _gtv

    try:
        si = subprocess.STARTUPINFO()
        si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        si.wShowWindow = subprocess.SW_HIDE
        output = subprocess.check_output(
            [tesseract_cmd, "--version"],
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            startupinfo=si,
        )
        raw = output.decode("utf-8", errors="replace")
        # 版本号在 "tesseract 5.5.0" 中，取第二段第一个数字串
        import re
        m = re.search(r'tesseract\s+(\S+)', raw)
        version_str = m.group(1) if m else "5.0.0"
        _gtv._result = _parse(version_str)
        logger.debug("Tesseract 版本: %s (缓存已预热)", version_str)
    except Exception:
        # 回退：硬编码一个足够高的版本号，跳过最低版本校验即可
        _gtv._result = _parse("5.5.0")
        logger.debug("Tesseract 版本检查失败，使用默认版本号 5.5.0")


class OcrEngine:
    def __init__(
        self,
        lang: str = "eng+chi_sim",
        psm: int = 3,
        oem: int = 1,
        enable_preprocessing: bool = True,
    ) -> None:
        self.lang = lang
        self.psm = psm
        self.oem = oem
        self.enable_preprocessing = enable_preprocessing

    def _preprocess(self, image) -> object:
        """预处理管线：灰度 → 对比度 → 锐化 → 去噪 → 放大 → 二值化"""
        from PIL import Image, ImageFilter, ImageOps

        # 1. 灰度化
        image = ImageOps.grayscale(image)
        # 2. 自动对比度 —— 拉伸直方图，增强明暗对比
        image = ImageOps.autocontrast(image)
        # 3. 锐化 —— 增强文字边缘，让字符轮廓更清晰
        image = image.filter(ImageFilter.UnsharpMask(radius=2, percent=150, threshold=3))
        # 4. 中值滤波去噪 —— 去除椒盐噪点，同时抚平锐化产生的过锐颗粒
        image = image.filter(ImageFilter.MedianFilter(size=3))
        # 5. 小图放大 —— Tesseract 在字符高度 30px+ 时效果最佳
        min_dim = min(image.size)
        if min_dim < 300 and min_dim > 0:
            scale = min(3.0, 300.0 / min_dim)
            new_size = (int(image.width * scale), int(image.height * scale))
            image = image.resize(new_size, Image.Resampling.LANCZOS)
        # 6. Otsu 二值化 —— 自动阈值转纯黑白，LSTM 引擎在二值图上识别率最高
        image = self._otsu_binarize(image)
        return image

    @staticmethod
    def _otsu_binarize(image) -> object:
        """Otsu 算法：遍历 256 级灰度，找到使类间方差最大的阈值，将图像转为纯黑白。"""
        hist = image.histogram()
        total = sum(hist)
        sum_all = sum(i * h for i, h in enumerate(hist))
        sum_b = 0
        w_b = 0
        max_variance = 0
        best_threshold = 128
        for t in range(256):
            w_b += hist[t]
            if w_b == 0:
                continue
            w_f = total - w_b
            if w_f == 0:
                break
            sum_b += t * hist[t]
            mean_b = sum_b / w_b
            mean_f = (sum_all - sum_b) / w_f
            variance = w_b * w_f * (mean_b - mean_f) ** 2
            if variance > max_variance:
                max_variance = variance
                best_threshold = t
        return image.point(lambda x: 255 if x > best_threshold else 0)

    def recognize(self, image: object) -> str:
        """OCR 识别，返回完整文本（兼容旧接口）。"""
        text, _ = self.recognize_blocks(image)
        return text

    def recognize_blocks(self, image: object) -> tuple[str, list[dict]]:
        """OCR 识别并按位置分块。

        使用 image_to_data 获取每个词的坐标，按 block_num
        分组后按 Y 坐标从上到下排序。一次 OCR 调用同时返回
        完整文本和分块列表，不增加耗时。

        Returns:
            (完整文本, 块列表)
            块列表: [{"text": "OK", "y": 50}, ...]  按 Y 升序排列
        """
        if self.enable_preprocessing:
            image = self._preprocess(image)

        pytesseract = _get_pytesseract()
        try:
            data = pytesseract.image_to_data(
                image,
                lang=self.lang,
                config=f"--psm {self.psm} --oem {self.oem}",
                output_type=pytesseract.Output.DICT,
            )
        except pytesseract.TesseractError as e:
            logger.error("OCR 识别失败: %s", e)
            return "", []

        # 按 block_num 分组，记录每块的文字和最小 Y 坐标
        blocks_map: dict[int, dict] = {}
        for i in range(len(data["text"])):
            word = data["text"][i].strip()
            if not word:
                continue
            conf = data["conf"][i]
            if isinstance(conf, str):
                conf = int(conf) if conf != "-1" else 0
            if conf < 30:
                continue

            bnum = data["block_num"][i]
            y = data["top"][i]
            entry = blocks_map.get(bnum)
            if entry is None:
                blocks_map[bnum] = {"text_parts": [word], "y": y}
            else:
                entry["text_parts"].append(word)
                if y < entry["y"]:
                    entry["y"] = y

        # 构建按 Y 排序的块列表
        blocks: list[dict] = []
        for info in blocks_map.values():
            text = " ".join(info["text_parts"]).strip()
            if text:
                blocks.append({"text": text, "y": info["y"]})
        blocks.sort(key=lambda b: b["y"])

        # 完整文本（用于相似度去重）
        full_text = "\n".join(b["text"] for b in blocks)

        # 清理空白行
        full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
        lines = [line.strip() for line in full_text.split("\n")]
        lines = [line for line in lines if line]

        if full_text:
            logger.debug("[DEBUG-ocr] 识别结果: text=%.150s, blocks=%d", full_text[:150], len(blocks))

        return "\n".join(lines), blocks
