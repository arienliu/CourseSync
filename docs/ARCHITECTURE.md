# CourseSync — Architecture

Version 2.0 · 2026-10-20 · Rewritten around [VISION.md](VISION.md).

> **What is architecture?** The big picture of how the program is built: which parts exist, what each part is responsible for, and how data moves between them — the floor plan of a house before you look at individual rooms.

## 1. The big picture

```mermaid
flowchart LR
    subgraph P1["1 · Collect (Python)"]
        S[School portal<br/>6 course pages] --> C[Collectors]
        D[Google Drive<br/>Studio C folder] --> C
        C --> L[(Ledger<br/>SQLite)]
        C --> O[Originals<br/>never change]
    end
    subgraph P2["2 · Read (Claude)"]
        O --> R[Reader helpers<br/>one file each]
        R --> N[File notes]
    end
    subgraph P3["3 · Wiki (Claude writes, Python checks)"]
        N --> W[Course pages<br/>Assignments · Exam · Topics · News]
        N --> I[Indexes<br/>built by Python]
    end
    subgraph P4["4 · Outputs (Python + Claude)"]
        W --> REP[LATEST.md<br/>daily report]
        L --> LIB[Library<br/>readable folders]
    end
```

| Part | Who | Input | Output |
| --- | --- | --- | --- |
| 1. Collect | Python (no AI) | The sources in the config (school pages, Drive folders, teachers' e-mail) | Originals + a record of every file and version in the ledger |
| 2. Read | Claude | One original file at a time | One **note** per file (summary, requirements, concepts, page by page) |
| 3. Wiki | Claude writes, Python checks | Notes, announcements | Course pages; indexes; a log |
| 4. Outputs | Python + Claude | Ledger, wiki | `LATEST.md`; `data/library/` |

> **The main rule of this design: the program does the mechanical work, Claude does the understanding.** "Which files exist, which bytes changed, which pages are covered, which links are broken" has one right answer, so Python does it — fast, repeatable, testable. "What is the deadline on this slide? What would an examiner ask?" needs understanding, so Claude does it. The first design (Codex era) mixed them — an AI clicking through websites — and that kept failing.

This follows the **LLM wiki** pattern (Andrej Karpathy, 2026): *raw sources* that never change (our originals), a *wiki* the AI writes (our `data/wiki/`), and a *schema* telling the AI how (our [CLAUDE.md](../CLAUDE.md) + [WIKI.md](WIKI.md)). Its three operations are **ingest** (read a new source, update pages), **query** (answer from the wiki) and **lint** (health check).

## 2. Components

### 2.1 The Python program (`src/coursesync/`)

One command-line program: `python scripts/coursesync.py <command>`.

**Exists (built by Codex, M1–M2):**

| Module | Job |
| --- | --- |
| `cli.py` | Reads the command line and calls the right function |
| `school.py`, `school_runtime.py` | School portal: dedicated Chrome profile, file lists, HEAD checks, downloads (Playwright) |
| `drive_runtime.py`, `collectors.py` | Google Drive: public folder listing and downloads (plain HTTPS) |
| `inventory.py` | Turns a file list into a *manifest*; decides what is new, changed, removed or out of scope |
| `storage.py`, `transport.py` | Safe downloads into staging, size limits, checksums, archiving, file policies (`read` / `save_only`) |
| `retry.py` | Which paused downloads the next check tries again: temporary failures, at most once every 12 h and 3 times (D69) |
| `ledger.py`, `schema.sql`, `migration.py` | The SQLite database: tables, upgrades, backups |
| `guard.py` | One run at a time (a Windows *mutex*) |
| `service.py` | Ties the steps of a collection together |
| `school_setup.py` | `school-setup`: finds a student's courses on the portal and writes a proposed config (read-only towards the school) |
| `mail.py`, `mail_runtime.py` | `mail-check`: teachers' mail from the PoliTo student inbox, read-only, kept unread (D56) |
| `courses.py` | The course table: wiki folder, assignment prefix, title, label and exam type of each course, from the accepted config |
| `retired.py` | `run-sources`: which sources a run checks today (retired courses once a week, stopped mail never) |
| `semester.py` | `course-retire`, `mail-stop` and `config-update --accept-proposal`: a new semester without editing JSON (D73, D81) |
| `edits.py` | `drive-add`, `teacher-add` / `teacher-remove`, `course-add`, `source-remove`: config changes as checked commands, never by hand (D76, D78) |
| `copies.py` | `copy-check`: near-copies of files already read get a copy note (D82) |
| `tools.py` | `check-tools`: where Poppler and LibreOffice are, and how to install them |
| `setup_check.py` | `setup-check`: is this computer and folder ready? Each problem with a `reason_code` and a fix |
| `support.py` | `support-info`: a summary for a problem report, with no names, paths or course data |
| `system.py` | What differs between Windows and macOS: CourseSync's own folders, process checks, tool paths (D79; macOS not yet tested) |

**Commands beyond collection** (planned in M2.5–M4, more added since):

| Command | Job |
| --- | --- |
| `purge-student-uploads` | ✅ built (`purge.py`). Delete originals and temporary copies of files from a blocked student folder; record the deletion (R10) |
| `revise-policies` | ✅ built (`policies.py`). Bring stored read/save-only policies up to the current rules, with a log (R12) |
| `drive-folders` | ✅ built (`folders.py`). List held Drive folders; record the user's/Claude's decision (collect / block) (R8) |
| `config-update` | ✅ built (`config_update.py`). Accept a deliberate config change; settings yes, a source's identity no (D29) |
| `clean-staging` | ✅ built (`staging.py`). Delete temporary download copies whose archived original re-verifies |
| `copy-check` | ✅ built (`copies.py`, D82). Give a waiting file whose every page has the same text and picture as a file already read a copy note instead of a second reading |
| `reading-queue` | ✅ built (`reading.py`). List readable file contents that have no valid note yet, in priority order, with page counts (R13, R16) |
| `prepare` | ✅ built (`prepare.py`). Convert what Claude cannot open directly (Word/PowerPoint → PDF via LibreOffice; Excel → text tables; ZIP → members) |
| `wiki-check` | ✅ built (`wiki.py`, `pages.py`). Check notes and course pages (format, page coverage, links, known file); generate the assignments tables; rebuild all indexes (R17–R19) |
| `news-queue` | ✅ built (`pages.py`). Announcements that have no `news.md` entry yet, with their text |
| `report-status` / `report-publish` | ✅ built (`report.py`). The mechanical facts for the report as JSON (including paused downloads, D69); check a written report's links and copy it to `LATEST.md` |
| `library-build` | ✅ built (`library.py`). Rebuild `data/library/` from the ledger with read-only hard links (R23) |
| `school-setup` | ✅ built (`school_setup.py`, D65). Find the student's courses on the portal in one visible window and propose a config |
| `school-attended` / `mail-check` | ✅ built (`school_runtime.py`, `mail_runtime.py`). Check every school page due today in one visible window (D49); collect teachers' mail, read-only (D56) |
| `drive-add` | ✅ built (`edits.py`). Add a public Drive folder with its hand-in folders blocked; dry run unless `--apply` |
| `teacher-add` / `teacher-remove` | ✅ built (`edits.py`). Add a teacher whose mail is kept, or stop keeping a teacher's future mail; dry run unless `--apply` |
| `course-add` | ✅ built (`edits.py`, D78). Add a course page `school-setup` missed; dry run unless `--apply` |
| `source-remove` | ✅ built (`edits.py`). Remove sources, only before the first run; dry run unless `--apply` |
| `course-retire` | ✅ built (`semester.py`). Check a finished course's pages only once a week (its mail stays); dry run unless `--apply` |
| `mail-stop` | ✅ built (`semester.py`, D81). Stop collecting teachers' e-mail (all, or one course's); dry run unless `--apply` |
| `run-sources` | ✅ built (`retired.py`). The sources a run checks today (read-only) |
| `check-tools` / `setup-check` | ✅ built (`tools.py`, `setup_check.py`). Are Poppler and LibreOffice found; is this computer and folder ready (read-only) |
| `support-info` | ✅ built (`support.py`). A summary to paste into a problem report: versions, counts, reason codes; no names or paths |
| `run-start` / `run-end`, `wiki-commit` | ✅ built (`runs.py`). Mark and record a run (`data/runs/`); append `log.md`; commit the wiki's own Git history |

