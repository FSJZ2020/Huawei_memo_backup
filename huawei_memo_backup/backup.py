"""备份流程编排：抓取 -> 分类映射 -> 详情/下载附件 -> 解析 -> 多格式导出。"""

from __future__ import annotations

import logging
import os

from .client import HuaweiCloudClient
from .exporters import get_exporter
from .models import Attachment, Note
from .parser import parse_note

logger = logging.getLogger(__name__)


def _attachment_filename(note: Note, index: int, att: Attachment) -> str:
    base = note.safe_filename(max_len=30)
    ext = os.path.splitext(att.name)[1] or ".jpg"
    return f"{base}_{index + 1}{ext}"


def _map_folder(note: Note, tags: dict[str, dict[str, str]]) -> str:
    for key in (note.tag_id, note.fold_id):
        if key and key in tags:
            return tags[key]["name"]
    return ""


def run_backup(
    cookie: str,
    output_dir: str,
    formats: list[str],
    download_attachments: bool = True,
    include_todos: bool = True,
    request_interval: float = 0.5,
    pdf_font: str = "",
) -> dict[str, list[str]]:
    """执行一次完整备份，返回 {格式: [生成文件路径...]}。"""
    os.makedirs(output_dir, exist_ok=True)
    client = HuaweiCloudClient(cookie=cookie, request_interval=request_interval)

    notes, todos = client.list_all()
    tags = client.fetch_tags()
    attachments_dir = os.path.join(output_dir, "attachments")

    for note in client.iter_notes_with_detail(notes):
        note.folder = _map_folder(note, tags)
        if download_attachments and note.attachments:
            os.makedirs(attachments_dir, exist_ok=True)
            for idx, att in enumerate(note.attachments):
                if not att.downloadable:
                    continue
                # 手写涂鸦的 .txt 矢量数据不下载，只下图片/附件本体
                if att.name.lower().endswith(".txt"):
                    continue
                filename = _attachment_filename(note, idx, att)
                dest = os.path.join(attachments_dir, filename)
                if client.download_attachment(att, dest):
                    logger.info("已下载附件：%s", filename)
        parse_note(note)

    if not include_todos:
        todos = []

    if not notes and not todos:
        logger.warning("没有抓取到任何数据，请检查 Cookie 是否有效。")

    results: dict[str, list[str]] = {}
    for fmt in formats:
        try:
            exporter = get_exporter(fmt, output_dir, pdf_font=pdf_font)
            paths = exporter.export(notes, todos)
            results[fmt] = paths
            logger.info("已导出 %s：%d 个文件。", fmt, len(paths))
        except Exception as exc:  # noqa: BLE001
            logger.error("导出格式 %s 失败：%s", fmt, exc)
            results[fmt] = []

    return results
