# CourseSync — Roadmap

Version 2.0 · 2026-10-20 · Rewritten around [VISION.md](VISION.md).

The project is built in small milestones. Each ends with something that really works and is tested, and lists **what you will learn** — this is a first project, so understanding *why* matters as much as getting it done.

## Status at a glance

| Milestone | What | Status |
| --- | --- | --- |
| M0 | Setup and design documents | ✅ Done (docs rewritten around VISION.md on 2026-10-20) |
| M1 | Ledger (database) and safe file import | ✅ Done (Codex, 2026-10-19) |
| M2 | Collect from all 7 sources | ✅ Done: school 348/348; Drive 29 files + 7 Google exports (`GROUPS` blocked by the user) |
| M2.5 | Clean up collection: official data folder, delete student uploads, fix policies, new-folder hold | ✅ Done (2026-10-20) |
| M3 | Read files and write checked notes | ✅ Done (2026-10-20): 7 real files read and checked |
| M4 | Course wiki, report and library | ✅ Done (2026-10-21): course pages, wiki Git + log, report, library, run-start/run-end; first real run |
| M5 | One week of real manual runs → **MVP done** | ✅ **MVP done** (accepted by the user 2026-12-04): manual part 2026-10-23 (D43), then the scheduled runs of M6 (TESTING F5) |
| M6 | Daily schedule | 🟡 Running: `coursesync-daily-2` started by itself 14 times from 2026-11-19 to 2026-12-03, every run finished; skipped day and late start seen (details below). Attended school run (D49) built and used |
| M7 | Any PoliTo course, any major (classmates first) — plan: [PLAN_ANY_COURSE.md](PLAN_ANY_COURSE.md) | ✅ Done 2026-12-03: course table and hand-in folders from the config, proved with a made-up course; Poppler/LibreOffice found and installed by the guide; `school-setup` builds a new student's config from the portal; docs and READMEs for any student |
| M8 | First real users: classmates from other majors install it from a clean clone | ✅ Closed 2026-12-04 without the test: reporting tools and the dry run done; no testers yet, so the test waits for a volunteer |
| M9 | One-command install (`setup.ps1`) | ✅ Done 2026-12-04: `scripts/setup.ps1` + `setup-check`; tested from clean clones (fresh, again, too-long path, bad tool variable) |
| M10 | A new semester: add the new courses, retire the finished ones | ✅ Done 2026-12-04 on synthetic data: retired courses checked weekly (`run-sources`, D72), `course-retire` and `config-update --accept-proposal` (D73), the report's retire suggestion (D74), a year rehearsal test, guide §6.1. Not yet tried on the real portal at a semester change |
| M11 | No hand-editing: the Drive folder and teachers by command | ✅ 2026-12-04 (`drive-add`, `teacher-add`, `teacher-remove` D76; co-lecturers and tutors from the course guide D77; `course-add`, `source-remove` D78) |
| M12 | Mac support | 🟡 Built 2026-12-04 (`system.py` D79; `setup.sh`, guide §12 D80); waits for a Mac user to test it (like M8) |

## M1 — Ledger and file import ✅

SQLite database with migrations and backups, safe archiving (checksum, size, never overwrite), versions, run lock. 77 automated tests.

**You learn:** what a database is; checksums (SHA-256); why "never overwrite" matters; what a test is.

## M2 — Collection ✅

School collector with the dedicated Chrome profile (Playwright), Drive public-folder collector, manifests, HEAD checks with 7-day re-check, exclusions, save-only policy. 148 automated tests. Real result: ~4 GB archived.

**You learn:** HTTP (GET/HEAD), JSON, how websites remember a login, why we don't trust names or dates.

## M2.5 — Clean up collection ✅

Already done: Codex's code committed (181b410), tests pass under Claude (148), English docs, `CLAUDE.md`, `VISION.md`.

