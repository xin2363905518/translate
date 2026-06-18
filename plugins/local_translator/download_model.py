#!/usr/bin/env python3
"""
NLLB-200-distilled-600M INT8 模型下载脚本

将 facebook/nllb-200-distilled-600M 下载并转换为 ctranslate2 INT8 量化格式，
供本地翻译插件使用。

用法:
    python download_model.py

目标目录:
    D:\\WorkSpace\\tools\\ctranslate2-models\\nllb-200-distilled-600M-int8

前置依赖（脚本会自动安装）:
    pip install ctranslate2 transformers sentencepiece huggingface_hub protobuf

注意:
    - 模型约 600MB（原始），INT8 量化后约 300MB
    - 下载 + 转换大约需要 5-15 分钟，取决于网络和 CPU
    - 需要约 2GB 临时磁盘空间
"""

from __future__ import annotations

import os as _os
import shutil
import subprocess
import sys
import time


_TARGET_DIR = _os.path.normpath(
    _os.path.join(
        _os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))),
        "..", "tools", "ctranslate2-models", "nllb-200-distilled-600M-int8",
    )
)
_MODEL_NAME = "facebook/nllb-200-distilled-600M"
_TEMP_DIR = _TARGET_DIR + "_tmp"


def _check_dependencies() -> list[str]:
    """检查并返回缺失的依赖包。"""
    required = {
        "ctranslate2": "ctranslate2",
        "transformers": "transformers",
        "sentencepiece": "sentencepiece",
        "huggingface_hub": "huggingface-hub",
    }
    missing = []
    for module, pkg in required.items():
        try:
            __import__(module)
        except ImportError:
            missing.append(pkg)
    return missing


def _install_dependencies(missing: list[str]) -> bool:
    """安装缺失的依赖。"""
    print(f"\n正在安装缺失的依赖: {' '.join(missing)}")
    try:
        subprocess.check_call(
            [sys.executable, "-m", "pip", "install"] + missing,
            stdout=sys.stdout, stderr=sys.stderr,
        )
        return True
    except subprocess.CalledProcessError:
        print("依赖安装失败，请手动执行:")
        print(f"  pip install {' '.join(missing)}")
        return False


def _download_tokenizer(target_dir: str) -> bool:
    """下载 NLLB tokenizer 文件到目标目录。"""
    print(f"\n[1/3] 下载 tokenizer ({_MODEL_NAME})...")
    try:
        from transformers import AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(_MODEL_NAME)
        tokenizer.save_pretrained(target_dir)
        print("  tokenizer 已保存到", target_dir)
        return True
    except Exception as e:
        print(f"  tokenizer 下载失败: {e}")
        return False


def _convert_model(target_dir: str) -> bool:
    """使用 ct2-transformers-converter 转换模型。"""
    print(f"\n[2/3] 转换模型为 ctranslate2 INT8 格式...")
    print(f"  源模型: {_MODEL_NAME}")
    print(f"  目标: {target_dir}")
    print("  (可能需要 5-15 分钟，请耐心等待...)")

    t0 = time.time()
    try:
        subprocess.check_call(
            [
                sys.executable, "-m", "ctranslate2.converters.transformers",
                "--model", _MODEL_NAME,
                "--output_dir", target_dir,
                "--quantization", "int8",
                "--force",
            ],
            stdout=sys.stdout, stderr=sys.stderr,
        )
        elapsed = time.time() - t0
        print(f"  转换完成，耗时 {elapsed:.0f}s")
        return True
    except subprocess.CalledProcessError as e:
        print(f"  转换失败: {e}")
        return False
    except Exception as e:
        print(f"  ct2-transformers-converter 不可用: {e}")
        print("  请确保已安装 ctranslate2: pip install ctranslate2")
        return False


