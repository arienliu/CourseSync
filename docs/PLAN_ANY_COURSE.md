# Plan — M7: any PoliTo course, any major

Draft 1 · 2026-12-03 · Written by Claude · **Status: approved 2026-12-03 — P1 A, P2 look at both, P3 Claude fills exam types (user)**

## 1. Goal

Today CourseSync works for the author's six courses and, with the classmate config pack, for students on the same courses. M7 makes it work for **any PoliTo student's courses, on Windows**, with no code changes and no JSON editing:

1. **Courses come from the config, not the code.** A new course needs only an entry in `config/sources.local.json`.
2. **A `school-setup` command writes that config.** The student signs in once, and it finds their courses and course-page numbers on the portal.
3. **Hand-in folders are a setting.** The "never open" Drive folders become part of each Drive source's config instead of the author's two folder names.

**For the author nothing visible changes:** the same seven wiki folders, the same `GEO-1`-style IDs, the same reports. The existing config keeps working.

**Not in M7** (later stages): a one-click installer, Mac support, platforms other than the portal, Drive and PoliTo mail, and inviting all of PoliTo (§7).

## 2. Decisions needed before starting

| # | Question | Options | Recommendation |
| --- | --- | --- | --- |
| P1 | **Where does development happen from now on?** The program code is identical in both places today (only line endings differ), but the docs differ, and every future change would have to be made twice. | **A.** The public repository becomes the only code. Your `CourseSync` folder becomes a normal install of it, with your `data/` and `config/*.local.json` unchanged; the old private history stays as an archive. **B.** Keep developing here and copy to the public copy by hand. | **A.** One place, no double work, and no risk of copying private details by accident. Personal rules (who you are, `my-work` details) move to files that stay out of Git. This is done as its own step (§4 step 0), with a backup first. |
| P2 | **How does `school-setup` find your courses?** | **A.** Read the portal pages in the dedicated school browser, as `school-check` already does. **B.** Use the interface of PoliTo's official student app, if it is open and allowed to use. | Look at both first (§4 step 4). B could be more robust; I believe the official app is open source, but this is **not verified**. |
| P3 | **Who sets each course's exam type** ("Written", "Oral", "Project-based"…)? | `school-setup` leaves it as "unknown", and Claude fills it from the course guide on the first run, then tells the user. Or the user types it. | Claude fills it and the report says so, so the user can correct it. |

**Decided (user, 2026-12-03):** all three recommendations — P1 **A**, P2 look at both, P3 Claude fills exam types.

## 3. Where the course knowledge is today

These five tables in the code know the author's courses. An unknown course stops the run with `unknown_course` (`reading.py`).

| File | Constant | What it holds |
| --- | --- | --- |
| `reading.py` | `WIKI_COURSE` | course ID → wiki folder (`building_physics_1` → `physics`) |
| `reading.py` | `DRIVE_HINTS` | Studio C Drive folder tokens → sub-course (`PSM` → `statistics`) |
| `pages.py` | `PREFIX` | wiki folder → assignment ID prefix (`physics` → `PHY`) |
| `library.py` | `SHORT` | wiki folder → library label |
| `wiki.py` | `COURSES`, `NAMES` | the list of wiki folders; title and exam type of each |
| `common.py` | `BLOCKED_DRIVE_FOLDERS` | `02_Deliveries`, `Studio C`: hand-in folders that are never opened |

Also affected: `docs/WIKI.md` (lists the seven folders and prefixes), the run docs, and 7 test files. The Obsidian setup script is already generic: it makes `my-work` folders from whatever wiki folders exist.

## 4. Steps

Each step is one commit. Tests run before and after it, and existing tests must still pass unchanged unless the step says otherwise.

