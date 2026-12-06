# CourseSync

English | [简体中文](README.zh-CN.md) | [Italiano](README.it.md)

CourseSync keeps track of your PoliTo course material, whatever you study. Each run it:

1. **collects** new and changed announcements and files from your course pages on the Teaching Portal, and optionally from a studio's Google Drive folder and your teachers' e-mails (never other students' uploads),
2. **reads** them completely (text and pictures) with Claude,
3. keeps a **course wiki** (assignments and their requirements, exam preparation, lecture topics, news) that you can browse or ask questions about,
4. writes one short English **report**: `data/reports/LATEST.md`.

> **New here? The easiest way: let Claude set it up.** Open Claude Code in a short folder such as `D:\` (the Claude desktop app's **Code** tab, or `claude` in a terminal) and send this line:
>
> ```text
> Set up CourseSync for me, following https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md
> ```
>
> Claude installs everything and stops when it needs you (to approve installs, sign in to PoliTo in Chrome, check your courses). See [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md).
>
> **Or do it yourself** with [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) (about 30–45 minutes, no programming needed). `school-setup` finds your courses on the portal and writes your course list, so you don't fill it in by hand.
>
> One student made this for their own courses and shares it so other students can use it too. It is **not affiliated with or endorsed by Politecnico di Torino**. If you run it, use only your own account, collect only what you may already see, and follow your school's IT and copyright rules. Course material is never part of this repository. License: [MIT](LICENSE).

Why: to know what the assignments are and what they require, and to prepare for the final exams. The one-page description of what it should do is [docs/VISION.md](docs/VISION.md).

## What you need

- **Windows 10 or 11.** macOS has code but is not yet tested ([guide §12](docs/GETTING_STARTED.md#12-on-a-mac-not-yet-tested)); Linux is not supported.
- **Google Chrome**, **Python** 3.12 or newer and **Git**, all free.
- **Your own PoliTo account.**
- **Claude Code with a paid Claude plan, one per person.** Claude does the reading, and each student runs CourseSync with their own plan. Without it, CourseSync still downloads and archives everything, but nothing is read. A first full semester uses a large part of a plan's usage limits ([what reading costs](docs/GETTING_STARTED.md#8-what-reading-costs)).

It runs on your own computer. Course files, the wiki, reports and logins never leave it or go into Git.

## Status (2026-12-04)

| Part | State |
| --- | --- |
| Set up | ✅ `school-setup` finds a student's courses on the portal, any major, and writes the course list. So far tried on the author's Architecture courses |
| Collect | ✅ Course pages (files and announcements), a studio's Drive folder (hand-in folders blocked, new folders held for a decision) and teachers' e-mails (read-only). Every version is kept |
| Read | ✅ Claude reads each file completely and writes a checked note. On the author's semester, 354 of 356 files are read (the other 2 are formats it can't read) |
| Wiki, report, library | ✅ Per course: assignments with a computed status, news, exam, topics. A daily report, a browsable library and an Obsidian vault |
| Changes | ✅ By command, never by editing a file: add a course, a teacher or a Drive folder; a new semester's courses; retire a finished course (checked weekly); stop collecting e-mail ([guide §6.1](docs/GETTING_STARTED.md#61-a-new-semester)) |
| Running | ✅ By hand ("run CourseSync" in Claude Code) or as a daily scheduled task in the Claude desktop app ([docs/DAILY_RUN.md](docs/DAILY_RUN.md)) |

Details and next steps: [docs/ROADMAP.md](docs/ROADMAP.md).

## Where to start reading

New to the project (or to programming)? Read in this order:

| # | Document | What you'll learn |
| --- | --- | --- |
| 0 | [docs/SETUP_WITH_CLAUDE.md](docs/SETUP_WITH_CLAUDE.md) | One line to paste into Claude Code: Claude sets it up with you |
| 0 | [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) | How to install and set it up for your own courses, by hand |
| 1 | [docs/VISION.md](docs/VISION.md) | What the user wants, in one page — every other doc follows it |
| 2 | [docs/PRD.md](docs/PRD.md) | The numbered requirements |
| 3 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built, and why each tool was chosen |
| 4 | [docs/SOURCES.md](docs/SOURCES.md) | The sources, collection, changes online, student uploads |
| 5 | [docs/WIKI.md](docs/WIKI.md) | How files are read, the wiki, the daily report |
| 6 | [docs/DAILY_RUN.md](docs/DAILY_RUN.md) | What happens in a run and how failures are handled |
| 7 | [docs/ROADMAP.md](docs/ROADMAP.md) | What's done, what's next |
| 8 | [docs/TESTING.md](docs/TESTING.md) | How we check it works |
| — | [docs/DECISIONS.md](docs/DECISIONS.md) | Why things are the way they are |
| — | [docs/GLOSSARY.md](docs/GLOSSARY.md) | Every term explained in plain English |
| — | [CLAUDE.md](CLAUDE.md) | Working rules for Claude (the AI that builds and runs this) |


## Quick start

The full setup, step by step, is in [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md). The short version: all commands run in PowerShell from your CourseSync folder.

Install everything with one command. It makes a private Python environment with the program's one package (Playwright, for the school portal), checks your computer, offers to install the two free tools that open course files (Poppler and LibreOffice), and runs the tests. It is safe to run again, and after `git pull` it updates:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Find your courses and write your course list (a Chrome window opens; sign in yourself):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

Sign in once more, so that later runs can sign in by themselves. Leave "Do not remember login" unticked, and replace `YOUR_SOURCE_ID` with any `polito_…` ID from `school-setup`'s answer:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source YOUR_SOURCE_ID
```

Then open Claude Code in the folder and say **run CourseSync**.

Run all automated tests:

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

## Reading in Obsidian

`data/vault/` is a clean [Obsidian](https://obsidian.md) vault with five folders (D50, D51):

| Folder | What it is | Who writes it |
| --- | --- | --- |
| `library` | the original course files, by course and folder (read-only) | the program |
| `reports` | the run reports; **`LATEST.md`** is the newest | Claude |
| `wiki` | summaries: **`INDEX.md`** → each course's assignments, exam, topics, news, one note per file | Claude |
| `my-work` | your own and your group's assignment work (see below) | you; Claude only `STATUS.md`, `README.md` and, when asked, new files in a new folder of its own under `drafts/` |
| `my-notes` | your own notes | only you |

`library`, `reports`, `wiki` and `my-work` are **junctions**: Windows shortcut-folders that show the real folders in `data/`. Nothing is copied, so the vault is always up to date and uses no extra space.

Set it up once (safe to run again; it never deletes anything), then in Obsidian choose **Open folder as vault** → your `CourseSync\data\vault` folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1
```

Good to know:
- Write only in `my-notes` and `my-work`. Each run rewrites `wiki` and `reports`, so your changes there would be lost or flagged by `wiki-check`.
- Links in reports and the wiki work in Obsidian; PDFs open inside Obsidian. Links to a *section* of a page open the page at the top — scroll or use Ctrl+F.
- Leave Obsidian's "Automatically update internal links" off (the setup script sets it), so renaming a file never rewrites the wiki.

## My work (assignments)

`data/my-work/` keeps your own and your group's work, so Claude can see what is done and help with what is next (D51). One folder per course (the wiki's short names: `up`, `history`, …), one folder per assignment:

```text
my-work/history/exercise-1/
  STATUS.md      what it is, due date, group, done / to do
  drafts/        draft-1.docx, draft-2.docx, …  (all kept, even unused ones)
  references/    material you looked up for it: PDFs, Word files, articles, screenshots
  submitted/     the final version exactly as you handed it in
```

- A course made of modules (like a studio) has a folder for each module, for that module's exercises, and one for the whole course, for work such as the group's final project (the author's Studio C: `aud`, `up`, `statistics` and `studio-c`). This matches the wiki, so the brief for `my-work/<course>/…` is always in `wiki/<course>/assignments.md`.
- `my-work/README.md` holds facts about you that Claude reads first: your team and your brief codes. Tell Claude when something there changes.
- Make the assignment folder yourself and put your files in. Number drafts so the order is clear.
- Copy what you look up into `references/` yourself (Claude never touches your Downloads folder). Claude can read it when you ask, like the rest of the folder.
- When you hand it in, put the final file in `submitted/` and tell Claude "History exercise 1 is submitted". Nothing is moved or deleted; the folder is simply finished.
- Ask Claude things like "help me with UP exercise 2" or "what's left for the Geomatics report?". Claude reads the brief from the wiki and your files here — only when you ask. It never changes your files; it writes only `STATUS.md` and, when you ask, new files in a new folder under `drafts/`.

`STATUS.md` looks like this (Claude can make it for you):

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

## Folder layout

```text
CourseSync/
  README.md            this file
  README.zh-CN.md      the same in Simplified Chinese
  README.it.md         the same in Italian
  CLAUDE.md            working rules for Claude
  docs/                design documents (English)
  config/              templates (*.example.json) + your sources.local.json and mail.local.json (written by school-setup; not in Git)
  src/coursesync/      the Python program
  scripts/             entry points and test runners
  tests/               automated tests
  data/                database, originals, wiki, reports, library, my-work, Obsidian vault (not in Git)
  validation/          evidence from real-world checks (not in Git)
```

## Privacy

School material is "for teaching use only — no redistribution". Other students' uploads are never collected. `data/`, `validation/` and `config/*.local.json` are listed in `.gitignore` so they are never committed. Never publish course files, the wiki or reports.
