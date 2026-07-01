"""数据模型定义。

将华为云返回的原始 JSON 归一化为统一的 Note / Todo / Attachment 对象，
供解析器和各个导出器使用。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional, Union

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t]')


def _to_datetime(ts: Optional[int]) -> Optional[datetime]:
    """把华为返回的时间戳（秒或毫秒）转换为本地 datetime。"""
    if ts is None:
        return None
    try:
        value = int(ts)
    except (TypeError, ValueError):
        return None
    if value <= 0:
        return None
    # 大于 10^12 视为毫秒级时间戳
    if value > 1_000_000_000_000:
        value = value / 1000
    try:
        return datetime.fromtimestamp(value)
    except (OverflowError, OSError, ValueError):
        return None


@dataclass
class Attachment:
    """备忘录中的附件（通常是图片）。

    下载所需的关键字段为 kind + note_guid + asset_id + version_id，
    用于拼出 /proxy/v1/download 的下载路径。
    """

    name: str = ""
    asset_id: str = ""
    version_id: str = ""
    kind: str = ""
    note_guid: str = ""
    resource_type: int = 0
    resource_length: int = 0
    hash: str = ""
    is_original: bool = False
    local_path: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def downloadable(self) -> bool:
        return bool(self.asset_id and self.version_id and self.note_guid and self.kind)


# content_blocks 中的一个块：("text", 文本) 或 ("image", Attachment)
ContentBlock = tuple[str, Union[str, Attachment]]


@dataclass
class Note:
    """一条归一化后的备忘录。"""

    guid: str
    kind: str = "newnote"
    note_guid: str = ""
    title: str = ""
    html_content: str = ""
    text_content: str = ""
    created: Optional[int] = None
    modified: Optional[int] = None
    folder: str = ""
    tag_id: str = ""
    fold_id: str = ""
    favorite: bool = False
    has_attachment: bool = False
    has_todo: bool = False
    attachments: list[Attachment] = field(default_factory=list)
    # 有序的图文块，供导出器还原图文混排顺序
    content_blocks: list[ContentBlock] = field(default_factory=list)
    # 保留原始数据，方便排查网页端到底返回了什么
    raw_summary: dict[str, Any] = field(default_factory=dict)
    raw_detail: dict[str, Any] = field(default_factory=dict)

    @property
    def created_dt(self) -> Optional[datetime]:
        return _to_datetime(self.created)

    @property
    def modified_dt(self) -> Optional[datetime]:
        return _to_datetime(self.modified)

    @property
    def display_title(self) -> str:
        """用于展示的标题：没有标题时取正文首行。"""
        if self.title.strip():
            return self.title.strip().splitlines()[0][:50]
        first_line = (self.text_content or "").strip().splitlines()
        if first_line:
            return first_line[0][:50]
        return "无标题"

    def safe_filename(self, max_len: int = 60) -> str:
        """生成可用作文件名的安全字符串（不含扩展名）。"""
        base = _INVALID_FILENAME_CHARS.sub("_", self.display_title).strip().strip(".")
        base = re.sub(r"\s+", " ", base)
        if not base:
            base = "无标题"
        if len(base) > max_len:
            base = base[:max_len].rstrip()
        return base

    def to_dict(self) -> dict[str, Any]:
        """转成可 JSON 序列化的字典。"""
        return {
            "guid": self.guid,
            "kind": self.kind,
            "title": self.title,
            "folder": self.folder,
            "favorite": self.favorite,
            "created": self.created,
            "modified": self.modified,
            "created_readable": self.created_dt.isoformat() if self.created_dt else None,
            "modified_readable": self.modified_dt.isoformat() if self.modified_dt else None,
            "text_content": self.text_content,
            "html_content": self.html_content,
            "attachments": [
                {
                    "name": a.name,
                    "asset_id": a.asset_id,
                    "version_id": a.version_id,
                    "resource_type": a.resource_type,
                    "resource_length": a.resource_length,
                    "hash": a.hash,
                    "is_original": a.is_original,
                    "local_path": a.local_path,
                }
                for a in self.attachments
            ],
        }


@dataclass
class Todo:
    """一条待办事项（来自列表接口的 taskList）。"""

    guid: str = ""
    body: str = ""
    completed: bool = False
    created: Optional[int] = None
    modified: Optional[int] = None
    due_date: Optional[int] = None
    reminder_time: Optional[int] = None
    importance: int = 0
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def modified_dt(self) -> Optional[datetime]:
        return _to_datetime(self.modified)

    @property
    def reminder_dt(self) -> Optional[datetime]:
        return _to_datetime(self.reminder_time)

    def to_dict(self) -> dict[str, Any]:
        return {
            "guid": self.guid,
            "body": self.body,
            "completed": self.completed,
            "importance": self.importance,
            "created": self.created,
            "modified": self.modified,
            "due_date": self.due_date,
            "reminder_time": self.reminder_time,
            "reminder_readable": self.reminder_dt.isoformat() if self.reminder_dt else None,
        }
