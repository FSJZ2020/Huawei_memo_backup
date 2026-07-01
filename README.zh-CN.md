# 华为备忘录备份工具 · HuaweiMemoBackup

**语言 / Language：[English](README.md) | 简体中文**

> 从华为云空间网页端（[cloud.huawei.com](https://cloud.huawei.com)）抓取你自己的备忘录，并一键导出为 **TXT / Markdown / HTML / JSON / PDF**（可自由选择格式）。

纯 Python 实现，依赖极少，开箱即用。适合在换机、迁移笔记、长期归档时把备忘录完整备份到本地。

---

## 特性

- 📥 抓取华为云空间里的全部**笔记 + 待办事项**（标题、正文、创建/修改时间、分类、收藏）
- 🖼️ **自动下载原图**并在笔记中**按原顺序还原图文混排**（文字与图片穿插的位置正确）
- 🧩 多格式导出，**导出时可任意选择**：
  - `json` —— 结构化数据（笔记 + 待办 + 分类、含原始字段），便于二次处理
  - `txt` / `md` —— 每条笔记一个文件、**按分类分文件夹**；文件的创建/修改时间会**同步成笔记的原始时间**，方便在文件管理器里直接排序
  - `html` —— 笔记页带**按创建/修改时间正倒序排序**按钮，待办页可按原始顺序正倒序；内联图片
  - `pdf` —— 图文混排，**英文用 Times-Roman、中文内置字体**；`notes.pdf` 以标题生成书签大纲、按修改时间倒序排列
- 🔐 通过浏览器登录态 Cookie 鉴权，**数据只在你本机处理**，不上传任何第三方服务器

---

## 安装

需要 Python 3.9+。

```bash
git clone https://github.com/<your-name>/HuaweiMemoBackup.git
cd HuaweiMemoBackup
pip install -r requirements.txt
```

> 国内网络安装较慢时，可加清华镜像：
> `pip install -i https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt`

---

## 获取 Cookie（关键步骤）

华为云空间没有公开导出接口，本工具复用你在浏览器里的登录态。请按下面步骤拿到 Cookie：

1. 在手机上开启备忘录云同步：**设置 → 华为账号 → 云空间 → 打开「备忘录」同步开关**，等待同步完成。
2. 电脑浏览器打开 [https://cloud.huawei.com](https://cloud.huawei.com) 并登录，点击进入 **备忘录**，确认能看到你的笔记。
3. 按 `F12` 打开开发者工具，切到 **Network（网络）** 面板。
4. 在页面上随便点开一条备忘录，让它发起请求；在请求列表里找到 `simplenote/query` 或 `note/query` 这类请求。
5. 点击该请求 → **Headers（标头）** → 找到 **Request Headers** 里的 `Cookie:` 字段，**完整复制**它后面的一长串内容。
6. **把复制的内容保存成一个文本文件**（例如 `cookie.txt`，一行即可），运行时用 `--cookie-file cookie.txt`。

> 💡 Cookie 很长，用 `--cookie-file cookie.txt` 从文件读取通常比在终端里直接粘贴更省心（避免个别终端把超长字符串换行/截断）；但两种方式都能正常工作，工具会自动清理粘贴时混入的空白。
>
> ⚠️ Cookie 等同于你的登录凭证，**请勿分享给他人或提交到代码仓库**（`cookie.txt` 已在 `.gitignore` 中）。Cookie 会过期，失效后重新复制即可。

---

## 使用方法

### 方式一：交互式（最简单）

直接运行，按提示选择格式、粘贴 Cookie：

```bash
python -m huawei_memo_backup
```

### 方式二：命令行参数

```bash
# 导出为 Markdown、HTML、PDF 三种格式到 output 目录
python -m huawei_memo_backup --cookie "粘贴你的Cookie" -f md html pdf

# 把 Cookie 存到文件里，导出全部格式
python -m huawei_memo_backup --cookie-file cookie.txt
```

### 方式三：配置文件

复制 `config.example.json` 为 `config.json` 并填入 Cookie：

```json
{
  "cookie": "你的Cookie",
  "output_dir": "output",
  "formats": ["json", "md", "html", "txt", "pdf"],
  "download_attachments": true,
  "request_interval": 0.5,
  "pdf_font": ""
}
```

然后运行：

```bash
python -m huawei_memo_backup --config config.json -y
```

### 常用参数

| 参数 | 说明 |
| --- | --- |
| `--cookie` | 直接传入 Cookie 字符串 |
| `--cookie-file` | 从文件读取 Cookie |
| `--config` | 指定 JSON 配置文件 |
| `-f, --format` | 选择导出格式（可多选）：`json txt md html pdf` |
| `-o, --output` | 输出目录，默认 `output` |
| `--no-attachments` | 不下载图片附件 |
| `--no-todos` | 不导出待办事项 |
| `--interval` | 每条详情请求间隔秒数，默认 `0.5`，避免请求过快 |
| `--pdf-font` | 自定义 PDF 中文字体（TTF 文件路径），不填用内置字体 |
| `-y, --yes` | 非交互模式，不弹任何提示 |
| `-v, --verbose` | 输出调试日志 |

也可以用环境变量提供 Cookie：`HUAWEI_CLOUD_COOKIE`。

---

## 输出目录结构

```
output/
├── attachments/            # 自动下载的原图/附件（所有格式共用）
│   └── 某条笔记_1.jpg
├── json/
│   └── notes.json          # 笔记 + 待办 + 分类的结构化数据（合在一起）
├── html/
│   ├── notes.html          # 笔记单页浏览版（目录 + 内联图片）
│   └── 待办清单.html        # 待办单独一页
├── pdf/
│   ├── notes.pdf           # 笔记 PDF（图文混排）
│   └── 待办清单.pdf         # 待办单独一份
├── md/
│   ├── <分类>/某条笔记.md    # 每条笔记一个 md，按分类分文件夹（无分类归「未分类」）
│   └── 待办清单.md          # 待办放在 md/ 根下
└── txt/
    ├── <分类>/某条笔记.txt
    └── 待办清单.txt
```

- **json**：笔记与待办合在一个文件里。
- **html / pdf**：笔记与待办各拆成两份。
- **md / txt**：每条笔记按华为备忘录里的分类归到 `md/<分类>/`、`txt/<分类>/` 下；待办清单放在 `md/`、`txt/` 目录根部。

---

## 工作原理

工具调用华为云空间的内部接口（需登录态 Cookie），流程如下：

| 用途 | 接口 |
| --- | --- |
| 列表（笔记 + 待办） | `POST /notepad/simplenote/query` → `noteList` / `taskList` / `startCursor` |
| 分类标签 | `POST /notepad/notetag/query` |
| 笔记详情 | `POST /notepad/note/query`（需传 `guid` + 该笔记的 `kind` + `startCursor`） |
| 图片下载 | `GET /proxy/v1/download/<编码路径>`（用详情返回的 `assetId`/`versionId` 拼出） |

1. 列表接口一次返回全部笔记与待办；每条笔记带 `kind`（`note` 旧格式 / `newnote` 新格式）。
2. 详情接口返回正文 `html_content`（`<element type="Text"/Attachment">` 结构，中文为 `&#xxxxx;` 数字实体）与附件元数据。
3. 解析器按 element 顺序还原图文；图片经 `/proxy/v1/download` 下载原图。

> 这些是华为**未公开**的私有接口，可能随时调整。如果抓取失败，多半是 Cookie 失效或接口变更。建议先用 `-f json -v` 跑一遍，查看 `notes.json` 里的原始字段（`raw_summary` / `raw_detail`）排查问题。

---

## 常见问题

- **提示「返回的不是 JSON / Cookie 失效」**：重新登录网页端并复制最新 Cookie。
- **抓不到任何备忘录**：确认手机端已开启备忘录云同步且同步完成，网页端能看到笔记。
- **PDF 中文不显示**：内置使用 reportlab 的中文字体；如仍有问题，用 `--pdf-font` 指定本机一个中文 TTF（如 Windows 的 `C:\Windows\Fonts\msyh.ttc`）。
- **图片下载报 403**：登录会话已过期（图片下载走 `/proxy` 令牌服务，校验比文字接口更严）。重新登录 cloud.huawei.com 复制最新 Cookie 即可。
- **图片没下载下来**：手写涂鸦笔记会下载其渲染好的 `graffiti.jpg`；若个别附件缺少 `assetId/versionId` 会跳过并保留文件名，可在 `notes.json` 中查看附件原始信息。

---

## 免责声明

本工具仅供**备份你本人华为账号下的数据**使用，请勿用于任何侵犯他人隐私或违反华为服务条款的用途。使用所产生的一切风险由使用者自行承担。

## License

[MIT](LICENSE)

## 致谢

接口结构经本项目在真实账号上独立抓包验证；早期思路参考了社区开源项目
[formero009/huawei_note_downloader](https://github.com/formero009/huawei_note_downloader)
与 [thsrite/huawei_note_to_xiaomi_note](https://github.com/thsrite/huawei_note_to_xiaomi_note)。
