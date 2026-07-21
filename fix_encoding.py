#!/usr/bin/env python3
"""
fix_encoding.py — 将已生成的错误编码 report.json / storyboard.json 修复为 UTF-8。

用法:
    # 修复单个文件 (原地覆盖)
    python fix_encoding.py outputs/reports/video_report.json

    # 修复单个文件 (输出到新路径)
    python fix_encoding.py input.json -o fixed.json

    # 批量修复目录下所有 JSON
    python fix_encoding.py outputs/reports/ --batch

    # 预览模式 (不写入，仅报告)
    python fix_encoding.py outputs/reports/ --batch --dry-run

特性:
    - 自动检测编码 (UTF-8, UTF-16 LE/BE, GBK, Latin-1)
    - 使用 chardet 增强检测 (如已安装)
    - BOM 字节自动剥离
    - 输出始终为 UTF-8 without BOM
    - 支持 --backup 选项保留原始文件
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Optional

ENCODINGS_TO_TRY: list[str] = [
    "utf-8",
    "utf-16",
    "utf-16-le",
    "utf-16-be",
    "gbk",
    "gb2312",
    "gb18030",
    "latin-1",
]


def detect_and_read(path: Path) -> tuple[str, str]:
    """Try multiple encodings and return (encoding_name, decoded_text).

    Args:
        path: File path.

    Returns:
        (encoding_used, decoded_content).

    Raises:
        ValueError: If no encoding can decode the file.
    """
    raw_bytes = path.read_bytes()

    # Strip BOM if present
    if raw_bytes[:2] == b"\xff\xfe":
        raw_bytes = raw_bytes[2:]
    elif raw_bytes[:2] == b"\xfe\xff":
        raw_bytes = raw_bytes[2:]
    elif raw_bytes[:3] == b"\xef\xbb\xbf":
        raw_bytes = raw_bytes[3:]

    # Try chardet first if available
    try:
        import chardet

        result = chardet.detect(raw_bytes)
        if result and result.get("encoding") and result.get("confidence", 0) > 0.7:
            detected = result["encoding"]
            try:
                text = raw_bytes.decode(detected)
                return (detected, text)
            except (UnicodeDecodeError, LookupError):
                pass
    except ImportError:
        pass

    # Fallback: try encodings in order
    for enc in ENCODINGS_TO_TRY:
        try:
            text = raw_bytes.decode(enc)
            return (enc, text)
        except (UnicodeDecodeError, LookupError):
            continue

    raise ValueError(f"无法解码文件: {path} (尝试了 {ENCODINGS_TO_TRY})")


def fix_file(
    input_path: Path,
    output_path: Optional[Path] = None,
    backup: bool = False,
    dry_run: bool = False,
) -> dict[str, str]:
    """Fix encoding of a single JSON file.

    Args:
        input_path: Source file.
        output_path: Output path (default: overwrite input).
        backup: Keep .bak copy of original.
        dry_run: Report only, don't write.

    Returns:
        {"input": str, "output": str, "encoding": str, "status": str}
    """
    output_path = output_path or input_path

    enc, text = detect_and_read(input_path)

    # Validate JSON
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        return {
            "input": str(input_path),
            "output": str(output_path),
            "encoding": enc,
            "status": f"SKIP — 非法 JSON: {e}",
        }

    # Re-serialize as UTF-8
    fixed = json.dumps(data, ensure_ascii=False, indent=2, default=str)

    if dry_run:
        return {
            "input": str(input_path),
            "output": str(output_path),
            "encoding": enc,
            "status": f"DRY-RUN — 将从 {enc} 转为 utf-8 ({len(fixed)} 字符)",
        }

    # Backup
    if backup and input_path.exists():
        bak_path = input_path.with_suffix(input_path.suffix + ".bak")
        input_path.rename(bak_path)

    # Write UTF-8
    output_path.write_text(fixed, encoding="utf-8")

    return {
        "input": str(input_path),
        "output": str(output_path),
        "encoding": enc,
        "status": f"OK — {enc} → utf-8 ({len(fixed)} 字符)",
    }


def batch_fix(
    directory: Path,
    pattern: str = "*.json",
    backup: bool = False,
    dry_run: bool = False,
) -> list[dict[str, str]]:
    """Fix all JSON files in a directory.

    Args:
        directory: Target directory.
        pattern: Glob pattern (default: *.json).
        backup: Keep .bak copies.
        dry_run: Report only.

    Returns:
        List of result dicts.
    """
    results: list[dict[str, str]] = []
    files = sorted(directory.rglob(pattern))
    for fp in files:
        if fp.suffix == ".bak":
            continue
        result = fix_file(fp, backup=backup, dry_run=dry_run)
        results.append(result)
    return results


# ═══════════════════════════════════════════════════════════════════════════
# CLI
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="修复错误编码的 JSON 文件为 UTF-8",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python fix_encoding.py report.json
  python fix_encoding.py report.json -o fixed.json --backup
  python fix_encoding.py outputs/reports/ --batch
  python fix_encoding.py outputs/reports/ --batch --dry-run
        """,
    )
    parser.add_argument(
        "path", help="输入文件路径或目录 (使用 --batch 时)"
    )
    parser.add_argument(
        "-o", "--output", default=None,
        help="输出文件路径 (默认覆盖原文件)"
    )
    parser.add_argument(
        "--batch", action="store_true",
        help="批量处理目录下所有 JSON 文件"
    )
    parser.add_argument(
        "--pattern", default="*.json",
        help="批量模式的 glob pattern (默认: *.json)"
    )
    parser.add_argument(
        "--backup", action="store_true",
        help="保留原始文件为 .bak"
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="仅报告，不写入"
    )

    args = parser.parse_args()
    path = Path(args.path)

    if args.batch:
        if not path.is_dir():
            print(f"错误: {path} 不是目录", file=sys.stderr)
            sys.exit(1)
        results = batch_fix(
            path,
            pattern=args.pattern,
            backup=args.backup,
            dry_run=args.dry_run,
        )
    else:
        if not path.exists():
            print(f"错误: 文件不存在: {path}", file=sys.stderr)
            sys.exit(1)
        output = Path(args.output) if args.output else None
        results = [fix_file(path, output_path=output, backup=args.backup, dry_run=args.dry_run)]

    # Print summary
    ok = sum(1 for r in results if r["status"].startswith("OK"))
    skip = sum(1 for r in results if "SKIP" in r["status"])
    dry = sum(1 for r in results if "DRY-RUN" in r["status"])

    for r in results:
        print(f"[{r['status'].split(' — ')[0]}] {Path(r['input']).name}  ({r['encoding']})")

    print(f"\n总计: {ok} 修复, {skip} 跳过, {dry} 预览")