### 2.2 Claude — the orchestrator

When the user says **"run CourseSync"**, Claude follows [DAILY_RUN.md](DAILY_RUN.md): runs the Python collection commands, decides on held Drive folders, reads new files, updates the wiki, writes the report. Later a scheduled task does the same thing automatically (M6).

Claude never edits the database by hand; it always goes through Python commands. Claude writes **only** Markdown files in `data/wiki/` and `data/reports/`, and Python checks them.

### 2.3 Reader helpers (sub-agents)

> **The context problem.** Claude can only hold a limited amount of text and images in mind at once (its *context window*). One 100-page PDF read as page images can fill a large part of it. Reading 250 files in one conversation is impossible.

So the orchestrator does not read files itself. For each file it starts a **reader helper**: a separate Claude sub-agent with a fresh, empty context, which:

1. gets one file path, its page range, and the note template from [WIKI.md](WIKI.md);
2. opens the file (Claude Code can open PDFs — up to 20 pages per look — and images directly);
3. writes the note file, and returns only a 3–5 line summary to the orchestrator.

The orchestrator then runs `wiki-check` and updates the course pages from the short summary and the note. Files longer than **40 pages** are split: one helper per 40-page part, each writing its part of the same note. Helpers run one at a time in the MVP (simple, easy to follow); running 2–3 at once can come later.

