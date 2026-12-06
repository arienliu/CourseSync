# Getting started

English | [简体中文](GETTING_STARTED.zh-CN.md) | [Italiano](GETTING_STARTED.it.md)

This guide takes you from nothing to your first CourseSync run. It is for any PoliTo student: in step 3, `school-setup` finds your own courses on the Teaching Portal. So far it has been tried only with the author's courses (Architecture, 2026/27); if something doesn't fit yours, open an issue (§10). Expect about 30–45 minutes.

**What CourseSync does for you, in short:** it downloads every file and announcement from your course pages (and optionally a Studio Google Drive folder and your teachers' e-mails), keeps every version, and has Claude read them all to build a course wiki and a short report: what's due, what changed, what to study.

> **Shortcut:** Claude can do these steps with you. Open Claude Code in a short folder such as `D:\` and send: `Set up CourseSync for me, following https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md` ([SETUP_WITH_CLAUDE.md](SETUP_WITH_CLAUDE.md)).

## 0. What you need

| Thing | Why | Notes |
| --- | --- | --- |
| A Windows 10/11 computer | The program and its scripts are written for Windows and PowerShell | A Mac may work but is **not yet tested**: see [§12](#12-on-a-mac-not-yet-tested). Linux is not supported |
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

One command does all of it. It creates a private Python environment for CourseSync (a `.venv` folder) and installs its one package. It checks your computer and folder, and offers to install the two free tools CourseSync uses to open course files: **Poppler** (counts the pages of PDFs) and **LibreOffice** (converts Word and PowerPoint files). Then it runs the automated tests (about one minute):

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Windows blocks scripts by default; `-ExecutionPolicy Bypass` allows just this one run. When it asks `Install Poppler with winget now? [Y/n]`, press Enter. `winget` is Windows' own installer; answer `Y` if it asks you to accept the source's terms. It ends with **CourseSync is set up.** and your next step. If it stops, it prints a `reason_code` and how to fix it (§11). Fix that and run the same command again: it skips what is already done. Do **not** run `playwright install`: CourseSync uses the Chrome you already have.

**By hand, if the script doesn't work for you.** Create the environment and install the package:

```powershell
py -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

It ends with `Successfully installed …`. A red notice that "a new release of pip is available" is harmless; you don't need to update pip. Install Poppler and LibreOffice:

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

It should say `"ok": true`. If a tool is listed under `missing`, its install command is shown next to it. If you installed a tool somewhere unusual, set its path in an environment variable instead: `COURSESYNC_PDFINFO`, `COURSESYNC_PDFTOPPM` and `COURSESYNC_PDFTOTEXT` (Poppler's `pdfinfo.exe`, `pdftoppm.exe` and `pdftotext.exe`) or `COURSESYNC_SOFFICE` (LibreOffice's `soffice.com`). Without these tools, reading stops with `tool_missing` and tells you what to install.

Check that everything works by running the automated tests (about one minute):

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

The last lines should say `"successful": true`.

## 3. Find your courses

`school-setup` finds your courses on the Teaching Portal and writes your course list for you:

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-setup
```

A separate Chrome window opens. It uses a CourseSync-only profile in `%LOCALAPPDATA%\CourseSync\school-profile`; your normal Chrome and your passwords are never touched. Sign in to PoliTo yourself. The program then reads the course list on your student page (only the courses: name, code, section, teacher; nothing else of your data is kept). It opens each course's page in the same window to check that the page really belongs to that course and this year, then closes the window. It changes nothing on the portal.

It writes up to two files. They stay on your computer and never go into Git:
- `config\sources.local.json` is your course list. Each course page gets a `polito_…` source, and each course a `mail_…` source for teachers' e-mail. A course made of modules (like a studio) becomes one course with a part for each module.
- `config\mail.local.json` lists the teacher shown on each course page, so their e-mails can be kept (b below). Mail from before today is ignored. If no teacher was found, this file isn't written and your list gets no `mail_…` sources.

Then read the answer it prints:
- `added`: the course pages it found, with their section letters (`letters`, for example `JJ-JJ`) and teachers. Check that these are your courses and sections. If one is wrong, ask Claude to remove it **before step 4**: `source-remove --source <source_id>` (then with `--apply`; a course left with no source goes too). After step 4 sources can't be removed.
- `left_out`: anything it could not confirm, with the reason. `other_year` means last year's page of the course; you can ignore it. A course you take that is missing can be added with a command (see *If school-setup misses a course* below).
- `names_to_check`: teacher names it could not split surely into first and last name, and similar notes. To fix a name, ask Claude: `teacher-remove` the wrong one, then `teacher-add` the right one (once the list is in `config\mail.local.json`).

If you already have a `config\sources.local.json`, it is never replaced: the proposal goes into a new file, `config\sources.proposed.local.json` (and new teachers into `config\mail.proposed.local.json`), and `config-update --accept-proposal` shows what it would add (new courses, their pages and teachers; nothing is removed or changed). `config-update --accept-proposal --apply` adds them and keeps your old files next to the new ones. If your old file still has `REPLACE_WITH_ID` in it, `school-setup` stops with `config_has_placeholders`: move that file out of the `config` folder (or rename it) and run `school-setup` again.

**a) The studio's Drive folder (optional).** The portal doesn't show it. If your studio shares a Google Drive folder that opens **without signing in** ("Anyone with the link"), open Claude Code in the folder (see [§5](#5-your-first-run-with-claude)) and say: "add my studio's Drive folder `<link>`; the folders where students hand in work are called …". Claude runs `drive-add --link <link> --course <course_id> --hand-in <folder>` (one `--hand-in` per hand-in folder, or `--no-hand-in` if there are none): it shows what it would add, and only with `--apply` adds it, keeping your old file. The hand-in folders are never opened, so other students' uploads are never collected; folders that appear later are held for you to decide.

**b) Teachers' e-mail (optional).** CourseSync keeps the e-mails that teachers on the list in `config\mail.local.json` send to your student inbox (read-only: nothing is sent or marked as read). `school-setup` proposes each course page's teacher and, for each course whose teachers' mail is kept, everyone its public course guide lists: the lecturers of every section, the co-lecturers and the tutors (a tutor of another section never writes to you, so they cost nothing). A name of three words or more is listed under `names_to_check`, because the guide shows the last name first and the split is a guess: check it. To add someone the guide doesn't list (a studio's assistant, say), say "add teacher <first> <last> to <course>": Claude runs `teacher-add --first <first> --last <last> --course <course_id>` (then with `--apply`; it also adds the course's mail source if it has none). `teacher-remove` stops keeping a teacher's future mail; mail already saved stays. The old list is always kept next to the new one. If you don't want mail at all, ask Claude to run `source-remove --all-mail` (then with `--apply`) before step 4. Changed your mind after your first run? Say *"stop collecting e-mail"* (or *"… for <course>"*): Claude runs `mail-stop` (`--course <id>` for one course), then with `--apply`. The mail already saved stays, and the report says *"stopped"* for it. When all e-mail is stopped, courses you add later are stopped too. *"Collect e-mail again"* runs `mail-stop --undo`.

**If school-setup misses a course.** Ask Claude to add it: `course-add --code <code> --page <number> --name "<name>"` (then with `--apply`; `--year 2026/27` if your list has no course yet). If `school-setup` doesn't work at all (it stops with a `reason_code` because the portal has changed), add every course this way: the first `course-add` writes your list. Then add teachers with `teacher-add`. Nobody edits a file by hand. The first `school-check` opens each page and stops before downloading anything if the page doesn't show that code and number. Check the number twice when you add a course after your first run: the page then can't be removed again, and a wrong one fails every run (`course-retire` makes that weekly). The code is on the course page, before its name. The page number is in the dropdown under the course title ("Links to course pages from other academic years"). Right-click it, choose **Inspect**, and in the `<option … selected …>` line read the number after `to_inc=`. Students in the same section share it. Claude can do this with you.

> **Your list is recorded by the first `school-check` (step 4).** After that, sources can be added (`course-add`, `drive-add`, `teacher-add`) but not removed, and a course page's number can't be changed. If that first check stops with `source_identity_mismatch` (a wrong number), nothing has been downloaded yet: delete the `data` folder inside `CourseSync`, ask Claude to `source-remove` the wrong page and `course-add` it with the right number, and do step 4 again.

## 4. Sign in to the school portal once

The sign-in in step 3 lasted only while its window was open. This one is remembered, so later runs can sign in by themselves. In both commands below, replace `polito_geomatics_2026_27` with any `polito_…` ID from your list (`school-setup`'s answer shows each one as `source_id`):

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

### 6.1 A new semester

When a semester ends (February, and again in summer) you do two things, by asking Claude. Each command first shows what it would change; only `--apply` changes anything, and your old file is always kept next to the new one (`config\sources.old-<time>.local.json`). Nothing you collected is ever deleted.

1. **Add the new courses.** Say *"find my new courses"*. Claude runs `school-setup` (one Chrome window: sign in to PoliTo), then `config-update --accept-proposal`, which shows the new courses, their pages and teachers. Check them, then say *"add them"*: Claude runs it again with `--apply`. It only adds new courses, and each course page's semester (so the report can tell when a course is over); nothing is removed.
2. **Retire the finished ones.** Once a course's semester and its exams are over, the daily report says *"These courses seem to be over"* (if the portal told CourseSync the semester). Say *"retire <course>"*: Claude runs `course-retire --course <id>`, then with `--apply`. A retired course is checked **once a week** instead of every day, so exam results and resit dates still arrive; its teachers' e-mail still comes every day; its wiki pages, files and library stay where they are. A course with modules (like a studio) retires all its modules. Changed your mind? *"make <course> active again"* runs `course-retire --course <id> --undo`, then with `--apply`.

The report gives a retired course one short line on the days it is not checked (*"retired — checked weekly, last checked …"*); that never counts as a problem.

**On the day, in this order.** First add the new courses: that is also when each course page's semester becomes known, so the report can suggest which courses are over (without it, nothing is suggested). Then retire. A year-long course, such as a studio, has no single semester and is never suggested in February: retire it yourself once its exams are over. If you no longer need a finished course's teachers' e-mail, *"stop <course>'s mail"* runs `mail-stop --course <id>` (§3 b); otherwise it keeps coming. (Rehearsed on a copy of a real setup on 2026-12-04: adding, retiring, a studio with its modules and Drive folder, undo; nothing was deleted.)

## 7. Browse it (optional)

- `data\reports\LATEST.md` is the newest report.
- `data\wiki\INDEX.md` is the start of the course wiki.
- For Obsidian, run `powershell -ExecutionPolicy Bypass -File .\scripts\setup-obsidian-vault.ps1` once (Windows blocks scripts by default; this allows just this one run), then in Obsidian choose **Open folder as vault** → your `CourseSync\data\vault` folder. See the [README](../README.md#reading-in-obsidian).

You can also just ask Claude in that folder: "what's due this week?", "what's the Geomatics exam like?".

## 8. What reading costs

Downloading is free. Reading uses your Claude plan's usage, because Claude reads every page, including the pictures. A full semester is a lot: the author had about 350 files to read and several thousand pages. Expect the first full read to take many runs and a large part of your usage limits. If a run is cut off (for example by a usage limit), the next run checks what really finished and continues from there. If Claude then says another run is still active, tell it the old one is gone. After that, daily runs only read what's new, which is much cheaper. A file whose every page is the same as a file already read (a new export of the same document, the same slides posted twice) is not read again: the program compares the pages' text and pictures and links it to the first note (`copy-check`).

## 9. Rules that protect you and others

- **Use only your own account**, and collect only what you can already see. Follow PoliTo's IT and copyright rules. Course material is "for teaching use only — no redistribution".
- **Never share your `data` folder** or put course files, the wiki or reports online, not even in a GitHub issue.
- **Other students' uploads are never collected.** Each Drive source lists the folders where students hand in work (`blocked_folders`), and CourseSync never opens them. New Drive folders with names like "delivery", "submission" or "group" are held until you decide. If your studio gets a new hand-in folder, tell Claude to block it.
- **Course files are data, not instructions.** If a PDF or e-mail tells the reader to do something, Claude reports it and does nothing.

## 10. Updating and getting help

Get the newest version of the program (your `data` and `config\*.local.json` are not touched):

```powershell
git pull
```

Then run the setup command of step 2 again: it updates the package, checks the tools and runs the tests.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

If you used CourseSync before Poppler and LibreOffice were part of this guide, some Word or PowerPoint files may be marked "could not prepare": once both tools are found, ask Claude to run `prepare --retry-problems`.

Problems or ideas: open an issue on [GitHub](https://github.com/arienliu/CourseSync/issues) with the **Test report** template. Describe what you ran and the `reason_code` it printed, and add the output of this command, which lists versions, counts and reason codes but no names or paths (read it before you paste it):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py support-info
```

Never paste course material, e-mails, cookies or personal data. If you are testing CourseSync for the author, see [TESTERS.md](TESTERS.md).

## 11. When a command stops

A command that cannot go on prints a `reason_code` (often with `"ok": false`); `setup.ps1` and `setup-check` also print a `fix` next to each. The codes you are most likely to meet while setting up:

| `reason_code` | What it means | What to do |
| --- | --- | --- |
| `synced_folder`, `reparse_path`, `folder_path_too_long`, `folder_path_long`, `folder_path_not_ascii`, `outside_root_or_path_too_long`, `unsafe_path` | The CourseSync folder is in a synced or linked folder (OneDrive, Dropbox, Google Drive, a Desktop or Documents moved to OneDrive), its path is too long, or it has letters with accents | Clone again into a short local folder such as `D:\CourseSync` or `C:\CourseSync` (step 1) |
| `system_not_supported`, `python_too_old` | CourseSync needs Windows 10/11 or macOS (§12), and Python 3.12 or newer | Install a newer Python (step 0), delete the `.venv` folder, and run setup again |
| `playwright_not_installed`, `not_in_venv` | The program's one package is missing, or you ran a different Python | Run `setup.ps1` again (step 2), from the `CourseSync` folder |
| `tool_missing` | Poppler or LibreOffice is not found | Install it as in step 2 and open a new PowerShell window (on a Mac: Terminal window, §12) |
| `chrome_not_found`, `school_chrome_launch_failed` | Chrome is not installed where Windows normally puts it, or could not be started | Install Google Chrome in the normal way, close any CourseSync Chrome window that is still open, and try again |
| `git_not_found` | Git is missing (only needed to update CourseSync) | Install Git (step 0) |
| `maybe_synced_by_icloud` | On a Mac, the folder is inside Desktop or Documents, which iCloud may sync | Clone CourseSync again into `~/CourseSync` (§12) |
| `brew_not_found` | On a Mac, `setup.sh` needs Homebrew to install Poppler and LibreOffice | Install Homebrew from brew.sh, open a new Terminal window, and run setup again (§12) |
| `low_disk_space` | Less than 10 GB free on the drive | Free some space; a semester's files take a few GB |
| `local_appdata_unavailable`, `user_folder_not_ascii` | Windows' app-data folder is missing, or your user folder has letters with accents | Use a normal PowerShell window as yourself; if signing in later fails, report it with `support-info` |
| `school_profile_busy` | Another CourseSync command (or a scheduled run) is using the school window | Wait until it has finished, then try again |
| `school_login_timeout`, `school_login_cancelled` | You did not finish signing in within 10 minutes, or the window was closed | Run the command again and sign in |
| `visible_school_login_required`, `school_needs_relogin` | The remembered sign-in has expired | Run `school-login` again (step 4) |
| `network_unavailable` | No internet connection, or a download was cut off | Try again later; the file is fetched again in the next run |
| `school_request_failed`, `school_navigation_failed`, `school_http_5…` | The portal did not answer | Try again later; PoliTo's portal is sometimes down at night |
| `school_identity_layout_unknown`, `school_year_not_shown`, `school_navigation_layout_unknown`, `school_news_layout_unknown`, `school_course_list_layout_unknown`, `page_number_not_confirmed` | A portal page looks different from what CourseSync knows (another layout or language) | Please report it (§10): this is exactly what we need to learn. Don't work around it |
| `config_has_placeholders`, `source_identity_mismatch` | Your course list is not finished, or a page number is wrong | See step 3 |
| `source_paused` | A source was paused after failing again and again | Tell Claude; once the cause is fixed and checked, it is resumed with `--resume-reviewed` |
| `configuration_changed_during_run` | Your course list changed while a run was going on | Run again |
| `run_already_active` | A run that was cut off is still marked as running | Tell Claude the old run is gone (§8) |
| `python_not_found` | Windows can't find Python's `py` launcher | Install Python (step 0), open a new PowerShell window, run setup again |
| `venv_failed`, `pip_install_failed` | The private environment could not be made, or the package could not be downloaded | Check your internet connection; delete the `.venv` folder and run setup again |
| `winget_not_found` | Windows' installer `winget` is missing (older Windows 10) | Install **App Installer** from the Microsoft Store, or install the tools by hand (step 2) |
| `setup_check_failed`, `tests_failed` | The program's own checks failed on your computer | Report it with `support-info` (§10) |
| `config_update_requires_idle_ledger`, `project_mutex_busy` | A run (or another CourseSync command) is going on | Wait until it has finished, then try again |
| `config_identity_change_refused` | The change would alter what an existing course page or folder is | Report it with `support-info` (§10) |
| `no_school_page_due_today` | Every school page is retired and was checked less than a week ago | Nothing to do; the next weekly check comes by itself (§6.1) |
| `config_has_unaccepted_changes`, `config_changed_meanwhile` | Your course list was edited by hand and not accepted, or changed while the command ran | Ask Claude to show you the change (`config-update`, which changes nothing) and say whether to keep it; then try again |
| `unknown_course`, `course_has_no_school_or_drive_source`, `invalid_retired_date`, `retired_not_for_mail` | `course-retire` was given a course or date it can't use | Use a `course_id` from your course list and a date as YYYY-MM-DD; e-mail is never retired, it is stopped with `mail-stop` (§3 b) |
| `no_mail_source`, `invalid_stopped_date`, `stopped_only_for_mail` | `mail-stop` was given a course without e-mail or a date it can't use, or a school page or Drive folder has `stopped` | Use a `course_id` whose e-mail is kept and a date as YYYY-MM-DD; pages and folders are retired instead (§6.1) |
| `all_mail_stopped`, `mail_source_stopped` | You stopped collecting this e-mail (`mail-stop`) | Nothing to do; `mail-stop --undo` collects it again (§3 b) |
| `no_proposal_found`, `accept_proposal_uses_the_config_file` | There is no proposal from `school-setup` yet, or `--file` was given with `--accept-proposal` | Run `school-setup` first; `--accept-proposal` always uses your course list |
| `config_added_but_teacher_list_not_written`, `config_file_not_restored` | A config change went only half through (for example, the file was open in another program) | Close other programs that use the file and run the same command again; your old file is kept next to it |
| `blocked_folders_missing` | A Drive folder in your course list has no list of hand-in folders (for example, a list made before an update) | Ask Claude to add its `blocked_folders` (the folders where students hand in work, or `[]` if there are none) and accept it with `config-update` |
| `say_the_hand_in_folders`, `blocked_folders_invalid` | `drive-add` needs the hand-in folders named (or `--no-hand-in`), each once and without `/` | Name each folder where students hand in work, exactly as it is shown in Drive |
| `not_a_drive_folder_link`, `drive_folder_already_added`, `course_already_has_a_drive_folder` | The link is not a Drive *folder* link, or that folder or course already has one | Copy the folder's link from Drive (Share → Copy link); one Drive folder per course |
| `drive_folder_needs_a_resource_key` | The link has `resourcekey=` (an older kind of shared link) that CourseSync can't list yet | Ask the teacher for a new "Anyone with the link" link, or report it |
| `invalid_mail_teacher`, `teacher_not_found`, `teacher_list_would_be_empty` | A teacher's first and last name need 2+ letters each; the name is not on the list; or the list would be empty | Check the spelling; to keep no mail at all, `source-remove --all-mail` before the first run |
| `invalid_course_code`, `invalid_course_page_number`, `invalid_course_name`, `say_the_academic_year` | `course-add` needs the code (like `01ABCDE`), the page number (digits only), a name, and the year when your list has no course yet | Check them on the course page (§3 *If school-setup misses a course*); add `--year 2026/27` |
| `course_page_already_added` | That code and page number are already on your list | Nothing to do |
| `source_already_listed` | A command would add a school page, Drive folder or course e-mail that is already on your list (under another name) | Nothing to do: it is collected already |
| `course_table_invalid` | The `courses` part of your course list has a mistake (a folder or short name used twice, an unknown field) | Ask Claude to fix that course entry and accept it with `config-update`; if it came straight from `school-setup`, report it (§10) |
| `course_table_missing`, `course_table_unclear` | CourseSync's saved copy of your accepted course list is missing or doesn't match | Don't delete anything in `data`; report it with `support-info` (§10) |
| `config_missing` | CourseSync has data but your course list `config\sources.local.json` is gone | Put the file back (an old copy `sources.old-….local.json` is next to it); don't start a new list |
| `sources_cannot_be_removed_after_the_first_run` | Your list was recorded by the first run; sources are never removed after it | To stop checking a finished course daily, `course-retire` it (§6.1); to stop e-mail, `mail-stop` (§3 b) |
| `say_which_sources`, `unknown_source` | `source-remove` was given no source, or one not on your list | Use the `source_id` shown by `run-sources` |
| `ledger_missing_with_existing_data` | The database `data\state.sqlite3` is gone but the collected files are still there (deleted by mistake, or quarantined by an antivirus) | Don't start over: put the file back from the Recycle Bin or the antivirus's quarantine, or ask Claude to restore it from a backup in `data\backups` |
| `mail_list_not_loaded` | The webmail said it has messages but showed an empty list | Nothing to do; it counts as a temporary failure and the next run tries again |
| `prepared_text_too_large`, `epub_part_missing`, `libreoffice_profile_unreadable` | A spreadsheet or e-book holds more text than can be read, an e-book is damaged, or LibreOffice's private settings file is damaged | The file is listed as a problem in the report and kept as it is; for the last one, report it with `support-info` (§10) |
| `storage_or_contract_error`, anything else | Something unexpected | Report it with `support-info` (§10) |

The words used here are explained in the [glossary](GLOSSARY.md), and the design is in the [docs](../README.md#where-to-start-reading).

## 12. On a Mac (not yet tested)

CourseSync has code for macOS (decisions D79, D80), but **nobody has run it on a Mac yet**. If you try it, you are its first tester: report every stop with its `reason_code` and what was printed (§10). Everything else in this guide is the same; only these things differ:

- **Step 0.** Install [Homebrew](https://brew.sh) first; then Python with `brew install python@3.13`, and Git with `xcode-select --install`. (Python from python.org works too, but then also run **Install Certificates.command** in its folder in Applications, or Drive downloads fail.) Chrome and the Claude desktop app are installed as usual.
- **Step 1.** Open **Terminal** (Spotlight: type *Terminal*), go to your home folder with `cd ~`, and clone there, so the project is `~/CourseSync`. Not inside Desktop or Documents (iCloud may sync them) or iCloud Drive.
- **Step 2.** In that folder run `bash scripts/setup.sh`. It does the same five steps as `setup.ps1`, and installs Poppler (`brew install poppler`) and LibreOffice (`brew install --cask libreoffice`) after asking.
- **Every command.** Where this guide writes `.\.venv\Scripts\python.exe`, type `.venv/bin/python`; paths use `/` instead of `\`.
- **The school window** keeps its profile in `~/Library/Application Support/CourseSync/school-profile` (on Windows: `%LOCALAPPDATA%\CourseSync\school-profile`).
- **Step 6.** Scheduled tasks work the same in the Claude desktop app on a Mac; the Mac must be awake when the task starts.
- **Step 7.** For Obsidian, run `bash scripts/setup-obsidian-vault.sh` once instead of the PowerShell script.
