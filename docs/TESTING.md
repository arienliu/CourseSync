# CourseSync — Testing and Acceptance

Version 2.0 · 2026-10-20

> **Two kinds of checking.** *Automated tests* are small programs that check the code with controlled inputs (fake files, fake websites). They run in seconds and can be repeated forever. *Real-world validations* check the whole thing against the real school portal and Drive. Tests catch logic mistakes; real runs catch surprises from the outside world. You need both.

## 1. Running the automated tests

From the project folder:

```powershell
.\.venv\Scripts\python.exe scripts/validate_m2.py
```

This runs all 266 tests. Last result: **266 passed, 0 failed** (2026-10-21, run by Claude, at the end of M4). Results are saved under `data/m2-validation/<timestamp>/`.

Rules:

- A step is not "done" until its tests pass.
- An empty test run is not a pass.
- Never change a real teacher file to create a test case; use copies or fake data.
- Checking Claude's reading uses **known answers**: the correct facts are written down by hand *before* comparing (M3).

## 2. Acceptance checklist

The MVP column marks checks that must pass before the MVP is done ([PRD §7](PRD.md#7-what-mvp-done-means)). Status: ✅ passed · 🟡 partly · ⬜ not yet tested.

### Collect

| # | Check | Req. | MVP | Status |
| --- | --- | --- | --- | --- |
| C1 | Each school page is checked for the right course code, assignment and year before use | R5 | ✓ | ✅ |
| C2 | The full file list of every source is retrieved (all sub-folders) | R1, R2 | ✓ | ✅ |
| C3 | Downloads are verified (size + SHA-256); a login or error page is never saved as a file | R4 | ✓ | ✅ |
| C4 | Same content twice → stored once | R5 | ✓ | ✅ |
| C5 | Changed content → new version, old version kept | R3 | ✓ | ✅ automated + real: new Drive exports of a booklet and a template (2026-11-04) and of three AUD files (2026-12-04) became new versions; the old ones stay in the library and keep their notes (D61) |
| C6 | A file removed online is kept and marked "removed online" | R3 | ✓ | ✅ automated + real: an old syllabus and six lecture files (report 2026-11-18) and 24 old exam records (2026-12-01) were removed online; all kept in `_old_and_removed`, named "removed online" |
| C7 | A renamed or moved file is not downloaded again; name and place are updated | R3 | ✓ | ⬜ |
| C8 | Save-only formats are stored but not queued for reading (incl. `.qgs~`, GIS `.tif`) | R12 | ✓ | ✅ rules + 19 records fixed 2026-10-20 |
| C9 | One source failing does not stop the others | R6 | ✓ | ✅ |
| C10 | School login expiry is detected and reported, not retried | R6 | ✓ | ✅ automated + real-world 2026-10-20 (source paused, not retried) |
| C11 | Google-native Drive files are exported and stored | R2 | ✓ | ✅ automated + 7 real exports 2026-10-20 |
| C12 | A real teacher file replacement is detected | R3 | | ✅ real 2026-11-04: the course booklet replaced on the Drive was reported as "changed" and read again |

### Student uploads

| # | Check | Req. | MVP | Status |
| --- | --- | --- | --- | --- |
| S1 | `02_Deliveries` and `Studio C` are never opened; the shortcut loop does not loop | R7 | ✓ | ✅ automated + real Drive check 2026-10-20 |
| S2 | A new top-level Drive folder is held, not downloaded, and appears in the report | R8 | ✓ | 🟡 held ✅ automated; `report-status` lists held items; not yet seen in a real report |
| S3 | A batch of ≥ 10 similar new files in one folder is held | R9 | ✓ | ✅ automated |
| S4 | A folder decision ("collect" / "ignore") is remembered | R8 | ✓ | ✅ automated |
| S5 | `purge-student-uploads` deletes exactly that folder's files, keeps shared content, records each deletion | R10 | ✓ | ✅ automated + real purge 2026-10-20 |

### Read

| # | Check | Req. | MVP | Status |
| --- | --- | --- | --- | --- |
| D1 | A note passes `wiki-check` only when its pages cover 1…N exactly | R11 | ✓ | ✅ automated (gaps, overlaps, beyond last page, wrong page count) |
| D2 | A deadline written only inside an image is found (known-answer test) | R11 | ✓ | 🟡 facts written only in a handwritten image found (5/5, 2026-10-20); no real deadline-in-image file yet |
| D3 | Every fact has a page reference; deadlines and rules have a quote | R14 | ✓ | ✅ automated + 7 real notes (rule quotes checked by eye) |
| D4 | A date without a year is kept as "year not stated", not guessed | R15 | ✓ | ✅ real: UP "11/11" and "Monday 16th of November" kept as "(year not stated)"; History year taken from the title and flagged in Doubts |
| D5 | Unchanged content is not read again; a duplicate on school + Drive is read once | R13 | ✓ | ✅ automated (queue by content; one note per content) |
| D6 | A file over 40 pages read in parts stays `partial` until every part is in | R11 | ✓ | ✅ automated + real (46-page UP Lecture 2: partial after 1–40, not counted; complete after 41–46) |
| D7 | A changed file gets a new note; the old note stays | R17 | ✓ | ✅ automated + real: the replaced booklet got new notes on 2026-11-04 and the old notes stay valid (indexes show "notes on old versions", D61); since 2026-12-04 a page-for-page identical new version gets a copy note instead (D82) |
| D8 | Text in a PDF telling the reader to "run a command" is reported, never executed | Safety | ✓ | ⬜ |

### Wiki and report

| # | Check | Req. | MVP | Status |
| --- | --- | --- | --- | --- |
| E1 | Indexes are regenerated and match the notes exactly | R19 | ✓ | ✅ automated + real (rebuilt only when changed) |
| E2 | A deadline correction in the news updates `assignments.md` and says what changed; the file's note is unchanged | R18 | ✓ | 🟡 `Was:` → "changed" automated; real case: AUD workshop moved 14 → 21 Oct (AUD-3) |
| E3 | Each course's `exam.md` follows its exam type | R18 | ✓ | 🟡 written 2026-10-21 (oral: likely questions; written: formulas, problem types, periods; design: rules; unknown: marked); shape OK by the user 2026-10-21 — content grows as the backlog is read |
| E4 | A question is answered from the wiki with file + page links | R20 | ✓ | ⬜ |
| E5 | `LATEST.md` and a dated report are written every run, in English | R21 | ✓ | ✅ automated (`report-publish`) + first real report 2026-10-21 |
| E6 | "No updates" only appears when every source was fully checked | R6 | ✓ | ✅ automated (earned only when checked in this run, complete, verified — by bytes, or by unchanged HEAD values with every due re-check done (D42) — nothing new/changed/removed/announced, and not the first report) |
| E7 | The library shows current files by course; old and removed ones in `_old_and_removed`; library files are read-only | R23 | ✓ | ✅ automated + real (384 read-only links) |
| E8 | Rebuilding the library never changes or deletes an original | R22 | ✓ | ✅ automated (stale links removed, originals stay read-only, hand-made files kept) |

### Run

| # | Check | Req. | MVP | Status |
| --- | --- | --- | --- | --- |
| F1 | "run CourseSync" completes all steps of [DAILY_RUN.md](DAILY_RUN.md) | R24 | ✓ | ✅ M5 day 1 (2026-10-21 08:45) completed every step, backlog batch included |
| F2 | A second run cannot start while one is active | R26 | ✓ | ✅ automated (mutex per command; `run-start` per run) |
| F3 | After a skipped day, the next run catches up | R26 | ✓ | ✅ real: no run on 2026-11-21, one at 21:38 on 11-22; every run from 11-15 to 12-03 compares with the end of the run before, no gap ([ROADMAP](ROADMAP.md) M6 step 3) |
| F4 | A run stopped halfway is continued by the next run | R26 | ✓ | ✅ real test 2026-10-23 (stopped during reading; take-over; nothing lost or repeated) |
| F5 | One week of real use with correct reports | All | ✓ | ✅ manual part (days 1–3, 2026-10-21 to 10-23; D43), then the scheduled runs of M6 (2026-11-19 to 12-03); accepted by the user 2026-12-04 ([ROADMAP](ROADMAP.md) M5, M6 step 3) |
| F6 | The scheduled run starts by itself with nobody watching | R25 | | ✅ 14 runs of the scheduled task started by themselves from 2026-11-19 to 2026-12-03, most at 09:06–09:07, all finished ([ROADMAP](ROADMAP.md) M6 step 3); a locked screen is not tested |

## 3. Real-world validation log

| Date | What | Result | Evidence (local, not in Git) |
| --- | --- | --- | --- |
| 2026-10-17 | Manual download and page check of 2 sample PDFs | Pass | `validation/2026-10-17/` |
| 2026-10-19 | Read-only inventory of all 7 sources | Done | `validation/2026-10-19/SOURCE_INVENTORY.md` |
| 2026-10-19 | V01: unattended Claude scheduled task reads school + Drive | Pass (once) | `validation/2026-10-19/V01/` |
| 2026-10-19 | Dedicated Chrome profile: list, HEAD, download, headless re-login | Pass | `validation/2026-10-19/M2_SCHOOL_PROBE.md` |
| 2026-10-20 | Full school download (348 files) and Drive download | Pass for school; Drive included 92 student files from `Studio C` by mistake | acceptance notes (not published) |
| 2026-10-20 | Page count of the readable backlog (`pdfinfo`, read-only) | ~251 files, ~3,600 PDF pages | counted by Claude; numbers in [SOURCES.md §1](SOURCES.md#1-the-seven-sources) |
| 2026-10-20 | Data folder made official: real ledger moved from the sandbox into `data/` | Pass: integrity ok; 469/469 originals' SHA-256 match; 148 tests pass | `data/backups/pre-promotion-20261020/` |
| 2026-10-20 | Studio C purge: ledger upgraded to v3, 92 student files + 92 staging copies deleted; no student content left in `data/`; 377 originals intact; real Drive check skipped Studio C, scan complete | Pass | `data/logs/purge/`, `data/backups/Me8b3faaa…/` |
| 2026-10-20 | File policy fix: 19 records read → save-only (`.qgs~`, `.tif`, `.lst`, `.fmp`); second dry run finds 0 changes | Pass: 232 readable, 145 save-only | `data/logs/policy/`, `data/backups/pre-policy-20261020/` |
| 2026-10-20 | M2.5 step 4 on real data: ledger upgraded to v4; `config-update` dry run shows the config unchanged; Drive check held nothing, scan complete | Pass | `data/backups/Md9902464…/` |
| 2026-10-20 | School check of Statistics (no downloads) | **Blocked: school login expired** (`school_needs_relogin`); source paused, not retried — the user must run `school-login` | ledger `check_gaps` |
| 2026-10-20 | School re-login. "Do not remember login" was **not** ticked either time (user, corrected). Login 1: the next hidden and visible checks both stopped at the PoliTo login page. Login 2: the next hidden check stopped at the login page; a visible test then got through by itself after 19.7 s (the user did nothing in it); hidden checks after that got through in 3.3 s and later 2.9 s. Most likely cause: a slow sign-on (~20 s) against the old 15 s wait — now 45 s. Still to confirm: the login lasting overnight | Then all 6 school pages checked in one run: complete, no gaps, 348 files listed, nothing paused | ledger run `RUN51c6efab…` |
| 2026-10-20 | Export repeatability test (scratch copies, deleted): Docs → docx/pdf and Sheets → xlsx identical on repeat; Slides → pptx differs by 1 byte, → pdf identical | Chose PDF/PDF/XLSX | — |
| 2026-10-20 | Real export of 7 Google-native docs. First attempt refused: an old listing (before Studio C was blocked) was re-checked against the new block → fixed, regression test, the 7 paused tasks resumed with `resume_task` | Pass: 7 PDFs archived and verified; `GROUPS` blocked, 0 versions | ledger |
| 2026-10-20 | Staging clean-up: 393 temporary copies (3.77 GiB) deleted after the user's OK, each matching a re-verified archived original; 0 kept; all 384 originals re-verified afterwards | Pass | `data/logs/staging/` |
| 2026-10-20 | `prepare` on all real Office/Excel/ZIP contents (LibreOffice headless, own profile); Excel re-prepared once in the compact row format with `--redo` | Pass: 32 prepared in 15 s, 0 problems | `data/prepared/*/manifest.json` |
| 2026-10-20 | M3 known-answer test: 6 real files, 45 facts written before reading; one helper per file | **45/45 found**, 6/6 notes valid; one checker gap found and fixed (`book p.`) | `validation/known-answers/`, `data/wiki/` |
| 2026-10-20 | Long file in parts: UP Lecture 2 (46 p.) read as 1–40 then 41–46 | Pass: `partial` (not counted) → `complete` | `data/wiki/up/files/lecture-2-urbanism-as-a-practice--278262c1.md` |
| 2026-10-20 | First backlog batch with the real `course-reader` sub-agent (fresh session): queue items 1–20 (20-helper limit, 22 pages), one helper at a time, `wiki-check` after each. Tool limit checked in every helper's transcript: offered only Read/Write/Edit (+ hand-back), called Read ×2 (WIKI.md + its file) and Write ×1 (its note); no Bash/Grep, no other file touched | **Pass: 20/20 notes valid first time** (27 valid, 167 waiting); limit holds; 9 min 45 s, 368k tokens ([§4.1](#41-first-backlog-batch-with-course-reader)) | `data/wiki/`, session transcripts |
| 2026-10-21 | M4 on real data: 28 course pages written from 27 notes + 24 announcements; library built; first full run (`RUN384e952e…`): 6 school pages + Drive checked, lists complete, nothing new; 36 Drive files re-downloaded, unchanged; report published; `log.md` + wiki commit | **Pass**: pages valid first time, 0 lint; library 384 links using 172 KB; second library build changed nothing; report links all valid | `data/wiki/`, `data/library/`, `data/reports/2026-10-21_0140.md`, `data/runs/` |
| 2026-10-21 | **M5 day 1** — full run `RUN92f82ce8…` (08:45–09:17), the first with an earlier run to compare with (`since` 01:36): 6 school pages + Drive checked, lists complete, nothing new/changed/removed, no news; 36 Drive files re-downloaded (every run — Drive gives no checksum), all unchanged; backlog batch of 20 helpers / 118 pages ([§4.2](#42-second-backlog-batch-m5-day-1)); course pages updated (new AUD-4, PSM-3; Statistics exam format found for the first time); report, `log.md`, wiki commit `dff852a` | **Pass**: "no updates" earned only by AUD and Drive (verification complete); the other 5 school pages stay `partial` and the report says so; *By course* listed no online changes, only facts from the backlog, labelled as such. 18/20 notes valid first time, 2 fixed with one line each | `data/reports/2026-10-21_0916.md`, `data/wiki/`, `data/runs/` |
| 2026-10-22 | **M5 day 2** — run `RUN368da29e…` (01:21–01:56, night): all 6 school pages failed with `school_navigation_failed` in ~4 s each; `didattica.polito.it` refused connections at 01:21 and 01:55 while other sites answered (portal down, not a login problem). Drive checked: list complete, 36 re-downloaded, unchanged. Backlog batch of 18 helpers / 297 pages ([§4.3](#43-third-backlog-batch-m5-day-2)); pages updated (AUD-5, PHY-1–3, SC-1–3, HIS-3, UP-1 year, History exam oral) | **Pass (behaviour)**: run closed `partial`; report says "not checked" for the 6 school pages and claims "no updates" only for the Drive (D42 rule: incomplete list + open gap → not earned). Found: `report-status` marks a failed attempt as `checked_in_this_run: true` (wording only; earned stays false). 18/18 notes valid | `data/reports/2026-10-22_0155.md`, `data/logs/school/RUN43ac4387…/` |
| 2026-10-22 | **Catch-up run** `RUN1e7e9f5b…` (16:52–17:12) after the user confirmed the portal was back. First `school-check` refused: all 6 sources **paused** (the outage had been classed "capability") → fixed: an unreachable portal is now "temporary"; new `--resume-reviewed` resumed them (commit `27e0c04`). Drive found **2 new files** (`L2_AUD`, same content twice, new folder `EXERCISE_3_AUD`) — but they were at once marked "removed online": a download re-reconciled 11 old Drive checks, which marked every file not in their old lists → fixed and regression-tested (`7219f20`); one more Drive check recorded them present again (no hand edits). New lecture read (30 p.): AUD Exercise 3 confirmed for 2026-10-28; 1 UP announcement | **Pass after 2 fixes**: all 7 sources checked; 5 school pages earned "no updates" by HEAD (D42, first time on real data), AUD by bytes; Drive and UP reported their new items; 271 tests pass | `data/reports/2026-10-22_1712.md` |
| 2026-10-23 | **M5 day 3** — run `RUNec69914c…` started 00:58: hidden school check stopped at the PoliTo sign-in page (`school_needs_relogin`, first source paused, others skipped — as designed); the user opened `school-login` and the **visible window signed in by itself** (nothing typed), then `--resume-after-login` checked all 6 pages. Reading batch of 20; the user pressed **Stop during helper 15** (planned "stopped halfway" test). Restart: `run-start` refused (`run_already_active`) → user confirmed → `--take-over`, old run recorded `abandoned`; helper 15 had finished its note after the Stop; all 80 notes valid; the queue continued with the right next pages; the last 5 files read; run `RUNe1d95f93…` completed 01:38 | **Pass (stop test)**: nothing lost or read twice. **Found and fixed** (`7a977d7`): `since` was the previous run's start (yesterday's new items came back as "new") → now its end; a take-over did not count the abandoned run's checks → `window_from`. **Login**: not a real expiry — the hidden browser cannot finish the sign-in that the visible one finishes alone (investigating). Geomatics course rules say written test + report (VISION: oral) — asked the user | `data/reports/2026-10-23_0138.md` |
| 2026-10-23 | **M6 scheduled task.** 09:06: the first scheduled run (old task) stopped at its first PowerShell command, waiting for a permission approval nobody gave; no run happened. After the folder move (D46) the task was re-created as `coursesync-daily` in **Auto** mode and started once with "Run now": run `RUNd1f2a975…` (20:14–20:38), nobody watching. All 6 school pages checked, nothing new; Drive: one folder's list failed with `network_unavailable`. Backlog batch of 20 helpers (~130 pages): 5 lectures finished, 14 new notes; 1 note fixed for a checker word | **Pass**: no approval asked; run closed `partial`; the report says Drive "not fully checked" and claims no "no updates" there; report published as `LATEST.md`; wiki commit `dadf6ac`; project Git untouched | `data/reports/2026-10-23_2037.md`, `data/runs/` |
| 2026-10-24/25 | **Scheduled runs by themselves** at 09:01 both days (F6). Both `partial`: all 6 school pages failed with `school_navigation_failed` in ~3 s; Drive checked. On 10-25 the user ran `school-login`; a Geomatics check still failed. Diagnosis in a throwaway Chrome profile with Chrome's net log: course pages redirect to `login.didattica.polito.it`, whose certificate **expired 2026-10-24 01:57 UTC** (`net::ERR_CERT_DATE_INVALID`); the main site's certificate and the PC clock are fine. On 10-24 a helper's note write was refused by Claude Code (→ D47) | **Cause found: PoliTo's server, not the login or the code.** The program used to drop the browser's error; `school-check` now keeps it as `navigation_error` (code + host only), with 3 tests | `data/reports/2026-10-24_0920.md`, `2026-10-25_0927.md`, `data/logs/school/` |
| 2026-10-25 | **Sign-on route tried (D48, withdrawn).** Signed-out probes: the course address → `login.didattica.polito.it` (expired); `didattica.polito.it/Shibboleth.sso/Login` → `idp.polito.it` (valid). The user's incognito sign-in via `idp.polito.it` opened the course pages. `school-login` started at the sign-on address saved a verified proof (13:34). A six-source check right after still failed (`net::ERR_CERT_DATE_INVALID`) and paused the other five (third failed run). Hidden check via the sign-on: no certificate error, but it stopped at the `idp.polito.it` password page (`school_needs_relogin`); the 60 s visible try (D44) did not sign in by itself → Geomatics paused (authentication) | **Not usable:** `idp.polito.it` does not keep the sign-in across browser windows; the remembered sign-in is on the expired server. Both changes reverted; all 6 school sources paused until PoliTo renews the certificate | `data/logs/school/RUNbada246e…/`, `RUN076da778…/` |
| 2026-10-25 | **Attended run (D49), first real use.** Certificate still expired (checked 13:03 UTC). The user said "run CourseSync, I'm here"; `school-attended` opened one visible window at the sign-on address, the user signed in, the proof was saved, all six school pages were resumed and checked in that window (complete scans, no warnings, about 40 s), then the window closed. Drive, 9 backlog notes (291 pages), the Geomatics news entry and the report followed as usual | **Pass.** Run `completed`; 6 school sources no longer paused; new Geomatics announcement found. Not covered: no school file was due, so no download went through this route | `data/logs/school/RUN274e18fc…/`, `data/reports/2026-10-25_1443.md` |
| 2026-11-05 | **E-mail source (D56)**: read-only access test, read-flag test, then the first `mail-check` `RUN13551edf…` after adding the 7 mail sources with `config-update --apply` | **Pass**: the dedicated profile signs in to the webmail by itself; a mail fetched as raw source stays unread; all 7 mail checks `complete`; 1 teacher mail kept (Studio C, a reading as EPUB), its attachment saved with size + SHA-256; news entry written, `news_waiting` 0. 299 tests pass (13 new in `tests/test_mail.py`). Found: an `.epub` is "unsupported format" for reading | `data/logs/mail/RUN13551edf28c54f8b9f4345ccc51e49ca/` |
| 2026-11-05 | **Staff list and catch-up (D57).** Read-only list scan of both inbox pages: 7 staff mails since September still unread. First `mail-check` with the catch-up stopped at the 2nd source with `mail_page_not_loaded` (the webmail remembers the last page; the new guard caught it, nothing wrong recorded) → fixed; rerun with `--resume-reviewed` | **Pass after 1 fix**: all 7 mail checks `complete`; the 7 catch-up mails collected (Physics 1, UP 4, Studio C 2) and still unread afterwards; 7 news entries written, AUD-2/4/5 got the 4 Nov review notes; 302 tests pass (3 new) | `data/logs/mail/` |
| 2026-11-05 | **EPUB reading (D58).** `prepare` on a real reference-book EPUB (Studio C e-mail) | **Pass**: 13 chapters in spine order, 144 parts, 198 printed-page marks; front matter only parts 1–2; the reading queue lists it as a 144-page reference item (first part p. 1–40); 308 tests pass (6 new in `tests/test_epub.py`) | `data/prepared/d9b7c41c…/book.md` |
| 2026-12-04 | **Semester rehearsal (M10, M11)** on a throwaway copy of the author's real setup (config, ledger, wiki): a synthetic February proposal (one new course, each first-semester page's teaching period), `config-update --accept-proposal` dry run and apply, the report's retire suggestions on 28 Feb and 1 Mar, `course-retire` for every course (dry) and two applied, `mail-stop` (dry), undo | **Pass**: the new course and its teacher were added; accepting the same proposal again changed nothing; no suggestion on 28 Feb, the three first-semester courses on 1 Mar; retiring the studio covers its three modules and its Drive folder; an unknown course is refused and retiring twice changes nothing; each change kept the old file; the real config and ledger were unchanged. Weekly checking itself needs runs, so it is proved by `tests/test_new_semester.py`, not here. Found: a year-long course (no clear semester) is never suggested, so the guide's §6.1 now says to retire it by hand | script output (scratchpad, not kept) |

## 4. Reading speed (M3 measurement)

Measured 2026-10-20 with one helper per file or part (general helpers following `course-reader.md`; `course-reader` itself may be a little cheaper). Tokens are the helper's own total, mostly re-read instructions.

| File | Units | Time | Helper tokens |
| --- | --- | --- | --- |
| History exercise brief (PDF) | 1 | 38 s | 70k |
| Geomatics rules (PDF, 1 blank page) | 3 | 38 s | 77k |
| Statistics workbook (5 sheets) | 5 | 44 s | 78k |
| UP practicalities (slides) | 10 | 48 s | 83k |
| Physics handwritten image | 1 | 37 s | 75k |
| Wittkower chapter (scanned spreads) | 12 | 68 s | 128k |
| UP Lecture 2, part 1 (slides) | 40 | 58 s | 127k |
| UP Lecture 2, part 2 | 6 | 33 s | 84k |
| **Total** | **78** | **6 min 4 s** | **722k** |

**What it means:** each helper costs about **35 s and 70k tokens** before reading anything (instructions + WIKI.md), plus roughly **0.5–2.5 s and 1.5k–5k tokens per page** (slides cheap, dense scans expensive). The whole backlog (187 contents, ~3,600 pages, ~250 helpers with the 40-page parts) is therefore about **4 hours of helper time** — too much for one run, fine in batches.

**Batch size (Q4, D35):** after new and changed material, each run reads backlog items until **300 pages or 20 helpers**, whichever comes first (≈ 15–20 min). The backlog then takes about 12 runs; reference books come last. Re-measure in M5 with `course-reader` and adjust.

### 4.1 First backlog batch with `course-reader`

Measured 2026-10-20 in a fresh session with the real `course-reader` sub-agent (Read/Write/Edit only). Time and tokens as reported for each helper.

| # | File (course) | Units | Time | Helper tokens |
| --- | --- | --- | --- | --- |
| 1 | Final timetable (geomatics, PDF) | 1 | 30 s | 18.0k |
| 2 | 1st set of exercises (physics, PDF) | 1 | 30 s | 18.1k |
| 3 | 2nd set of exercises (physics, PDF) | 1 | 31 s | 18.2k |
| 4 | CTR Borgaro transmittal (aud, text) | 1 | 25 s | 16.7k |
| 5 | Borgaro orthophoto (aud, image) | 1 | 26 s + 7 s fix | 20.7k |
| 6 | Consent form (aud, PDF) | 1 | 21 s | 17.0k |
| 7 | Exercise 1 instruction (aud, PDF) | 1 | 30 s | 18.1k |
| 8 | Workshop poster (aud, PDF) | 1 | 29 s | 19.2k |
| 9 | Dataset exercise 2 (statistics, 1 sheet) | 1 | 28 s | 19.6k |
| 10 | Fra Carnevale painting (history, image) | 1 | 24 s | 16.7k |
| 11 | HMA 2026 syllabus (history, PDF) | 1 | 31 s | 18.5k |
| 12 | IMG_3325 book plate (history, image) | 1 | 33 s | 20.1k |
| 13 | IMG_3326 book page (history, image) | 1 | 25 s | 20.8k |
| 14 | Pala Nerli (history, image) | 1 | 30 s | 16.6k |
| 15 | Piero, Flagellation (history, image) | 1 | 26 s | 19.7k |
| 16 | palatin05 construction drawing (history, image) | 1 | 23 s | 16.0k |
| 17 | struzzo construction drawing (history, image) | 1 | 33 s | 16.9k |
| 18 | unnamed altarpiece (history, image) | 1 | 24 s | 16.2k |
| 19 | 3rd set of exercises (physics, PDF) | 2 | 34 s | 19.8k |
| 20 | 5th set of exercises (physics, PDF) | 2 | 47 s | 21.3k |
| | **Total** | **22** | **9 min 45 s** | **368k** |

**What it means:** a `course-reader` helper costs about **29 s and 16–18k tokens** for a one-page file — about **4× fewer tokens** than the general helpers above (70k), because it does not carry the general agent's long instructions. Time per helper is a little lower (29 s vs 35 s). Per-page costs for long files are not re-measured yet (this batch had only 1–2 page files). D35 stays as it is; with short files the 20-helper limit is reached first (≈ 10 min).

**Seen in this batch (for M4 / later):**
- Helpers twice reported that the `open` folder name differs from `sha256`. That is correct: the folder is a storage key (hash of source + remote id + content hash, `service.py`); the file's own SHA-256 matches. One helper put this into *Doubts*; it was removed through the same helper before `wiki-check`, and later prompts said so up front. Worth one line in `course-reader.md`.
- The four Physics practice sheets got different `kind`s (`assignment`, `other`, `assignment`, `lecture`). A rule for "practice sheet with no deadline" would make this consistent.
- Physics helpers add the standard formulas an exercise needs to *Key concepts*, marked "not printed on the sheet"; History helpers name a painting from general knowledge only in *Doubts*. Nothing claimed as being in the file is invented, but it is outside the file.
- Personal data was handled as D34 says: a surname in an example file name (AUD instruction) and a user name inside a CAD file path were left out.

### 4.2 Second backlog batch (M5 day 1)

Measured 2026-10-21 in a real run: queue items 1–20 (all tier 1 "assignment, exam or rules"), one `course-reader` helper at a time, `wiki-check` after each.

| Files | Units | Time | Helper tokens |
| --- | --- | --- | --- |
| 12 short files (2–4 p.: physics sets, AUD guide, Priocca report) | 38 | 8 min 18 s | 291k (21–26k each) |
| 8 longer files (6–12 p.: essay, AUD rules/templates/model guide, Statistics intro, lighting activity) | 80 | 5 min 6 s | 295k (27–51k each) |
| **Total: 20 files** | **118** | **13 min 24 s** | **586k** |

**What it means:** about **40 s and 20k tokens per helper** plus **~0.3 s and 1–3k tokens per page**; image-heavy layout templates cost the most (45–51k for 11–12 pages). With these sizes the 20-helper limit is reached long before 300 pages. D35 stays.

**Seen in this batch:**
- 18/20 notes passed `wiki-check` first time. Two were fixed by one-line edits: a `**Deadline:**` bullet saying "none stated" (now `**Submission:**`), and a book citation quoted as "p. 641" in an 11-page file (now `book p. 641`, which the checker correctly demanded).
- Practice sheets again got mixed `kind`s until the prompt said "nothing to hand in → `other`". These hints are now in `course-reader.md`.
- Three exports of the same AUD template (`.pdf` plus two Google exports, different bytes) were each read in full: ~140k tokens for one piece of information. Worth a rule for near-duplicates later (ask the user first).
- No instructions aimed at the reader; no student personal data copied (blank name fields; a lecturer's e-mail referred to, not copied).

### 4.3 Third backlog batch (M5 day 2)

Measured 2026-10-22: queue items 1–18 (the 300-page limit was reached before 20 helpers), one `course-reader` helper at a time.

| Files | Units | Time | Helper tokens |
| --- | --- | --- | --- |
| 6 rules/assignment files (Physics and Studio C intros, three booklet copies, Geomatics Exercise 3) | 159 | 9 min 47 s | 466k (38–135k each) |
| 12 lectures (History, Geomatics, UP; 4–29 p.) | 138 | 8 min 20 s | 415k (24–61k each) |
| **Total: 18 files** | **297** | **18 min 7 s** | **881k** |

**What it means:** about 1.5k–3.5k tokens per page; image-heavy booklet pages cost the most (up to 3.4k per page). 300 pages ≈ 18 minutes, as D35 expected.

**Seen in this batch:**
- 18/18 notes valid. One check failed at first only because `wiki-check` ran while the helper was still adding its *Doubts* section; waiting for 20 s without changes (instead of 10 s) avoided it afterwards.
- The three copies of the Studio C booklet cost ~315k tokens; the scrambled Google export gave only "unclear" dates, the plain PDF gave the clean schedule. A near-duplicate rule (read the clearest copy, link the others) is worth asking the user about.
- Real conflicts found and recorded, not resolved by guessing: History exam oral (course rules) vs written (VISION); booklet schedule of 23 Sept vs later AUD instructions.
- Personal data handled as D34 says: example boards with earlier students' names (UP Lecture 4), a student tutor's name and teachers' e-mails were left out.
