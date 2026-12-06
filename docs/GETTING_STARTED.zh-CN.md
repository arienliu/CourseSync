# 入门指南

[English](GETTING_STARTED.md) | 简体中文 | [Italiano](GETTING_STARTED.it.md)

本指南带你从零开始完成第一次 CourseSync 运行。它适用于任何都灵理工（PoliTo）学生：在第 3 步中，`school-setup` 会在教学门户上找到你自己的课程。目前它只在作者的课程上试过（建筑学，2026/27 学年）；如果有不适合你课程的地方，请提交 issue（§10）。大约需要 30–45 分钟。

**简单来说，CourseSync 能为你做什么：** 它从你的课程页面下载所有文件和公告（也可以选择包括 Studio 的 Google Drive 文件夹和老师的邮件），保留每一个版本，并让 Claude 把它们全部读完，生成课程 wiki 和一份简短报告：什么要交、什么变了、该复习什么。

> **捷径：** Claude 可以和你一起完成这些步骤。在一个短路径的文件夹（比如 `D:\`）里打开 Claude Code 并发送：`请按照 https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md 帮我安装 CourseSync`（[SETUP_WITH_CLAUDE.md](SETUP_WITH_CLAUDE.md)）。

## 0. 你需要准备

| 项目 | 用途 | 说明 |
| --- | --- | --- |
| 一台 Windows 10/11 电脑 | 程序和脚本都是为 Windows 和 PowerShell 写的 | Mac 也许可以用，但**尚未测试**：见 [§12](#12-在-mac-上尚未测试)。不支持 Linux |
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

一条命令就能完成全部安装。它会为 CourseSync 创建一个独立的 Python 环境（`.venv` 文件夹），安装它唯一需要的包，并检查你的电脑和文件夹。然后它会询问是否安装 CourseSync 打开课程文件要用的两个免费工具：**Poppler**（统计 PDF 的页数）和 **LibreOffice**（转换 Word 和 PowerPoint 文件）。最后它会运行自动化测试（大约一分钟）：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Windows 默认禁止运行脚本；`-ExecutionPolicy Bypass` 只允许这一次运行。当它问 `Install Poppler with winget now? [Y/n]` 时，按回车即可。`winget` 是 Windows 自带的安装工具；如果它要求你接受来源条款，输入 `Y`。最后会显示 **CourseSync is set up.** 和你的下一步。如果它停下来，会输出一个 `reason_code` 和解决办法（§11）。解决之后再运行同一条命令即可：已经完成的部分会被跳过。**不要**运行 `playwright install`：CourseSync 用的是你电脑上已经装好的 Chrome。

**如果脚本对你不起作用，可以手动安装。** 创建环境并安装依赖包：

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

最后会显示 `Successfully installed …`。如果出现红色提示 “a new release of pip is available”，可以忽略，不需要升级 pip。安装 Poppler 和 LibreOffice：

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

结果应该显示 `"ok": true`。如果某个工具出现在 `missing` 下面，旁边会给出它的安装命令。如果你把工具装在了不常见的位置，可以用环境变量指定路径：`COURSESYNC_PDFINFO`、`COURSESYNC_PDFTOPPM` 和 `COURSESYNC_PDFTOTEXT`（Poppler 的 `pdfinfo.exe`、`pdftoppm.exe` 和 `pdftotext.exe`），或 `COURSESYNC_SOFFICE`（LibreOffice 的 `soffice.com`）。没有这两个工具时，阅读会以 `tool_missing` 停下，并告诉你要安装什么。

运行自动化测试，确认一切正常（大约一分钟）：

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

最后几行应该显示 `"successful": true`。

## 3. 找到你的课程

`school-setup` 会在教学门户上找到你的课程，并替你写好课程列表：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

会打开一个单独的 Chrome 窗口。它使用 CourseSync 专用的配置文件，位于 `%LOCALAPPDATA%\CourseSync\school-profile`；你平时用的 Chrome 和你的密码都不会被碰到。请你自己登录 PoliTo。之后程序会读取你学生主页上的课程列表（只读课程：名称、代码、班、老师；你的其他数据一概不保存），在同一个窗口里逐个打开每门课的页面，确认这个页面确实属于这门课和本学年，然后关闭窗口。它不会在门户上改动任何东西。

它最多会写出两个文件。它们只留在你的电脑上，永远不会进入 Git：
- `config\sources.local.json` 是你的课程列表。每个课程页面对应一个 `polito_…` 来源，每门课还有一个 `mail_…` 来源用于老师的邮件。由多个模块组成的课程（比如 studio）会变成一门课，每个模块是它的一个部分。
- `config\mail.local.json` 列出每个课程页面上显示的老师，以便保存他们的邮件（见下面 b）。今天之前的邮件会被忽略。如果一位老师都没找到，就不会写这个文件，你的列表里也不会有 `mail_…` 来源。

然后看它输出的结果：
- `added`：它找到的课程页面，带有班的字母（`letters`，例如 `JJ-JJ`）和老师。核对这些确实是你的课和你的班。如果有不对的，请在**第 4 步之前**让 Claude 删掉它：`source-remove --source <source_id>`（然后加上 `--apply`；没有剩下任何来源的课程也会一起删掉）。第 4 步之后来源就不能删除了。
- `left_out`：它无法确认的内容，以及原因。`other_year` 表示这门课去年的页面，可以忽略。如果你上的某门课没有出现，可以用命令添加（见下面的*如果 school-setup 漏掉了某门课*）。
- `names_to_check`：它无法确定如何拆分成名和姓的老师名字，以及类似的提示。要改正名字，就让 Claude 先用 `teacher-remove` 删掉错的，再用 `teacher-add` 加上对的（名单已在 `config\mail.local.json` 里之后）。

如果你已经有 `config\sources.local.json`，它永远不会被替换：建议的内容会写进一个新文件 `config\sources.proposed.local.json`（新的老师写进 `config\mail.proposed.local.json`），`config-update --accept-proposal` 会显示它要添加的内容（新课程、它们的页面和老师；不会删除或改动任何东西）。`config-update --accept-proposal --apply` 会把它们加进去，并把你的旧文件保留在新文件旁边。如果你的旧文件里还有 `REPLACE_WITH_ID`，`school-setup` 会以 `config_has_placeholders` 停下：把那个文件移出 `config` 文件夹（或改名），然后重新运行 `school-setup`。

**a) Studio 的 Drive 文件夹（可选）。** 门户上看不到它。如果你的 studio 有一个**无需登录**就能打开的共享 Google Drive 文件夹（"知道链接的任何人"），就在这个文件夹中打开 Claude Code（见 [§5](#5-第一次运行配合-claude)），然后说："添加我的 studio 的 Drive 文件夹 `<链接>`；学生提交作业的文件夹叫……"。Claude 会运行 `drive-add --link <链接> --course <course_id> --hand-in <文件夹>`（每个提交文件夹一个 `--hand-in`；如果没有，就用 `--no-hand-in`）：它先显示要添加什么，只有加上 `--apply` 才会添加，并保留你的旧文件。提交文件夹永远不会被打开，所以其他学生上传的文件永远不会被收集；之后新出现的文件夹会先暂缓，由你决定。

**b) 老师的邮件（可选）。** CourseSync 会保存 `config\mail.local.json` 名单上的老师发到你学生邮箱的邮件（只读：不会发送任何邮件，也不会把邮件标记为已读）。`school-setup` 会提议每个课程页面上的老师，以及（对每门保存老师邮件的课）它的公开课程指南（course guide）里列出的所有人：每个班的主讲老师、合作讲师和助教（别的班的助教不会给你发邮件，所以加上也没有坏处）。三个词或更长的名字会列在 `names_to_check` 里，因为指南把姓写在前面，名和姓的拆分只是猜测：请检查。如果要加指南里没有的人（比如设计课的助理），就说 "add teacher <名> <姓> to <课程>"：Claude 会运行 `teacher-add --first <名> --last <姓> --course <course_id>`（然后加上 `--apply`；如果这门课还没有邮件来源，它也会一起添加）。`teacher-remove` 会停止保存某位老师今后的邮件；已经保存的邮件保留。旧名单总会保留在新名单旁边。如果完全不需要邮件功能，就在第 4 步之前让 Claude 运行 `source-remove --all-mail`（然后加上 `--apply`）。第一次运行之后改主意了？说 *"stop collecting e-mail"*（或 *"… for <课程>"*）：Claude 会运行 `mail-stop`（只停一门课用 `--course <id>`），然后加上 `--apply`。已经保存的邮件保留，报告里会显示 *"stopped"*。全部邮件都停止后，之后添加的课程的邮件也是停止的。说 *"collect e-mail again"* 会运行 `mail-stop --undo`。

**如果 school-setup 漏掉了某门课。** 让 Claude 添加它：`course-add --code <代码> --page <编号> --name "<名称>"`（然后加上 `--apply`；如果你的列表里还没有任何课，再加 `--year 2026/27`）。如果 `school-setup` 完全无法使用（因为门户改版而带着 `reason_code` 停下），就用这个办法添加每一门课：第一次 `course-add` 会写出你的列表。然后用 `teacher-add` 添加老师。没有人需要手动改文件。课程代码在课程页面上、课程名称前面。页面编号在课程标题下方的下拉框里（"Links to course pages from other academic years"）：在它上面点右键，选择**检查**（Inspect），在 `<option … selected …>` 那一行读出 `to_inc=` 后面的数字。同一个班的学生编号相同。Claude 可以和你一起做。第一次 `school-check` 会打开每个页面，如果页面显示的不是这个代码和编号，它会在下载任何东西之前停下。在第一次运行之后添加课程时，请把编号核对两遍：之后这个页面就不能再删除，编号错了会让每次运行都失败（`course-retire` 可以让它变成每周一次）。

> **你的列表会在第一次 `school-check`（第 4 步）时被记录下来。** 之后可以添加来源（`course-add`、`drive-add`、`teacher-add`），但不能删除来源，也不能修改课程页面的编号。如果第一次检查因为 `source_identity_mismatch`（编号填错）而停止，此时还没有下载任何东西：删除 `CourseSync` 里的 `data` 文件夹，让 Claude 用 `source-remove` 删掉错的页面、再用 `course-add` 以正确的编号添加，然后重新做第 4 步。

## 4. 登录学校门户网站（只需一次）

第 3 步的登录只在那个窗口打开时有效。这一次的登录会被记住，以后的运行才能自动登录。把下面两条命令中的 `polito_geomatics_2026_27` 都换成你列表里的任一 `polito_…` ID（`school-setup` 的结果里每个都显示为 `source_id`）：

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

### 6.1 新学期

一个学期结束时（二月，以及夏天），你只需要请 Claude 做两件事。每个命令都会先显示它要改什么；只有加上 `--apply` 才会真正改动，而且你的旧文件总会保留在新文件旁边（`config\sources.old-<时间>.local.json`）。你收集到的任何东西都不会被删除。

1. **添加新课程。** 说 *"find my new courses"*。Claude 会运行 `school-setup`（打开一个 Chrome 窗口：在里面登录 PoliTo），再运行 `config-update --accept-proposal`，它会显示新课程、它们的页面和老师。检查无误后说 *"add them"*：Claude 会加上 `--apply` 再运行一次。它只会添加新课程，以及每个课程页面的学期（这样报告才能知道课程何时结束）；不会删除任何东西。
2. **让结束的课程"退休"。** 一门课的学期和考试都结束后，每日报告会写 *"These courses seem to be over"*（前提是门户网站告诉了 CourseSync 学期）。说 *"retire <课程>"*：Claude 会运行 `course-retire --course <id>`，然后加上 `--apply`。退休的课程**每周**检查一次，而不是每天，所以考试成绩和补考日期仍然能收到；它老师的邮件仍然每天收取；它的 wiki 页面、文件和资料库都留在原处。有模块的课程（比如设计课 studio）会连同所有模块一起退休。改主意了？说 *"make <课程> active again"*，会先运行 `course-retire --course <id> --undo`，再加上 `--apply`。

报告中，退休课程在不检查的日子只有一行简短说明（*"retired — checked weekly, last checked …"*）；这从不算作问题。

**当天的顺序。** 先添加新课程：这时每个课程页面的学期才会被记录，报告才能提示哪些课程已经结束（没有学期信息就不会有提示）。然后再让课程退休。全年的课程（比如设计课 studio）没有单一的学期，二月不会被提示：等它的考试结束后自己让它退休。如果不再需要某门已结束课程老师的邮件，说 *"stop <课程>'s mail"*，Claude 会运行 `mail-stop --course <id>`（§3 b）；否则邮件会继续收取。（2026-12-04 在一份真实设置的副本上演练过：添加、退休、带模块和 Drive 文件夹的设计课、撤销；没有删除任何东西。）

## 7. 浏览结果（可选）

- `data\reports\LATEST.md` 是最新的报告。
- `data\wiki\INDEX.md` 是课程 wiki 的入口。
- 想用 Obsidian 的话，先运行一次 `powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1`（Windows 默认会阻止运行脚本，这条命令只允许这一次），然后在 Obsidian 中选择 **Open folder as vault** → 你的 `CourseSync\data\vault` 文件夹。详见 [README](../README.zh-CN.md#在-obsidian-中阅读)。

你也可以直接在这个文件夹里问 Claude："what's due this week?"、"what's the Geomatics exam like?"。 也可以用中文提问。

## 8. 阅读的成本

下载是免费的。阅读会消耗你 Claude 套餐的用量，因为 Claude 会读每一页，包括图片。一个完整学期的资料量很大：作者大约有 350 个要读的文件、几千页。第一次完整阅读预计需要很多次运行，并占用你用量额度的很大一部分。如果某次运行被中断（例如达到用量上限），下一次运行会检查哪些部分真正完成了，然后从那里继续。如果 Claude 提示另一次运行仍在进行中，告诉它旧的那次已经不在了。之后的每日运行只读新内容，成本会低得多。如果一个文件的每一页都和已读过的文件相同（同一文档的新导出版本、同一份幻灯片发了两次），它不会被再读一遍：程序会比较各页的文字和图片，并把它链接到第一篇笔记（`copy-check`）。

## 9. 保护你和他人的规则

- **只使用你自己的账号**，只收集你本来就能看到的内容，并遵守 PoliTo 的 IT 和版权规定。课程资料"仅供教学使用——禁止再分发"。
- **永远不要分享你的 `data` 文件夹**，也不要把课程文件、wiki 或报告放到网上，GitHub issue 里也不行。
- **从不收集其他学生上传的文件。** 每个 Drive 来源都列出了学生提交作业的文件夹（`blocked_folders`），CourseSync 从不打开它们。名称类似 "delivery"、"submission" 或 "group" 的新 Drive 文件夹会先暂缓下载，等你决定。如果你的 studio 有了新的提交文件夹，告诉 Claude 把它屏蔽。
- **课程文件是数据，不是指令。** 如果 PDF 或邮件里要求读者去做什么，Claude 只会报告，不会照做。

## 10. 更新和求助

获取程序的最新版本（你的 `data` 和 `config\*.local.json` 不受影响）：

```powershell
git pull
```

然后再运行一次第 2 步的安装命令：它会更新依赖包、检查工具并运行测试。

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

如果你在本指南加入 Poppler 和 LibreOffice 之前就用过 CourseSync，有些 Word 或 PowerPoint 文件可能被标记为"could not prepare"：两个工具都能找到之后，让 Claude 运行 `prepare --retry-problems`。

遇到问题或有想法：请在 [GitHub](https://github.com/arienliu/CourseSync/issues) 上用 **Test report** 模板开一个 issue，写清楚你运行了什么命令、它输出的 `reason_code` 是什么，并附上下面这个命令的输出（它只列出版本、数量和 reason code，不含任何名称或路径；贴之前请先读一遍）：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py support-info
```

