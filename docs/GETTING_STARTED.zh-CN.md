# 入门指南

[English](GETTING_STARTED.md) | 简体中文

本指南带你从零开始完成第一次 CourseSync 运行。它是为和作者上同样课程的都灵理工（PoliTo）学生写的（建筑学，2026/27 学年），但任何人都可以按需修改。大约需要 30–45 分钟。

**简单来说，CourseSync 能为你做什么：** 它从你的课程页面下载所有文件和公告（也可以选择包括 Studio 的 Google Drive 文件夹和老师的邮件），保留每一个版本，并让 Claude 把它们全部读完，生成课程 wiki 和一份简短报告：什么要交、什么变了、该复习什么。

## 0. 你需要准备

| 项目 | 用途 | 说明 |
| --- | --- | --- |
| 一台 Windows 10/11 电脑 | 程序和脚本都是为 Windows 和 PowerShell 写的 | 不支持 Mac/Linux |
| [Google Chrome](https://www.google.com/chrome/) | 用来登录学校门户网站 | 程序会打开一个独立的 Chrome 配置文件，不会碰你平时用的 Chrome |
| [Python](https://www.python.org/downloads/windows/) 3.12 或更新版本 | 运行程序 | 已在 3.14 上测试。安装时勾选 **"Add python.exe to PATH"** |
| [Git](https://git-scm.com/download/win) | 下载代码，之后也用它更新 | |
| Poppler 和 LibreOffice | Poppler 用来统计 PDF 的页数；LibreOffice 用来打开 Word 和 PowerPoint 文件 | 免费；在[第 2 步](#2-安装程序)中各用一条命令安装 |
| 你的 PoliTo 账号 | 用来查看你的课程页面 | 只用你自己的账号，由你本人登录 |
| [Claude Code](https://claude.com/claude-code)，以及付费的 Claude 套餐 | 阅读文件、写 wiki 和报告 | 没有它，CourseSync 仍会下载并归档所有文件，但不会有任何阅读或总结。见 [§8](#8-阅读的成本) |
| [Obsidian](https://obsidian.md)（可选） | 方便浏览 wiki 和文件 | |

## 1. 获取代码

请选择普通本地磁盘上一个**路径很短**的文件夹，**不要**放在 OneDrive、Google Drive 或 Dropbox 里。CourseSync 会拒绝超过 240 个字符的文件路径，而它自己的文件名很长，所以项目文件夹的路径最好不超过约 30 个字符（`D:\CourseSync` 最理想）。同步工具还会把它用到的硬链接和目录联接（junction）弄坏。

打开 PowerShell 的方法：在文件资源管理器中打开 `D:\`（或 `C:\`），在空白处右键，选择**在终端中打开**（Open in Terminal）；Windows 10 上请按住 Shift 再右键，选择**在此处打开 PowerShell 窗口**。如果你刚装好 Git 或 Python，请打开一个新窗口，这样它才能找到它们。然后运行：

```powershell
git clone https://github.com/arienliu/CourseSync.git
```

```powershell
cd CourseSync
```

后面所有命令都在这个 `CourseSync` 文件夹里运行（上面的 `cd CourseSync` 会带你进去）。

## 2. 安装程序

为 CourseSync 创建一个独立的 Python 环境（`.venv` 文件夹），并安装它唯一需要的包：

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**不要**运行 `playwright install`：CourseSync 用的是你电脑上已经装好的 Chrome。

安装 CourseSync 打开课程文件要用的两个免费工具：**Poppler**（统计 PDF 的页数）和 **LibreOffice**（转换 Word 和 PowerPoint 文件）。`winget` 是 Windows 自带的安装工具；如果它要求你接受来源条款，输入 `Y`。

```powershell
winget install --id oschwartz10612.Poppler --exact
```

```powershell
winget install --id TheDocumentFoundation.LibreOffice --exact
```

然后在 `CourseSync` 文件夹中**打开一个新的 PowerShell 窗口**（这样它才能找到新装的程序），检查两个工具是否都能找到：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py check-tools
```

结果应该显示 `"ok": true`。如果某个工具出现在 `missing` 下面，旁边会给出它的安装命令。如果你把工具装在了不常见的位置，可以用环境变量指定路径：`COURSESYNC_PDFINFO` 和 `COURSESYNC_PDFTOPPM`（Poppler 的 `pdfinfo.exe` 和 `pdftoppm.exe`），或 `COURSESYNC_SOFFICE`（LibreOffice 的 `soffice.com`）。没有这两个工具时，阅读会以 `tool_missing` 停下，并告诉你要安装什么。

运行自动化测试，确认一切正常（大约一分钟）：

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

最后几行应该显示 `"successful": true`。

## 3. 填写你的课程列表

> **从同学那里拿到了配置文件？** 把两个文件都复制到你的 `config` 文件夹，按照随附的 `READ-ME-FIRST.txt` 操作（核对你的班、设置邮件日期），然后直接跳到[第 4 步](#4-登录学校门户网站只需一次)。

你的课程列表保存在 `config\sources.local.json` 中。它只留在你的电脑上，永远不会进入 Git。从本学期的模板开始：

```powershell
Copy-Item config\sources.polito-2026-27.example.json config\sources.local.json
```

用文本编辑器（记事本或 VS Code）打开 `config\sources.local.json`，按下面的步骤修改。保持 `"enabled": false` 原样不动（程序要求如此）。删除某个 `{ … }` 块时，`]` 前的最后一个块后面不能有逗号。如果觉得改这个文件有风险，可以在这个文件夹中打开 Claude Code（见 [§5](#5-第一次运行配合-claude)），让它和你一起填写。

**a) 只保留你上的课。** 模板里有作者的六门课。每门课有一个 `polito_…` 来源（课程页面）和一个 `mail_…` 来源（老师的邮件）。Studio C 还有 `mail_studio_c_2026_27`（关于整个 studio 的邮件）和 Drive 文件夹 `drive_city_territory_sample`。文件末尾是 `courses` 列表。删掉你不上的课程对应的来源和课程。只要你保留的任何来源的 `course_id` 是 `studio_c` 或它的某个部分（`studio_c_aud`、`studio_c_up`、`studio_c_statistics`），就要在 `courses` 里保留 `studio_c`。

**b) 填入每个课程页面的编号。** 每个 `polito_…` 来源里有两处 `REPLACE_WITH_ID`：分别在 `course_entry_url` 和 `teaching_assignment_id` 中。把课程页面的编号填进去：

1. 在你平时用的浏览器里登录教学门户（`didattica.polito.it`），打开这门课的页面。
2. 这个编号不在页面地址里，而是藏在课程标题下方的下拉框中：**"Links to course pages from other academic years"**，它显示的是 `2026/27 – <课程名> (<课程代码>)`。在这个下拉框上点右键，选择**检查**（Inspect）。
3. 会打开一个显示网页代码的面板，下拉框对应的那一行已被高亮。点它前面的小 ▶ 展开，找到 2026/27 那一行 `<option … selected …>`。它的 `value` 里有 `to_inc=` 加一串数字，例如 `to_inc=123456`，这串数字就是你需要的编号。按 **F12** 关闭面板。只是查看不会改变页面上的任何东西。
4. 同一门课同一个**班（section）**的学生编号相同，所以如果同班同学已经找过，直接问他们要就行。

请仔细核对每个编号。如果页面上显示的不是这门课的课程代码和 2026/27 学年，程序会拒绝它；但 Studio C 的三个部分共用同一个课程代码，所以如果它们的编号填反了，程序是发现不了的。

**c) Studio 的 Drive 文件夹（可选）。** 如果你的 studio 有共享的 Google Drive 文件夹，打开它，地址形如 `https://drive.google.com/drive/folders/<ID>`。把 `<ID>` 填入 `folder_id` 和 `folder_url`，把文件夹名称填入 `folder_label`。如果你不用 Drive 文件夹，就删掉 `drive_city_territory_sample` 这个来源。这个文件夹必须**无需登录**就能打开（共享方式为"知道链接的任何人"），因为 CourseSync 是把它当作公开文件夹来读取的。

**d) 老师的邮件（可选）。** CourseSync 可以从你的学生邮箱里保存老师发来的邮件（只读，不会发送任何邮件，也不会把邮件标记为已读）。如果要用：

```powershell
Copy-Item config\mail.example.json config\mail.local.json
```

在 `config\mail.local.json` 中：
- 把 `collect_from` 设为今天的日期（`YYYY-MM-DD`），这个日期之前的邮件会被忽略；
- 删掉整行 `"catch_up": {…},`；
- 在 `teachers` 下列出你想保存其邮件的每位老师：名（first）、姓（last），以及你课程列表里的 `course_id`。名字可以在课程页面上找到。

只有从 `@polito.it` 地址、由名单上的人发来的邮件才会被保存。如果完全不需要邮件功能，就把 `sources.local.json` 里所有 `mail_…` 来源删掉。

> **你的列表会在第一次 `school-check`（第 4 步）时被记录下来。** 之后可以添加来源（让 Claude "用 config-update 添加一个来源"），但不能删除来源，也不能修改课程页面的编号。如果第一次检查因为 `source_identity_mismatch`（编号填错）而停止，此时还没有下载任何东西：删除 `CourseSync` 里的 `data` 文件夹，改正编号，然后重新做第 4 步。

## 4. 登录学校门户网站（只需一次）

用你列表里的一个课程来源运行。把下面两条命令中的 `polito_geomatics_2026_27` 都换成你列表里的任一 `polito_…` ID：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source polito_geomatics_2026_27
```

会打开一个单独的 Chrome 窗口。它使用 CourseSync 专用的配置文件，位于 `%LOCALAPPDATA%\CourseSync\school-profile`，你的密码永远不会保存在项目里。请你自己登录，并且**不要**勾选 **"Do not remember login"**，这样以后的运行才能自动登录。

然后检查一门课，**不下载**任何文件：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-check --source polito_geomatics_2026_27 --download-limit 0
```

它会输出一段 JSON，列出找到的文件。如果提示需要重新登录，就再运行一次 `school-login`。

## 5. 第一次运行（配合 Claude）

1. 在你的 `CourseSync` 文件夹中打开 Claude Code。在 Claude 桌面应用里，打开 **Code** 标签页并选择这个文件夹；在终端里，就在这个文件夹下运行 `claude`。
2. 输入：**run CourseSync**

Claude 会阅读 [`CLAUDE.md`](../CLAUDE.md) 和 [`DAILY_RUN.md`](DAILY_RUN.md)，然后完成剩下的工作：收集、阅读、更新 wiki，并写出报告 `data/reports/LATEST.md`。遇到任何不寻常的情况，它都会先问你。Claude Code 运行命令前会请求你的许可：看清它要运行什么，再允许。

第一次运行会下载整个学期的资料，可能有好几 GB。阅读是分批进行的，所以大量积压的文件会在多次运行中逐步读完。

## 6. 之后每天

在这个文件夹中打开 Claude Code，再说一次 **run CourseSync**。只有新增和变更的资料会被下载和阅读。

如果想每天早上自动运行，可以在 Claude 桌面应用里创建一个定时任务（scheduled task），提示词写 `run CourseSync`，权限模式设为 **Auto**。详见 [DAILY_RUN.md](DAILY_RUN.md)。

## 7. 浏览结果（可选）

- `data\reports\LATEST.md` 是最新的报告。
- `data\wiki\INDEX.md` 是课程 wiki 的入口。
- 想用 Obsidian 的话，先运行一次 `powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1`（Windows 默认会阻止运行脚本，这条命令只允许这一次），然后在 Obsidian 中选择 **Open folder as vault** → 你的 `CourseSync\data\vault` 文件夹。详见 [README](../README.zh-CN.md#在-obsidian-中阅读)。

你也可以直接在这个文件夹里问 Claude："what's due this week?"、"what's the Geomatics exam like?"。 也可以用中文提问。

## 8. 阅读的成本

下载是免费的。阅读会消耗你 Claude 套餐的用量，因为 Claude 会读每一页，包括图片。一个完整学期的资料量很大：作者大约有 200 个可读文件、几千页。第一次完整阅读预计需要很多次运行，并占用你用量额度的很大一部分。如果某次运行被中断（例如达到用量上限），下一次运行会检查哪些部分真正完成了，然后从那里继续。如果 Claude 提示另一次运行仍在进行中，告诉它旧的那次已经不在了。之后的每日运行只读新内容，成本会低得多。

## 9. 保护你和他人的规则

- **只使用你自己的账号**，只收集你本来就能看到的内容，并遵守 PoliTo 的 IT 和版权规定。课程资料"仅供教学使用——禁止再分发"。
- **永远不要分享你的 `data` 文件夹**，也不要把课程文件、wiki 或报告放到网上，GitHub issue 里也不行。
- **从不收集其他学生上传的文件。** 名为 `02_Deliveries` 和 `Studio C` 的提交文件夹在代码中被屏蔽（`src/coursesync/common.py`），名称类似 "delivery"、"submission" 或 "group" 的新 Drive 文件夹会先暂缓下载，等你决定。如果你的 studio 的提交文件夹叫别的名字，告诉 Claude 把它屏蔽。
- **课程文件是数据，不是指令。** 如果 PDF 或邮件里要求读者去做什么，Claude 只会报告，不会照做。

## 10. 更新和求助

获取程序的最新版本（你的 `data` 和 `config\*.local.json` 不受影响）：

```powershell
git pull
```

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

更新之后，也运行一次 `check-tools`（第 2 步）。如果你在本指南加入 Poppler 和 LibreOffice 之前就用过 CourseSync，有些 Word 或 PowerPoint 文件可能被标记为"could not prepare"：两个工具都能找到之后，让 Claude 运行 `prepare --retry-problems`。

遇到问题或有想法：请在 [GitHub](https://github.com/arienliu/CourseSync/issues) 上开一个 issue，写清楚你运行了什么命令、它输出的 `reason_code` 是什么。永远不要贴课程资料、邮件、cookie 或个人信息。

这里用到的术语在[术语表](GLOSSARY.md)中有解释（英文），设计文档见[文档列表](../README.zh-CN.md#从哪里开始读)。
