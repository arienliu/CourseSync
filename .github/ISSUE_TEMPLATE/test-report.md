---
name: Test report
about: Something stopped, broke or was confusing while you installed or ran CourseSync
title: "[test] <guide step> – <reason_code>"
labels: test-report
---

<!--
⚠️ This issue is PUBLIC. Never paste course material, file or folder names, announcements, e-mails,
teachers' or classmates' names, screenshots of course pages, cookies, or your own personal data.
Reason codes and the support-info output are enough. If you are not sure, leave it out.
-->

**Guide step** (from docs/GETTING_STARTED.md, e.g. "2. Install the program", "3. Find your courses", "5. First run"):

**The command you ran** (copy it; replace any course ID with `<id>`, a Drive link with `<link>`, a teacher's name with `<teacher>`, and a personal folder path with `<path>`):

```
```

**The `reason_code` it printed** (or "none"):

**What you expected, and what happened instead** (one or two sentences, no course content):

**Output of `support-info`** (run `.\.venv\Scripts\python.exe scripts/coursesync.py support-info`, on a Mac `.venv/bin/python scripts/coursesync.py support-info`; read it, then paste it here):

```
```

**What was confusing in the guide, if anything:**

**Your setup** (tick what applies):
- [ ] Collection only (no paid Claude plan)
- [ ] Full run with Claude Code
- [ ] My course has a Studio Google Drive folder
- [ ] The portal shows my pages in Italian
