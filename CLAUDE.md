# Worklaude kit: instructions for Claude

When the user asks to set up Worklaude (in any words), publish the page for them. That's all. The page's own setup screens then check Claude Code and the connectors, ask their questions in one form, and create the routines. Don't create routines, folders or config files from the chat, and don't run shell commands.

Keep messages short and plain. They may not be technical.

1. **Get the file.** Use `worklaude.html` if they attached it or it's in the current folder. Otherwise ask them to download `worklaude.html` from the kit's GitHub page and drag it into this chat. Don't clone the repo.
2. **Check for an existing feed.** List their artifacts. If one titled "Worklaude" (or "Routine Feed", its old name) exists, ask whether to update it with this file or keep it as it is. Don't publish a second one.
3. **Publish.** Read `worklaude.html` in full, then publish it unchanged as a private artifact titled "Worklaude", with `icon: "chart"`, pinned, with these capabilities:

   ```json
   {"mcp": {"servers": [
      {"server": "Google Drive", "tools": ["search_files", "read_file_content", "create_file", "trash_file"]},
      {"server": "Gmail", "tools": ["list_labels"]},
      {"server": "Google Calendar", "tools": ["list_calendars"]}]},
    "desktop": {}}
   ```

   Gmail and Google Calendar are only checked by the setup screens when a routine needs them; a missing connector there doesn't stop the page.
4. **Finish** with the link and one line: "Open it, click Install as app, then follow the numbered steps in the app."

## The job scanner (for changes to this kit)

`scanner/find_jobs.py` is what the job shortlist routine runs first: step 3 of its instructions downloads the file from this repository's `main` branch on every run, so a push here changes what everyone's routine runs. When you change it:

- Keep it one file, standard library only, working on macOS, Windows and Linux (Python 3.8 or newer).
- No personal settings in the file. Everything about a person comes from their settings file (`scanner-settings.json` or `--settings`), in their own words.
- Someone who needs no sponsorship must never have a job dropped for "no sponsorship". Someone who never said keeps those jobs, marked to double-check.
- Keep it polite: a plain User-Agent that says it's a script, back off when a site answers 403 or 429, public pages only, never sign in, never try to get past a bot check. Workday refuses scripts at random: those jobs are listed as not checked, for a person to open.
- It only finds jobs. It never fills in or submits an application.
- Internships only (co-ops and student placements count). Full-time search is a separate piece of work, not a setting here.
- Any field. What a person is looking for comes from their settings: the roles they typed, `role_include`, `role_exclude`, `role_focus` and `companies`. Never put one person's field in the file. The ready-made kinds of work (`FAM`) only add title words for common fields; a field with no entry there still works through the typed words.
- Lists are per kind of work (`sources_for`). Add a list only after fetching it and reading its rows: it must exist, parse, and link straight to employers' job pages (not to a site that copies job ads). From a small or new list, use only links to known job-board sites (`SMALL_LISTS`), and say how many other links were left out.
- When little fits, say so with the numbers (`coverage_lines`, the "THIN COVERAGE" line). Never print a short or empty batch without the reason, and never fill it with other kinds of jobs.
- Run `python3 tests/test_scanner.py` before every push. The routine's steps live in `starter-routines.md` and in `STARTER_PROMPTS` in the page; the test fails if the two differ.
