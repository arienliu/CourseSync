# CourseSync — Sources and Collection

Version 2.0 · 2026-10-20 · Covers part 1 of the workflow (collect). Requirements R1–R10 in [PRD.md](PRD.md).

## 1. The author's sources

The author's seven sources (yours are the ones in your `config/sources.local.json`, plus your teachers' e-mail, §8). Measured with read-only listings on 2026-10-19; downloaded by 2026-10-20.

| Source ID (in config) | What | Files | Readable | Main formats |
| --- | --- | ---: | ---: | --- |
| `polito_geomatics_2026_27` | School page, Geomatics | 38 | 37 | 37 PDF (1,654 pages, incl. 28 reference PDFs), 1 E57 point cloud |
| `polito_building_physics_1_2026_27` | School page, Physics | 87 | 81 | 66 PDF (~930 pages), 10 PNG, Word, Excel, 6 MP4 |
| `polito_studio_c_aud_2026_27` | School page, AUD | 0 | 0 | announcements only (materials are on Drive) |
| `polito_studio_c_up_2026_27` | School page, UP | 177 | ~57 | mostly GIS data (QGIS, GeoPackage, TIF), 28 ZIP, 15 PDF |
| `polito_studio_c_statistics_2026_27` | School page, Statistics | 4 | 4 | 2 PDF (137 pages), 2 Excel |
| `polito_history_early_modern_2026_27` | School page, History | 42 | 38 | 30 PDF (~400 pages), 8 images |
| `drive_city_territory_sample` | Studio C Drive folder, `01_Information` only | 37 | ~25 | 13 PDF (~420 pages), DWG/CTB/fonts, 8 Google Docs/Sheets/Slides |

**Totals:** **232 readable files** (after the policy fix), **~3,600 PDF pages**, plus images, Office files and ZIP members. Five PDFs over 100 pages hold ~820 of those pages (mostly Geomatics references).

**Collection status (2026-10-20):** school 348/348 archived. Drive: 29 normal files + **7 Google-native documents exported** (§3.4; the `GROUPS` sheet is blocked by the user), and **92 student files downloaded by mistake** from `Studio C` — **deleted on 2026-10-20** (§3.3).

## 2. School portal

### 2.1 How it works

> **HTTP in one paragraph.** Your browser talks to websites with *requests*. `GET` means "send me this page/file". `HEAD` means "tell me *about* this file (size, date) but don't send it" — much cheaper. The server answers with a status (200 = OK, 403 = forbidden, 404 = not found) and *headers* (facts about the response).

