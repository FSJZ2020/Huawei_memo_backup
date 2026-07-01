"""华为云空间备忘录客户端。

通过登录态 Cookie 调用 cloud.huawei.com 的私有接口抓取备忘录、待办与图片。

接口（均在真实账号上验证过）：
  - 列表：POST /notepad/simplenote/query    → noteList / taskList / discardList + startCursor
  - 分类：POST /notepad/notetag/query       → backLoglist（分类名、颜色）
  - 详情：POST /notepad/note/query          → content.html_content + attachments
  - 下载：GET  /proxy/v1/download/<enc>     → 附件二进制

注意：这些都是华为未公开的内部接口，随时可能变化；本工具仅用于备份你
自己账号下的数据。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Iterator, Optional
from urllib.parse import quote

import requests

from .models import Attachment, Note, Todo

logger = logging.getLogger(__name__)

BASE = "https://cloud.huawei.com"
LIST_URL = f"{BASE}/notepad/simplenote/query"
DETAIL_URL = f"{BASE}/notepad/note/query"
TAG_URL = f"{BASE}/notepad/notetag/query"
DOWNLOAD_BASE = f"{BASE}/proxy/v1/download/"

# 下载路径模板：kind / noteGuid / assetId / versionId 四个占位
DOWNLOAD_PATH_TMPL = (
    "/v2/dataSync/callback/v1/1001/kind/{kind}/record/{note_guid}"
    "/assets/{asset_id}/revisions/{version_id}"
)

DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Origin": BASE,
    "Referer": f"{BASE}/",
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
}


class HuaweiCloudError(RuntimeError):
    """调用华为云接口失败时抛出。"""


class HuaweiCloudClient:
    """封装华为云备忘录抓取逻辑。"""

    def __init__(
        self,
        cookie: str,
        request_interval: float = 0.5,
        timeout: int = 30,
    ) -> None:
        if not cookie or not cookie.strip():
            raise ValueError("Cookie 不能为空，请先登录 cloud.huawei.com 并复制 Cookie。")
        self.cookie = cookie.strip()
        self.request_interval = max(0.0, request_interval)
        self.timeout = timeout
        self.session = requests.Session()
        self.session.headers.update(DEFAULT_HEADERS)
        # 关键：把 Cookie 装进 cookie jar（带 domain），而不是钉成静态请求头。
        # 静态 Cookie 头会导致 /proxy 下载令牌服务校验失败（403）。
        self._load_cookies(self.cookie)
        # 由列表接口返回，详情/下载都需要
        self.start_cursor: str = ""

    def _load_cookies(self, cookie_str: str) -> None:
        for part in cookie_str.split(";"):
            part = part.strip()
            if "=" not in part:
                continue
            key, value = part.split("=", 1)
            key = key.strip()
            if key:
                self.session.cookies.set(
                    key, value.strip(), domain="cloud.huawei.com"
                )

    # ------------------------------------------------------------------ #
    # 底层请求
    # ------------------------------------------------------------------ #
    @staticmethod
    def _trace_id() -> str:
        return uuid.uuid4().hex

    def _post_json(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self.session.post(
                url, data=json.dumps(payload), timeout=self.timeout
            )
        except requests.RequestException as exc:
            raise HuaweiCloudError(f"请求 {url} 失败：{exc}") from exc

        if resp.status_code != 200:
            raise HuaweiCloudError(
                f"请求 {url} 返回 HTTP {resp.status_code}，"
                f"可能是 Cookie 失效或接口已变更。响应片段：{resp.text[:200]}"
            )

        text = resp.text.strip()
        if not text:
            raise HuaweiCloudError(f"请求 {url} 返回空响应，Cookie 可能已失效。")

        try:
            data = resp.json()
        except json.JSONDecodeError as exc:
            raise HuaweiCloudError(
                f"请求 {url} 返回的不是 JSON，通常意味着未登录或 Cookie 失效。"
                f"响应片段：{text[:200]}"
            ) from exc

        self._check_result(url, data)
        return data

    @staticmethod
    def _check_result(url: str, data: dict[str, Any]) -> None:
        """检查华为接口的 Result 业务码。"""
        result = data.get("Result")
        if isinstance(result, dict):
            code = str(result.get("code", "0"))
            desc = result.get("desc", "")
            # code "0" 且 desc 含 "not found" 属于单条资源问题，交由上层处理
            if code not in ("0", "200", "") and "success" not in desc.lower():
                raise HuaweiCloudError(
                    f"接口 {url} 返回业务错误：code={code} desc={desc}"
                    "（Cookie 失效、无权限或接口变更时常见）。"
                )

    def _sleep(self) -> None:
        if self.request_interval:
            time.sleep(self.request_interval)

    # ------------------------------------------------------------------ #
    # 列表：笔记 + 待办 + 回收站
    # ------------------------------------------------------------------ #
    def list_all(self) -> tuple[list[Note], list[Todo]]:
        """一次拉取全部笔记与待办。"""
        payload = {"guids": "", "traceId": self._trace_id()}
        data = self._post_json(LIST_URL, payload)
        self.start_cursor = str(data.get("startCursor") or "")
        rsp = data.get("rspInfo") or {}

        note_items = rsp.get("noteList")
        if note_items is None:
            raise HuaweiCloudError(
                "列表接口未返回 noteList 字段，接口结构可能已变更。"
                f"实际顶层字段：{list(data.keys())}，rspInfo 字段：{list(rsp.keys())}"
            )

        notes = [self._parse_note_summary(it) for it in note_items]
        notes = [n for n in notes if n.guid]

        todos = [self._parse_todo(it) for it in (rsp.get("taskList") or [])]
        todos = [t for t in todos if t.body or t.guid]

        logger.info("获取到 %d 条笔记、%d 条待办。", len(notes), len(todos))
        return notes, todos

    @staticmethod
    def _load_data(item: dict[str, Any]) -> dict[str, Any]:
        raw = item.get("data")
        if isinstance(raw, str):
            try:
                return json.loads(raw)
            except json.JSONDecodeError:
                return {}
        if isinstance(raw, dict):
            return raw
        return {}

    def _parse_note_summary(self, item: dict[str, Any]) -> Note:
        data = self._load_data(item)
        guid = str(data.get("guid") or item.get("guid") or "")
        return Note(
            guid=guid,
            kind=str(item.get("kind") or "newnote"),
            note_guid=str(item.get("noteGuid") or ""),
            title=str(data.get("title") or ""),
            created=data.get("created") or data.get("createTime"),
            modified=data.get("modified") or data.get("modifyTime"),
            tag_id=str(data.get("tag_id") or ""),
            fold_id=str(data.get("fold_id") or ""),
            favorite=bool(data.get("favorite")),
            has_attachment=bool(data.get("has_attachment")),
            has_todo=bool(data.get("has_todo")),
            raw_summary={"item": item, "data": data},
        )

    def _parse_todo(self, item: dict[str, Any]) -> Todo:
        data = self._load_data(item)
        return Todo(
            guid=str(data.get("guid") or item.get("guid") or ""),
            body=str(data.get("mBody") or ""),
            completed=bool(data.get("mComplete")),
            created=data.get("mOrdinaDate") or data.get("mCreatedTime"),
            modified=data.get("mModifiedTime"),
            due_date=data.get("mDueDate"),
            reminder_time=data.get("mReminderTime"),
            importance=int(data.get("mImportance") or 0),
            raw=data,
        )

    # ------------------------------------------------------------------ #
    # 分类标签
    # ------------------------------------------------------------------ #
    def fetch_tags(self) -> dict[str, dict[str, str]]:
        """返回 {guid: {"name":..., "color":...}} 的分类映射。"""
        try:
            data = self._post_json(TAG_URL, {"traceId": self._trace_id()})
        except HuaweiCloudError as exc:
            logger.warning("获取分类失败（忽略）：%s", exc)
            return {}
        rsp = data.get("rspInfo") or {}
        tags: dict[str, dict[str, str]] = {}
        for item in rsp.get("backLoglist") or []:
            d = self._load_data(item)
            content = d.get("content") if isinstance(d.get("content"), dict) else d
            guid = str(content.get("guid") or item.get("guid") or "")
            name = str(content.get("name") or "")
            if guid and name:
                tags[guid] = {"name": name, "color": str(content.get("color") or "")}
        logger.info("获取到 %d 个分类。", len(tags))
        return tags

    # ------------------------------------------------------------------ #
    # 笔记详情
    # ------------------------------------------------------------------ #
    def fetch_note_detail(self, note: Note) -> Note:
        """根据 guid + kind 拉取正文与附件，回填到 note。"""
        payload = {
            "ctagNoteInfo": "",
            "startCursor": self.start_cursor,
            "guid": note.guid,
            "kind": note.kind or "newnote",
            "traceId": self._trace_id(),
        }
        data = self._post_json(DETAIL_URL, payload)
        rsp = data.get("rspInfo")
        if not isinstance(rsp, dict) or not rsp:
            result = data.get("Result") or {}
            raise HuaweiCloudError(
                f"笔记 {note.guid} 详情为空（kind={note.kind}）：{result}"
            )

        detail_raw = rsp.get("data")
        detail: dict[str, Any] = {}
        if isinstance(detail_raw, str):
            try:
                detail = json.loads(detail_raw)
            except json.JSONDecodeError:
                detail = {}
        elif isinstance(detail_raw, dict):
            detail = detail_raw
        note.raw_detail = detail

        content = detail.get("content")
        if isinstance(content, dict):
            note.html_content = str(
                content.get("html_content") or content.get("content") or ""
            )
            if not note.title:
                note.title = str(content.get("title") or "")
        elif isinstance(content, str):
            note.html_content = content

        note.attachments = self._parse_attachments(rsp.get("attachments"), note)
        return note

    @staticmethod
    def _parse_attachments(raw_list: Any, note: Note) -> list[Attachment]:
        if not isinstance(raw_list, list):
            return []
        out: list[Attachment] = []
        for f in raw_list:
            if not isinstance(f, dict):
                continue
            usage = str(f.get("usage") or f.get("name") or "")
            out.append(
                Attachment(
                    name=usage,
                    asset_id=str(f.get("assetId") or ""),
                    version_id=str(f.get("versionId") or ""),
                    kind=note.kind,
                    note_guid=note.guid,
                    resource_type=int(f.get("resourceType") or 0),
                    resource_length=int(f.get("resourceLength") or 0),
                    is_original="_original." in usage,
                    raw=f,
                )
            )
        return out

    def iter_notes_with_detail(self, notes: list[Note]) -> Iterator[Note]:
        """依次拉取每条笔记的详情。"""
        total = len(notes)
        for idx, note in enumerate(notes, start=1):
            try:
                self.fetch_note_detail(note)
            except HuaweiCloudError as exc:
                logger.warning("拉取笔记 %s 详情失败：%s", note.guid, exc)
            logger.info("[%d/%d] %s", idx, total, note.display_title)
            yield note
            self._sleep()

    # ------------------------------------------------------------------ #
    # 附件下载
    # ------------------------------------------------------------------ #
    def _download_url(self, att: Attachment) -> str:
        path = DOWNLOAD_PATH_TMPL.format(
            kind=att.kind,
            note_guid=att.note_guid,
            asset_id=att.asset_id,
            version_id=att.version_id,
        )
        return DOWNLOAD_BASE + quote(path, safe="")

    # 下载请求附带的头，与网页端前端保持一致
    _DOWNLOAD_HEADERS = {
        "x-hw-client-mode": "frontend",
        "x-hw-os-brand": "Web",
    }

    def download_attachment(self, att: Attachment, dest_path: str) -> bool:
        """下载单个附件到指定路径，成功返回 True。"""
        if not att.downloadable:
            return False
        url = self._download_url(att)
        headers = dict(self._DOWNLOAD_HEADERS)
        headers["x-hw-trace-id"] = self._trace_id()
        try:
            resp = self.session.get(
                url, headers=headers, timeout=self.timeout, stream=True
            )
            resp.raise_for_status()
        except requests.HTTPError as exc:
            if resp is not None and resp.status_code == 403:
                self._warn_403_once()
            else:
                logger.warning("下载附件 %s 失败：%s", att.name, exc)
            return False
        except requests.RequestException as exc:
            logger.warning("下载附件 %s 失败：%s", att.name, exc)
            return False
        with open(dest_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    fh.write(chunk)
        att.local_path = dest_path
        return True

    _warned_403 = False

    def _warn_403_once(self) -> None:
        if HuaweiCloudClient._warned_403:
            logger.warning("下载附件失败：403 Forbidden（已忽略后续同类提示）。")
            return
        HuaweiCloudClient._warned_403 = True
        logger.warning(
            "下载图片 403 Forbidden：登录会话可能已过期（图片下载的令牌服务校验较严）。\n"
            "  → 请重新登录 cloud.huawei.com，复制最新的完整 Cookie 存成 cookie.txt，\n"
            "    再运行 python -m huawei_memo_backup --cookie-file cookie.txt"
        )
