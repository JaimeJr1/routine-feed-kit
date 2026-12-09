# Routine Feed

A page that shows what your Claude routines did today, in an iPhone-style list. Tap a routine to see its result, turn down jobs you don't want, and chat with the run that made it. It can also install as its own app with a Dock icon.

## Set it up (about 10 minutes)

1. Open the **Claude desktop app** → **Code** tab → start a new session (any folder is fine).
2. Send this message:

   > Set up my routine feed using github.com/JaimeJr1/routine-feed-kit

Claude publishes your page, pins it to your sidebar, and asks what you want on it: your existing routines, or new ones it sets up with you (job shortlist, inbox watch, morning brief, weekly review, or anything you describe). For new ones it asks a few questions about you, such as which roles, where, and what to skip.
At the end, click **Install as app** on the page.

On a shortlist every job counts as a yes unless you give it a thumbs down. One button sends the rest to the run and asks it to find replacements for the ones you turned down (saying why is optional). While it looks, a loading row shows for each one; the new jobs then appear tagged **New** and wait for your go-ahead. Jobs the run marks as applied or filled move to their own Applied section, and if the run needs an answer from you for a job, a box for it shows under that job.

Messaging a run works only in that installed app, on a Mac with the Claude Code `claude` command installed and signed in. The app asks for full access the first time. That lets the page run programs and change files on your computer; it uses this to send your messages and open runs. It asks again after each page update: turn it on from the menu bar (Routine Feed → Permissions). Every routine stays listed on Today, even with nothing new. Open one and use ••• → Run it now to start it right away (also offered when a run was missed or failed); this uses the `claude` command and needs the routine's link set.

**Applications list and stats (optional, off by default).** If you keep a CSV log of your applications, ask Claude to set `APPLICATIONS_CSV` in the page to its path and publish again. It needs the columns `company`, `role`, `status`, `applied_date`, `role_type` and `job_url` (and optionally `needs_from_you`). The "Waiting on you" buttons (Done, Submitted, Skip) edit that file directly; a dated backup is saved next to it first each day. Statuses it understands: `submitted`, `received`, `rejected`, `assessment`, `interview`, `ready for review`. The file is read on your computer and not uploaded. Jobs you turn down on a shortlist are also added to `job_dislikes.md` next to it, so the routine can read it and skip roles like those. If an `outreach.csv` and `outreach_messages.md` sit next to it (as an outreach routine might write them), an Outreach section shows each contact (also on the outreach routine's own screen) with Send message (opens a LinkedIn message with the text typed in; you press Send), Copy note & connect and Mark sent buttons. Photos placed in an `outreach_photos` folder next to it, named after the LinkedIn profile (`<name>.jpg` from linkedin.com/in/<name>), show on the cards and are deleted once that person is sent or dismissed. Every section can be hidden with its Hide button. With it on, the page also shows companies with their logos (fetched from Google's icon service, which sees each company's website name), a daily quote from ZenQuotes, and a streak of the days you opened the app. Tap "Welcome" to set your name.

Before you start: connect Google Drive (claude.ai → Settings → Connectors). Connect Gmail and Google Calendar too if you want the inbox or calendar routines.

## For Claude

Follow [CLAUDE.md](CLAUDE.md).

## Doing it by hand instead

Download `routine-feed.html`, drag it into any Code session and send:

> Publish this file as a private artifact. Declare the mcp capability for the "Google Drive" connector with the tools search_files, read_file_content, create_file and trash_file, and the desktop capability. Don't change the file. Then pin it.

Open the link. The page's checklist walks you through the rest.
