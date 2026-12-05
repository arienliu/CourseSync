# Set up CourseSync with Claude

**For students.** You need Windows 10/11, Google Chrome and a paid Claude plan (Claude does the reading; see [what reading costs](GETTING_STARTED.md#8-what-reading-costs)).

1. Open Claude Code **in a short folder on your computer**, for example `D:\` or `C:\`: CourseSync goes inside it. In the Claude desktop app: the **Code** tab, choose that folder, and make sure the session runs on **this computer** (not in the cloud). In a terminal: `cd D:\`, then `claude`.
2. Paste this line and send it:

```text
Set up CourseSync for me, following https://raw.githubusercontent.com/arienliu/CourseSync/main/docs/SETUP_WITH_CLAUDE.md
```

Claude does the installing and stops when it needs you: to say yes to installing programs, to click **Yes** when Windows asks "Allow this app to make changes?", to sign in to PoliTo in a Chrome window, and to check your course list. Your password is typed by you, in Chrome, never into the chat. It takes about 30–45 minutes, mostly downloads. Write in your own language and Claude answers in it. Prefer doing it yourself? Follow [GETTING_STARTED.md](GETTING_STARTED.md): the same steps.

---

## The steps (written for Claude, to follow with the student)

**Before anything**, tell the student in a few plain lines what will happen, and go on only after they say yes: you will download CourseSync from github.com/arienliu/CourseSync into a folder they choose; install Python and Git if missing, then Poppler and LibreOffice (free, with `winget`; Windows will ask them to allow it); run its setup script (it makes a private Python environment, downloads one package from PyPI, checks the computer, runs the tests); then open Chrome twice for them to sign in to PoliTo. Offer to show what `scripts\setup.ps1` does before running it. Then go step by step: show each command, explain it in one sentence (the student is usually not a programmer), and stop at every **Student** step. Details and fixes for each step are in the guide, [GETTING_STARTED.md](GETTING_STARTED.md) (after cloning, read the local copy); a command that stops prints a `reason_code`, explained in its [§11](GETTING_STARTED.md#11-when-a-command-stops).

**How to run things.** Use **PowerShell** (not Git Bash). Three steps take longer than a normal command may: `setup.ps1` (LibreOffice is about 350 MB), `school-setup` and `school-login` (each waits up to 10 minutes for the sign-in, then works on). Run each of them **in the background** and wait until it has ended; never start a second copy while one runs.

**Never, at any step:** ask for or type the student's PoliTo password; read browser passwords or cookies; edit a JSON file in `config` by hand (the program's commands do it, after a dry run); guess the names of a studio's hand-in folders; download from anywhere but this repository, PyPI (through `setup.ps1`), `winget`, PoliTo and the student's own Drive link; start the first daily run in this setup session.

### 1. Check the computer

- **Windows only.** On a Mac, say the Mac version is not tested yet and follow the guide's [§12](GETTING_STARTED.md#12-on-a-mac-not-yet-tested) with the student. Linux is not supported.
- Run `git --version` and `py --version` (3.12 or newer), and check that Chrome exists: `Test-Path "$env:ProgramFiles\Google\Chrome\Application\chrome.exe", "${env:ProgramFiles(x86)}\Google\Chrome\Application\chrome.exe", "$env:LOCALAPPDATA\Google\Chrome\Application\chrome.exe"` (one `True` is enough). No Chrome: the student installs it from google.com/chrome.
- If `py` is not found but `python` works, that Python (often the Microsoft Store one) has no `py` launcher, which CourseSync needs: install the python.org one too.
- **Student:** to install what is missing, ask, then use `winget install --id Git.Git --exact` and `winget install --id Python.Python.3.14 --exact` (3.14 is the tested version). `winget` may ask to accept its terms: show the student, and add `--accept-source-agreements --accept-package-agreements` only after they agree.
- After installing, this shell still has the old PATH. Before the next commands that need them, reload it in the same command: `$env:Path = [Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')`.

### 2. Get the code

- Clone into the folder this session was opened in, if it is short (under about 30 characters), local, and not inside OneDrive, Google Drive or Dropbox: `git clone https://github.com/arienliu/CourseSync.git`. Otherwise **Student:** ask them to open Claude Code again in a folder like `D:\` (step 1 for students) and paste the line again. Longer folders give warnings and over 50 characters stop the setup; synced folders break the files; letters with accents give a warning.
- **A `CourseSync` folder is already there?** If it is a clone of this repository (`git -C CourseSync remote -v` shows `arienliu/CourseSync`), update it with `git -C CourseSync pull` and go on with step 3; if not, ask the student.
- All later commands run inside `CourseSync`. Read `CourseSync\CLAUDE.md` now: its rules (especially *Rules that must never be broken*) apply to the rest of the setup. This session was not started in that folder, so it did not load by itself.

### 3. Install

- **Student:** CourseSync needs Poppler (PDF page counts) and LibreOffice (Word and PowerPoint files). Ask to install them, then run, one at a time and in the background: `winget install --id oschwartz10612.Poppler --exact` and `winget install --id TheDocumentFoundation.LibreOffice --exact` (add the agreement flags only after the student agreed to the terms, as in step 1). LibreOffice shows Windows' **"Allow this app to make changes?"** box: tell the student to click **Yes**. If `winget` says it is already installed, go on.
- Then, in the background: `powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1 -Yes` (`-Yes` answers the script's own install question, which it cannot ask in your shell). It ends with **CourseSync is set up.** If it stops, read its `fix`, fix it with the student, and run it again; it skips what is done.

### 4. Find the student's courses

- **Student:** tell them first: *"A Chrome window will open. Sign in to PoliTo there yourself; I can't see or type in it."* Then, in the background: `.\.venv\Scripts\python.exe scripts/coursesync.py school-setup`.
- Read its answer to the student in plain words: `added` (their course pages and sections: are these theirs?), `left_out` (with reasons; `other_year` can be ignored), `names_to_check` (teacher names to confirm). Fix only on the student's word, with the guide's [§3](GETTING_STARTED.md#3-find-your-courses) commands (`source-remove`, `course-add`, `teacher-remove`, `teacher-add`), each as a dry run first, then with `--apply`.
- **No course found** (`added` is empty): add each course with `course-add --code <code> --page <number> --name "<name>" --year 2026/27`, as the guide's *If school-setup misses a course* explains (the student finds the code and page number with you).
- **The student already had a course list** (an earlier setup): `school-setup` then writes only `config\sources.proposed.local.json`; show it with `config-update --accept-proposal` and, on their yes, add it with `config-update --accept-proposal --apply`.
- **Student (optional):** a studio's Google Drive folder ("Anyone with the link"). Ask for the link **and** the names of the folders where students hand in work: those are never opened. Then `drive-add` as in [§3 a](GETTING_STARTED.md#3-find-your-courses). If they don't know the hand-in folders, leave the Drive folder out for now.
- **Student (optional):** teachers' e-mail is collected read-only from the list `school-setup` wrote ([§3 b](GETTING_STARTED.md#3-find-your-courses)). If they don't want it: `source-remove --all-mail`, then with `--apply`.
- Settle the list now: after the first `school-check` (next step) sources can be added but never removed.

### 5. Sign in once more, and test one course

- **Student:** in the background, `.\.venv\Scripts\python.exe scripts/coursesync.py school-login --source <any polito_… source_id from the answer>` opens Chrome again. Tell them to sign in and leave **"Do not remember login"** unticked, so later runs sign in by themselves.
- Then `.\.venv\Scripts\python.exe scripts/coursesync.py school-check --source <same id> --download-limit 0`: it lists the course's files without downloading anything, and records the course list. If it asks for the sign-in again, repeat `school-login`. What to expect: the guide's [§4](GETTING_STARTED.md#4-sign-in-to-the-school-portal-once).

### 6. Hand over

Tell the student, in a few lines:
- Setup is done, and their course list is now recorded (courses can be added later, not removed).
- For the first run, open a **new** Claude Code session **in the `CourseSync` folder** (desktop app: Code tab, choose that folder; terminal: `claude` from it) and type **run CourseSync**. There the project's rules and its reader helper load by themselves, which is why the run starts in a new session.
- The first run downloads the whole semester (often a few gigabytes), and reading takes several runs and a large part of their plan's usage ([§8](GETTING_STARTED.md#8-what-reading-costs)).
- To run it every morning, create a scheduled task in the Claude desktop app with the prompt `run CourseSync`, in **Auto** permission mode ([§6](GETTING_STARTED.md#6-every-day-after-that)).
- The rules that protect them and other students: [§9](GETTING_STARTED.md#9-rules-that-protect-you-and-others).
