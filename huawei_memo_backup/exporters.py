"""多格式导出器。

支持把备忘录列表导出为：json / txt / md / html / pdf。
每种格式对应一个 Exporter 类，通过 ``get_exporter`` 按名称获取。
"""

from __future__ import annotations

import html
import json
import logging
import os
from datetime import datetime
from typing import Iterable, Optional

from .models import Note

logger = logging.getLogger(__name__)

SUPPORTED_FORMATS = ("json", "txt", "md", "html", "pdf")


def _fmt_time(dt: Optional[datetime]) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S") if dt else "未知时间"


def _unique_path(directory: str, base: str, ext: str) -> str:
    """在目录下生成不重名的文件路径。"""
    candidate = os.path.join(directory, f"{base}.{ext}")
    if not os.path.exists(candidate):
        return candidate
    i = 2
    while True:
        candidate = os.path.join(directory, f"{base}_{i}.{ext}")
        if not os.path.exists(candidate):
            return candidate
        i += 1


class BaseExporter:
    """导出器基类。"""

    name = ""

    def __init__(self, output_dir: str) -> None:
        self.output_dir = output_dir
        os.makedirs(output_dir, exist_ok=True)

    def export(self, notes: list[Note]) -> list[str]:
        """导出全部备忘录，返回生成的文件路径列表。"""
        raise NotImplementedError


class JsonExporter(BaseExporter):
    """导出为单个 JSON 文件（含原始与解析后数据）。"""

    name = "json"

    def export(self, notes: list[Note]) -> list[str]:
        path = os.path.join(self.output_dir, "notes.json")
        payload = {
            "exported_at": datetime.now().isoformat(),
            "count": len(notes),
            "notes": [n.to_dict() for n in notes],
        }
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
        return [path]


class TxtExporter(BaseExporter):
    """每条备忘录导出为一个 .txt 文件。"""

    name = "txt"

    def export(self, notes: list[Note]) -> list[str]:
        paths: list[str] = []
        for note in notes:
            path = _unique_path(self.output_dir, note.safe_filename(), "txt")
            lines = [
                note.display_title,
                "=" * 40,
                f"创建时间：{_fmt_time(note.created_dt)}",
                f"修改时间：{_fmt_time(note.modified_dt)}",
            ]
            if note.attachments:
                names = "、".join(a.name or "未命名" for a in note.attachments)
                lines.append(f"附件：{names}")
            lines.append("")
            lines.append(note.text_content)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(lines).rstrip() + "\n")
            paths.append(path)
        return paths


class MarkdownExporter(BaseExporter):
    """每条备忘录导出为一个 .md 文件。"""

    name = "md"

    def export(self, notes: list[Note]) -> list[str]:
        paths: list[str] = []
        for note in notes:
            path = _unique_path(self.output_dir, note.safe_filename(), "md")
            parts = [f"# {note.display_title}", ""]
            parts.append(f"> 创建：{_fmt_time(note.created_dt)}　|　修改：{_fmt_time(note.modified_dt)}")
            if note.folder:
                parts.append(f">")
                parts.append(f"> 分类：{note.folder}")
            parts.append("")
            parts.append(note.text_content or "")
            if note.attachments:
                parts.append("")
                parts.append("## 附件")
                for a in note.attachments:
                    if a.local_path:
                        rel = os.path.relpath(a.local_path, self.output_dir).replace("\\", "/")
                        parts.append(f"![{a.name or '附件'}]({rel})")
                    else:
                        parts.append(f"- {a.name or '未命名附件'}")
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("\n".join(parts).rstrip() + "\n")
            paths.append(path)
        return paths


class HtmlExporter(BaseExporter):
    """导出为单个 HTML 文件，带简单样式，方便浏览全部备忘录。"""

    name = "html"

    _CSS = """
    body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
           max-width: 820px; margin: 0 auto; padding: 24px; color: #222;
           background: #fafafa; line-height: 1.7; }
    h1 { text-align: center; }
    .note { background: #fff; border: 1px solid #e5e5e5; border-radius: 10px;
            padding: 18px 22px; margin: 18px 0; box-shadow: 0 1px 3px rgba(0,0,0,.05); }
    .note h2 { margin: 0 0 6px; font-size: 1.15rem; }
    .meta { color: #888; font-size: .82rem; margin-bottom: 10px; }
    .content { white-space: pre-wrap; word-break: break-word; }
    .attachments { margin-top: 12px; }
    .attachments img { max-width: 100%; border-radius: 6px; margin: 6px 0; }
    .toc a { display: block; color: #2a6; text-decoration: none; padding: 2px 0; }
    """

    def export(self, notes: list[Note]) -> list[str]:
        path = os.path.join(self.output_dir, "notes.html")
        blocks: list[str] = []
        toc: list[str] = []
        for i, note in enumerate(notes):
            anchor = f"note-{i}"
            toc.append(f'<a href="#{anchor}">{html.escape(note.display_title)}</a>')
            blocks.append(self._render_note(note, anchor))

        document = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>华为备忘录备份（{len(notes)} 条）</title>
