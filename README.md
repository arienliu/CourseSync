# CourseSync

English | [简体中文](README.zh-CN.md)

A tool that keeps track of your PoliTo course material. Each run it:

1. **collects** new and changed announcements and files from six school course pages and one Google Drive folder (never other students' uploads),
2. **reads** them completely (text and pictures) with Claude,
3. keeps a **course wiki** — assignments and requirements, exam preparation, lecture topics, news — that you can browse or ask questions about,
4. writes one short English **report**: `data/reports/LATEST.md`.

> **New here? Start with [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md)** (about 30–45 minutes, no programming needed). A ready course list for the 2026/27 Architecture courses is in `config/sources.polito-2026-27.example.json`.
>
> One student made this for their own courses and shares it so classmates can use it too. It is **not affiliated with or endorsed by Politecnico di Torino**. If you run it, use only your own account, collect only what you may already see, and follow your school's IT and copyright rules. Course material is never part of this repository. License: [MIT](LICENSE).

Why: to know what the assignments are and what they require, and to prepare for the final exams. The one-page description of what it should do is [docs/VISION.md](docs/VISION.md).

It runs on your own Windows computer. Course files, the wiki, reports and logins never leave it or go into Git.

## Status (2026-10-21)

| Part | State |
| --- | --- |
| Collect | ✅ Works. 348 school files + Drive teacher files and 7 Google Docs/Slides exports archived; 92 student files collected by mistake were deleted; new Drive folders are held for a decision |
| Read | ✅ Works (M3). `reading-queue` lists what to read, `prepare` converts Office/Excel/ZIP, the `course-reader` helper writes one note per file, `wiki-check` verifies it. 27 of 194 readable files read so far; 45/45 known facts found in the test |
| Wiki, report, library | ✅ Works (M4). Per course: assignments (with computed status), news, exam, topics; the wiki's own Git history and `log.md`; the report in `data/reports/LATEST.md`; a browsable `data/library/` of read-only links |
| Running | ✅ By hand ("run CourseSync" in Claude Code) or as a daily scheduled task in the Claude desktop app ([docs/DAILY_RUN.md](docs/DAILY_RUN.md)) |

Details and next steps: [docs/ROADMAP.md](docs/ROADMAP.md).

## Where to start reading

New to the project (or to programming)? Read in this order:

| # | Document | What you'll learn |
| --- | --- | --- |
| 0 | [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) | How to install and set it up for your own courses |
| 1 | [docs/VISION.md](docs/VISION.md) | What the user wants, in one page — every other doc follows it |
| 2 | [docs/PRD.md](docs/PRD.md) | The numbered requirements |
| 3 | [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | How it is built, and why each tool was chosen |
| 4 | [docs/SOURCES.md](docs/SOURCES.md) | The 7 sources, collection, changes online, student uploads |
| 5 | [docs/WIKI.md](docs/WIKI.md) | How files are read, the wiki, the daily report |
| 6 | [docs/DAILY_RUN.md](docs/DAILY_RUN.md) | What happens in a run and how failures are handled |
| 7 | [docs/ROADMAP.md](docs/ROADMAP.md) | What's done, what's next |
| 8 | [docs/TESTING.md](docs/TESTING.md) | How we check it works |
| — | [docs/DECISIONS.md](docs/DECISIONS.md) | Why things are the way they are |
| — | [docs/GLOSSARY.md](docs/GLOSSARY.md) | Every term explained in plain English |
| — | [CLAUDE.md](CLAUDE.md) | Working rules for Claude (the AI that builds and runs this) |


## Quick start

The full setup, step by step, is in [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md). The short version: all commands run in PowerShell from your CourseSync folder.

Create the Python environment, then install the one third-party package (Playwright, used for the school portal):

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Log in to the school portal once (a Chrome window opens; sign in yourself and leave "Do not remember login" unticked):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source polito_geomatics_2026_27
```

Check a source without downloading anything:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-check --source polito_geomatics_2026_27 --download-limit 0
```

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
.\scripts\setup-obsidian-vault.ps1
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

- Studio C: its three parts keep their own folders, `aud`, `up` and `statistics`, for their exercises. `studio-c` is for work that belongs to the whole studio, such as the group's final project. This matches the wiki, so the brief for `my-work/<course>/…` is always in `wiki/<course>/assignments.md`.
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
  CLAUDE.md            working rules for Claude
  docs/                design documents (English)
  config/              sources.polito-2026-27.example.json (course list template) + sources.local.json (yours, not in Git)
  src/coursesync/      the Python program
  scripts/             entry points and test runners
  tests/               automated tests
  data/                database, originals, wiki, reports, library, my-work, Obsidian vault (not in Git)
  validation/          evidence from real-world checks (not in Git)
```

## Privacy

School material is "for teaching use only — no redistribution". Other students' uploads are never collected. `data/`, `validation/` and `config/*.local.json` are listed in `.gitignore` so they are never committed. Never publish course files, the wiki or reports.
