# Worklaude

A page that shows what your Claude routines did today, in an iPhone-style list. Tap a routine to see its result and turn down jobs you don't want. It installs as its own app, its setup screens create your routines for you, and after that everything is buttons: no chatting.

## Set it up from scratch (about 30 minutes)

You don't need to know anything technical. Do the parts in order; each step is one click or one action.

**What you need first**
- A Mac with macOS 13 (Ventura) or newer, or a PC with Windows 10 or 11. To check: on a Mac, click the Apple menu (top left) → About This Mac. On Windows, open Start → Settings → System → About.
- A Google account (any Gmail address). No account? Make one free at accounts.google.com.
- A paid Claude plan: Pro or higher. The free plan can't run Claude Code or routines.

### 1. Make your Claude account (5 minutes)

1. Go to claude.ai and sign up. Signing up with your Google account is the simplest.
2. Upgrade to Pro (or higher) with the upgrade button on claude.ai.

### 2. Install the Claude app (5 minutes)

On a Mac:
1. Go to claude.com/download and download the Mac version.
2. Open the file it downloaded (it's in Downloads) and drag Claude into the Applications folder.
3. Open Claude from Applications. If your Mac asks whether you're sure, click Open.
4. Sign in with your Claude account.

On Windows:
1. Go to claude.com/download and download the Windows version. Settings → System → About says whether your PC is "x64" (most are) or "ARM"; pick the matching one.
2. Open the downloaded file and follow the installer.
3. Open Claude from the Start menu and sign in with your Claude account.

### 3. Connect Google (3 minutes)

1. Go to claude.ai/settings/connectors.
2. Find Google Drive, press Connect, sign in with your Google account, and allow access.
3. Want the inbox or calendar routines? Connect Gmail and Google Calendar the same way.

### 4. Get Worklaude (3 minutes)

1. Download `worklaude.html` (in this repo: open the file, then the download button). It goes to your Downloads folder.
2. In the Claude app, start a new chat, the same way you'd ask Claude anything.
3. Drag `worklaude.html` from Downloads into the message box (or click **+** and pick it).
4. Paste this message and send it:

   > Publish the attached file as a private artifact titled Worklaude, exactly as it is: use the file itself, don't retype or change it. Declare the mcp capability for "Google Drive" with the tools search_files, read_file_content, create_file and trash_file, for "Gmail" with list_labels, and for "Google Calendar" with list_calendars, plus the desktop capability. Then pin it.

5. If Claude asks you to allow something, choose Allow.
6. Claude answers with your Worklaude page. Click its title (or right-click it), choose **Install as app**, then **Install**.

### 5. Finish inside Worklaude (10 minutes)

Open Worklaude (Dock or Launchpad on a Mac, Start menu on Windows) and follow its numbered steps. It installs Claude Code with you: you copy one line, paste it into Terminal (Mac) or PowerShell (Windows), and the app says exactly where to click. Then you fill in one form, and it creates your routines. When something needs fixing first, the step tells you what to do and shows **Check again**.

**Application answers.** The form has the questions application forms usually ask (contact, work authorization, availability and pay, education, experience, common questions), plus questions for your field. Software and CS jobs get a ready set; for any other job (aerospace, M&A, nursing…) the app does a quick web search on what those applications ask and adds those. Press **Fill in for me** to have Claude read your CV and your LinkedIn PDF (on your profile: More → Save to PDF) and fill in everything it finds; the empty ones are outlined so you only type what's left. Your answers are saved in your feed folder and every routine reads them, so no one asks you twice.

The steps check that Claude Code is installed and signed in on your computer (if not, they show the one command to paste), check your connectors, then create each routine with its instructions written from your answers and the feed step already in it. **Run it now** on the last screen shows a first card within a few minutes.

Already have routines of your own? On the Pick step choose **Add them by hand instead**: the page makes the folder and shows a short block to paste at the end of each routine. Starter routines can be added later from **Manage routines → Add starter routines**.

### On Windows

- You don't need Git or anything else: PowerShell comes with Windows.
- Install Claude Code from PowerShell with `irm https://claude.ai/install.ps1 | iex` (the setup step shows this too). It puts `claude.exe` in `%USERPROFILE%\.local\bin` and the app finds it there.
- The installer doesn't add that folder to your Path, so typing `claude` in a terminal fails until you add it. Only needed if you want to use `claude` yourself. In PowerShell:

  ```powershell
  [Environment]::SetEnvironmentVariable("Path", [Environment]::GetEnvironmentVariable("Path","User") + ";$env:USERPROFILE\.local\bin", "User")
  ```

  Then open a new terminal.
- When the app needs full access (the first time, and again after each new version is published) it shows a **Turn on full access** button. Press it and choose Allow. On a Mac in full screen, Claude can't show that box: use the menu bar instead (Worklaude, then Permissions), which leaves full screen for you.

## Using it

On a shortlist every job counts as a yes unless you give it a thumbs down. One button sends the rest to the run: the starter shortlist drafts a cover letter for each in your Google Drive, and the run also finds replacements for the ones you turned down (tap a reason like Wrong place if you want). What the run did shows under Updates. While it looks, a loading row shows for each one; the new jobs then appear tagged **New** and wait for your go-ahead. Jobs the run marks as applied or filled move to their own Applied section. If a run needs something for a job (a portfolio link, say), a box under that job asks for it. Your answer goes to the run and is saved in your feed folder, so no later run asks for it again; the saved ones are listed under Manage routines, each with a Remove button. Runs never ask anything any other way.

The buttons that reach a run (Draft cover letters, Run it now) and creating routines work only in the installed app, on a computer with Claude Code installed and signed in. The app asks for full access the first time. That lets the page run programs and change files on your computer; it uses this to create routines, send your button presses to runs and open them. It asks again after each page update: turn it on from Worklaude → Permissions in the menu bar on a Mac, or with the **Open Permissions** button the app shows on Windows. Every routine stays listed on Today, even with nothing new. Open one and press Run it now to start it right away; on a job list the button is Find more jobs, which searches again and skips jobs you've already seen. The job shortlist runs every day on its own, and you can press that button as often as you like: a run started from the page has to finish first, and the next one can start 30 minutes after it at the earliest, so a run can't pile up by accident.

**Applications list and stats (optional, off by default).** If you keep a CSV log of your applications, ask Claude to set `APPLICATIONS_CSV` in the page to its path and publish again. It needs the columns `company`, `role`, `status`, `applied_date`, `role_type` and `job_url` (and optionally `needs_from_you`). The "Waiting on you" buttons (Done, Submitted, Skip) edit that file directly; a dated backup is saved next to it first each day. Statuses it understands: `submitted`, `received`, `rejected`, `assessment`, `interview`, `ready for review`. The file is read on the computer that has it. Worklaude there also keeps one compressed copy of it (with `outreach.csv` and `outreach_messages.md`) in the feed folder in your Google Drive, so the app on your other computers shows the same lists. Buttons pressed on those computers save each change in that folder, and the computer with the log makes it the next time Worklaude is open there. Jobs you turn down on a shortlist are also added to `job_dislikes.md` next to it, so the routine can read it and skip roles like those. If an `outreach.csv` and `outreach_messages.md` sit next to it (as an outreach routine might write them), an Outreach section shows each contact (also on the outreach routine's own screen) with Send message (opens a LinkedIn message with the text typed in; you press Send), Copy note & connect and Mark sent buttons. Photos placed in an `outreach_photos` folder next to it, named after the LinkedIn profile (`<name>.jpg` from linkedin.com/in/<name>), show on the cards and are deleted once that person is sent or dismissed. Every section can be hidden with its Hide button. With it on, the page also shows companies with their logos (fetched from Google's icon service, which sees each company's website name), a daily quote from ZenQuotes, and a streak of the days you opened the app. Tap "Welcome" to set your name.

## Files

- `worklaude.html`: the page, with the setup screens.
- `starter-routines.md` and `feed-block.txt`: the starter routines' instructions and the feed step every routine ends with. The page keeps an exact copy of both; change them together.
- `CLAUDE.md`: what Claude does if you ask it to set up the feed instead of pasting the message above.