**Step 0 — Decision P1** ✅ done 2026-12-03 (variant B: the `.git` folder could not be renamed while the app had it open, so the old history is the local branch `private-history`, set up so it can't be pushed, plus a full copy in `D:\CLAUDE_PROJECTS\CourseSync-private-history`; database backup `data/backups/before-m7`). Was: (only if A is chosen). First back up your `data/` and `config/`. Then make the public repository the code source for your `CourseSync` folder, and move personal rules out of tracked files. Check with one manual "run CourseSync" before going on. This changes how your project folder is set up, so you approve the exact steps before it starts.

**Step 1 — One course table, read from the config.** ✅ done 2026-12-03. As built: the table comes from the **registered** config snapshot (what `begin_run` or `config-update` accepted), not from the file on disk; with no config registered yet, the author's table is used. Two changes from the draft below: a course also has an optional `title` (wiki and library heading; default: the course name), and the Drive tokens became an optional `hints` list on each **part** of a shared course (default: the part's prefix, so `AUD`, `PSM`, `UP` need no setting), instead of `course_hints` on the Drive source. The Drive's name in reports and the library is the shared course's label plus "Drive". A bad table is refused with `course_table_invalid` when the config is registered. Tests: `tests/test_courses.py`; on the author's data the wiki indexes, library and report names came out unchanged. Draft: a new module `courses.py` builds the course table from `config/sources.local.json`. Each entry in `courses` gets optional fields:

```json
{"course_id": "building_physics_1", "parent_course_id": null, "course_name": "Building Physics 1",
 "teaching_unit": true, "wiki": "physics", "prefix": "PHY", "label": "Physics", "exam": "Written"}
```

- **Missing fields get today's values for the six known courses**, so your config works unchanged. For any other course they are derived: `wiki` from the course name (`machine-learning`), `prefix` from its first letters (`ML`), and `exam` is "unknown".
- **Checks:** `wiki` must be unique and use lowercase letters, digits and `-`; `prefix` must be unique and use 2–4 capital letters. A bad table stops the run with a clear reason code; it is never guessed.
- **The six code tables are replaced by lookups** into this table. The Drive tokens move into the Drive source as `course_hints`, so `{"PSM": "studio_c_statistics", …}` lives next to the folder it is about.

**Step 2 — Hand-in folders as a setting.** ✅ done 2026-12-03. As built: `common.blocked_rules` reads the setting; the collectors take it from the source's settings, and the listing check, folder decisions and purges take it from the registered config. `[]` is allowed and means "nothing to block"; a Drive source without the setting is refused, at registration and at collection. A folder ID once resolved as blocked stays excluded even if its name is later dropped from the setting, and the Drive check now refuses a config file that is not the registered one (`configuration_changed_during_run`). The author's config was updated through `config-update` (backup `data/backups/before-m7-step2`, old file kept as `config/sources.before-m7-step2.local.json`); a real Drive check then came out complete, with `02_Deliveries` and `Studio C` out of scope and nothing listed inside them. The classmate config pack got the same setting. Tests: `tests/test_blocked_setting.py`. Draft: each Drive source gets `blocked_folders: [{"name": "02_Deliveries", "must_exist": true}, …]`.

- Your config gets today's two entries, applied through `config-update`.
- **A Drive source without the setting is refused** (`blocked_folders_missing`), not treated as "nothing blocked".
- The existing safety nets stay as they are. A blocked folder's ID is remembered even if it is renamed, new top-level folders and folders named like submissions are held, and so are batches of group-work files (D18, D19, D64).

**Step 3 — Proof with a course the author doesn't take.** ✅ done 2026-12-03 (`tests/test_any_course.py`; it passed with no code change). **Found while doing it (not about courses):** the program needs two outside tools that the guide never mentions, and their default paths are the author's (`D:\Apps\Poppler\…\pdfinfo.exe`, `D:\Apps\LibreOffice\…\soffice.com`; `reading.py`, `prepare.py`). Without Poppler every PDF is listed as "could not read"; without LibreOffice no Word or PowerPoint file can be prepared. **Fixed 2026-12-03:** `tools.py` finds both in their usual install places (winget, Program Files) or on the system path (an environment variable can override); both guides install them (step 2) and `check-tools` checks them; a missing tool stops `prepare` and `reading-queue` with `tool_missing` and the install command, while `wiki-check` reports it and blames no file. Also `reading.BACKLOG_BEFORE` is the author's install date (2026-10-21): it only affects reading order. Draft: a test config with a made-up course (`01ABCDE Machine Learning`) goes through every stage on synthetic data: a school check, the reading queue, a note, `wiki-check`, news, the report and the library. This is the acceptance test for steps 1–2.