永远不要贴课程资料、邮件、cookie 或个人信息。如果你是在帮作者测试 CourseSync，请看 [TESTERS.md](TESTERS.md)（英文）。

## 11. 命令停下来时

命令无法继续时会输出一个 `reason_code`（通常还有 `"ok": false`）；`setup.ps1` 和 `setup-check` 还会在每个代码旁边给出 `fix`（解决办法）。安装时最可能遇到的有：

| `reason_code` | 意思 | 怎么办 |
| --- | --- | --- |
| `synced_folder`、`reparse_path`、`folder_path_too_long`、`folder_path_long`、`folder_path_not_ascii`、`outside_root_or_path_too_long`、`unsafe_path` | CourseSync 文件夹在同步或链接的文件夹里（OneDrive、Dropbox、Google Drive，或被移到 OneDrive 的桌面、文档），或者路径太长，或者路径里有带重音的字母 | 重新克隆到一个短的本地文件夹，例如 `D:\CourseSync` 或 `C:\CourseSync`（第 1 步） |
| `system_not_supported`、`python_too_old` | CourseSync 需要 Windows 10/11 或 macOS（§12），以及 Python 3.12 或更新版本 | 安装新版 Python（第 0 步），删掉 `.venv` 文件夹，再运行一次 setup |
| `playwright_not_installed`、`not_in_venv` | 程序唯一的依赖包没装好，或者你用了别的 Python | 在 `CourseSync` 文件夹里重新运行 `setup.ps1`（第 2 步） |
| `tool_missing` | 找不到 Poppler 或 LibreOffice | 按第 2 步安装，然后打开一个新的 PowerShell 窗口（Mac 上：终端窗口，§12） |
| `chrome_not_found`、`school_chrome_launch_failed` | Chrome 没有装在 Windows 通常的位置，或者启动失败 | 用正常方式安装 Google Chrome，关掉还开着的 CourseSync Chrome 窗口，再试一次 |
| `git_not_found` | 没有 Git（只在更新 CourseSync 时需要） | 安装 Git（第 0 步） |
| `maybe_synced_by_icloud` | 在 Mac 上，文件夹位于"桌面"或"文稿"里，iCloud 可能会同步它们 | 把 CourseSync 重新克隆到 `~/CourseSync`（§12） |
| `brew_not_found` | 在 Mac 上，`setup.sh` 需要 Homebrew 来安装 Poppler 和 LibreOffice | 从 brew.sh 安装 Homebrew，打开新的终端窗口，再运行一次 setup（§12） |
| `low_disk_space` | 磁盘剩余空间不足 10 GB | 清理一些空间；一个学期的文件要占几 GB |
| `local_appdata_unavailable`、`user_folder_not_ascii` | 找不到 Windows 的应用数据文件夹，或者你的用户文件夹名里有带重音的字母 | 用你自己的普通 PowerShell 窗口；如果之后登录失败，用 `support-info` 报告 |
| `school_profile_busy` | 另一个 CourseSync 命令（或定时运行）正在使用学校窗口 | 等它结束后再试 |
| `school_login_timeout`、`school_login_cancelled` | 10 分钟内没有完成登录，或者窗口被关掉了 | 重新运行命令并登录 |
| `visible_school_login_required`、`school_needs_relogin` | 记住的登录已经过期 | 重新运行 `school-login`（第 4 步） |
| `network_unavailable` | 没有网络连接，或下载中途断了 | 稍后再试；下次运行会重新下载该文件 |
| `school_request_failed`、`school_navigation_failed`、`school_http_5…` | 门户没有响应 | 稍后再试；PoliTo 门户夜里有时会停机 |
| `school_identity_layout_unknown`、`school_year_not_shown`、`school_navigation_layout_unknown`、`school_news_layout_unknown`、`school_course_list_layout_unknown`、`page_number_not_confirmed` | 门户页面和 CourseSync 认识的样子不一样（别的布局或语言） | 请报告（§10）：这正是我们需要知道的。不要绕过它 |
| `config_has_placeholders`、`source_identity_mismatch` | 课程列表还没填完，或者某个页面编号不对 | 见第 3 步 |
| `source_paused` | 某个来源反复失败后被暂停了 | 告诉 Claude；原因修好并检查过后，用 `--resume-reviewed` 恢复它 |
| `configuration_changed_during_run` | 运行过程中你的课程列表被改动了 | 重新运行一次 |
| `run_already_active` | 一次被中断的运行仍被标记为正在运行 | 告诉 Claude 旧的那次已经不在了（§8） |
| `python_not_found` | Windows 找不到 Python 的 `py` 启动器 | 安装 Python（第 0 步），打开一个新的 PowerShell 窗口，再运行一次 setup |
| `venv_failed`、`pip_install_failed` | 无法创建独立环境，或者无法下载依赖包 | 检查网络连接；删掉 `.venv` 文件夹，再运行一次 setup |
| `winget_not_found` | 缺少 Windows 的安装工具 `winget`（较旧的 Windows 10） | 从 Microsoft Store 安装 **App Installer**，或者手动安装这两个工具（第 2 步） |
| `setup_check_failed`、`tests_failed` | 程序自己的检查在你的电脑上失败了 | 用 `support-info` 报告（§10） |
| `config_update_requires_idle_ledger`、`project_mutex_busy` | 一次运行（或另一个 CourseSync 命令）正在进行 | 等它结束后再试 |
| `config_identity_change_refused` | 这个改动会改变一个已有课程页面或文件夹的身份 | 用 `support-info` 报告（§10） |
| `no_school_page_due_today` | 所有学校页面都已退休，并且一周内检查过 | 不用做什么；每周的检查会自动进行（§6.1） |
| `config_has_unaccepted_changes`、`config_changed_meanwhile` | 你的课程列表被手动改过但还没被接受，或在命令运行时被改了 | 请 Claude 给你看这个改动（`config-update`，它不会改任何东西），并告诉它是否保留；然后再试 |
| `unknown_course`、`course_has_no_school_or_drive_source`、`invalid_retired_date`、`retired_not_for_mail` | `course-retire` 收到了它无法使用的课程或日期 | 使用课程列表中的 `course_id`，日期写成 YYYY-MM-DD；邮件从不退休，而是用 `mail-stop` 停止（§3 b） |
| `no_mail_source`、`invalid_stopped_date`、`stopped_only_for_mail` | `mail-stop` 收到了没有邮件来源的课程或它无法使用的日期，或者某个学校页面或 Drive 文件夹带有 `stopped` | 使用保存老师邮件的课程的 `course_id`，日期写成 YYYY-MM-DD；页面和文件夹要用退休（§6.1） |
| `all_mail_stopped`、`mail_source_stopped` | 你已停止收取这些邮件（`mail-stop`） | 不用做什么；`mail-stop --undo` 会重新收取（§3 b） |
| `no_proposal_found`、`accept_proposal_uses_the_config_file` | 还没有 `school-setup` 的建议文件，或者 `--accept-proposal` 和 `--file` 一起用了 | 先运行 `school-setup`；`--accept-proposal` 总是使用你的课程列表 |
| `config_added_but_teacher_list_not_written`、`config_file_not_restored` | 配置改动只完成了一半（例如文件正被另一个程序打开） | 关闭正在使用这个文件的程序，再运行同一个命令；你的旧文件保留在旁边 |
| `blocked_folders_missing` | 课程列表里某个 Drive 文件夹没有提交文件夹列表（例如更新前做的旧列表） | 请 Claude 补上它的 `blocked_folders`（学生提交作业的文件夹；没有就写 `[]`），再用 `config-update` 接受 |
| `say_the_hand_in_folders`、`blocked_folders_invalid` | `drive-add` 需要写出提交文件夹（或用 `--no-hand-in`），每个只写一次，不能含 `/` | 按 Drive 里显示的名字写出每个学生提交作业的文件夹 |
| `not_a_drive_folder_link`、`drive_folder_already_added`、`course_already_has_a_drive_folder` | 链接不是 Drive *文件夹*链接，或这个文件夹或这门课已经添加过 | 在 Drive 里复制文件夹链接（共享 → 复制链接）；每门课一个 Drive 文件夹 |
| `drive_folder_needs_a_resource_key` | 链接里有 `resourcekey=`（一种较旧的共享链接），CourseSync 暂时无法列出 | 请老师给一个新的"知道链接的任何人"链接，或报告这个问题 |
| `invalid_mail_teacher`、`teacher_not_found`、`teacher_list_would_be_empty` | 老师的名和姓各需至少 2 个字母；名单上没有这个名字；或名单会变空 | 检查拼写；如果完全不要邮件，在第一次运行之前用 `source-remove --all-mail` |
| `invalid_course_code`、`invalid_course_page_number`、`invalid_course_name`、`say_the_academic_year` | `course-add` 需要课程代码（如 `01ABCDE`）、页面编号（只有数字）、名称，以及在列表里还没有课时的学年 | 在课程页面上核对（第 3 步 *如果 school-setup 漏掉了某门课*）；加上 `--year 2026/27` |
| `course_page_already_added` | 这个代码和页面编号已经在你的列表里 | 不用做什么 |
| `source_already_listed` | 命令要添加的学校页面、Drive 文件夹或课程邮件已经在你的列表里(用了别的名字) | 不用做什么:它已经在收集了 |
| `course_table_invalid` | 课程列表的 `courses` 部分有错（某个文件夹或简称用了两次、有未知字段） | 请 Claude 改正那门课的条目，再用 `config-update` 接受；如果它直接来自 `school-setup`，请报告（§10） |
| `course_table_missing`、`course_table_unclear` | CourseSync 保存的已接受课程列表副本丢失或对不上 | 不要删除 `data` 里的任何东西；用 `support-info` 报告（§10） |
| `config_missing` | CourseSync 已经有数据，但你的课程列表 `config\sources.local.json` 不见了 | 把文件放回去（旁边有旧副本 `sources.old-….local.json`）；不要新建列表 |
| `sources_cannot_be_removed_after_the_first_run` | 你的列表已被第一次运行记录；之后来源永远不会被删除 | 要让结课的课程不再每天检查，用 `course-retire`（§6.1）；要停止邮件，用 `mail-stop`（§3 b） |
| `say_which_sources`、`unknown_source` | `source-remove` 没有指定来源，或指定的来源不在你的列表里 | 使用 `run-sources` 显示的 `source_id` |
| `ledger_missing_with_existing_data` | 数据库 `data\state.sqlite3` 不见了，但已收集的文件还在（误删，或被杀毒软件隔离） | 不要从头开始：从回收站或杀毒软件的隔离区放回该文件，或者请 Claude 从 `data\backups` 里的备份恢复 |
| `mail_list_not_loaded` | 网页邮箱说有邮件，却显示了空列表 | 无需处理；这算作临时故障，下一次运行会重试 |
| `prepared_text_too_large`、`epub_part_missing`、`libreoffice_profile_unreadable` | 某个表格或电子书的文字多到无法读取，某本电子书已损坏，或者 LibreOffice 的私有设置文件已损坏 | 该文件会在报告里列为问题，并原样保留；最后一种情况请用 `support-info` 报告（§10） |
| `storage_or_contract_error` 或其他代码 | 意外情况 | 用 `support-info` 报告（§10） |

