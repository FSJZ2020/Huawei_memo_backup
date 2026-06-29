"""备忘录正文解析。

华为备忘录的正文是一段带自定义标签（如 <hw_font>）的 HTML，图片通常以
占位文本/占位标签出现。这里负责把 HTML 转为可读纯文本，并尽量把图片占位
替换为对应的附件文件名。
"""

from __future__ import annotations

import html
import logging
import re
from typing import Optional

from bs4 import BeautifulSoup

from .models import Note

logger = logging.getLogger(__name__)

# 华为正文里常见的图片占位文本
_IMAGE_PLACEHOLDERS = ("图片", "[图片]", "image", "[image]")


def html_to_text(raw_html: str) -> str:
    """把备忘录 HTML 转为纯文本，尽量保留换行。"""
    if not raw_html:
        return ""
    text = html.unescape(raw_html)
    try:
        soup = BeautifulSoup(text, "html.parser")
    except Exception:  # noqa: BLE001 - 解析失败时退化为去标签
        return _strip_tags(text)

    # 块级标签转换成换行，避免所有文字粘连在一起
    for br in soup.find_all(["br"]):
        br.replace_with("\n")
    for block in soup.find_all(["p", "div", "li", "tr"]):
        block.append("\n")

    result = soup.get_text()
    return _normalize_whitespace(result)


def _strip_tags(text: str) -> str:
    return _normalize_whitespace(re.sub(r"<[^>]+>", "", text))


def _normalize_whitespace(text: str) -> str:
    text = text.replace("\u00a0", " ").replace("\xa0", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def apply_attachment_names(text: str, note: Note) -> str:
    """把正文里的图片占位文本，按顺序替换为附件文件名标记。"""
    if not note.attachments or not text:
        return text

    names = [a.name or f"附件{i + 1}" for i, a in enumerate(note.attachments)]
    counter = {"idx": 0}

    pattern = re.compile("|".join(re.escape(p) for p in _IMAGE_PLACEHOLDERS))

    def _replace(_match: re.Match[str]) -> str:
        idx = counter["idx"]
        if idx < len(names):
            counter["idx"] += 1
            return f"[图片: {names[idx]}]"
        return _match.group(0)

    return pattern.sub(_replace, text)


def parse_note(note: Note) -> Note:
    """把 Note 的 html_content 解析成 text_content，并处理图片占位。"""
    text = html_to_text(note.html_content)
    text = apply_attachment_names(text, note)
    note.text_content = text
    return note
