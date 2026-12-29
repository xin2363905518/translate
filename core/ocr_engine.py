import logging
import os as _os
import sys
import tempfile
import threading
from pathlib import Path

from utils.constants import CONFIG_DIR_NAME, _PROJECT_ROOT

logger = logging.getLogger(__name__)

# ── 延迟导入 pytesseract / PIL ──────────────────────────
# 这两个库体量很大（合计 ~220MB），启动时加载会拖慢 3-4 秒。
# 延迟到首次 OCR 时才加载，让应用秒开。
_pytesseract = None

_ocr_temp_dir: Path | None = None
_ocr_temp_lock = threading.Lock()

MIN_WORD_CONFIDENCE = 15

_CJK_PUNCT = set("，。、；：！？（）【】《》〈〉「」『』“”‘’…—～·〃々〆〇")
_NO_SPACE_BEFORE = set(",.;:!?%)]}>") | _CJK_PUNCT
_NO_SPACE_AFTER = set("([{<") | set("（【《〈「『“‘")


def _is_cjk(ch: str) -> bool:
    code = ord(ch)
    return (
        0x3400 <= code <= 0x4DBF
        or 0x4E00 <= code <= 0x9FFF
        or 0xF900 <= code <= 0xFAFF
        or code == 0x3007
    )


def _needs_space(prev: str, cur: str) -> bool:
    a, b = prev[-1], cur[0]
    if b in _NO_SPACE_BEFORE or a in _NO_SPACE_AFTER:
        return False
    if _is_cjk(a) and _is_cjk(b):
        return False
    if _is_cjk(a) and b in _CJK_PUNCT:
        return False
    if a in _CJK_PUNCT or b in _CJK_PUNCT:
        return False
    return True


def _join_tokens(tokens: list[str]) -> str:
    """拼接一行内的 OCR token：中文之间不加空格，中英文之间保留空格。"""
    text = ""
    for token in tokens:
        token = token.strip()
        if not token:
            continue
        if text and _needs_space(text, token):
            text += " "
        text += token
    return text


def _build_ocr_blocks(data: dict) -> tuple[str, list[dict]]:
    """把 image_to_data 的 TSV 结果重组为按行整理的段落块。"""
    lines: dict[tuple[int, int, int], dict] = {}
    for i in range(len(data["text"])):
        word = str(data["text"][i]).strip()
        if not word:
            continue
        try:
            conf = int(float(data["conf"][i]))
        except (TypeError, ValueError):
            conf = 0
        if conf < MIN_WORD_CONFIDENCE:
            continue
        key = (
            int(data["block_num"][i]),
            int(data["par_num"][i]),
            int(data["line_num"][i]),
        )
        left = int(data["left"][i])
        top = int(data["top"][i])
        entry = lines.get(key)
        if entry is None:
            lines[key] = {"tokens": [(left, word)], "top": top, "left": left}
        else:
            entry["tokens"].append((left, word))
            entry["top"] = min(entry["top"], top)
            entry["left"] = min(entry["left"], left)

    paragraphs: dict[tuple[int, int], dict] = {}
    for (bnum, pnum, _lnum), line in sorted(lines.items()):
        line_tokens = [w for _, w in sorted(line["tokens"], key=lambda item: item[0])]
        line_text = _join_tokens(line_tokens).strip()
        if not line_text:
            continue
        pkey = (bnum, pnum)
        para = paragraphs.get(pkey)
        if para is None:
            paragraphs[pkey] = {
                "lines": [line_text],
                "top": line["top"],
                "left": line["left"],
            }
        else:
            para["lines"].append(line_text)
            para["top"] = min(para["top"], line["top"])
            para["left"] = min(para["left"], line["left"])

    ordered: list[tuple[int, int, str]] = []
    for para in paragraphs.values():
        text = "\n".join(para["lines"]).strip()
        if text:
            ordered.append((para["top"], para["left"], text))
    ordered.sort(key=lambda item: (item[0], item[1]))
    blocks = [{"text": text, "y": top} for top, _left, text in ordered]

    full_text = "\n".join(block["text"] for block in blocks)
    full_text = full_text.replace("\r\n", "\n").replace("\r", "\n")
    cleaned_lines = [line.strip() for line in full_text.split("\n")]
    cleaned_lines = [line for line in cleaned_lines if line]
    return "\n".join(cleaned_lines), blocks


