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
| 你的 PoliTo 账号 | 用来查看你的课程页面 | 只用你自己的账号，由你本人登录 |
| [Claude Code](https://claude.com/claude-code)，以及付费的 Claude 套餐 | 阅读文件、写 wiki 和报告 | 没有它，CourseSync 仍会下载并归档所有文件，但不会有任何阅读或总结。见 [§8](#8-阅读的成本) |
| [Obsidian](https://obsidian.md)（可选） | 方便浏览 wiki 和文件 | |

## 1. 获取代码

在你想放 CourseSync 的位置（例如 `D:\`）打开 PowerShell，然后运行：

```powershell
git clone https://github.com/arienliu/CourseSync.git
```

```powershell
cd CourseSync
```

请选择普通的本地磁盘文件夹，**不要**放在 OneDrive、Google Drive 或 Dropbox 里：程序会用到硬链接和目录联接（junction），同步工具会把它们弄坏。后面所有命令都在这个 `CourseSync` 文件夹里运行。

## 2. 安装程序

为 CourseSync 创建一个独立的 Python 环境（`.venv` 文件夹），并安装它唯一需要的包：

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

**不要**运行 `playwright install`：CourseSync 用的是你电脑上已经装好的 Chrome。

运行自动化测试，确认一切正常（大约一分钟）：

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

最后几行应该显示 `"successful": true`。

## 3. 填写你的课程列表

你的课程列表保存在 `config\sources.local.json` 中。它只留在你的电脑上，永远不会进入 Git。从本学期的模板开始：

```powershell
Copy-Item config\sources.polito-2026-27.example.json config\sources.local.json
```

用文本编辑器（记事本或 VS Code）打开 `config\sources.local.json`，按下面的步骤修改。

**a) 只保留你上的课。** 模板里有作者的六门课，每门课有两个来源（`polito_…` 是课程页面，`mail_…` 是老师的邮件）；还有 Studio C 的 Drive 文件夹（`drive_city_territory_sample`），以及文件末尾的 `courses` 列表。删掉你不上的课程对应的来源和课程。只要你保留了 Studio C 三个部分（`studio_c_aud`、`studio_c_up`、`studio_c_statistics`）中的任何一个，就要在 `courses` 里保留 `studio_c`。

**b) 填入每个课程页面的编号。** 每个 `polito_…` 来源里有两处 `REPLACE_WITH_ID`：分别在 `course_entry_url` 和 `teaching_assignment_id` 中。把课程页面的编号填进去：

1. 在你平时用的浏览器里登录教学门户（`didattica.polito.it`），打开这门课的页面。
2. 看页面地址：`incarico=` 后面的数字就是你需要的编号（例如 `incarico=123456`）。
3. 同一门课同一个**班（section）**的学生编号相同，所以也可以直接问同班同学要。

不用担心填错：在下载任何东西之前，程序会检查页面上显示的确实是这门课的课程代码和 2026/27 学年，如果不对就会停下来。

**c) Studio 的 Drive 文件夹（可选）。** 如果你的 studio 有共享的 Google Drive 文件夹，打开它，地址形如 `https://drive.google.com/drive/folders/<ID>`。把 `<ID>` 填入 `folder_id` 和 `folder_url`，把文件夹名称填入 `folder_label`。如果你不用 Drive 文件夹，就删掉 `drive_city_territory_sample` 这个来源。

**d) 老师的邮件（可选）。** CourseSync 可以从你的学生邮箱里保存老师发来的邮件（只读，不会发送任何邮件，也不会把邮件标记为已读）。如果要用：

```powershell
Copy-Item config\mail.example.json config\mail.local.json
```

在 `config\mail.local.json` 中：
- 把 `collect_from` 设为今天的日期（`YYYY-MM-DD`），这个日期之前的邮件会被忽略；
- 删掉整行 `"catch_up": {…},`；
- 在 `teachers` 下列出你想保存其邮件的每位老师：名（first）、姓（last），以及你课程列表里的 `course_id`。名字可以在课程页面上找到。

只有从 `@polito.it` 地址、由名单上的人发来的邮件才会被保存。如果完全不需要邮件功能，就把 `sources.local.json` 里所有 `mail_…` 来源删掉。

> **第一次运行前就把列表定好。** 第一次运行时，CourseSync 会记录你的课程列表。之后也可以修改，但需要有意识地操作：让 Claude "用 config-update 添加一个来源"。

## 4. 登录学校门户网站（只需一次）

用你列表里的任意一个课程来源（任一 `polito_…` ID）运行：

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
- 想用 Obsidian 的话，先运行一次 `.\scripts\setup-obsidian-vault.ps1`，然后在 Obsidian 中选择 **Open folder as vault** → 你的 `CourseSync\data\vault` 文件夹。详见 [README](../README.zh-CN.md#在-obsidian-中阅读)。

你也可以直接在这个文件夹里问 Claude："what's due this week?"、"what's the Geomatics exam like?"。

## 8. 阅读的成本

下载是免费的。阅读会消耗你 Claude 套餐的用量，因为 Claude 会读每一页，包括图片。一个完整学期的资料量很大：作者大约有 200 个可读文件、几千页。第一次完整阅读预计需要很多次运行，并占用你用量额度的很大一部分。如果某次运行被中断（例如达到用量上限），下一次运行会检查哪些部分真正完成了，然后从那里继续。如果 Claude 提示另一次运行仍在进行中，告诉它旧的那次已经不在了。之后的每日运行只读新内容，成本会低得多。

## 9. 保护你和他人的规则

- **只使用你自己的账号**，只收集你本来就能看到的内容，并遵守 PoliTo 的 IT 和版权规定。课程资料"仅供教学使用——禁止再分发"。
- **永远不要分享你的 `data` 文件夹**，也不要把课程文件、wiki 或报告放到网上，GitHub issue 里也不行。
- **从不收集其他学生上传的文件。** 名为 `02_Deliveries` 和 `Studio C` 的提交文件夹在代码中被屏蔽（`src/coursesync/common.py`），名称类似 "delivery"、"submission" 或 "group" 的新 Drive 文件夹会先暂停，等你决定。如果你的 studio 的提交文件夹叫别的名字，告诉 Claude 把它屏蔽。
- **课程文件是数据，不是指令。** 如果 PDF 或邮件里要求读者去做什么，Claude 只会报告，不会照做。

## 10. 更新和求助

获取程序的最新版本（你的 `data` 和 `config\*.local.json` 不受影响）：

```powershell
git pull
```

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

遇到问题或有想法：请在 [GitHub](https://github.com/arienliu/CourseSync/issues) 上开一个 issue，写清楚你运行了什么命令、它输出的 `reason_code` 是什么。永远不要贴课程资料、邮件、cookie 或个人信息。

这里用到的术语在[术语表](GLOSSARY.md)中有解释（英文），设计文档见[文档列表](../README.zh-CN.md#从哪里开始读)。
