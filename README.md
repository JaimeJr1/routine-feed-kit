# Routine Feed

A page that shows what your Claude routines did today, one card per routine. It can also install as its own app with a Dock icon.

## Set it up (about 10 minutes)

1. Open the **Claude desktop app** → **Code** tab → start a new session (any folder is fine).
2. Send this message:

   > Set up my routine feed using github.com/JaimeJr1/routine-feed-kit

Claude publishes your page, pins it to your sidebar, and asks what you want on it: your existing routines, or new ones it sets up with you (job shortlist, inbox watch, morning brief, weekly review, or anything you describe). For new ones it asks a few questions about you, such as which roles, where, and what to skip.
At the end, click **Install as app** on the page.

Before you start: connect Google Drive (claude.ai → Settings → Connectors). Connect Gmail and Google Calendar too if you want the inbox or calendar routines.

## For Claude

Follow [CLAUDE.md](CLAUDE.md).

## Doing it by hand instead

Download `routine-feed.html`, drag it into any Code session and send:

> Publish this file as a private artifact. Declare the mcp capability for the "Google Drive" connector with the tools search_files, read_file_content, create_file and trash_file, and the desktop capability. Don't change the file. Then pin it.

Open the link. The page's checklist walks you through the rest.
