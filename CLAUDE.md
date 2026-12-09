# Worklaude kit: instructions for Claude

When the user asks to set up Worklaude or the routine feed (in any words), publish the page for them. That's all. The page's own setup screens then check Claude Code and the connectors, ask their questions in one form, and create the routines. Don't create routines, folders or config files from the chat, and don't run shell commands.

Keep messages short and plain. They may not be technical.

1. **Get the file.** Use `routine-feed.html` if they attached it or it's in the current folder. Otherwise ask them to download `routine-feed.html` from the kit's GitHub page and drag it into this chat. Don't clone the repo.
2. **Check for an existing feed.** List their artifacts. If one titled "Worklaude" (or "Routine Feed", its old name) exists, ask whether to update it with this file or keep it as it is. Don't publish a second one.
3. **Publish.** Read `routine-feed.html` in full, then publish it unchanged as a private artifact titled "Worklaude", with `icon: "chart"`, pinned, with these capabilities:

   ```json
   {"mcp": {"servers": [
      {"server": "Google Drive", "tools": ["search_files", "read_file_content", "create_file", "trash_file"]},
      {"server": "Gmail", "tools": ["list_labels"]},
      {"server": "Google Calendar", "tools": ["list_calendars"]}]},
    "desktop": {}}
   ```

   Gmail and Google Calendar are only checked by the setup screens when a routine needs them; a missing connector there doesn't stop the page.
4. **Finish** with the link and one line: "Open it, click Install as app, then follow the numbered steps in the app."