def _probe_writable_dir(path: Path) -> bool:
    """测试目录能否创建并写入临时文件。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(prefix="ocr_probe_", dir=path, delete=True):
            pass
        return True
    except OSError:
        return False


def _prepare_ocr_temp_dir() -> Path:
    """准备 OCR 临时目录并应用到 tempfile。

    打包模式使用每用户可写的 %LOCALAPPDATA%\\TranslateTool\\temp，
    开发模式使用项目根目录下的 temp；首选目录不可写时回退到系统临时目录。
    """
    global _ocr_temp_dir
    if _ocr_temp_dir is not None:
        return _ocr_temp_dir

    with _ocr_temp_lock:
        if _ocr_temp_dir is not None:
            return _ocr_temp_dir

        if getattr(sys, "frozen", False):
            local_app_data = _os.environ.get("LOCALAPPDATA") or str(
                Path.home() / "AppData" / "Local"
            )
            preferred = Path(local_app_data) / CONFIG_DIR_NAME / "temp"
        else:
            preferred = Path(_PROJECT_ROOT) / "temp"

        fallback = Path(tempfile.gettempdir())
        candidates = [preferred]
        if fallback != preferred:
            candidates.append(fallback)

        for candidate in candidates:
            if _probe_writable_dir(candidate):
                tempfile.tempdir = str(candidate)
                _ocr_temp_dir = candidate
                if candidate != preferred:
                    logger.warning(
                        "OCR 临时目录不可写，使用回退目录: %s（首选: %s）",
                        candidate, preferred,
                    )
                else:
                    logger.debug("OCR 临时目录: %s", candidate)
                return candidate

        raise RuntimeError(
            f"OCR 临时目录不可用，请检查写权限: {preferred}"
        )


def _get_pytesseract():
    """延迟导入并配置 pytesseract，仅首次调用时加载。"""
    global _pytesseract
    if _pytesseract is None:
        import pytesseract
        _prepare_ocr_temp_dir()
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
        lang: str = "chi_sim+eng",
        psm: int = 3,
        oem: int = 1,
        enable_preprocessing: bool = True,
    ) -> None:
        self.lang = lang
        self.psm = psm
        self.oem = oem
        self.enable_preprocessing = enable_preprocessing

    def _preprocess(self, image) -> object:
        """轻量预处理：灰度 → 自动对比度 → 暗底反色 → 放大。"""
        from PIL import Image, ImageOps

        image = ImageOps.grayscale(image)
        image = ImageOps.autocontrast(image, cutoff=1)

        # 暗色界面（白字深底）转成浅底深字，Tesseract 识别更稳定
        hist = image.histogram()
        total = sum(hist)
        if total:
            acc = 0
            median = 128
            for value, count in enumerate(hist):
                acc += count
                if acc * 2 >= total:
                    median = value
                    break
            if median < 120:
                image = ImageOps.invert(image)

        # 屏幕文字通常较小：小选区放大 3 倍，其余放大 2 倍，并限制总尺寸
        width, height = image.size
        scale = 3.0 if min(width, height) < 150 else 2.0
        max_dim = max(width, height)
        if max_dim * scale > 3200:
            scale = max(1.0, 3200.0 / max_dim)
        if scale > 1.0:
            image = image.resize(
                (max(1, round(width * scale)), max(1, round(height * scale))),
                Image.Resampling.LANCZOS,
            )
        return image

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
        except OSError as e:
            temp_dir = _prepare_ocr_temp_dir()
            logger.error("OCR 临时文件读写失败（临时目录: %s）: %s", temp_dir, e)
            raise RuntimeError(
                f"OCR 临时文件读写失败（临时目录: {temp_dir}）: {e}"
            ) from e

        full_text, blocks = _build_ocr_blocks(data)

        if full_text:
            logger.debug("[DEBUG-ocr] 识别结果: text=%.150s, blocks=%d", full_text[:150], len(blocks))

        return full_text, blocks