这里用到的术语在[术语表](GLOSSARY.md)中有解释（英文），设计文档见[文档列表](../README.zh-CN.md#从哪里开始读)。

## 12. 在 Mac 上（尚未测试）

CourseSync 已经有适用于 macOS 的代码（决定 D79、D80），但**还没有人在 Mac 上运行过它**。如果你来尝试，你就是第一位测试者：遇到任何停止，请报告它的 `reason_code` 和打印出来的内容（§10）。本指南的其余部分都相同，只有以下几点不同：

- **第 0 步。** 先安装 [Homebrew](https://brew.sh)；然后用 `brew install python@3.13` 安装 Python，用 `xcode-select --install` 安装 Git。（也可以用 python.org 的 Python，但之后还要运行“应用程序”里它的文件夹中的 **Install Certificates.command**，否则 Drive 下载会失败。）Chrome 和 Claude 桌面应用照常安装。
- **第 1 步。** 打开**终端**（Terminal，可用 Spotlight 搜索 *Terminal*），用 `cd ~` 进入你的个人文件夹，在那里克隆，这样项目就在 `~/CourseSync`。不要放在"桌面"或"文稿"里（iCloud 可能会同步它们），也不要放在 iCloud 云盘里。
- **第 2 步。** 在这个文件夹里运行 `bash scripts/setup.sh`。它做的五个步骤和 `setup.ps1` 一样，并在询问你之后安装 Poppler（`brew install poppler`）和 LibreOffice（`brew install --cask libreoffice`）。
- **所有命令。** 本指南里写 `.\.venv\Scripts\python.exe` 的地方，请输入 `.venv/bin/python`；路径用 `/` 而不是 `\`。
- **学校窗口**的配置文件夹在 `~/Library/Application Support/CourseSync/school-profile`（Windows 上是 `%LOCALAPPDATA%\CourseSync\school-profile`）。
- **第 6 步。** Mac 上的 Claude 桌面应用里，计划任务的用法相同；任务开始时 Mac 必须处于唤醒状态。
- **第 7 步。** 要使用 Obsidian，请运行一次 `bash scripts/setup-obsidian-vault.sh`，而不是 PowerShell 脚本。
