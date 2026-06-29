"""备份流程编排：抓取 -> 解析 -> 下载附件 -> 多格式导出。"""

from __future__ import annotations

import logging
import os
from typing import Optional

from .client import HuaweiCloudClient
from .exporters import get_exporter
from .models import Note
from .parser import parse_note

logger = logging.getLogger(__name__)


def _safe_attachment_name(note: Note, index: int, attachment_name: str) -> str:
    base = note.safe_filename(max_len=30)
    ext = os.path.splitext(attachment_name)[1] or ".jpg"
    return f"{base}_{index + 1}{ext}"


def run_backup(
    cookie: str,
    output_dir: str,
    formats: list[str],
    download_attachments: bool = True,
    request_interval: float = 0.5,
    pdf_font: str = "",
) -> dict[str, list[str]]:
    """执行一次完整备份。

    返回 {格式: [生成的文件路径...]} 的字典。
    """
    os.makedirs(output_dir, exist_ok=True)
    client = HuaweiCloudClient(cookie=cookie, request_interval=request_interval)

    notes: list[Note] = []
    attachments_dir = os.path.join(output_dir, "attachments")

    for note in client.iter_notes(with_detail=True):
        parse_note(note)
        if download_attachments and note.attachments:
            os.makedirs(attachments_dir, exist_ok=True)
            for idx, att in enumerate(note.attachments):
                if not att.url:
                    continue
                filename = _safe_attachment_name(note, idx, att.name or "")
                dest = os.path.join(attachments_dir, filename)
                if client.download_attachment(att, dest):
                    logger.info("已下载附件：%s", filename)
        notes.append(note)

    if not notes:
        logger.warning("没有抓取到任何备忘录，请检查 Cookie 是否有效。")

    results: dict[str, list[str]] = {}
    for fmt in formats:
        try:
            exporter = get_exporter(fmt, output_dir, pdf_font=pdf_font)
            paths = exporter.export(notes)
            results[fmt] = paths
            logger.info("已导出 %s：%d 个文件。", fmt, len(paths))
        except Exception as exc:  # noqa: BLE001 - 单一格式失败不应中断其余格式
            logger.error("导出格式 %s 失败：%s", fmt, exc)
            results[fmt] = []

    return results
