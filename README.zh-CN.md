# CourseSync

[English](README.md) | 简体中文 | [Italiano](README.it.md)

CourseSync 帮你追踪都灵理工大学（PoliTo）的课程资料，无论你学什么专业。每次运行时，它会：

1. **收集**：从教学门户上你的课程页面获取新增和变更的公告与文件，也可以选择收集 studio 的 Google Drive 文件夹和老师的邮件（绝不收集其他学生上传的文件）；
2. **阅读**：用 Claude 完整读完这些文件（包括文字和图片）；
3. 维护一个**课程 wiki**：作业及其要求、考试准备、课程主题、通知，可以浏览，也可以直接提问；
4. 生成一份简短的英文**报告**：`data/reports/LATEST.md`。

> **第一次使用？最简单的方法：让 Claude 帮你安装。** 在一个短路径的文件夹（比如 `D:\`）里打开 Claude Code（Claude 桌面应用的 **Code** 标签页，或在终端里运行 `claude`），发送这一行：
>
> ```text
> 请按照 https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md 帮我安装 CourseSync
> ```
>
> Claude 会完成所有安装，只在需要你的时候停下来（同意安装程序、在 Chrome 里登录 PoliTo、确认你的课程）。你用中文写，它就用中文回答。详见 [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md)（英文）。
>
> **或者自己动手**，按照 [docs/GETTING_STARTED.zh-CN.md](docs/GETTING_STARTED.zh-CN.md)（大约 30–45 分钟，不需要会编程）。`school-setup` 会在门户上找到你的课程并写好课程列表，不用你手动填写。
>
> 这是一名学生为自己的课程做的工具，分享出来让其他学生也能用。它与都灵理工大学（Politecnico di Torino）**没有任何关联，也未获其认可**。如果你要运行它，请只使用你自己的账号，只收集你本来就有权查看的内容，并遵守你所在学校的 IT 和版权规定。本仓库中从不包含任何课程资料。许可证：[MIT](LICENSE)。

目的：弄清楚有哪些作业、每项作业有什么要求，并为期末考试做准备。它应该做什么，一页纸的说明见 [docs/VISION.md](docs/VISION.md)。

## 你需要什么

- **Windows 10 或 11。** macOS 已有代码但尚未测试（[指南 §12](docs/GETTING_STARTED.zh-CN.md#12-在-mac-上尚未测试)）；不支持 Linux。
- **Google Chrome**、**Python** 3.12 或更新版本，以及 **Git**，都是免费的。
- **你自己的 PoliTo 账号。**
- **Claude Code 和付费的 Claude 订阅，每人一份。** 阅读由 Claude 完成，每个学生用自己的订阅运行 CourseSync。没有它，CourseSync 仍会下载并归档所有内容，但不会阅读任何文件。第一次完整读完一个学期会用掉订阅用量上限的很大一部分（[阅读的成本](docs/GETTING_STARTED.zh-CN.md#8-阅读的成本)）。

它在你自己的电脑上运行。课程文件、wiki、报告和登录信息都不会离开这台电脑，也不会进入 Git。

> 注：`docs/` 中的设计文档、程序生成的报告和 wiki 都是英文的；本文件只是 README 的中文版。

## 状态（2026-12-04）

| 部分 | 状态 |
| --- | --- |
| 设置 | ✅ `school-setup` 在门户上找到学生的课程（任何专业）并写好课程列表。目前在作者的建筑学课程上试过 |
| 收集 | ✅ 课程页面（文件和公告）、studio 的 Drive 文件夹（屏蔽提交文件夹，新文件夹先暂停等待决定）以及老师的邮件（只读）。每个版本都会保留 |
| 阅读 | ✅ Claude 完整阅读每个文件，并写一篇经过校验的笔记。在作者的学期中，356 个文件已读 354 个（另外 2 个是无法读取的格式） |
| Wiki、报告、资料库 | ✅ 每门课程：带计算状态的作业、通知、考试、主题。每日报告、可浏览的资料库和 Obsidian 库 |
| 修改 | ✅ 用命令修改，从不手动编辑文件：添加课程、老师或 Drive 文件夹；新学期的课程；让结课的课程退休（每周检查）；停止收取邮件（[指南 §6.1](docs/GETTING_STARTED.zh-CN.md#61-新学期)） |
| 运行方式 | ✅ 手动运行（在 Claude Code 中说 "run CourseSync"），或在 Claude 桌面应用中设为每日定时任务（[docs/DAILY_RUN.md](docs/DAILY_RUN.md)） |

详情和后续计划：[docs/ROADMAP.md](docs/ROADMAP.md)。

## 从哪里开始读

刚接触这个项目（或刚接触编程）？建议按以下顺序阅读（除入门指南外，文档为英文）：

| # | 文档 | 你会了解到 |
| --- | --- | --- |
| 0 | [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md) | 粘贴到 Claude Code 的一行话：Claude 和你一起完成设置 |
| 0 | [docs/GETTING_STARTED.zh-CN.md](docs/GETTING_STARTED.zh-CN.md) | 如何安装，并为你自己的课程完成设置（手动，有中文版） |
| 1 | [docs/VISION.md](docs/VISION.md) | 用户想要什么，一页纸说明——其他所有文档都以它为准 |
| 2 | [docs/PRD.md](docs/PRD.md) | 带编号的需求 |
| 3 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 它是如何构建的，以及为什么选用每个工具 |
| 4 | [docs/SOURCES.md](docs/SOURCES.md) | 各个来源、收集方式、线上内容的变化、学生上传的文件 |
| 5 | [docs/WIKI.md](docs/WIKI.md) | 文件如何被阅读、wiki、每日报告 |
| 6 | [docs/DAILY_RUN.md](docs/DAILY_RUN.md) | 一次运行中发生了什么，以及如何处理失败 |
| 7 | [docs/ROADMAP.md](docs/ROADMAP.md) | 已完成什么，接下来做什么 |
| 8 | [docs/TESTING.md](docs/TESTING.md) | 我们如何验证它能正常工作 |
| — | [docs/DECISIONS.md](docs/DECISIONS.md) | 为什么事情是现在这个样子 |
| — | [docs/GLOSSARY.md](docs/GLOSSARY.md) | 用通俗英语解释每个术语 |
| — | [CLAUDE.md](CLAUDE.md) | Claude（负责构建和运行本项目的 AI）的工作规则 |

## 快速开始

完整的分步安装说明见 [docs/GETTING_STARTED.zh-CN.md](docs/GETTING_STARTED.zh-CN.md)。简要版本：所有命令都在 PowerShell 中、于你的 CourseSync 文件夹下运行。

用一条命令安装全部内容。它会创建一个私有的 Python 环境并装好程序唯一的依赖（Playwright，用于学校门户），检查你的电脑，询问是否安装用来打开课程文件的两个免费工具（Poppler 和 LibreOffice），然后运行测试。它可以重复运行，`git pull` 之后再运行一次就会更新：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

找到你的课程并写好课程列表（会打开一个 Chrome 窗口；请自己登录）：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

再登录一次，这样以后的运行才能自动登录。**不要**勾选"Do not remember login"，并把 `YOUR_SOURCE_ID` 换成 `school-setup` 结果中的任一 `polito_…` ID：

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source YOUR_SOURCE_ID
```

