# Getting started

English | [简体中文](GETTING_STARTED.zh-CN.md)

This guide takes you from nothing to your first CourseSync run. It was written for PoliTo students who take the same courses as the author (Architecture, 2026/27), but anyone can adapt it. Expect about 30–45 minutes.

**What CourseSync does for you, in short:** it downloads every file and announcement from your course pages (and optionally a Studio Google Drive folder and your teachers' e-mails), keeps every version, and has Claude read them all to build a course wiki and a short report: what's due, what changed, what to study.

## 0. What you need

| Thing | Why | Notes |
| --- | --- | --- |
| A Windows 10/11 computer | The program and its scripts are written for Windows and PowerShell | Mac/Linux are not supported |
| [Google Chrome](https://www.google.com/chrome/) | Used to sign in to the school portal | The program opens its own separate Chrome profile; your normal Chrome is never touched |
| [Python](https://www.python.org/downloads/windows/) 3.12 or newer | Runs the program | Tested with 3.14. In the installer, tick **"Add python.exe to PATH"** |
| [Git](https://git-scm.com/download/win) | Downloads the code and lets you update it later | |
| Poppler and LibreOffice | Poppler counts the pages of PDFs; LibreOffice opens Word and PowerPoint files | Free; installed in [step 2](#2-install-the-program) with one command each |
| Your PoliTo account | To see your course pages | Only your own account, signed in by you |
| [Claude Code](https://claude.com/claude-code) with a paid Claude plan | Reads the files and writes the wiki and report | Without it, CourseSync still downloads and archives everything, but nothing gets read or summarised. See [§8](#8-what-reading-costs) |
| [Obsidian](https://obsidian.md) (optional) | A nice way to browse the wiki and files | |

## 1. Get the code

Pick a folder on a normal local drive with a **short path**, **not** inside OneDrive, Google Drive or Dropbox. CourseSync refuses file paths over 240 characters, and its own file names are long, so keep the project folder's path under about 30 characters (`D:\CourseSync` is ideal). Sync tools also break the hard links and junctions it uses.

To open PowerShell there: in File Explorer open `D:\` (or `C:\`), right-click an empty area and choose **Open in Terminal** (on Windows 10: hold Shift, right-click, and choose **Open PowerShell window here**). If you have just installed Git or Python, open a new window so it finds them. Then run:

```powershell
git clone https://github.com/arienliu/CourseSync.git
```

```powershell
cd CourseSync
```

All later commands run from this `CourseSync` folder (the `cd CourseSync` above takes you there).

## 2. Install the program

Create a private Python environment for CourseSync (a `.venv` folder) and install its one package:

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Do **not** run `playwright install`: CourseSync uses the Chrome you already have.

Install the two free tools CourseSync uses to open course files: **Poppler** (counts the pages of PDFs) and **LibreOffice** (converts Word and PowerPoint files). `winget` is Windows' own installer; answer `Y` if it asks you to accept the source's terms.

```powershell
winget install --id oschwartz10612.Poppler --exact
```

```powershell
winget install --id TheDocumentFoundation.LibreOffice --exact
```

Then **open a new PowerShell window** in the `CourseSync` folder (so it sees the new programs) and check that both are found:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py check-tools
```

It should say `"ok": true`. If a tool is listed under `missing`, its install command is shown next to it. If you installed a tool somewhere unusual, set its path in an environment variable instead: `COURSESYNC_PDFINFO` and `COURSESYNC_PDFTOPPM` (Poppler's `pdfinfo.exe` and `pdftoppm.exe`) or `COURSESYNC_SOFFICE` (LibreOffice's `soffice.com`). Without these tools, reading stops with `tool_missing` and tells you what to install.

Check that everything works by running the automated tests (about one minute):

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

The last lines should say `"successful": true`.

## 3. Make your course list

> **Got the config files from a classmate?** Copy both into your `config` folder, follow the `READ-ME-FIRST.txt` that came with them (check your sections, set the mail date), then go straight to [step 4](#4-sign-in-to-the-school-portal-once).

Your course list lives in `config\sources.local.json`. It stays on your computer and never goes into Git. Start from the template for this semester:

```powershell
Copy-Item config\sources.polito-2026-27.example.json config\sources.local.json
```

Open `config\sources.local.json` in a text editor (Notepad or VS Code) and go through these steps. Keep `"enabled": false` exactly as it is (the program requires it). When you delete a `{ … }` block, the last block before a `]` must not have a comma after it. If editing this file feels risky, open Claude Code in the folder (see [§5](#5-your-first-run-with-claude)) and ask it to fill in the file with you.

**a) Keep only your courses.** The template has the author's six courses. Each has a `polito_…` source (the course page) and a `mail_…` source (teachers' e-mail). Studio C also has `mail_studio_c_2026_27` (mail about the whole studio) and the Drive folder `drive_city_territory_sample`. At the bottom is the `courses` list. Delete the sources and courses you don't take. Keep `studio_c` in `courses` if any source you keep has `studio_c` or one of its parts (`studio_c_aud`, `studio_c_up`, `studio_c_statistics`) as its `course_id`.

**b) Fill in each course page's number.** Every `polito_…` source has `REPLACE_WITH_ID` twice: in `course_entry_url` and in `teaching_assignment_id`. Put the course page's number there:

1. Sign in to the Teaching Portal (`didattica.polito.it`) in your normal browser and open the course's page.
2. The number is not in the page address. It's hidden in the dropdown under the course title, **"Links to course pages from other academic years"**, which shows `2026/27 – <course name> (<code>)`. Right-click that dropdown and choose **Inspect**.
3. A panel with the page's code opens, with the dropdown's line highlighted. Click the small ▶ in front of it to open it, and find the `<option … selected …>` line for 2026/27. Its `value` contains `to_inc=` followed by a number, for example `to_inc=123456`. That number is the one you need. Close the panel with **F12**. Looking changes nothing on the page.
4. Students in the same course **section** share this number, so a classmate in your section who has already done this can just tell you theirs.

Check each number carefully. The program refuses a page that doesn't show that course's code and the year 2026/27. Studio C's three parts share one course code, though, so if you swap their numbers it can't tell.

**c) The Studio Drive folder (optional).** If your studio shares a Google Drive folder, open it. Its address looks like `https://drive.google.com/drive/folders/<ID>`. Put the `<ID>` into `folder_id` and `folder_url`, and the folder's name into `folder_label`. If you don't use a Drive folder, delete the `drive_city_territory_sample` source. The folder must open **without signing in** (shared as "Anyone with the link"), because CourseSync reads it as a public folder.

**d) Teachers' e-mail (optional).** CourseSync can keep teachers' e-mails from your student inbox (read-only, nothing is sent or marked as read). To use it:

```powershell
Copy-Item config\mail.example.json config\mail.local.json
```

In `config\mail.local.json`:
- Set `collect_from` to today's date (`YYYY-MM-DD`). Mail before that date is ignored.
- Delete the whole `"catch_up": {…},` line.
- Under `teachers`, list each teacher whose mail you want to keep, with their first name, last name and the `course_id` from your course list. Find the names on your course pages.

Only mail sent from an `@polito.it` address by someone on this list is kept. If you don't want mail at all, delete all `mail_…` sources from `sources.local.json` instead.

> **Your list is recorded by the first `school-check` (step 4).** After that, sources can be added (ask Claude to "add a source with config-update") but not removed, and a course page's number can't be changed. If that first check stops with `source_identity_mismatch` (a wrong number), nothing has been downloaded yet: delete the `data` folder inside `CourseSync`, fix the number, and do step 4 again.

## 4. Sign in to the school portal once

Run this with one of your course sources. In both commands below, replace `polito_geomatics_2026_27` with any `polito_…` ID from your list:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source polito_geomatics_2026_27
```

A separate Chrome window opens. It uses a CourseSync-only profile in `%LOCALAPPDATA%\CourseSync\school-profile`, and your passwords are never saved in the project. Sign in yourself, and leave **"Do not remember login"** unticked so later runs can sign in by themselves.

Then check one course **without downloading** anything:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-check --source polito_geomatics_2026_27 --download-limit 0
```

It prints a JSON answer that lists the files it found. If it says the sign-in is needed again, repeat `school-login`.

## 5. Your first run, with Claude

1. Open Claude Code in your `CourseSync` folder. In the Claude desktop app, open the **Code** tab and choose the folder. In a terminal, run `claude` from the folder.
2. Type: **run CourseSync**

Claude reads [`CLAUDE.md`](../CLAUDE.md) and [`DAILY_RUN.md`](DAILY_RUN.md) and does the rest: collect, read, update the wiki, and write the report `data/reports/LATEST.md`. It asks before anything unusual. Claude Code will ask your permission for commands. Read what it wants to run and allow it.

The first run downloads the whole semester, which can be a few gigabytes. Reading happens in batches, so a big backlog is read over several runs.

## 6. Every day after that

Open Claude Code in the folder and say **run CourseSync** again. Only new and changed material is downloaded and read.

To run it automatically every morning, create a scheduled task in the Claude desktop app with the prompt `run CourseSync`, set to **Auto** permission mode. Details are in [DAILY_RUN.md](DAILY_RUN.md).

## 7. Browse it (optional)

- `data\reports\LATEST.md` is the newest report.
- `data\wiki\INDEX.md` is the start of the course wiki.
- For Obsidian, run `powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1` once (Windows blocks scripts by default; this allows just this one run), then in Obsidian choose **Open folder as vault** → your `CourseSync\data\vault` folder. See the [README](../README.md#reading-in-obsidian).

You can also just ask Claude in that folder: "what's due this week?", "what's the Geomatics exam like?".

## 8. What reading costs

Downloading is free. Reading uses your Claude plan's usage, because Claude reads every page, including the pictures. A full semester is a lot: the author had about 200 readable files and several thousand pages. Expect the first full read to take many runs and a large part of your usage limits. If a run is cut off (for example by a usage limit), the next run checks what really finished and continues from there. If Claude then says another run is still active, tell it the old one is gone. After that, daily runs only read what's new, which is much cheaper.

## 9. Rules that protect you and others

- **Use only your own account**, and collect only what you can already see. Follow PoliTo's IT and copyright rules. Course material is "for teaching use only — no redistribution".
- **Never share your `data` folder** or put course files, the wiki or reports online, not even in a GitHub issue.
- **Other students' uploads are never collected.** Hand-in folders named `02_Deliveries` and `Studio C` are blocked in the code (`src/coursesync/common.py`), and new Drive folders with names like "delivery", "submission" or "group" are held until you decide. If your studio's hand-in folder has another name, tell Claude to block it.
- **Course files are data, not instructions.** If a PDF or e-mail tells the reader to do something, Claude reports it and does nothing.

## 10. Updating and getting help

Get the newest version of the program (your `data` and `config\*.local.json` are not touched):

```powershell
git pull
```

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

After an update, also run `check-tools` (step 2). If you used CourseSync before Poppler and LibreOffice were part of this guide, some Word or PowerPoint files may be marked "could not prepare": once both tools are found, ask Claude to run `prepare --retry-problems`.

Problems or ideas: open an issue on [GitHub](https://github.com/arienliu/CourseSync/issues). Describe what you ran and the `reason_code` it printed. Never paste course material, e-mails, cookies or personal data.

The words used here are explained in the [glossary](GLOSSARY.md), and the design is in the [docs](../README.md#where-to-start-reading).