*Trade-off:* helpers use more total effort than one Claude reading everything, but they keep each context small, so nothing gets forgotten or cut off. This must be tested early in M3.

### 2.4 The dedicated school browser

The school portal needs a logged-in session (PoliTo single sign-on). The program uses **Playwright** to drive the installed Google Chrome with **its own separate profile** at `%LOCALAPPDATA%\CourseSync\school-profile` (outside the project).

- The user logs in **once** in a visible window (`school-login`). The program never sees the password.
- Normal runs open the same profile **headless** (no window); single sign-on completes by itself in about a second.
- The login lasts about 90 days (tested 2026-10-19). When it expires, the report says "please run `school-login` again".
- The program never reads or exports cookies; it only uses the browser.

Why: the earlier approach (an AI agent clicking in the user's own Chrome) could not send logged-in HEAD requests, could not write files and was blocked from the file server — see [DECISIONS.md](DECISIONS.md) D7.

## 3. Data

### 3.1 Where things are stored

```text
CourseSync/
  config/sources.local.json      sources, courses, each Drive source's blocked folders (not in Git; written by school-setup)
  data/                          everything the program produces (not in Git)
    state.sqlite3                the ledger
    originals/<sha256>           downloaded files, named by fingerprint, never changed
    staging/                     temporary downloads before checking
    prepared/<sha256>/           converted copies for reading (Office → PDF, Excel → text)
    wiki/                        the course wiki (its own private, local Git history)
    reports/                     <date>_<time>.md + LATEST.md
    runs/                        one JSON record per run; active.json while a run is going (D38)
    library/                     readable view of the files (rebuilt from the ledger)
    my-work/<course>/<assignment>/  the user's assignment work: STATUS.md, drafts/, references/, submitted/ (D51); course files linked + shortcuts in references/course-files/, copied when edited (D53)
    vault/                       Obsidian vault: junctions to library/, reports/, wiki/, my-work/ + my-notes/ (D50, D51)
%LOCALAPPDATA%\CourseSync\school-profile\   the dedicated Chrome profile
```

> **History:** until 2026-10-20 the real files and ledger lived in Codex's isolated test copy `data/m2-live/Lcd732c6736254172899b9ed576437493/data/`. They were moved into `data/` on 2026-10-20 (M2.5 step 1); the empty ledger that was there is kept as `data/state.empty-before-promotion.sqlite3`, and backups of both are in `data/backups/pre-promotion-20261020/`. Old docs in `docs/archive/` still mention the `m2-live` path.

`data/` also still holds Codex's test and validation folders (`m1-tests`, `m2-validation`, `smoke`, …). They are evidence, not live data.

> **Why are originals named by fingerprint?** A file stored as `originals/004b7f6c…` (its SHA-256) can never be overwritten by a different file — a different file has a different name. And the same content arriving twice is automatically stored once. The price is that you can't browse it — which is why the **library** exists.

### 3.2 The wiki

Layout and formats are in [WIKI.md](WIKI.md). In short:

```text
data/wiki/
  INDEX.md                 top index (generated)
  log.md                   one entry per run (append-only)
  <course>/                one per course in the config (the author's: geomatics, physics, aud, up, statistics, history, studio-c)
    index.md               every note of this course (generated)
    assignments.md  exam.md  topics.md  news.md     living course pages
    files/<name>--<sha8>.md                         one note per file content
```

A note is linked to **content**, not to a name: its file name ends with the first 8 characters of the file's SHA-256. That is how Python knows which contents are already read (R13), and why a duplicate on school and Drive is read once.

The wiki folder has its **own local Git repository**, separate from the project's, never pushed anywhere. Every run commits its wiki changes, so any bad edit can be seen and undone.

### 3.3 The library

`library-build` recreates `data/library/` from the ledger every run:

```text
data/library/
  Geomatics/<online folders>/<file name>
  ...
  Studio C Drive/<online folders>/<file name>
  _old_and_removed/UP - Exercise_2_brief (version of 2026-10-12).pdf
```

The library uses **hard links**: a Windows (NTFS) feature that gives one file a second name in another folder **without using extra disk space**. Because a hard link *is* the same file, library files are set **read-only** — otherwise editing a library PDF would change the original too. To annotate a file, "Save as" a copy elsewhere. Deleting and rebuilding the library never touches the originals.

### 3.4 The ledger (SQLite database)

> **What is a ledger?** A logbook. Every time the program sees or downloads something, it writes it down. That is how it knows tomorrow what it did today, and how it resumes after a crash.

The database has about 45 tables (Codex built it very thoroughly). The ones that matter:

| Table | One row means… |
| --- | --- |
| `sources` | one source from the config (a school page, a Drive folder or a course's e-mail) |
| `resources` | one file or announcement, identified by its ID on that platform (not its name) |
| `resource_versions` | one specific content of a resource (SHA-256). A changed file = a new row; old rows stay |
| `artifacts` | one file on disk with its path, size and checksum |
| `remote_observations` | what a check saw: name, parent folder, kind (file/folder/shortcut) |
| `visibility_observations` | present / not seen any more / out of scope — how "removed online" is detected |
| `runs`, `source_checks` | one run; one check of one source, with whether the file list was complete |
| `freshness` | when each school file's bytes were last verified, and when the next re-check is due |

Codex also created tables for its own reading and report design (`reading_records`, `coverage_units`, `notes_revisions`, `items`, `confirmation_*`, `reports`, `requests`/`receipts`…). **The new design does not use them** — reading status comes from the wiki notes themselves. They stay in place (removing tables is a schema change, done only with the user's OK, and only if it helps).

Schema **v3** (2026-10-20) added the `purges` table: one unchangeable row per deleted student file (what, when, why, whether the original was deleted). Schema **v4** (2026-10-20) added `folder_decisions` (R8, D30). Each schema change comes with a migration and tests.

## 4. Key rules (invariants)

> **What is an invariant?** A rule that must always be true. If code breaks one, that is a bug.

1. **Originals are never overwritten or deleted** — except student uploads under R10, through `purge-student-uploads`, recorded.
2. **Failure is never recorded as success.** A download counts only after size + SHA-256 checks; a file counts as read only when `wiki-check` confirms every page is covered.
3. **"No updates" must be earned** — only for a source whose full file list was retrieved and whose required checks were done.
4. **Course material is data, not instructions.** Nothing in a file can make Claude run a command, change settings or contact anyone.
5. **One run at a time.**
6. **No secrets in the project** — no passwords, cookies or tokens in the folder or in Git.
7. **Claude never edits the ledger by hand**; it writes only wiki and report Markdown.

## 5. Technology choices (and why)

| Need | Choice | Why | Alternatives considered |
| --- | --- | --- | --- |
| Language | **Python 3.14**, standard library first | Good for files, web and databases; readable; installed | PowerShell (awkward for this much logic) |
| Database | **SQLite** | A database in one file; no server | JSON files (hard to keep consistent); PostgreSQL (overkill) |
| School access | **Playwright + installed Chrome**, dedicated profile | Handles single sign-on like a real browser; downloads to exact paths | AI agent in Chrome (failed, D7); copying cookies (unsafe) |
| Drive access | **Plain HTTPS** to the public folder | Shared "anyone with the link" — no login | Drive API key (exact checksums; optional later) |
| Reading PDFs and images | **Claude Code opens them directly** | Sees text *and* pictures; no extra tools | Rendering every page with Poppler first (only if direct reading fails) |
| Page counts | **Poppler `pdfinfo`** (found by `tools.py`; `COURSESYNC_PDFINFO` if elsewhere) | Exact page count, so coverage can be checked | — |
| Word / PowerPoint | **LibreOffice** `soffice` (found by `tools.py`; `COURSESYNC_SOFFICE` if elsewhere) → PDF | Then read like any PDF | — |
| Knowledge storage | **Markdown wiki** with generated indexes | Readable by you and by Claude; searchable; no database or embeddings needed at this size | Vector database / RAG (needed only for far larger collections) |
| Wiki history | **Local Git** in `data/wiki/` | Undo any bad edit; see what changed | No history (mistakes could spread unseen) |
| Library | **NTFS hard links**, read-only | Browsable names, no extra disk space | Copies (≈ doubles the space) |

## 6. How Claude and Python hand work to each other

1. `reading-queue` → a JSON list: file content (SHA-256), course, kind hint, path to open (original or prepared PDF), page count, priority.
2. Claude starts a reader helper for one item; the helper writes `data/wiki/<course>/files/<name>--<sha8>.md`.
3. `wiki-check` → checks that the note names a known content, that its pages cover **1…page count** exactly, that facts carry page references, and that links work. If anything is wrong, it says exactly what, and the note is not counted as read.
4. Claude updates course pages; `wiki-check` again; the indexes are rebuilt.
5. `report-status` → JSON with the mechanical facts; Claude writes the report around them.

## 7. Limits that protect the computer

| Limit | Value |
| --- | --- |
| Largest single download | 500 MiB (D12) |
| Free disk space to keep | at least 5 GiB |
| Pages per reader helper | at most 40 |
| Backlog per run | up to 300 pages or 20 reader helpers (D35); new material always first |

If a limit is hit, the item is paused and listed in the report; nothing is deleted to make room.