def _verify(target_dir: str) -> bool:
    """验证模型目录内容。"""
    print(f"\n[3/3] 验证模型...")
    if not _os.path.isdir(target_dir):
        print(f"  错误: 目标目录不存在 ({target_dir})")
        return False

    files = _os.listdir(target_dir)
    has_model = any(fn.endswith(".bin") for fn in files)
    has_config = "config.json" in files
    has_tokenizer = any(
        fn in files for fn in ("tokenizer.json", "tokenizer_config.json",
                               "sentencepiece.bpe.model", "source.spm")
    )

    total_size = sum(
        _os.path.getsize(_os.path.join(target_dir, fn))
        for fn in files
        if _os.path.isfile(_os.path.join(target_dir, fn))
    )
    total_mb = total_size / (1024 * 1024)

    print(f"  文件数: {len(files)}, 大小: {total_mb:.1f} MB")
    print(f"  模型文件: {'[OK]' if has_model else '[FAIL]'}")
    print(f"  配置文件: {'[OK]' if has_config else '[FAIL]'}")
    print(f"  Tokenizer: {'[OK]' if has_tokenizer else '[FAIL]'}")

    if has_model and has_config:
        print(f"\n[OK] 模型验证通过！模型路径: {target_dir}")
        return True
    else:
        print(f"\n[FAIL] 模型验证失败，缺少必要文件")
        return False


def _test_inference(target_dir: str) -> bool:
    """快速推理测试。"""
    print("\n运行翻译测试...")
    try:
        import ctranslate2
        from transformers import AutoTokenizer

        translator = ctranslate2.Translator(target_dir, device="cpu")
        tokenizer = AutoTokenizer.from_pretrained(target_dir, src_lang="eng_Latn")

        text = "Hello, how are you?"
        encoded = tokenizer(text, return_tensors="pt", truncation=True)
        input_ids = encoded.input_ids[0].tolist()
        source_tokens = tokenizer.convert_ids_to_tokens(input_ids)
        tgt_prefix = tokenizer.convert_ids_to_tokens(
            [tokenizer.lang_code_to_id["zho_Hans"]]
        )

        results = translator.translate_batch(
            [source_tokens],
            target_prefix=[tgt_prefix],
            beam_size=1,
            max_decoding_length=128,
        )
        output = tokenizer.decode(
            tokenizer.convert_tokens_to_ids(results[0].hypotheses[0]),
            skip_special_tokens=True,
        )
        print(f"  输入: {text}")
        print(f"  输出: {output.strip()}")
        print("  [OK] 推理测试通过")
        return True
    except Exception as e:
        print(f"  推理测试失败: {e}")
        return False


def main() -> int:
    print("=" * 60)
    print("NLLB-200-distilled-600M 模型下载工具")
    print("=" * 60)
    print(f"\n目标目录: {_TARGET_DIR}")

    # 检查依赖
    missing = _check_dependencies()
    if missing:
        print(f"\n缺少依赖: {missing}")
        if not _install_dependencies(missing):
            return 1
        # 重新检查
        still_missing = _check_dependencies()
        if still_missing:
            print(f"依赖仍未安装: {still_missing}")
            return 1

    # 检查目标目录是否已存在
    if _os.path.isdir(_TARGET_DIR) and _verify(_TARGET_DIR):
        resp = input("\n模型已存在且完整。是否重新下载？[y/N] ").strip().lower()
        if resp != "y":
            print("跳过下载。")
            return 0
        shutil.rmtree(_TARGET_DIR)

    # 创建父目录
    _os.makedirs(_os.path.dirname(_TARGET_DIR), exist_ok=True)

    # Step 1: 下载 tokenizer（先放到临时目录，转换后再合并）
    tt_dir = _TEMP_DIR
    if _os.path.isdir(tt_dir):
        shutil.rmtree(tt_dir)
    _os.makedirs(tt_dir, exist_ok=True)

    if not _download_tokenizer(tt_dir):
        print("\n[FAIL] Tokenizer 下载失败")
        return 1

    # Step 2: 转换模型到目标目录
    if not _convert_model(_TARGET_DIR):
        # 清理失败的输出
        if _os.path.isdir(_TARGET_DIR):
            shutil.rmtree(_TARGET_DIR)
        return 1

    # 将 tokenizer 文件合并到目标目录
    for fn in _os.listdir(tt_dir):
        src = _os.path.join(tt_dir, fn)
        dst = _os.path.join(_TARGET_DIR, fn)
        if not _os.path.exists(dst):
            if _os.path.isfile(src):
                shutil.copy2(src, dst)
            elif _os.path.isdir(src):
                if not _os.path.exists(dst):
                    shutil.copytree(src, dst)
    shutil.rmtree(tt_dir)

    # Step 3: 验证
    if not _verify(_TARGET_DIR):
        return 1

    # 推理测试
    _test_inference(_TARGET_DIR)

    print("\n" + "=" * 60)
    print("下载完成！本地翻译插件可以使用了。")
    print(f"模型路径: {_TARGET_DIR}")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())