1. ✅ **Make the data folder official** (2026-10-20). Ledger backed up with SQLite's backup method; all 794 stored paths confirmed relative; `data/m2-live/Lcd732…/data/*` moved into `data/`; empty ledger kept as `state.empty-before-promotion.sqlite3`. Verified: integrity `ok`, `query` shows 469 versions, all 469 originals' SHA-256 match (3.81 GiB), 148 tests pass.
2. ✅ **Block `Studio C` and delete its 92 student files** (2026-10-20). Block list in code (`BLOCKED_DRIVE_FOLDERS`); schema v3 adds the `purges` table (database-only backup before upgrading); `purge-student-uploads` built with 13 tests; 92 originals + 92 staging copies deleted and verified; a real Drive check afterwards skipped `Studio C` and completed ([SOURCES.md §3.3](SOURCES.md#33-deleting-student-uploads-downloaded-by-mistake)).
3. ✅ **Fix wrong file policies** (2026-10-20). One shared rule `policy_for(name)` (was copy-pasted in 3 places); TIF, `*~` backups, `.lst`, `.fmp` → save-only; `revise-policies` command; 6 tests; 19 real records revised (now 232 readable, 145 save-only) ([SOURCES.md §6](SOURCES.md#6-file-policies)).
4. ✅ **Safe config changes, new-folder hold and decisions** (2026-10-20). `config-update` accepts settings changes and refuses identity changes (D29). New top-level Drive folders and batches of ≥ 10 new files are held; `drive-folders` lists them and records decisions in the new `folder_decisions` table, schema v4 (D30). 15 new tests; a real Drive check afterwards held nothing and completed ([SOURCES.md §3.2](SOURCES.md#32-new-folders-and-student-uploads)).
5. ✅ **Export the Google-native docs** (2026-10-20). Public export links work without login; one repeatable format per type (Docs/Slides → PDF, Sheets → Excel); a narrow address rule for Google's export servers; a single file can be blocked; 7 exported, `GROUPS` blocked by the user. Also fixed: an old listing from before a folder was blocked no longer rejects later downloads (regression test). 7 new tests ([SOURCES.md §3.4](SOURCES.md#34-google-docs-sheets-and-slides-exports)).
6. ✅ **Clean up temporary copies** (2026-10-20). New `clean-staging` command: deletes a staging copy only if an archived original with the same SHA-256 re-verifies and its attempt is finished. With the user's OK: 393 copies (3.77 GiB) deleted; all 384 originals re-verified. It now runs at the end of every run (DAILY_RUN step 11).
7. ✅ **Remove Codex-only leftovers** (2026-10-20). Removed `scripts/m2_session.py` (old hand-fed browser workflow, replaced by D7) and `scripts/validate_m1.py` (`validate_m2.py` runs all tests). Kept, because they are used or useful: `data/exchange/` (the program's request/receipt audit trail), the CLI `session` command (generic way to submit operations such as `resume_task`), `probe_school_chrome.py` (for M6), `smoke_m1.py` (real-file smoke test).

**You learn:** backups, database migrations, why you test before and after a change, safe deletion.

## M3 — Read and write notes ✅

1. ✅ `reading-queue` (2026-10-20) — readable contents without a complete, valid note, in priority order (D33), with page counts (`pdfinfo`) and the next 40-page part. Read-only. Real data: 217 contents, 185 waiting (≈ 3,670 pages), 32 need `prepare`. Announcements wait for M4 (D34).
2. ✅ `prepare` (2026-10-20) — Word/PowerPoint → PDF (LibreOffice, headless, own profile) plus speaker notes/comments; Excel → one line per row with cell addresses (standard library, macros never run); ZIP → readable members only, nested ZIPs too. Built in a work folder, finished by `manifest.json`; `--redo` rebuilds one content. Real data: 32 prepared in 15 s, no problems (4 Word/PowerPoint, 4 Excel, 28 ZIPs → 1 distinct legend PDF; 20 ZIPs hold only GIS data).
3. ✅ The **reader helper** (2026-10-20): the `course-reader` sub-agent ([.claude/agents/course-reader.md](../.claude/agents/course-reader.md)) can only read files and write its note; rules and the checker's list in [WIKI.md §2](WIKI.md#2-the-file-note); files > 40 pages in parts (`partial` → `complete`).
4. ✅ `wiki-check` (2026-10-20) for notes: header fields, known SHA-256, real page count, page coverage 1…N, page references, deadline quotes, real dates, `partial` vs `complete`, one note per content ([WIKI.md §2.3](WIKI.md#23-what-wiki-check-enforces)); rebuilds `INDEX.md` and `<course>/index.md` only when they change; exit code 1 if a note fails.
5. ✅ **Known-answer tests** (2026-10-20): 6 real files (History exercise brief, UP practicalities slides with dates, Geomatics rules with a blank page, a scanned Wittkower chapter, a Statistics Excel workbook, a handwritten Physics image). 45 facts written down by Claude *before* any helper ran (`validation/known-answers/`, not in Git); `scripts/check_known_answers.py` compares. Result: **45/45 found, all 6 notes pass `wiki-check`**, no invented deadline, made-up phone numbers left out. `wiki-check` caught one real ambiguity (a book's printed page "p. 41" vs PDF pages) → new rule `book p. N` ([WIKI.md §2.2](WIKI.md#22-rules-for-notes)).
6. ✅ **Measured** (2026-10-20) — see [TESTING.md §4](TESTING.md#4-reading-speed-m3-measurement); a 46-page lecture read in two parts (1–40, 41–46) went `partial` → `complete` as designed (D23 confirmed). Backlog batch size set (Q4 → D35): after new material, up to **300 pages or 20 helpers per run**.

**First batch in the wiki:** 7 notes, all valid (6 known-answer files + the 46-page UP Lecture 2). 187 contents (~3,600 pages) wait in the queue.

**Still open after M3:** the `course-reader` sub-agent definition only loads in a *new* session — in this session the helpers were general helpers told to follow it with only Read/Write/Edit (one helper once used a search tool on WIKI.md, harmless). The first run in a new session should use `course-reader` itself, whose tool limit is enforced; check it there. A deadline written only inside an image (TESTING D2) and an instruction aimed at the reader (D8) did not occur in these files.

**You learn:** file formats, checking an AI's output instead of trusting it, designing a data format, sub-agents and context limits.

## M4 — Wiki, report and library ✅

1. ✅ **Course pages** (2026-10-21) — `pages.py`: `wiki-check` now checks `assignments.md`, `news.md`, `exam.md` and `topics.md` (source link on every fact, links and anchors, `p. N` within the cited note, assignment IDs, `Due`/`Was` lines, news entries against the stored announcement versions) and **generates the assignments table** with a computed status: open / passed / unclear / conflict, plus "changed" (D37). `news-queue` lists announcements without an entry (anchor `a<number>-<sha8>`, D40). Real data: 28 pages written by Claude from the 27 notes and the 24 announcements (16 assignments), all valid on the first check, no lint warnings ([WIKI.md §3](WIKI.md#3-course-pages)).
2. ✅ **Wiki history and log** (2026-10-21) — `runs.py`: `data/wiki/` has its own local Git repository (explicit `--git-dir`, refuses if a remote appears; never pushed); `wiki-commit`; `run-end` appends one entry to `log.md` and commits. Indexes now link each course's pages.
3. ✅ **Report** (2026-10-21) — `report.py`: `report-status` (JSON facts: per-source check state and an earned "no updates", new/changed/removed files with library and note links, announcements, held Drive items, wiki state, backlog, next 14 days incl. days without a year, flagged); `report-publish` checks the report's links and copies it byte for byte to `LATEST.md` ([WIKI.md §5](WIKI.md#5-the-daily-report)).
4. ✅ **Library** (2026-10-21) — `library.py`: `library-build` makes read-only NTFS hard links by course and online folder, `_old_and_removed` for old versions and removed files, stable short names for over-long paths, never deletes a file it did not make; `purge-student-uploads` now removes library links and the read-only flag first (D39). Real data: 384 links, **172 KB** extra on disk; a second build changes nothing ([ARCHITECTURE.md §3.3](ARCHITECTURE.md#33-the-library)).
5. ✅ **Lint** — mechanical checks are in `wiki-check` (errors: broken links, bad pages; warnings: pages not written, lecture notes missing from `topics.md`, partial notes, stray files); Claude's weekly contradiction check is a step in [DAILY_RUN.md §2.1](DAILY_RUN.md#21-the-commands-in-order).
6. ✅ **`run-start` / `run-end`** and the full procedure ([DAILY_RUN.md §2.1](DAILY_RUN.md#21-the-commands-in-order)); one run at a time through `data/runs/active.json` (D38).

**First real run** (2026-10-21 01:36–01:41, `RUN384e952e…`): all 6 school pages and the Drive folder checked, lists complete, nothing new or changed, nothing held; no new material to read (the backlog batch was skipped on purpose — this session built M4); 36 Drive files re-downloaded (Drive files without a checksum are re-downloaded every run), all unchanged, their staging copies cleaned; library rebuilt; first report published as `data/reports/LATEST.md`; `log.md` entry and wiki commit written. 266 tests pass.

**Still open after M4 (for M5):**
- School sources almost never *earn* "no updates": between 7-day byte re-checks their verification is `partial` by design (only HEAD values are compared). The report says "list complete; bytes re-checked on a 7-day rotation" instead. Decide in M5 whether HEAD + rotation should count as enough.
- The first report could not compare with an earlier run, so it shows the starting point, not changes. From the second run on, *By course* lists only what is new.
- Check with the user that year-less dates in *Coming up* ("Mon 10-26 (year not stated)") read well.

**You learn:** turning data into a useful view, generated vs hand-written files, idempotency (running twice gives the same result), hard links.

## M5 — One week of real use → MVP ✅ (manual part, D43)

**MVP done — accepted by the user on 2026-12-04**, after the check of the scheduled runs in M6 step 3: every run from 2026-11-15 to 2026-12-03 compared with the run before, and the reports named every source they could not check. The weak spot then was the school sign-in (school pages not checked on several days around 20–30 Nov until the user signed in) and paused downloads that no report listed, fixed by D69.

**Status 2026-10-23:** the manual runs (days 1–3, plus a catch-up) and the stopped-halfway test are done; 8 real bugs were found and fixed along the way. Still to see during the M6 week: a skipped day, a new top-level Drive folder (a new *sub*folder, `EXERCISE_3_AUD`, was collected correctly on 2026-10-22), the visible sign-in retry (D44) on the real portal, and the Geomatics exam type (user will confirm). The MVP is done when that week's reports are correct (TESTING F5).

**Day 1 — 2026-10-21 08:45–09:17 (`RUN92f82ce8…`), completed.** The first run with an earlier run to compare with. All 7 sources checked, nothing new online; backlog batch of 20 files / 118 pages read (47 / 194 now); new facts from old files: the Statistics exam format (first found), AUD-4 (Exercise 2 site model) and PSM-3 (two graded Statistics group assignments). Report `data/reports/2026-10-21_0916.md` is `LATEST.md` (local only). Details: [TESTING.md §3](TESTING.md#3-real-world-validation-log), [§4.2](TESTING.md#42-second-backlog-batch-m5-day-1).

Learned on day 1:
- *By course* with `since` set works: no online change was claimed; backlog facts were shown under a clear "read for the first time" line.
- "No updates" was earned by AUD (announcements only) and the Drive (every file re-downloaded every run — the M4 notes called this a "7-day rotation"; that applies only to school files). The 5 school pages with files stay `partial` → **open question for the user** (below).
- Two notes needed a one-line fix after `wiki-check`; the rules behind them are now in `course-reader.md`.
- Three exports of one AUD template were read three times (~140k tokens). A near-duplicate rule could save this — later, with the user's OK. → ✅ built 2026-12-04: `copy-check` (D82).
- Tool tips: in this environment a Bash `cd` moves the session's working folder (use absolute paths); PowerShell output piped into Python can start with a BOM.

**Decided (user, 2026-10-21) — D42:** school files with unchanged HEAD values (size, Last-Modified, ETag) count as checked, with full byte checks every 7 days, so school pages can earn "no updates". At the same time, new announcements and removed files now block "no updates" (they did not before). On day 1's real data the new rule earns "no updates" for all 7 sources (5 by HEAD, 2 by bytes).

**Day 2 — 2026-10-22 01:21–01:56 (`RUN368da29e…`), partial.** The PoliTo portal refused connections all night (other sites worked), so the 6 school pages were "not checked"; the Drive was checked (no updates). The run continued as DAILY_RUN §4 says and the report said so — an unplanned real test of "a source could not be checked". Backlog: 18 files / 297 pages (64 / 194 read). The reading found dates you did not have: AUD Exercise 3 due 2026-10-28, Studio C mid-term 2026-11-11 and pre-final 2026-12-16, Physics voluntary mid-terms (first 2026-11-12), the History sketchbook; and a conflict: **History's exam is oral** in the course rules, written in VISION (asked the user).

Learned on day 2:
- Night runs can hit portal maintenance → choose a daytime run time in M6 (Q1).
- `report-status` calls a failed attempt `checked_in_this_run: true`; "no updates" is still refused, but the field name misleads — small fix to consider.
- `wiki-check` right after a helper can see a half-written note; wait until the note has not changed for 20 s.
- Near-duplicates again (three booklet copies, ~315k tokens).

**Day 2b — catch-up run 2026-10-22 16:52–17:12 (`RUN1e7e9f5b…`), completed.** After the portal came back, the user chose a short catch-up run (no backlog). It found and fixed two real bugs, each with a test: (1) the night outage had **paused** all school pages (classed "capability") — an unreachable portal is now temporary, and `school-check --resume-reviewed` resumes a reviewed pause; (2) the first **new Drive files** since M2 (AUD Lecture 2, in a new `EXERCISE_3_AUD` folder) were wrongly marked "removed online" by old checks re-reconciled after a download — fixed. The new lecture confirms AUD Exercise 3 for 2026-10-28. D42 worked on real data: 5 school pages earned "no updates" by unchanged HEAD values.

**Plan shortened (user, 2026-10-22) — D43:** a few manual runs plus the four unusual tests, then M6; the scheduled runs finish the week of real use (VISION 33).

1. ✅ Manual "run CourseSync": day 1 ✅; day 2 (2026-10-22) 🟡 partial (portal down) + catch-up ✅; day 3 (2026-10-23) ✅ with the "stopped halfway" test.

**Day 3 — 2026-10-23 00:58–01:38, completed after a take-over.** Stop test passed (see TESTING F4). Two run bugs found and fixed: yesterday's new items were reported again (`since` now = previous run's end) and a take-over did not count the abandoned run's checks (`window_from`). The "login expired" was really the hidden browser failing to finish a sign-in that the visible window finishes by itself → fix proposed to the user. Geomatics exam: course rules say written test + report, VISION says oral → asked the user.
2. Check each report against the real sites; fix what breaks.
3. Test unusual conditions once each:
   - **A day skipped** — done in the M6 week: one day without a scheduled run (computer off or task paused); the next run must compare with the last run and catch up.
   - ✅ **A run stopped halfway** — stopped during reading on 2026-10-23; the next run continued from what really finished.
   - **Login expired** — cannot be caused safely by Claude (rule 5: no touching the login profile). Already seen once for real on 2026-10-20 (collection side, before the report existed); automated tests cover the pause (`test_school.py`) and, in general, that a source not checked in the run never earns "no updates" (`test_report.py`). If it happens during the week, check the report; the user may also choose to test it on purpose.
   - **New Drive folder** — only the teachers can create one. Holding is covered by automated tests (`test_folders.py`); if one appears during the week, check that it is held and you are asked.
4. Then M6. The scheduled runs count as the rest of the week: Claude checks each scheduled report; when the week has passed with correct reports, the MVP is done ([TESTING.md](TESTING.md) F5).

**You learn:** debugging real-world failures, logs.

## M6 — Daily schedule 🟡

1. ✅ Run time: **09:00 every day** (Q1, D45 — user, 2026-10-23; daytime because the portal failed at night twice).
2. ✅ A saved prompt for a Claude scheduled task: "run CourseSync" — task `coursesync-daily`, Auto mode, re-created in the new project folder on 2026-10-23 (D46). Set up again as `coursesync-daily-2` in the user's current Claude account on 2026-11-18, because scheduled tasks belong to one account (no run on 2026-11-17).
3. Test: unattended run, locked screen, app restarted.
   - ✅ **Unattended run** — started with "Run now" on 2026-10-23, no approval asked; closed `partial` (one Drive folder unreachable), reported honestly ([TESTING.md](TESTING.md) §3). ✅ **Start by itself** — the app's run list (checked 2026-12-04) shows 14 runs of `coursesync-daily-2` from 2026-11-19 to 2026-12-03, most started at 09:06–09:07 local time, all finished.
   - **Locked screen** — dropped by the user for now ("later if needed").
   - ✅ **App restarted / a day skipped** — seen in the same list: no run on 2026-11-21, then one at 21:38 on 2026-11-22; late starts at 13:37 on 2026-11-25 and 13:07 on 2026-11-30 (the computer or app was not on at 09:00, and the missed run started when it came back). ✅ Checked 2026-12-04: all 21 runs from 2026-11-15 to 2026-12-03 compare with the end of the run before (no gap, no overlap), the late ones included; the 22, 25 and 30 Nov reports name every source that was not checked and claim "no updates" only for sources checked that day.
4. ⬜ **Attended school run (D49, approved by the user 2026-10-25)** — a fallback when the unattended school check cannot get in (since 2026-10-24: PoliTo's expired certificate on `login.didattica.polito.it`). Goal: the user signs in once in a visible window, and the program checks all six school sources in that same window.
   1. ✅ (2026-10-25, 7 tests; 284 pass) Code: a `school-attended` command. One visible browser for the sign-in and all six sources. The sign-on address is used only here. Paused sources are resumed with the user's proof. Tests for the following:
      - the sign-in timeout;
      - a sign-in page in the middle of the run;
      - resuming only the run's own sources;
      - one browser window for every source.
   2. ✅ (2026-10-25; the "School needs you" line is in WIKI §5.2) Docs: DAILY_RUN gets a "run CourseSync, I'm here" variant of step 2, a new "School needs you" row in §4 and the command in §2.1; the scheduled prompt gets the report line.
   3. ✅ (2026-10-25, "run CourseSync, I'm here") The user signed in. All six school pages were checked in one window, all six resumed, no warnings; the report listed the new Geomatics announcement ([TESTING.md](TESTING.md) §3). No file was due, so no download went through this route yet. Real test, while the certificate is still expired: the user runs it and signs in. Expected: the six sources are checked, the downloads are verified and paused sources are resumed. The next report lists what was found.
   - Still to confirm on the first day a school file is due: whether file downloads on `didattica.polito.it` also open without the expired server. The incognito test only showed the course pages.

## M8 — First real users ✅ (closed without the test)

**Closed by the user on 2026-12-04:** there are no testers for now, so steps 3–5 are skipped. Steps 1–2 stay useful, because anyone who tries CourseSync can already report safely (`support-info`, the issue template, [TESTERS.md](TESTERS.md)), and the guide explains every setup `reason_code`. When a volunteer appears, steps 3–5 can run as written. Until then, no other student has run CourseSync. Still untested: a first sign-in on a new computer, `winget` installs, a non-ASCII Windows user name, another major's portal pages.

**Approved by the user 2026-12-04.** Decided at the same time:
- **Two testers:** one from another architecture studio, one from engineering. The user finds them; Claude never contacts anyone.
- **The tester chooses how to report:** a public GitHub issue, or a private message to the user, who passes it on. Both use the same template, with only reason codes and the `support-info` output.
- **A tester without a paid Claude plan still tests, collection only:** install, `school-setup`, sign-in and `school-check` with downloads, but no reading and no report. For them, "done" means a complete `school-check`.

**Goal.** One or two classmates from other majors (another studio, an engineering course) install CourseSync **on their own computers from a clean clone**, with nothing but [GETTING_STARTED.md](GETTING_STARTED.md), and reach their first report. We learn what breaks **without ever seeing their course material or personal data**: they send only reason codes and a summary the program makes for them.

Why now: M7 made CourseSync work for any course on paper and with a made-up course, but only the author has run it, on the computer it was built on.

1. ✅ **A safe way to report problems** (code + docs, before anyone tests). Done 2026-12-04 (D70): `support-info` (`support.py`, `tests/test_support.py`), `.github/ISSUE_TEMPLATE/test-report.md`, [TESTERS.md](TESTERS.md) (including the collection-only path with `school-attended`), and the guide's §10 in both languages. On the author's install it printed 14 numbered sources and nothing personal. The plan was:
   - A new `support-info` command prints a short summary a tester can paste anywhere: CourseSync version, Windows and Python versions, whether Poppler/LibreOffice/Chrome are found, how many courses and sources of each kind, and for each source (numbered, e.g. `school 3`, never named) its last check and `reason_code`, plus the last run's reason codes. It prints **no** course names or codes, teachers, file names, paths, e-mail or user name. Tests check exactly that.
   - A GitHub issue template "Test report": which guide step, the command, the `reason_code`, the `support-info` output, what was confusing, with a warning never to paste course material, e-mails or screenshots of course pages.
   - `docs/TESTERS.md`: what we ask of a tester (time needed, what to report), what we never ask, and how to remove everything afterwards (the folder and the school profile).
2. ✅ **A dry run of the guide from a clean clone** — 2026-12-04, guide steps 1–2 in `D:\CS-dry` (cloned from GitHub at `53f1a60`): venv, install, `check-tools` and `support-info` work on a fresh clone. Found and fixed in the guide: a command's `reason_code` was the only thing a user saw, with no explanation, so §11 now lists the setup codes with what to do (e.g. `reparse_path` for a folder inside OneDrive). It also says pip's red "new release" notice is harmless. On paper: the course-page checks match codes, numbers and years, not words, so an Italian portal should work (only the empty-news text is matched, in both languages); a missing Chrome gives `school_chrome_launch_failed`. Not testable on this computer: the winget installs (the tools are in the author's own folder) and another Windows user name. ✅ Guide steps 3–4 in the clone (user signed in, 2026-12-04): `school-setup` wrote both config files (ignored by Git), with the same six pages as M7 and nothing left out; `school-login` verified; `school-check --download-limit 0` listed the page completely with no gaps, and `support-info` showed it correctly. Nothing new broke. The clone shares the school profile with the author's install, so this did not test a first sign-in in a brand-new profile; the testers will. The plan: on the author's computer (a new short folder, steps 1–4 exactly as written), plus a check on paper of the risks a new computer brings. Fix what breaks before the testers start. Risks to check:
   - a Windows user name with accents or spaces in `%LOCALAPPDATA%`;
   - a Desktop or Documents folder synced by OneDrive;
   - Chrome installed in an unusual place, or only Edge;
   - antivirus software blocking the automated browser;
   - an Italian-language portal;
   - courses with no teacher, no files, no Drive or no modules, and courses from other years (first year vs third);
   - an exam type that stays "unknown".
3. **The test** (the user finds the testers). Ideally tester A from another architecture studio, with a Drive folder whose hand-in folders have different names, and tester B from engineering, with plain courses and no Drive. They follow the guide alone: install, `school-setup`, `school-login`, the first "run CourseSync". They report every stop through the issue template.
4. **Sort and fix**, in this order:
   1. **Safety and privacy**: another student's upload collected, or personal data in any output. Testers pause and it is fixed the same day.
   2. **Blockers**: install or first run cannot finish.
   3. **Wrong results**: missed files, a wrong "no updates", a wrong course or section.
   4. **Confusing guide text.**
   5. **Wishes** → a list for M9.

   Each fix is one tested commit. After the user says to push, testers update with `git pull`.
5. **A week of use.** Testers keep running it (by hand or scheduled) for about a week and send `support-info` once at the end, so we see whether their runs stay healthy, still without seeing their data.

**Done when:** each tester got from a clean clone to a published report, or every stop they hit gave a `reason_code` and is fixed. No safety issue is open. What we learned is in [TESTING.md](TESTING.md) without any tester's data, and the guide is updated.

**Not in M8:** a one-click installer, Mac, inviting students beyond these classmates (that needs PoliTo IT's OK first, [PLAN_ANY_COURSE.md §7](PLAN_ANY_COURSE.md#7-after-m7-not-planned-in-detail)).

## M9 — One-command install ✅

**Approved by the user 2026-12-04 · done the same day (D71).** As built:
- `setup-check` (`setup_check.py`, 6 tests) and `scripts/setup.ps1`.
- Clean-clone runs: fresh, 70 s to "CourseSync is set up."; again, nothing changed; in a 74-character path, stopped with `folder_path_too_long`; with `COURSESYNC_SOFFICE` pointing nowhere, stopped with `tool_missing`. That last run found a bug, fixed before the commit: such a problem would have slipped past step 4.
- The guide's step 2 is the one command in both languages, with the separate commands as the fallback. §11 explains all of the script's codes, and a test enforces it.
- **Review** (fresh Claude subagent; Codex paused) found no blocker. Fixed:
  - an empty answer with redirected input no longer counts as "yes" to a winget install;
  - a broken `.venv` stops with `venv_failed`, not a misleading internet message;
  - winget's all-users folders are searched;
  - the newest Python 3.12+ is picked, not `py`'s default;
  - `PYTHONUTF8` is set, zero tests run never counts as success, and the caller's folder is left unchanged.
  The OneDrive link check could never fire, so a folder-name check (`synced_folder`) for OneDrive, Dropbox and Google Drive replaces it. Retested: a normal rerun, and a broken `.venv`.
- **Not tested on a real clean computer:** the winget prompt path, no `py`, an old Windows without winget, PowerShell 7.

**Goal.** Guide step 2 (create the environment, install the package, install Poppler and LibreOffice, check the tools, run the tests) is several commands, and each one can go wrong in its own way. M9 makes it **one command** that a non-programmer can run again safely:

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\setup.ps1
```

Why now: without testers, the best way to make installation safer is to give it fewer steps, so there are fewer ways to go wrong. It is also the first item after M7 in [PLAN_ANY_COURSE.md §7](PLAN_ANY_COURSE.md#7-after-m7-not-planned-in-detail).

1. **The checks, in Python** (testable). A new `setup-check` command looks at what `support-info` already sees: the folder (length, OneDrive or other synced or linked folder, non-ASCII path), Python ≥ 3.12, Chrome, Poppler and LibreOffice. It prints what is fine and, for each problem, a `reason_code` and the exact command or step that fixes it. It is read-only. Unit tests cover each problem.
2. **`scripts/setup.ps1`, kept thin.** It does the following, in order:
   - finds Python ≥ 3.12 through `py`, or stops with what to install;
   - creates `.venv` if it is missing;
   - runs `pip install -r requirements.txt`;
   - runs `setup-check`;
   - installs Poppler or LibreOffice with `winget` only if `setup-check` says one is missing, and only after asking (Y/N);
   - runs `check-tools` and the tests, then prints one line: done, and the next step (`school-setup`).

   It is safe to run again and skips what is already done. After `git pull` the same command updates the package and re-runs the checks. It never installs Python, Git or Chrome, and never touches `config` or `data`.
3. **Tested from clean clones.** It runs three times:
   - once fresh;
   - once again in the same clone (nothing changes);
   - once in a folder that breaks a rule (a path that is too long), which must stop with the right `reason_code`.

   The parts that can't be tested here, such as a computer without the tools, are written down as such.
4. **Docs.** Guide step 2 in both languages becomes the one command, with the separate commands kept as the fallback. The README quick start and §11's table get the new codes, plus a decision record.

**Done when:** from a clean clone, one command reaches `check-tools` ok and passing tests; running it again changes nothing; every way it stops has a `reason_code` that the guide's §11 explains.

**Not in M9:** installing Python, Git or Chrome for the user (they come first, and Git is needed to get the code at all), a Mac version, a packaged `.exe`.

## M10 — A new semester ✅

**Approved by the user 2026-12-04:** R1 weekly checks, R2 the report suggests.

**Goal.** When a semester ends and the next one starts (February 2027; then a new academic year in September), any student can do two things through the program, without editing JSON:
- **add the new courses:** `school-setup` finds them, and one command accepts its proposal;
- **retire the finished ones:** a retired course is no longer checked every day. Its wiki, library, files and history all stay, and it can be made active again at any time.

Why: today a source can never be removed, and every run checks every course page in the config. After a few semesters a student would have 15–30 old pages checked daily, inside a run budget of about 25 minutes (D60), with their lines in every report. Accepting a `school-setup` proposal is also a manual job for Claude today. The author meets this in February too.

1. **Retiring a course page** (code + tests). ✅ 2026-12-04 (D72, `retired.py`, `tests/test_retired.py`).
   - A source setting `retired` (the date) is a settings change, so `config-update` accepts it.
   - A retired school page is checked **once a week** instead of every day, so exam dates and resit news still arrive (decision R1). Its teachers' mail stays active.
   - A new read-only command, `run-sources`, lists the sources due today, so a run never has to work this out from the config. `school-attended` and the run procedure use it.
   - In the report, a retired source has its own short line. It never makes a run partial, and it earns "no updates" only on the days it is checked.
2. **Two commands for the user's two wishes.** ✅ 2026-12-04 (D73, `semester.py`, `tests/test_semester.py`).
   - `course-retire --course <id>` (and `--undo`) writes the new config through `config-update`, keeping the old file next to it.
   - `config-update --accept-proposal` takes `school-setup`'s proposed course list and teacher list. It shows what is added, makes them the config, and keeps the old files. Nothing is ever removed.
3. **The semester is known.** ✅ 2026-12-04 (D74; the value's format is not documented, so only clear `1`/`2` values give a suggestion). `school-setup` keeps each course's teaching period from the portal's course list (`teachingPeriod`), if the portal gives it. When a course's period and its exam session are over, the report suggests retiring it, but never retires it by itself (decision R2).
4. **A rehearsal on synthetic data.** ✅ 2026-12-04 (`tests/test_new_semester.py`: the proposal is written as school-setup writes it, which `test_school_setup` checks on its own; guide §6.1 in both languages; DAILY_RUN §6). One test runs a whole year: first-semester courses, then the second semester added from a proposal, then the first retired, a week of runs and the report. The guide gets a short section "A new semester" (both languages), plus DAILY_RUN and a decision record.

**Decisions needed:**
- **R1:** should a retired page be checked once a week, or never? Recommendation: weekly, because resit dates are posted on the course page.
- **R2:** should the report suggest retiring, or should it wait until the user asks? Recommendation: suggest.

**Done when:** on synthetic data, a student can add a semester and retire one with the two commands. Retired pages are checked weekly and reported correctly, nothing is ever deleted, and the author's current config works unchanged.

**Not in M10:** moving old courses' wiki pages anywhere (they stay where they are), and archiving or compressing old files.

## M11 — No hand-editing ✅

**Approved by the user 2026-12-04**, with `teacher-remove` (the old list kept).

**Goal.** A student never edits a JSON file, not even through Claude: the two setup steps still done by hand (the studio's Drive folder, the teacher list) become commands that check what they write, show the change first, and keep the old file.

Why: a hand edit can drop a hand-in folder (other students' uploads would be collected) or misspell a teacher (their mail would be missed), and nothing checks it until a run fails.

1. ✅ 2026-12-04 (D76) **`drive-add --link <url> --course <id> --hand-in <folder> …`** (dry run, then `--apply`). Reads the folder ID from the link, adds a Drive source with the hand-in folders blocked, through `change_config` (the old config kept). Refuses without hand-in folders unless `--no-hand-in` says there are none, and a second Drive folder for the same course.
2. ✅ 2026-12-04 (D76; it also adds a course's missing mail source) **`teacher-add` / `teacher-remove --first --last --course`** (dry run, then `--apply`). Change `config/mail.local.json` the same safe way: names checked like `mail-check` checks them, the course must exist, the old list kept. Removing a teacher only stops future mail from being kept; saved mail stays.
3. ✅ 2026-12-04 (D77; all sections, as the author's own list) **Co-lecturers and tutors from the public course guide.** `school-setup` also reads each course's public guide page (`gap.pkg_guide.viewGap`) and proposes its co-lecturers and tutors in the teacher-list proposal. Starts with one read-only look at that public page with the user.
4. ✅ 2026-12-04 (D78) **Tests, both guides, review.** The guide's "By hand" steps become the commands: `course-add` (a missed course, or every course when `school-setup` can't read the portal) and `source-remove` (before the first run only); a test sets a student up from an empty config folder with commands only. The author's config works unchanged (`run-sources`: 6 school, 1 Drive, 7 mail; `source-remove` refused).

**Done when:** on synthetic data a student can add a Drive folder and change the teacher list with commands only; every change is checked, shown first, and keeps the old file; the author's config works unchanged.

## M12 — Mac support 🟡

**Approved by the user 2026-12-04** ("Yes, build M12"). The last big barrier for "any PoliTo student" ([PLAN_ANY_COURSE.md §7](PLAN_ANY_COURSE.md)). Read-only inventory of what is Windows-only today:

| Piece | Today | On a Mac |
| --- | --- | --- |
| Run lock (`guard.Mutex`) | Windows mutex | `fcntl` lock file: already there as a fallback, never tested |
| Crash check (`guard.process_birth`) | Windows process start time | **Broken**: reads Linux's `/proc`; needs `ps -o lstart= -p <pid>` |
| School and LibreOffice profiles | `%LOCALAPPDATA%\CourseSync\…` | `~/Library/Application Support/CourseSync/…` |
| Poppler and LibreOffice (`tools.py`) | winget, Program Files | Homebrew (`/opt/homebrew/bin`), `/Applications/LibreOffice.app` |
| Install (`setup.ps1`, `setup-check`) | PowerShell + winget; `setup-check` refuses other systems | `setup.sh` with Homebrew |
| My-work shortcuts (D53, made by Claude) | `.lnk` files | symbolic links |
| The guide | PowerShell commands, `\` paths | Terminal (zsh) commands |

Already fine on a Mac: hard links (library), the no-replace file write, Chrome through Playwright, the Claude desktop app's scheduled task.

1. ✅ 2026-12-04 (D79) **A platform layer** (`system.py`, since Python already has a `platform`): the profile folder, the crash check and the tool search per system; Windows behaviour unchanged, proved by the existing tests. Testable here.
2. ✅ 2026-12-04 (D80) **`setup.sh` and `setup-check` on macOS** (and `setup-obsidian-vault.sh`). Written here; **untested until a Mac user tries it** (like M8's testers).
3. ✅ 2026-12-04 (D80) **Both guides with Mac steps**: one section, §12 *On a Mac (not yet tested)*, with what differs at each step, and the §11 rows.

**Done when:** all tests pass on Windows unchanged, and one Mac user installs from a clean clone and runs `school-check` and `drive-check`. Until then the Mac support is marked "not yet tested".

## Extras after the MVP

- ✅ Obsidian vault `data/vault/` for reading the library, reports and wiki in one place (D50, 2026-10-27).
- ✅ My work folder `data/my-work/` for my own and my group's assignment work (D51, 2026-10-28). Course files linked from each `STATUS.md`, files copied into `drafts/` when the user starts editing them (D53). Maybe later: assignment status in the report (Vision F), a `_done/` folder per course.
- ✅ **E-mail source `mail-check`** (D56, user 2026-11-05; plan in [SOURCES.md §8](SOURCES.md#8-e-mail-d56)). ✅ Read-only access test (2026-11-05): the dedicated profile reaches the inbox with no password. Next:
  1. ✅ (2026-11-05) Teacher list `config/mail.local.json`: the 6 course-page teachers plus Studio C co-teachers and assistants and a Geomatics contact (user: "include all"); shape in `config/mail.example.json`.
  2. ✅ (2026-11-05) Read-flag test: one unread teacher mail fetched as raw source (`_action=viewsource`, 200, 5.8 MB) was still unread afterwards.
  3. ✅ (2026-11-05) Code `mail-check` (design A, user: full integration): 7 mail sources added with `config-update`; 13 tests, 299 pass.
  4. ✅ (2026-11-05) First real run: 1 teacher mail (Studio C) with its attachment; news entry written; step 3 of [DAILY_RUN.md](DAILY_RUN.md) runs `mail-check`. EPUB made readable the same day (D58).

- ✅ **Near-copies are not read twice: `copy-check`** (D82, 2026-12-04; every page the same text and picture, else read as usual). Its first real run (same day) found three copies of AUD files whose full notes belong to the files' older versions; `reading-queue` did not load older versions and called those copies invalid. Fixed the same day (it loads them now; regression test).
- ✅ **Set up by pasting one line into Claude Code** (D84, 2026-12-04): `docs/SETUP_WITH_CLAUDE.md`, dry-run by a fresh Claude; not yet tried by a real student.
- ✅ **Whole-project review** (D85, 2026-12-04): fresh Claude helpers (Codex paused) checked reading, the wiki, config changes, install and docs; copy notes need copy-check's record, accepted proposals keep what the user removed, the same page can't be added twice, shared teachers' mail is filed where it is collected, plus install and guide fixes.
- ✅ **Italian guide** (2026-12-06): `README.it.md` and `docs/GETTING_STARTED.it.md`, next to the English and Chinese ones; checked by a fresh Claude helper, not yet by a native Italian speaker. A test keeps every `reason_code` explained in all three guides. The report and wiki stay in English.
- ✅ **Edge-case and safety review** (D86, 2026-12-05): fresh Claude helpers (Codex paused) looked for boundary conditions in collection, reading, safety and setup; about 40 fixes, most with a regression test (500+ tests pass). The `course-reader` write guard (`scripts/reader_guard.py`) runs as a hook from `.claude/settings.json`.
- ✅ **Files without a name ending are read** (D83, 2026-12-04): an e-mail attachment named without `.pdf`/`.jpg` is recognised by its first bytes (PDF, JPEG, PNG) and read through a named copy.
- ✅ **Stop collecting e-mail after the first run: `mail-stop`** (D81, 2026-12-04; `--undo` resumes; the saved mail stays).
- ✅ **Paused downloads are retried and reported** (D69, 2026-12-04). Found while checking why a run re-downloaded 64 unchanged files (that part is D6, as designed): 8 files had been paused for weeks, two Geomatics photo sets never downloaded, and no report said so.

## Later (only if needed)

- Drive API key for exact checksums and maybe the uploader (Q5).
- Running 2–3 reader helpers at once.
- Removing database tables the new design doesn't use (with the user's OK).
- A search tool for the wiki if it grows far beyond its current size.

## How we work on each step

1. Agree on the goal of the step (one or two sentences).
2. Write or change the code in small pieces.
3. Run the tests; add tests for new behaviour.
4. Try it on real data where it makes sense.
5. Commit to Git with a clear message.
6. Update the docs if anything changed.

I (Claude) explain each step as we go. Ask "why?" any time — that is the point.
