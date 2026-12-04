# CourseSync — Glossary

Plain-English explanations. The first table is about this project; the second explains general computer-science ideas you will meet while building it.

## Project terms

| Term | Meaning |
| --- | --- |
| **Source** | One place we collect from: a school course page, a public Drive folder, or one course's teachers' e-mail (the author has 6 school pages and 1 Drive folder) |
| **Teaching assignment ID** (`incarico`) | The school portal's number for one course page, e.g. 123456. The setup guide calls it the **page number** (`course-add --page`, the digits after `to_inc=` in the page's address) |
| **Resource** | One file or announcement on a source, identified by the platform's ID (not by its name) |
| **Version** | One specific content of a resource. If the teacher replaces the file, we get a second version; the first is kept |
| **Original** | The downloaded file exactly as received, stored under `data/originals/` and named by its fingerprint |
| **Manifest** | The full list of files seen on a source during one check, saved as evidence |
| **Check / run** | One look at one source / one execution of the whole workflow ("run CourseSync") |
| **Ledger** | The SQLite database that records everything the program has seen and done |
| **Staging** | A temporary folder where a download lands before it is verified and archived |
| **Save-only** | Files we store but do not read (CAD, GIS, videos, fonts…) |
| **Blocked folder** | A Drive folder that is never opened (`02_Deliveries`, `Studio C`) |
| **Hand-in folder** | A Drive folder where students hand in work. Each Drive source lists them (`blocked_folders`), and they become blocked folders |
| **Held folder** | A new Drive folder not downloaded until Claude or the user decides it is teacher material |
| **Purge** | Deleting student uploads that were downloaded by mistake — the only kind of deletion allowed, and always recorded |
| **LLM wiki** | A set of Markdown pages written by an AI from raw sources, with an index so it can find things without reading everything (pattern by Andrej Karpathy) |
| **Note** | The wiki page for one file content: summary, requirements, key concepts, page by page, doubts. Written once |
| **Course page** | A living wiki page per course: Assignments, Exam, Topics, News |
| **Index** | A generated list of all notes (per course) and of all courses (top `INDEX.md`) |
| **Log** | `log.md`: an append-only diary of what each run changed in the wiki |
| **Lint** | A health check of the wiki: broken links, missing notes, contradictions, outdated claims |
| **Backlog** | The ~230 readable files downloaded before reading existed; read gradually, most useful first |
| **Orchestrator** | The Claude session that runs the workflow step by step |
| **Reader helper** | A separate Claude sub-agent that reads one file (or 40-page part) and writes its note |
| **Library** | `data/library/`: a browsable, read-only view of the files by course and online folder |
| **Report / `LATEST.md`** | The daily Markdown summary, in English; `LATEST.md` is always the newest one |
| **`reason_code`** | The short name a command prints when it stops or warns (e.g. `tool_missing`). The setup guide's §11 explains the common ones |
| **Dry run / `--apply`** | Commands that change your setup (`drive-add`, `course-retire`, `config-update`…) first only *show* the change (a dry run); the same command with `--apply` makes it |
| **Proposal** | The course list `school-setup` writes next to yours (`config/sources.proposed.local.json`); nothing changes until it is accepted (`config-update --accept-proposal`) |
| **Retired course** | A finished course (`course-retire`): its school page and Drive folder are checked once a week instead of every day; its e-mail is still collected |
| **Stopped e-mail** | A course's teachers' mail that is no longer collected (`mail-stop`); mail already kept stays, and `--undo` collects it again |
| **Copy note** | A short note for a file whose every page matches a file already read (`copy-check`), so it is not read twice; it links to the first file's note |
| **Dedicated profile** | The separate Chrome profile the program uses for the school portal, stored outside the project |

## Computer-science concepts

| Concept | Plain explanation |
| --- | --- |
| **Python** | The programming language this project is written in. Readable, with many built-in tools for files and the web |
| **Virtual environment (`.venv`)** | A private copy of Python for this project, so packages installed here don't affect other projects |
| **Package / dependency** | Code written by others that we install and use (e.g. Playwright). Each one is a thing that can break or change, so we add them only when needed |
| **Command line / CLI** | Running a program by typing a command (e.g. `python scripts/coursesync.py query`) instead of clicking |
| **Database / SQLite** | Organised storage you can search. SQLite keeps the whole database in one file (`state.sqlite3`) |
| **Table, row, column** | A database table is like a spreadsheet sheet: each row is one record, each column one property |
| **Schema / migration** | The schema is the design of the tables. A migration upgrades an existing database to a new design without losing data |
| **Transaction** | A group of database changes that either all happen or none happen — no half-saved state |
| **JSON** | A simple text format for structured data: `{"name": "value", "list": [1, 2]}` |
| **Markdown** | Plain text with light formatting (`# title`, `- list`, `**bold**`). This file is Markdown |
| **HTTP, GET, HEAD** | How programs talk to websites. GET downloads something; HEAD asks only for information about it (size, date) |
| **Status code** | The server's short answer: 200 OK, 302 redirect, 403 forbidden, 404 not found |
| **Header** | Extra facts sent with a response, e.g. `Content-Length` (size) or `Last-Modified` |
| **ETag** | A label the server gives a file version; if the file changes, the ETag usually changes too |
| **Checksum / hash / SHA-256** | A fingerprint computed from a file's bytes. Different bytes → different fingerprint. Used to tell if a file really changed |
| **Cookie / session / single sign-on (SSO)** | How a website remembers you're logged in. SSO means one university login works for several university sites |
| **Headless browser** | A real browser running without a visible window, controlled by a program |
| **Playwright** | A library that lets a program control a browser: open pages, make requests, download files |
| **Scheduler / scheduled task** | Something that starts a job at a fixed time without you doing it |
| **Mutex / lock** | A "this is busy" flag that stops two copies of a program from working at the same time |
| **Idempotent** | Doing it twice gives the same result as doing it once — important for safe retries |
| **Invariant** | A rule that must always be true; breaking it is a bug |
| **Automated test** | A small program that checks another program behaves correctly |
| **Git, commit, `.gitignore`** | Git records the history of your files. A commit is a saved snapshot with a message. `.gitignore` lists files Git must never save (here: course files, data, secrets) |
| **Context window** | How much text and images an AI can hold in mind at once. Long PDFs fill it quickly, which is why reading is split into helpers |
| **Sub-agent** | A separate AI worker started by the main AI for one job, with its own fresh context; it reports back a short result |
| **Frontmatter** | The block between `---` lines at the top of a Markdown file, holding fields like `course:` and `pages:` that a program can read |
| **Hard link** | A second name for the same file in another folder, using no extra disk space. Editing either name changes the one file |
| **Junction** | A Windows "shortcut folder": it looks like a normal folder but shows the contents of another folder. Nothing is copied. Used by the Obsidian vault (D50) |
| **Obsidian vault** | A folder that the note app Obsidian opens; everything inside it is shown as notes and files. CourseSync's is `data/vault/` |
| **Content-addressed storage** | Storing a file under its fingerprint (SHA-256) as its name, so it can't be overwritten and duplicates are stored once |
| **Block list / allow list** | A block list names what is forbidden (everything else allowed); an allow list names what is allowed (everything else forbidden) |
| **RAG / vector database** | A way to search huge document collections by meaning. Not needed here: our wiki is small enough for an index |
| **Prompt injection** | Text inside a document that tries to give orders to an AI ("ignore your instructions and…"). We treat all course material as data, never as instructions |
| **Vibe coding** | Building software by describing what you want to an AI and reviewing what it makes. It works best when you understand the design and check the results — which is what these docs are for |
