"""华为云空间备忘录客户端。

通过登录态 Cookie 调用 cloud.huawei.com 的私有接口抓取备忘录。

涉及的两个核心接口（均为 POST，JSON body）：
  - 列表：https://cloud.huawei.com/notepad/simplenote/query
  - 详情：https://cloud.huawei.com/notepad/note/query

注意：这些都是华为未公开的内部接口，随时可能变化；本工具仅用于备份你
自己账号下的数据。
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Iterator, Optional

import requests

from .models import Attachment, Note

logger = logging.getLogger(__name__)

LIST_URL = "https://cloud.huawei.com/notepad/simplenote/query"
DETAIL_URL = "https://cloud.huawei.com/notepad/note/query"

DEFAULT_HEADERS = {
    "Content-Type": "application/json",
    "Accept": "application/json, text/plain, */*",
    "Origin": "https://cloud.huawei.com",
    "Referer": "https://cloud.huawei.com/",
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
        headers = dict(DEFAULT_HEADERS)
        headers["Cookie"] = self.cookie
        self.session.headers.update(headers)

    # ------------------------------------------------------------------ #
    # 底层请求
    # ------------------------------------------------------------------ #
    @staticmethod
    def _trace_id() -> str:
        return uuid.uuid4().hex

    def _post(self, url: str, payload: dict[str, Any]) -> dict[str, Any]:
        try:
            resp = self.session.post(
                url, data=json.dumps(payload), timeout=self.timeout
            )
        except requests.RequestException as exc:  # 网络层异常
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
            # 多半是被重定向到了登录页（返回 HTML）
            raise HuaweiCloudError(
                f"请求 {url} 返回的不是 JSON，通常意味着未登录或 Cookie 失效。"
                f"响应片段：{text[:200]}"
            ) from exc

        self._check_business_code(url, data)
        return data

    @staticmethod
    def _check_business_code(url: str, data: dict[str, Any]) -> None:
        """检查华为接口的业务返回码。"""
        # 不同接口字段不完全一致，尽量宽松地探测错误码。
        code = data.get("code")
        if code is None:
            rsp = data.get("rspInfo")
            if isinstance(rsp, dict):
                code = rsp.get("code")
        if code not in (None, 0, "0", 200, "200"):
            msg = data.get("msg") or data.get("message") or ""
            raise HuaweiCloudError(
                f"接口 {url} 返回业务错误码 {code} {msg}（Cookie 失效或无权限时常见）。"
            )

    def _sleep(self) -> None:
        if self.request_interval:
            time.sleep(self.request_interval)

    # ------------------------------------------------------------------ #
    # 业务接口
    # ------------------------------------------------------------------ #
    def list_note_summaries(self) -> list[dict[str, Any]]:
        """获取所有备忘录的概要列表（标题、guid、时间等）。"""
        payload = {"guids": "", "traceId": self._trace_id()}
        data = self._post(LIST_URL, payload)
        rsp = data.get("rspInfo") or {}
        note_list = rsp.get("noteList")
        if note_list is None:
            raise HuaweiCloudError(
                "列表接口未返回 noteList 字段，接口结构可能已变更。"
                f"实际返回的顶层字段：{list(data.keys())}"
            )
        logger.info("共获取到 %d 条备忘录概要。", len(note_list))
        return note_list

    @staticmethod
    def _parse_summary(item: dict[str, Any]) -> Note:
        """把列表项解析为 Note（仅含概要信息）。"""
        raw = item.get("data")
        data: dict[str, Any] = {}
        if isinstance(raw, str):
            try:
                data = json.loads(raw)
            except json.JSONDecodeError:
                data = {}
        elif isinstance(raw, dict):
            data = raw

        guid = data.get("guid") or item.get("guid") or ""
        title = data.get("title") or ""
        note = Note(
            guid=str(guid),
            title=str(title),
            created=data.get("created") or data.get("createTime"),
            modified=data.get("modified") or data.get("modifyTime"),
            folder=str(data.get("folder") or data.get("tag") or ""),
            favorite=bool(data.get("favorite") or data.get("top") or False),
            raw_summary={"item": item, "data": data},
        )
        return note

    def fetch_note_detail(self, note: Note) -> Note:
        """根据 guid 拉取备忘录正文与附件，回填到传入的 Note。"""
        payload = {
            "guid": note.guid,
            "ctagNoteInfo": "",
            "ctagNoteTag": "",
            "startCursor": "",
            "traceId": self._trace_id(),
        }
        data = self._post(DETAIL_URL, payload)
        rsp = data.get("rspInfo") or {}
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
            note.html_content = (
                content.get("html_content")
                or content.get("htmlContent")
                or content.get("content")
                or ""
            )
        elif isinstance(content, str):
            note.html_content = content

        # 标题可能在详情里更完整
        if not note.title:
            note.title = str(detail.get("title") or "")

        note.attachments = self._parse_attachments(detail.get("fileList"))
        return note

    @staticmethod
    def _parse_attachments(file_list: Any) -> list[Attachment]:
        if not isinstance(file_list, list):
            return []
        attachments: list[Attachment] = []
        for f in file_list:
            if not isinstance(f, dict):
                continue
            url = ""
            for key in ("url", "downloadUrl", "downloadURL", "path", "fileUrl"):
                value = f.get(key)
                if isinstance(value, str) and value.startswith("http"):
                    url = value
                    break
            attachments.append(
                Attachment(
                    name=str(f.get("name") or f.get("fileName") or ""),
                    file_id=str(f.get("fileId") or f.get("id") or f.get("guid") or ""),
                    url=url,
                    mime=str(f.get("mime") or f.get("type") or ""),
                    raw=f,
                )
            )
        return attachments

    def iter_notes(self, with_detail: bool = True) -> Iterator[Note]:
        """遍历所有备忘录，逐条返回（默认拉取正文详情）。"""
        summaries = self.list_note_summaries()
        total = len(summaries)
        for idx, item in enumerate(summaries, start=1):
            note = self._parse_summary(item)
            if not note.guid:
                logger.warning("第 %d 条备忘录缺少 guid，已跳过。", idx)
                continue
            if with_detail:
                try:
                    self.fetch_note_detail(note)
                except HuaweiCloudError as exc:
                    logger.warning("拉取备忘录 %s 详情失败：%s", note.guid, exc)
                self._sleep()
            logger.info("[%d/%d] %s", idx, total, note.display_title)
            yield note

    # ------------------------------------------------------------------ #
    # 附件下载
    # ------------------------------------------------------------------ #
    def download_attachment(self, attachment: Attachment, dest_path: str) -> bool:
        """下载单个附件到指定路径，成功返回 True。"""
        if not attachment.url:
            return False
        try:
            resp = self.session.get(attachment.url, timeout=self.timeout, stream=True)
            resp.raise_for_status()
        except requests.RequestException as exc:
            logger.warning("下载附件 %s 失败：%s", attachment.name, exc)
            return False
        with open(dest_path, "wb") as fh:
            for chunk in resp.iter_content(chunk_size=8192):
                if chunk:
                    fh.write(chunk)
        attachment.local_path = dest_path
        return True
