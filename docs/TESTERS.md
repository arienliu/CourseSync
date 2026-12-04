# Testing CourseSync — a page for testers

Thank you for trying CourseSync. You are one of its first users from outside the author's course (M8 in the [roadmap](ROADMAP.md)). This page says what we ask of you, what we never ask, and how to remove everything afterwards.

## What we ask

1. **Follow [GETTING_STARTED.md](GETTING_STARTED.md) on your own computer, alone.** Don't skip steps or work around one. A stop is exactly what we want to find.
2. **Report every stop and every confusing sentence**, in one of two ways (you choose):
   - a GitHub issue with the **Test report** template ([new issue](https://github.com/arienliu/CourseSync/issues/new/choose)). It is public and shows your GitHub name;
   - or a private message to the person who invited you, with the same content (the template's headings are a good checklist).
3. **Each report has**: the guide step, the command, the `reason_code` it printed (first look it up in the guide's [§11](GETTING_STARTED.md#11-when-a-command-stops): many codes say what to do), and the output of:

   ```powershell
   .\.venv\Scripts\python.exe scripts/coursesync.py support-info
   ```

   `support-info` lists versions, yes/no answers, counts, dates and reason codes. It never prints course names, file names, teachers, paths, e-mail or your user name; sources are just numbered (`school 1`, `drive 1`). **Read it before you send it** anyway, and delete any line that looks personal (and tell us, because that would be a bug).
4. **Keep using it for about a week** if you can: by hand ("run CourseSync") or scheduled ([DAILY_RUN.md](DAILY_RUN.md)). At the end, send one more `support-info`.

**On a Mac?** You would be the first: CourseSync has Mac code (M12) that has never run on a Mac. Follow the guide with its [§12](GETTING_STARTED.md#12-on-a-mac-not-yet-tested), run `support-info` as `.venv/bin/python scripts/coursesync.py support-info`, and report every stop, even in step 2. Getting through `bash scripts/setup.sh`, `school-setup` and one `school-check` already helps a lot.

**Time:** about 30–45 minutes to install and find your courses (guide steps 0–4). The first full run downloads the whole semester and can take an hour or more; reading continues over several runs.

## Without a paid Claude plan: collection only

You can still test the part where most problems on a new computer appear. Do guide steps 0–4, then check all your course pages and download their files in one visible window (you sign in there yourself):

```powershell
.\.venv\Scripts\python.exe scripts/coursesync.py school-attended
```

If you added a Drive folder, also run `drive-check --source <its source_id> --download-limit 100`. You are done when these finish without a `reason_code`, or when you have reported the one they gave. No reading, wiki or report happens without Claude.

## What we never ask

- Your `data` folder, course files, the wiki or reports, or screenshots of course pages or e-mails.
- Your password, cookies or the school profile. Nobody but you signs in, and only in the window CourseSync opens.
- Anything that the course rules forbid you to share. Course material is "for teaching use only".

If something you see looks like another student's work (for example a folder of group hand-ins was downloaded), **stop**, report it right away without its names, and wait for an answer. That is the most important kind of report.

## Removing CourseSync afterwards

Nothing is installed outside these places:

1. If you made a scheduled task in the Claude desktop app, delete it there.
2. Delete the CourseSync folder itself. Some files in `data\library` are read-only, so use PowerShell from the folder above it:

   ```powershell
   Remove-Item -Recurse -Force .\CourseSync
   ```

3. Delete the CourseSync-only Chrome profile (this signs that window out of PoliTo; your normal Chrome is not touched):

   ```powershell
   Remove-Item -Recurse -Force "$env:LOCALAPPDATA\CourseSync"
   ```

4. Optional: uninstall Poppler and LibreOffice (`winget uninstall --id oschwartz10612.Poppler` and `winget uninstall --id TheDocumentFoundation.LibreOffice`) if you don't use them otherwise.