**Step 4 — Look at the portal (read-only, user present).** ✅ done 2026-12-03: findings in [SOURCES.md §2.3](SOURCES.md#23-finding-a-students-courses-m7-step-4-looked-at-2026-12-03). The student page's own JSON call (`sviluppo.studente.getStudentData`, field `carico`) lists every course with code, section number and letters, teacher and an id, inside the signed-in school window; the official app's interface (P2) needs the password, so it is not used.

- Through the program and the dedicated school profile, find the page that lists a student's courses for the current year, and how each course page shows:
  - its code;
  - its section letters (`(JJ-JJ)`);
  - its course-page number (the `to_inc` in the year dropdown, as `school-check` already reads it);
  - its teaching staff (shown on the course page).
- Research P2 (the official app interface) at the same time.
- Write the findings into `docs/SOURCES.md` before any code.

**Step 5 — `school-setup`.** ✅ built 2026-12-03 (`src/coursesync/school_setup.py`, `tests/test_school_setup.py`, D65). Real check: run as a new student it found the same six pages as the author's hand-made config (Studio C with its three modules) and one teacher per page; run on the existing config it proposed nothing. Names it cannot split surely into first and last are listed for the user. Not covered: co-lecturers and the Drive folder (by hand). The command signs in like `school-attended` (a visible window; the user signs in themself). It then lists the courses found and writes a **proposed** config:

- If none exists, `config/sources.local.json`.
- If one exists, a new file next to it, which `config-update` shows as a plan to accept.

It also writes `config/mail.local.json` with each course's teaching staff. It never removes a source and never guesses a course-page number: anything it can't confirm is left out and listed. The checks that already protect a run (course code, year, `to_inc`) are run on every course before the file is written.

**Step 6 — Docs.** ✅ done 2026-12-03: both guides start from `school-setup` (hand-editing is the fallback), both READMEs rewritten (any PoliTo student, what you need, fresh status, `school-setup` quick start), WIKI/DAILY_RUN/ARCHITECTURE/SOURCES updated, decisions D66–D68 added (D65 in step 5).

- `GETTING_STARTED` (both languages): step 3 becomes "run `school-setup`", and manual editing becomes the fallback.
- `README.md` and `README.zh-CN.md` (user, 2026-12-03: wait until M7 is done, not before):
  - the opening speaks to any PoliTo student, any major;
  - the quick start is `school-setup`;
  - "What you need" says Windows only for now and a paid Claude plan per user;
  - the stale status section (from 2026-10-21) is refreshed.
- `WIKI.md`: the course folders and prefixes now come from the config.
- `DAILY_RUN`, `ARCHITECTURE`, `SOURCES`: updated to match.
- `DECISIONS.md`: new decisions for the config course table, the blocked-folder setting and `school-setup`.
- The classmate config pack is no longer needed: `school-setup` replaces it, and the guide no longer mentions it.

## 5. How we know it works

- All existing tests pass after each step. Your real config is checked by the program with no changes (step 1) and after the `config-update` (step 2).
- The made-up course passes the full run on synthetic data (step 3).
- `school-setup` on your own account proposes exactly your current six courses and numbers (step 5).
- One real "run CourseSync" after each of steps 0, 2 and 5 gives the same report sections and wiki folders as before.

## 6. Risks

| Risk | Guard |
| --- | --- |
| Your daily run breaks | Built-in defaults for your six courses; a backup before step 0 and step 2; a real run after the risky steps |
| A hand-in folder is opened for a new student | A Drive source must declare its blocked folders, and the existing hold rules stay |
| `school-setup` records a wrong course page | It writes only courses that pass the same identity check as `school-check`, and only as a proposal the user accepts |
| The portal looks different for other majors | Step 4 looks before coding; unknown layouts stop with a reason code instead of guessing |

## 7. After M7 (not planned in detail)

- **Install:** one PowerShell script for Python, the environment and the tests.
- **Mac:** replace the Windows-only pieces (the run lock, junctions, hard links, PowerShell scripts).
- **Other platforms:** teachers' own sites and similar, case by case.
- **All of PoliTo:** before inviting students beyond classmates, ask PoliTo's IT office whether many students running this against the portal is acceptable, and decide what support the author can give. Every user also needs a paid Claude plan for the reading.