For each course page in the config (the author has six), the program (inside the dedicated headless Chrome, see [ARCHITECTURE.md §2.4](ARCHITECTURE.md#24-the-dedicated-school-browser)):

1. opens `sviluppo.chiama_materia?cod_ins=<code>&incarico=<id>` and checks the page shows the right course code, teaching assignment and year 2026/27, so files never land under the wrong course;
2. calls the file manager's JSON list `sviluppo.filemanager.list?p_id_inc=<id>`, then `&p_node=<folder key>` for every sub-folder, until the whole tree is known;
3. sends a `HEAD` request for every file: `Content-Length` (exact size), `Last-Modified`, `ETag`;
4. downloads (`GET`) only what needs downloading, into `data/staging/`;
5. reads the announcements (*Avvisi*) from the course page.

Each file has a stable numeric `key` (e.g. `34192953`); the name is only for display. Only teachers can upload to these pages, so school files are never student uploads.

### 2.2 Login

- First time: `school-login` opens a Chrome window; log in yourself; it closes when the file list answers.
- On the PoliTo login page, leave "Do not remember login" unticked (ticking it makes PoliTo forget the login when Chrome closes).
- **Watch (2026-10-20):** after a fresh login, the first checks twice stopped at the PoliTo login page; the sign-on was later seen taking ~20 s, longer than the old 15 s wait (now 45 s). Afterwards hidden checks got in within 3 s. Still to confirm: the login lasting overnight — see [TESTING.md §3](TESTING.md#3-real-world-validation-log).
- The remembered sign-on usually takes 1–3 s but was seen at ~20 s, so the program waits up to 45 s (`SSO_WAIT_MS` in `school.py`) before concluding the login is gone.
- After a re-login, the paused source is resumed with `school-check ... --resume-after-login <proof path>` — the proof file printed by `school-login`, valid for one hour.
- After that: no window. The login lasts about 90 days.
- When the hidden check stops at the sign-in page, the program first tries once with a visible window of the same profile, which usually signs in by itself (D44; seen 2026-10-20 and 2026-10-23). Only if that fails are school sources marked "needs re-login" in the report; Drive keeps working.

### 2.3 Finding a student's courses (M7 step 4, looked at 2026-12-03)

Two read-only looks through the program's school window (the user signed in; nothing clicked, downloaded or submitted). Only page structure, call addresses and JSON field *names* were saved, in `validation/portal-look/` (out of Git). This is what `school-setup` (M7 step 5) will build on.

- **Student home page.** `sviluppo.pagina_studente_2016.main` now opens the new student page `/pls/static/studente/#/` (a single-page app). Its *Carico Didattico – 2026/2027* box shows each course as name, then `<code> - <n> CFU - Corso <n> (<letters>)` (e.g. `Corso 3 (JJ-JJ)`), or `<code> - 3 Moduli - 14 CFU` for a course with modules. A course without sections shows no `Corso`/letters. The course-page links on that page are icons without text: `sviluppo.chiama_materia?cod_ins=<code>&incarico=<id>`, one per module.
- **Its data call.** The page loads `GET sviluppo.studente.getStudentData` (JSON) with the browser's own sign-in: no password, token or API key. `data.carico.data[]` has one entry per course with the fields `name, shortcode, numcor, alfa, cfu, isModule, hasModules, id, teacherId, teacherName, year, url, teachingPeriod, category, enrollmentRole, isInPersonalStudyPlan, order, style, isOverBooking, previousEditions` (the same names as the official app's course list, plus `numcor` = section number, `alfa` = letters and `url`). **Confirmed in step 5** (a third look, field names and types only): `id` is a whole number and is the course page's `incarico`; a course with modules (Studio C) has `hasModules: true` and a `modules` list whose rows have the same fields (`isModule: true`, their own `id`, name and teacher), and their pages carry the course's code. `previousEditions` lists other years and is not read. The course-page links on the student page are hidden icons next to recent announcements, so a course without recent news may have none.
- **The same response also carries personal data** (`anagrafica` with the tax code, `career` with averages and credits, exams, timetable). The program must read only `carico` and never store the response.
- **Course page.** Heading `<code> - <name> (<letters>) (<n> cfu)`; a module adds its name: `<code> - <course> (<module>) (AA-ZZ) (14 cfu)`. Below it `Docente: <name>`, linked to `sviluppo.scheda_pers_swas.show?m=<staff id>`, and the year dropdown with `to_inc` (as `school-check` already checks). Only the course's main teacher is shown; co-lecturers and tutors are in the public course guide (`gap.pkg_guide.viewGap`, §8.5).
- **Public course guide** (seen 2026-12-04, M11 step 3; no sign-in needed). `gap.pkg_guide.viewGap?p_cod_ins=<code>&p_a_acc=<second year>` (2026/27 → 2027). Its code(s) (`01ABCDE, 01ABCXX, …`) and `A.A. 2026/27` are in `p.policorpo`; the lecturers of every section are in a table (`<name> - Corso <n>`, or the module's name in a studio), the co-lecturers and tutors in a hidden table inside `#collabCompleti` ("Co-lectures"), already in the page. Names are shown last name first and link to `scheda_pers`. `school-setup` reads it in its window and proposes everyone on it (D77).
- **`teachingPeriod` (M10, D74):** `school-setup` keeps it as the page's `teaching_period` setting, exactly as written (at most 20 characters). The official spec only says it is "the semester(s) this course belongs to", with no example, so the report reads it only when it is exactly `1`, `2` or a pair of them (`1-2`, `1/2`, `1, 2`, `1 e 2`); anything else gives no suggestion. Each module page keeps its own module's value. Not yet seen on the real portal.
- **As built (`school-setup`, M7 step 5, D65):** possible page numbers come from each row's `id` and `url`, its `modules`, and the links; each is opened and kept only if its own page confirms it (code, year, `to_inc`), else it is listed under `left_out`. Tried on the author's portal as a new student (2026-12-03): it found the same six pages as the hand-made config, Studio C as a course with three modules, and one teacher per page.
- `https://didattica.polito.it/` itself sends a signed-in browser to `www.polito.it`, outside the school hosts, so the program refuses it; not needed.
- **The official app's interface (P2).** PoliTo publishes its specification ([polito/api-spec](https://github.com/polito/api-spec), app code EUPL-1.2): `GET /v2/courses` (same fields as above), `GET /courses/{id}` with `staff: [{role, id}]`, `GET /people/{id}`. But it signs in with `POST /auth/login` and the student's **username and password** (or a single-sign-on key) in exchange for a token, and the production address is not published (only a mock one). CourseSync never handles passwords (CLAUDE.md rule 5), and the portal's own call above gives the same course list inside the signed-in school window, so **P2 is not used** (D65, user, 2026-12-03).

## 3. Google Drive

The Studio C folder is shared "anyone with the link can view", so no login is needed.

### 3.1 Listing and downloading

1. **Listing.** The program walks the folder tree through Drive's public folder pages.
2. **Shortcut loop.** The root contains a shortcut back to itself. It is recorded, never followed.
3. **Downloads.** Normal files come through Drive's public download links into `data/staging/`.

Top level of the folder:

| Folder | Content | Rule |
| --- | --- | --- |
| `01_Information` | Teacher material: booklet, exercise briefs and templates, lectures, references | **Collected** |
| `02_Deliveries` | Submission area: sub-folders per student or group | **Blocked** — never opened |
| `Studio C` | 46 DWG + 46 JPG named `R<row>B<block>_<student name>` — student uploads (confirmed by the user 2026-10-20) | **Blocked** — never opened; the 92 copies were deleted |

The two blocks are the Drive source's `blocked_folders` setting in the config (M7 step 2; until then they were `BLOCKED_DRIVE_FOLDERS` in the code) — a safety floor no decision can lift (D27). A folder marked `must_exist` must be found exactly once, otherwise the check records a gap and stops, so a renamed hand-in area is never crawled by accident; a Drive source without the setting is refused (`blocked_folders_missing`). Folders blocked later by a decision (§3.2) are treated the same way. The collector never requests anything inside them, the inventory rejects any listing that went inside one, and each blocked folder's ID is remembered (`scope_resolutions`) so it stays blocked even if renamed. `02_Deliveries` must exist (if it can't be found, the scan stops); `Studio C` may disappear.

### 3.2 New folders and student uploads

Students upload exercises into this Drive folder, so new folders need a look before anything is downloaded. The rule is a **block list plus a check**, not an allow list (decision D18):

| Situation | What happens |
| --- | --- |
| Folder on the block list | Never opened |
| **New top-level folder** | Listed, **not downloaded**. In the same run Claude looks at it: clear teacher material → allowed and downloaded; looks like student uploads or unsure → **held**, and the report asks the user |
| **New sub-folder with a hand-in name** (`deliver`, `submission`, `submit`, `upload`, `consegn`, `midterm`, `group`/`gruppo`, `student`), at any depth (D64) | Held like a new top-level folder |
| Other new sub-folder inside an allowed folder | Collected normally — unless the batch check below fires |
| **Batch check**: one folder gains many similar files at once (≥ 10 new files in one run, or ≥ 2 new names like `Group05.pdf`, `gruppo 3`, `team_2` — D64) | Those files are held for Claude's look, as above |
| User answers "collect" or "ignore" | Recorded as a folder decision; never asked again |

**How it is built (2026-10-20):**

- *New* means an ID never seen in any earlier check of the source. A brand-new source therefore holds all its top-level folders on its first check.
- A held folder, and the files new in a held batch, stay *new* until a decision is made: each later check holds them again rather than opening or downloading them (`folders.waiting`; before the review of 2026-12-05 a second check took them as known).
- A hand-in folder (`blocked_folders`) whose ID an earlier check recorded is skipped by that ID, so renaming it on Drive doesn't stop the scan.
- A held top-level folder becomes the gap `folder_held`: the scan is **incomplete** for that folder, so the report can never claim "no updates" while it waits.
- A folder with **≥ 10** (`HOLD_BATCH`) new files in one check becomes the gap `files_held`: the files are listed but those new files are not downloaded; files known from before still re-download.
- **Added 2026-11-18 (D64):** a new folder at any depth whose name matches `SUBMISSION_FOLDER` is held the same way (`folder_held`), and **≥ 2** (`GROUP_WORK_FILES`) new files matching `GROUP_WORK_FILE` make `files_held` even below 10. Both patterns are in `common.py`. A trusted (`collect`) folder skips both checks.
- Claude judges from **names only** — the folder name, plus file names for a batch — and never opens or downloads anything to decide.
- Decisions live in the database table `folder_decisions` (schema v4), not in the config, because the program writes them (D30). Rows are only added; the newest per folder counts. `collect` = trusted folder (opened; no batch check inside it); `block` = never opened. Since the review of 2026-12-05 only the **user's** `collect` turns the batch checks off: a folder Claude approved from its name (which a classmate may have chosen) is opened, but a big or group-work batch inside it is still held.

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py drive-folders --source drive_city_territory_sample
```

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py drive-folders --source drive_city_territory_sample --folder <id> --decide collect --by user --reason "teacher lecture folder"
```

The first command lists what is held (with names) and past decisions; the second records one. The next Drive check acts on it.

Signals of student uploads (R9) — names alone are not reliable (`Group 05`, `G05_final`, `Rossi_M`, `R1B2_Rossi`…), so several are combined:

1. **Where it is** — inside a submission folder (strongest).
2. **Many look-alikes** — dozens of files with the same pattern, differing only by a name, number or group. Teachers post unique files.
3. **A person's name or group number in the name** — a hint, not proof.
4. **The uploader**, if the public listing shows it (open question Q5).

Any strong signal, or doubt → hold and ask. Asking once too often is better than downloading classmates' work.

### 3.3 Deleting student uploads downloaded by mistake

`purge-student-uploads --source <id> --folder <id> [--apply]` — a dry run unless `--apply` is given:

1. finds every resource under that folder in the ledger;
2. deletes their originals, staging copies and prepared copies (`data/prepared/<sha256>/`: a converted PDF, a ZIP's files). Each file has its own original, so a file in the folder always loses its own; staging and prepared copies, which are found by content, stay when a file outside the folder has the same bytes (e.g. a teacher's brief copied into it). Before the review of 2026-12-05 an original with a twin elsewhere was kept, which protected nothing, and prepared copies were left behind;
3. records each deletion in a `purges` table (resource, content checksum, path, reason, time) and marks the resources out of scope;
4. never deletes anything outside that folder, and never reads the files; refuses a folder that is not blocked — on the built-in block list, or blocked with `drive-folders --decide block` (D64). So a sub-folder found later is first blocked (never collected again), then purged.

It records first and deletes after, so an interrupted purge is finished by running it again. Backups skip purged originals.

**Done 2026-10-20:** the 92 `Studio C` files (≈ 58 MB) and their 92 staging copies were deleted, with the user's OK (decision B in [VISION.md](VISION.md)). Verified: no file anywhere in `data/` still has their content; the other 377 originals are intact. The ledger keeps their *names* as history of what was seen online, not their content. Log: `data/logs/purge/`.

### 3.4 Google Docs, Sheets and Slides (exports)

These have no file to download; the program **exports** them through their public links (`https://docs.google.com/<type>/d/<id>/export?format=…`), no login needed. Google hands the export to a download server with a changing name (e.g. `doc-08-cc-docstext.googleusercontent.com`); only that exact shape is allowed (`HOST_PATTERNS` in `transport.py`), and only when `docs.google.com` itself is allowed.

| Type | Exported as | Why |
| --- | --- | --- |
| Docs | PDF | Keeps layout and pictures; repeated exports give identical bytes |
| Slides | PDF | The PowerPoint export changes a byte every time, so it would look "changed" on every check |
| Sheets | Excel (`.xlsx`) | Keeps cells and columns; repeated exports identical |

They are re-exported like other Drive files; because exports are repeatable, a new SHA-256 means a real edit. There is no editable copy — the original stays in Drive.

**Done 2026-10-20:** 7 exported (2 booklets, 2 templates, `INSTRUCTION`, `L1_AUD`, `Model_Guideline`; ≈ 9 MB). The `GROUPS` sheet lists classmates' names, so the user blocked that single file (`drive-folders --decide block`): it is listed but never downloaded.

## 4. When things change online

The program identifies every file by its **platform ID** (school `key`, Drive file ID), not by its name or place — like a student number for the file.

| Online event | How it is detected | What happens |
| --- | --- | --- |
| **Added** | A new ID appears in the full list | Downloaded, read, reported as new |
| **Updated** | Same ID, new bytes (see §5) | New version saved **next to** the old one; both kept; new version read; report says what changed |
| **Removed** | A full list no longer contains the ID (`visibility_observations`: not observed) | Local copy kept; marked "removed online" in report, wiki index and library (`_old_and_removed`) |
| **Renamed / moved** | Same ID, new name or parent folder | Not downloaded again; name and place updated in ledger, wiki index and library |

"Removed" is only concluded from a **complete** list. If a listing was cut short (network error), nothing is marked removed.

## 5. Detecting changed content

> **What is a checksum (SHA-256)?** A short "fingerprint" computed from a file's bytes. Change one byte and the fingerprint is completely different. That is how the program knows whether a file *really* changed.

A name or a date on a website is not proof of change. The strongest available signal is used:

| Source | Signal checked every run | Strength | When we re-download |
| --- | --- | --- | --- |
| School files | `HEAD`: exact size, `Last-Modified`, `ETag` (`hex mtime – hex size`, e.g. `6ac4ccbb-2f6fd`) | **Medium** — very likely to change on replacement; not yet seen in a real one (Q3) | When any HEAD value changes, **or** at least every 7 days per file. Unchanged HEAD values count as checked, so a school page can earn "no updates" every day (D42) |
| School announcements | The text itself | **Strong** (SHA-256 of the text) | Read every run (small) |
| Drive files | Date shown, only to the day | **Weak** | Every run (no checksum without an API key; 36 files ≈ 2 min, 120 MB of staging copies cleaned afterwards) — so Drive can earn "no updates" every day |
| Drive files with an API key (later) | MD5 + exact modified time | **Strong** | Only when the checksum changes |

After a download the SHA-256 decides: same → nothing changed; different → new version, new note.

## 6. File policies

| Policy | Meaning | Formats |
| --- | --- | --- |
| **read** | Downloaded and fully read | PDF, Word, PowerPoint, Excel, EPUB e-books, images (PNG, JPG…), Google Docs/Sheets/Slides exports, plain text; readable members of ZIP files |
| **save-only** | Downloaded and versioned, not read; listed in the report when new or changed | CAD (DWG, DXF, CTB, PC3, SHX), point clouds (E57), GIS (GPKG, QGS, QGZ, QML, QLR, TIF/TIFF/TFW, PRJ, DB), fonts and font metadata (TTF, OTF, WOFF, LST, FMP), InDesign (INDD, IDML), video (MP4), web links, and any backup file ending in `~` (e.g. `.qgs~`) |

The rule lives in one function, `policy_for(name)` in `src/coursesync/storage.py`, judged by the **original** file name, and is used by every collector. Each record stores the rule version it was decided with (`policy_revision`, now `storage-v0.11`). When the rules change, `revise-policies` (dry run unless `--apply`) brings older records up to date and logs the old values in `data/logs/policy/`; it refuses if reading of a file has already started.

**Fixed 2026-10-20:** 19 records that were wrongly *read* became save-only: QGIS backups `.qgs~` (9), GIS rasters `.tif` in UP (7: scanned 1923/1968 topographic sheets and an orthophoto), font metadata `.lst`/`.fmp` (3). Small `.txt` notes (e.g. `NOTA_METODOLOGICA.txt`) stay readable.

**Reading order** for the backlog (R16): announcements → assignment briefs, exercise and exam documents → course rules → lecture slides → everything else → reference books (e.g. Geomatics `REFERENCES/`) last.

## 7. Still to do in collection

| Item | Plan | Milestone |
| --- | --- | --- |
| ~~Delete the 92 `Studio C` student files; block the folder~~ | Done 2026-10-20 (§3.3) | M2.5 |
| ~~Fix wrong policies (`.qgs~`, GIS `.tif`, `.lst`, `.fmp`)~~ | Done 2026-10-20 (§6) | M2.5 |
| ~~New-folder hold and batch check~~ | Done 2026-10-20 (§3.2) | M2.5 |
| ~~8 Google-native files~~ | Done 2026-10-20: 7 exported, `GROUPS` blocked (§3.4) | M2.5 |
| School change signal (Q3) | Keep HEAD + 7-day re-check; confirm the ETag changes the first time a teacher replaces a file | whenever it happens |
| E-mail source `mail-check` (D56) | See §8: read-flag test, collector, teacher list, report and wiki | after the MVP |

## 8. E-mail (D56)

Decided by the user on 2026-11-05 (VISION 40–46); built and first used the same day (design A: full integration, user 2026-11-05).

### 8.1 What was tested (2026-11-05, read-only)

- The dedicated school profile opens `https://mail.studenti.polito.it/?_task=mail&_mbox=INBOX`. On its own it shows the webmail's welcome page. That page has a single **Login** button. Since 2026-11-09 it goes to `didattica.polito.it/secure/mail/` (before: `login.didattica.polito.it/secure-studenti/MailLogin.php`), and the remembered PoliTo sign-on then opens the inbox (*Posta in arrivo*) with no password typed. The welcome page can also come back empty, and so can the inbox address `?_task=mail&_mbox=INBOX` even while signed in (both seen 2026-11-16; `?_task=mail` works). So the program never clicks the button: whenever the inbox is not shown it opens that fixed sign-in address itself, which leads back to the inbox (D62).
- The webmail is Roundcube (skin `polito`) and lists 50 messages per page.
- All 7 mail sources read the **same** inbox, so `mail-check` opens it once before any source's check. If that fails, no source is checked or charged with the failure (nothing is paused); the report says "not checked" with the reason, and the next run tries again (D62). Before this, one webmail problem paused one mailbox per day, 2026-11-09 to 11-16.
- **Important:** its setting "mark as read when previewed" is 0 seconds, so opening a message in the normal view marks it as read at once. The collector must never use that view.
- No message was opened and no sender or subject was printed or saved.
- **Read-flag test (same day):** the message list gives each row's sender name and address, date and unread flag without opening anything. One unread teacher mail was fetched as raw source with `?_task=mail&_uid=<uid>&_mbox=INBOX&_action=viewsource` (status 200, the whole `.eml`, 5.8 MB). After reloading the list it was **still unread**, so this is the request `mail-check` uses. Nothing was saved.
- The list shows recent dates as words ("Oggi 10:00", "Lun 16:09"), so the exact date comes from the mail's own `Date:` header.

### 8.2 How it will work

1. Open the inbox as in §8.1, using the same profile and lock as the school checks (one browser at a time).
2. **List** the new mail (date, sender address and name, subject, size, whether it has attachments) through the webmail's message list, page by page, until it reaches mail from before 2026-11-05. Listing does not open or mark anything.
3. **Filter:** keep a mail only when the sender's address ends in `@polito.it` (not `@studenti.polito.it`) and the sender's name is on the teacher list in `config/mail.local.json` (outside Git; each name is mapped to its course). Nothing is stored for any other mail; the report only gives the number skipped. The teacher's last name must be in the **address** (`name.surname@polito.it`), the first name in the address or the shown name, both as whole words: the shown name alone never counts, since anyone can type a teacher's name there, and "Anna" is never found inside "Giovanna" (review 2026-12-05).
4. **Fetch** each kept mail as its raw message source (`.eml`), through a request that leaves the read flag alone. Before any real collection, this is tested on one unread mail: it must still be unread afterwards. If no such request exists, collection stops and the user decides.
5. Save the `.eml` with size and SHA-256 checks like any file. A mail is identified by its `Message-ID`; the same ID with different bytes becomes a new version.
6. Attachments are taken out of the saved `.eml` (nothing more is downloaded) and go through the normal policies (§6) and reading.
7. Report and wiki: a kept mail appears under its course as news "(e-mail)", is added to `news.md`, and any deadline in it goes into *Assignments*, citing the mail's date and sender.

### 8.3 Never

- Send, answer, forward, delete, move, flag or mark any mail; change any webmail setting or filter.
- Open the normal message view (it marks mail as read).
- Act on what a mail asks for (rule 4): it is reported only.
- Save other people's mail, or student mail from `@studenti.polito.it`.

"No updates" for e-mail is earned like the other sources (D41): the list was read back to 2026-11-05 without a gap and every kept mail was saved and checked.

### 8.4 As built (2026-11-05)

- **Seven mail sources**, one per course, all reading the same inbox: `mail_geomatics_2026_27`, `mail_building_physics_1_2026_27`, `mail_studio_c_aud_2026_27`, `mail_studio_c_up_2026_27`, `mail_studio_c_statistics_2026_27`, `mail_history_early_modern_2026_27`, `mail_studio_c_2026_27` (kind `polito_mail`, identity field `mailbox`). Added with `config-update --apply`. Each teacher on the list is mapped to one course; Studio C teachers who are not tied to one module go to `studio_c`.
- `mail-check` opens one browser (the school profile and its lock) and does one ledger check per source. Each check reads the list again, newest first, and fetches only that course's teachers' mails. Sorted by date, the first row older than `collect_from` ends it; in arrival order (the webmail's default) only a page of nothing but older rows does, since a mail dated last year can arrive today. An empty list ends it only when the inbox says it has no mail (`mail_list_not_loaded` otherwise, retried next run), and a mail delivered twice is kept once (review 2026-12-05). The teacher list's SHA-256 is recorded in each check's identity evidence.
- A kept mail is an **announcement** `mail:<16 hex of its Message-ID's SHA-256>` (news anchor `am<16 hex>-<sha8>`) whose text starts with From, Subject, Date and the attachment names. Each attachment is a **file** `mail:<key>:<n>` named `<date> <teacher> - <file name>` in the folder `E-mail`, with its MD5, so an unchanged attachment is not copied again. The raw mail is kept as `data/collection/raw/<sha256>.eml`.
- Images shown inside the mail's text (logos, signatures) are not saved as attachments.
- After fetching, `mail-check` reloads the list and checks that every mail that was unread still is; otherwise it stops and warns.
- **Stopping (2026-12-04, D81):** `mail-stop` (all mail, or `--course <id>`) gives a mail source the setting `stopped`; from that day `mail-check` never checks it and the report says "stopped by you". Saved mail stays; `mail-stop --undo` resumes.
- ~~**Known gap:** an `.epub` attachment is saved but reading cannot open it yet~~ — fixed 2026-11-05: `prepare` makes `book.md` (WIKI.md §1); an e-book is a reference book (tier 4) and waits with the backlog.

### 8.5 Staff list, catch-up and paging (2026-11-05, D57)

- **Staff:** the list has 21 people: teachers of the user's sections and of the other sections (Geomatics, History), co-lecturers and PhD tutors from the public course guide (`gap.pkg_guide.viewGap?p_cod_ins=<code>&p_a_acc=2027`, "Co-lectures"), and the Studio C team from the intro slides. A read-only list scan found no staff writing from a `@studenti.polito.it` address; the other `@polito.it` senders were offices (student services, career hub, vice-rector), so they are not on the list.
- **Catch-up:** `catch_up` in `config/mail.local.json` names 7 older mails (from 2026-09-01) by list uid and key: the staff mails still unread on 2026-11-05. The list is then read back to 2026-09-01. Rows before 2026-11-05 that are not on the catch-up list are not fetched.
- **Paging, two fixes:** the webmail ignores `_page=` in the address and also remembers the last page shown. Page 1 therefore reloads the inbox, and any other page is switched with the webmail's own list call. A page that shows a different page number than the one asked for stops the check (`mail_page_not_loaded`). The first run with the catch-up hit this once and paused one mail source; it was resumed with `mail-check --resume-reviewed "<reason>"`.