<style>{self._CSS}</style>
</head>
<body>
<h1>华为备忘录备份</h1>
<p style="text-align:center;color:#888;">共 {len(notes)} 条　导出于 {datetime.now():%Y-%m-%d %H:%M}</p>
<div class="toc note">{''.join(toc)}</div>
{''.join(blocks)}
</body>
</html>
"""
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(document)
        return [path]

    def _render_note(self, note: Note, anchor: str) -> str:
        meta = f"创建：{_fmt_time(note.created_dt)}　|　修改：{_fmt_time(note.modified_dt)}"
        if note.folder:
            meta += f"　|　分类：{html.escape(note.folder)}"
        attach_html = ""
        if note.attachments:
            items = []
            for a in note.attachments:
                if a.local_path:
                    rel = os.path.relpath(a.local_path, self.output_dir).replace("\\", "/")
                    items.append(f'<img src="{html.escape(rel)}" alt="{html.escape(a.name)}">')
                else:
                    items.append(f"<div>📎 {html.escape(a.name or '未命名附件')}</div>")
            attach_html = f'<div class="attachments">{"".join(items)}</div>'
        return (
            f'<div class="note" id="{anchor}">'
            f"<h2>{html.escape(note.display_title)}</h2>"
            f'<div class="meta">{meta}</div>'
            f'<div class="content">{html.escape(note.text_content)}</div>'
            f"{attach_html}"
            f"</div>"
        )


class PdfExporter(BaseExporter):
    """导出为单个 PDF 文件（支持中文）。"""

    name = "pdf"

    def __init__(self, output_dir: str, font: str = "") -> None:
        super().__init__(output_dir)
        self.font = font

    def export(self, notes: list[Note]) -> list[str]:
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import (
                Paragraph,
                SimpleDocTemplate,
                Spacer,
            )
        except ImportError as exc:
            raise RuntimeError(
                "导出 PDF 需要安装 reportlab：pip install reportlab"
            ) from exc

        font_name = self._register_font()
        path = os.path.join(self.output_dir, "notes.pdf")
        doc = SimpleDocTemplate(
            path,
            pagesize=A4,
            leftMargin=18 * mm,
            rightMargin=18 * mm,
            topMargin=18 * mm,
            bottomMargin=18 * mm,
            title="华为备忘录备份",
        )
        styles = getSampleStyleSheet()
        title_style = ParagraphStyle(
            "NoteTitle", parent=styles["Heading2"], fontName=font_name, fontSize=14, spaceAfter=4
        )
        meta_style = ParagraphStyle(
            "NoteMeta", parent=styles["Normal"], fontName=font_name, fontSize=8,
            textColor="#888888", spaceAfter=6,
        )
        body_style = ParagraphStyle(
            "NoteBody", parent=styles["Normal"], fontName=font_name, fontSize=10.5, leading=16,
        )

        story = [Paragraph("华为备忘录备份", title_style), Spacer(1, 8)]
        for note in notes:
            story.append(Paragraph(self._escape(note.display_title), title_style))
            meta = f"创建：{_fmt_time(note.created_dt)} | 修改：{_fmt_time(note.modified_dt)}"
            story.append(Paragraph(self._escape(meta), meta_style))
            body = self._escape(note.text_content).replace("\n", "<br/>")
            if body.strip():
                story.append(Paragraph(body, body_style))
            if note.attachments:
                names = "、".join(a.name or "未命名" for a in note.attachments)
                story.append(Paragraph(self._escape(f"附件：{names}"), meta_style))
            story.append(Spacer(1, 14))

        doc.build(story)
        return [path]

    @staticmethod
    def _escape(text: str) -> str:
        return (
            text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
        )

    def _register_font(self) -> str:
        """注册一个支持中文的字体，返回字体名。

        优先使用 reportlab 自带的 CID 字体（无需外部字体文件），
        若用户指定了字体文件则使用该 TTF。
        """
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont

        if self.font and os.path.exists(self.font):
            try:
                pdfmetrics.registerFont(TTFont("UserFont", self.font))
                return "UserFont"
            except Exception as exc:  # noqa: BLE001
                logger.warning("注册指定字体 %s 失败：%s，改用内置中文字体。", self.font, exc)

        # reportlab 内置的中文 CID 字体，无需外部文件
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont

        for cid in ("STSong-Light", "STSongStd-Light"):
            try:
                pdfmetrics.registerFont(UnicodeCIDFont(cid))
                return cid
            except Exception:  # noqa: BLE001
                continue
        logger.warning("未能注册中文字体，PDF 中的中文可能无法显示。")
        return "Helvetica"


def get_exporter(fmt: str, output_dir: str, pdf_font: str = "") -> BaseExporter:
    """按格式名返回对应导出器实例。"""
    fmt = fmt.lower().strip()
    if fmt == "json":
        return JsonExporter(output_dir)
    if fmt == "txt":
        return TxtExporter(output_dir)
    if fmt == "md":
        return MarkdownExporter(output_dir)
    if fmt == "html":
        return HtmlExporter(output_dir)
    if fmt == "pdf":
        return PdfExporter(output_dir, font=pdf_font)
    raise ValueError(f"不支持的导出格式：{fmt}（支持：{', '.join(SUPPORTED_FORMATS)}）")