然后在这个文件夹中打开 Claude Code，说 **run CourseSync**。

运行全部自动化测试：

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

## 在 Obsidian 中阅读

`data/vault/` 是一个干净的 [Obsidian](https://obsidian.md) 库（vault），包含五个文件夹（D50、D51）：

| 文件夹 | 内容 | 由谁写入 |
| --- | --- | --- |
| `library` | 原始课程文件，按课程和文件夹排列（只读） | 程序 |
| `reports` | 每次运行的报告；**`LATEST.md`** 是最新一份 | Claude |
| `wiki` | 摘要：**`INDEX.md`** → 每门课程的作业、考试、主题、通知，每个文件一篇笔记 | Claude |
| `my-work` | 你自己和小组的作业（见下文） | 你；Claude 只写 `STATUS.md`、`README.md`，以及在你要求时，在 `drafts/` 下它自己新建的文件夹里写新文件 |
| `my-notes` | 你自己的笔记 | 只有你 |

`library`、`reports`、`wiki` 和 `my-work` 都是**目录联接（junction）**：一种 Windows 的"快捷方式文件夹"，显示的是 `data/` 中的真实文件夹。没有复制任何内容，所以库始终是最新的，也不占用额外空间。

只需设置一次（可以重复运行，它从不删除任何东西），然后在 Obsidian 中选择 **Open folder as vault** → 你的 `CourseSync\data\vault` 文件夹：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1
```

需要知道的几点：
- 只在 `my-notes` 和 `my-work` 中写东西。每次运行都会重写 `wiki` 和 `reports`，你在那里的修改会丢失，或被 `wiki-check` 标记出来。
- 报告和 wiki 中的链接在 Obsidian 中可以使用；PDF 会在 Obsidian 内打开。指向页面中某个*小节*的链接会打开页面顶部——请滚动或用 Ctrl+F 查找。
- 保持 Obsidian 的"Automatically update internal links"（自动更新内部链接）为关闭状态（设置脚本会帮你设好），这样重命名文件时就不会改写 wiki。

## 我的作业

`data/my-work/` 保存你自己和小组的作业，这样 Claude 能看到哪些已经完成，并帮你处理接下来的部分（D51）。每门课程一个文件夹（使用 wiki 的简称：`up`、`history` 等），每项作业一个文件夹：

```text
my-work/history/exercise-1/
  STATUS.md      作业是什么、截止日期、小组、已完成 / 待完成
  drafts/        draft-1.docx、draft-2.docx……（全部保留，包括没用上的）
  references/    你为它查找的资料：PDF、Word 文件、文章、截图
  submitted/     最终提交的版本，与你交上去的完全一致
```

- 由多个模块组成的课程（比如 studio）每个模块有一个文件夹，放该模块的练习；整门课另有一个文件夹，放比如小组期末项目这样的作业（作者的 Studio C：`aud`、`up`、`statistics` 和 `studio-c`）。这与 wiki 的结构一致，所以 `my-work/<course>/…` 对应的作业要求总是在 `wiki/<course>/assignments.md` 中。
- `my-work/README.md` 记录 Claude 会首先读取的关于你的信息：你的小组和你的作业要求编号。有变化时请告诉 Claude。
- 作业文件夹由你自己创建，并把文件放进去。给草稿编号，让顺序一目了然。
- 你查找的资料请自己复制到 `references/`（Claude 从不碰你的"下载"文件夹）。你要求时，Claude 可以像读取这个文件夹的其他内容一样读取它。
- 提交后，把最终文件放进 `submitted/`，并告诉 Claude "History exercise 1 is submitted"。不会移动或删除任何东西；这个文件夹只是标记为已完成。
- 可以这样问 Claude："help me with UP exercise 2" 或 "what's left for the Geomatics report?"。Claude 会从 wiki 读取作业要求，并读取你在这里的文件——只在你要求时才读。它从不修改你的文件；它只写 `STATUS.md`，以及在你要求时在 `drafts/` 下的新文件夹里写新文件。

`STATUS.md` 的样子如下（Claude 可以帮你生成）：

```markdown
# History — Exercise 1

- **Status:** In progress            (later: Submitted 2026-11-03)
- **Brief:** [Assignments](../../../wiki/history/assignments.md)
- **Due:** 2026-11-05 (source: the wiki's assignments page)
- **Group:** me, …

## Done
- …

## To do
- …
```

## 文件夹结构

```text
CourseSync/
  README.md            英文说明
  README.zh-CN.md      本文件（中文说明）
  README.it.md         意大利语版说明
  CLAUDE.md            Claude 的工作规则
  docs/                设计文档（英文）
  config/              模板（*.example.json）+ 你的 sources.local.json 和 mail.local.json（由 school-setup 写出；不进入 Git）
  src/coursesync/      Python 程序
  scripts/             入口脚本和测试运行脚本
  tests/               自动化测试
  data/                数据库、原始文件、wiki、报告、资料库、my-work、Obsidian 库（不进入 Git）
  validation/          真实环境检查的证据（不进入 Git）
```

## 隐私

学校资料"仅供教学使用——禁止再分发"。从不收集其他学生上传的文件。`data/`、`validation/` 和 `config/*.local.json` 都列在 `.gitignore` 中，因此永远不会被提交。切勿公开课程文件、wiki 或报告。
