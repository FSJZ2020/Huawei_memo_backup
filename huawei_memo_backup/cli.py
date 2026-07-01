"""命令行入口。

用法示例：
    python -m huawei_memo_backup --cookie "..." --format md html pdf
    python -m huawei_memo_backup --config config.json
    python -m huawei_memo_backup            # 交互式选择格式 + 粘贴 Cookie
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from typing import Optional

from .backup import run_backup
from .exporters import SUPPORTED_FORMATS

logger = logging.getLogger("huawei_memo_backup")


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def _load_config(path: str) -> dict:
    if not os.path.exists(path):
        raise SystemExit(f"配置文件不存在：{path}")
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _normalize_cookie(cookie: str) -> str:
    """去掉换行等，避免粘贴时混入的空白破坏 Cookie。"""
    return " ".join(cookie.split()).strip()


def _read_cookie_from_file(path: str) -> str:
    with open(path, "r", encoding="utf-8") as fh:
        return _normalize_cookie(fh.read())


def _prompt_formats() -> list[str]:
    print("\n请选择要导出的格式（可多选，用空格或逗号分隔，直接回车表示全选）：")
    for i, fmt in enumerate(SUPPORTED_FORMATS, start=1):
        print(f"  {i}. {fmt}")
    raw = input("你的选择：").strip()
    if not raw:
        return list(SUPPORTED_FORMATS)
    chosen: list[str] = []
    for token in raw.replace(",", " ").split():
        if token.isdigit():
            idx = int(token) - 1
            if 0 <= idx < len(SUPPORTED_FORMATS):
                chosen.append(SUPPORTED_FORMATS[idx])
        elif token.lower() in SUPPORTED_FORMATS:
            chosen.append(token.lower())
    return chosen or list(SUPPORTED_FORMATS)


def _prompt_cookie() -> str:
    print(
        "\n[强烈建议] 在终端直接粘贴超长 Cookie 容易被截断，导致图片下载 403。\n"
        "推荐把完整 Cookie 存成一个文本文件，然后用 --cookie-file cookie.txt 运行。\n"
        "若仍要现在粘贴，请确保一次性粘贴完整（获取方法见 README）："
    )
    return _normalize_cookie(input("Cookie："))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="huawei_memo_backup",
        description="华为云空间备忘录备份工具：抓取网页端备忘录并导出为多种格式。",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--cookie", help="登录 cloud.huawei.com 后复制的 Cookie 字符串")
    parser.add_argument("--cookie-file", help="保存 Cookie 的文本文件路径")
    parser.add_argument("--config", help="JSON 配置文件路径（可写入 cookie/formats 等）")
    parser.add_argument(
        "-f",
        "--format",
        nargs="+",
        choices=SUPPORTED_FORMATS,
        metavar="FORMAT",
        help=f"导出格式，可多选：{', '.join(SUPPORTED_FORMATS)}（默认全部）",
    )
    parser.add_argument(
        "-o", "--output", default="output", help="输出目录（默认：output）"
    )
    parser.add_argument(
        "--no-attachments", action="store_true", help="不下载图片等附件"
    )
    parser.add_argument(
        "--no-todos", action="store_true", help="不导出待办事项"
    )
    parser.add_argument(
        "--interval", type=float, default=0.5, help="每条详情请求之间的间隔秒数（默认 0.5）"
    )
    parser.add_argument(
        "--pdf-font", default="", help="导出 PDF 时使用的中文 TTF 字体文件路径（可选）"
    )
    parser.add_argument(
        "-y", "--yes", action="store_true", help="非交互模式：不弹出任何提示"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="输出调试日志")
    return parser


def resolve_settings(args: argparse.Namespace) -> dict:
    """合并配置文件、命令行参数、交互输入，得到最终配置。"""
    config: dict = {}
    if args.config:
        config = _load_config(args.config)

    cookie = args.cookie or config.get("cookie") or os.environ.get("HUAWEI_CLOUD_COOKIE", "")
    if not cookie and args.cookie_file:
        cookie = _read_cookie_from_file(args.cookie_file)
    if not cookie and config.get("cookie_file"):
        cookie = _read_cookie_from_file(config["cookie_file"])

    formats = args.format or config.get("formats") or None

    output_dir = args.output if args.output != "output" else config.get("output_dir", args.output)

    download_attachments = config.get("download_attachments", True)
    if args.no_attachments:
        download_attachments = False

    include_todos = config.get("include_todos", True)
    if args.no_todos:
        include_todos = False

    interval = args.interval if args.interval != 0.5 else config.get("request_interval", 0.5)
    pdf_font = args.pdf_font or config.get("pdf_font", "")

    # 交互补全（非 -y 模式）
    if not args.yes:
        if not formats:
            formats = _prompt_formats()
        if not cookie:
            cookie = _prompt_cookie()

    if not formats:
        formats = list(SUPPORTED_FORMATS)

    return {
        "cookie": _normalize_cookie(cookie) if cookie else cookie,
        "formats": formats,
        "output_dir": output_dir,
        "download_attachments": download_attachments,
        "include_todos": include_todos,
        "request_interval": interval,
        "pdf_font": pdf_font,
    }


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    _setup_logging(args.verbose)

    settings = resolve_settings(args)

    if not settings["cookie"]:
        logger.error("缺少 Cookie。请通过 --cookie / --cookie-file / --config 提供，或在交互模式下粘贴。")
        return 2

    logger.info("导出格式：%s", ", ".join(settings["formats"]))
    logger.info("输出目录：%s", os.path.abspath(settings["output_dir"]))

    try:
        results = run_backup(
            cookie=settings["cookie"],
            output_dir=settings["output_dir"],
            formats=settings["formats"],
            download_attachments=settings["download_attachments"],
            include_todos=settings["include_todos"],
            request_interval=settings["request_interval"],
            pdf_font=settings["pdf_font"],
        )
    except Exception as exc:  # noqa: BLE001
        logger.error("备份失败：%s", exc)
        return 1

    total_files = sum(len(v) for v in results.values())
    logger.info("完成！共生成 %d 个文件，保存在：%s", total_files, os.path.abspath(settings["output_dir"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
