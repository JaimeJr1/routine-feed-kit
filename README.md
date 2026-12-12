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

**Let your job shortlist open job sites (2 minutes, once).** Routines run in Claude's cloud, which blocks job sites until you allow them. Without that, the shortlist can't check that its jobs are still open (Worklaude still checks each link on your computer and hides closed jobs: it reads job pages in English, German, French, Spanish, Italian, Dutch and Portuguese, and asks Greenhouse, Lever, Ashby, Workday and SmartRecruiters directly. A job whose page it can't read, because the site blocks automatic visits, is marked **Not checked**: open it before you apply). After its first run, Today shows **Let your job shortlist open job sites** with the steps: in the routine's Edit box, open its cloud environment's settings, choose **Limited** network access and paste the job sites Worklaude copies for you (Greenhouse, Lever, Ashby, Workday and other job boards) into **Allowed domains**.

**Applying from this computer (5 minutes, once per computer).** If you picked the job shortlist, Today then shows the steps to apply from this computer: install Google Chrome if it isn't there, add Claude's Chrome extension (the button opens its page in the Chrome Web Store; choose **Add to Chrome**, then sign in to it with the same Claude account), pick your CV as a PDF, and check the copy of it Claude makes. Details are under **Applying** below.

**Application answers.** The form has the questions application forms usually ask (contact, work authorization, availability and pay, education, experience, common questions), plus questions for your field. Software and CS jobs get a ready set; for any other job (aerospace, M&A, nursing…) the app does a quick web search on what those applications ask and adds those. The form fills itself. In the installed app with full access on (if it's off, the Allow box comes up when the form opens, and the form shows a **Turn on full access** button), Claude reads the CV this computer already has (or the one you choose), opens your own LinkedIn page in your Chrome and reads it, and uses the answers you saved before. It fills in everything it finds, the job and the place included; the empty ones are outlined, so you only type what's left and change what you don't like. It only reads your LinkedIn page: it never signs in, and if LinkedIn asks you to sign in it stops and tells you. A later setup starts from your last answers. If you keep a file with notes about yourself (work authorization, start dates, pay), ask Claude to set `NOTES_FILE` in the page to its path and publish again: the form reads that file first. Your answers are saved in your feed folder and every routine reads them, so no one asks you twice.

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

On a shortlist every job is ticked unless you untick it or give it a thumbs down. Press **Apply** and, on the computer you pressed it on, Claude tailors your resume to each ticked job, writes a cover letter if the form takes one, fills the form in Chrome and leaves it open there. Claude never submits: each filled job waits under the shortlist, with anything Claude wrote itself (why this company, a cover letter). Check the form in Chrome, press Submit on it yourself, then press **I submitted it** (or **Don't submit**). If you use Worklaude on more than one computer, Apply on one leaves out jobs another is applying to or has filled (it saves a small claim file in your feed folder for each job, and the job shows where it is, like **Filled on your Windows PC**). The run also finds replacements for the ones you turned down (tap a reason like Wrong place if you want). What the run did shows under Updates (in the right-hand column, where the streak is, when the window is wide). While it looks, a loading row shows for each one; the new jobs then appear tagged **New** and wait for your go-ahead. Jobs the run marks as applied or filled move to their own Applied section. If a run needs something for a job (a portfolio link, say), a box under that job asks for it. Your answer is used for that application right away and saved in your feed folder, so it's never asked again; the saved ones are listed under Manage routines, each with a Remove button. Runs never ask anything any other way.

The buttons that reach a run or apply (Apply, Run it now) and creating routines work only in the installed app, on a computer with Claude Code installed and signed in. The app asks for full access the first time. That lets the page run programs and change files on your computer; it uses this to create routines, send your button presses to runs, open them and apply. It asks again after each page update: press the **Turn on full access** button the app shows, then Allow (on a Mac in full screen, use Worklaude → Permissions in the menu bar). Every routine stays listed on Today, even with nothing new. Open one and press Run it now to start it right away; on a job list the button is Find more jobs, which searches again and skips jobs you've already seen. The job shortlist runs every day on its own, and you can press that button as often as you like: a run started from the page has to finish first, and the next one can start 30 minutes after it at the earliest, so a run can't pile up by accident.

**Applying.** Applications are done on the computer where you press Apply, never on another one: that computer's Claude Code drives that computer's Chrome through Claude's Chrome extension. Your account, Drive folder, routines and computer are yours alone, and nobody else's applications ever reach them. Each computer you apply from needs a few things, and Worklaude shows the steps at the top of Today until they're done:

1. Google Chrome.
2. Claude's Chrome extension (search "Claude" by Anthropic in the Chrome Web Store), signed in to the same Claude account as the app.
3. Your CV as a PDF, picked once on that computer (**Choose your CV**). It's kept in a `.worklaude` folder in your home folder.
4. A check of your resume copy. The first time, Claude makes an editable copy of your CV (about 2 minutes). Press **Open it**, and if it looks like yours press **Looks right**: every job then gets its own tailored version of it, with only true facts reworded and reordered. If it doesn't, press **Use my CV as it is** and forms get your CV unchanged. Once checked, the copy is kept in your Worklaude folder in Drive, so your other computers use it too.

For each job, Claude first reads the posting and the form and writes its packet (tailored resume, cover letter if needed, and every answer) in `.worklaude/packets`, then fills the form and leaves it open in Chrome for you to check and submit. It uses your saved answers (in your feed folder) and anything in a `profile.md` file in your Worklaude folder in Drive, like your work authorization or how you answer common questions. If a form needs something Claude doesn't have, a box under that job lists each thing: type it once (it's saved, so it's never asked again) or choose the file (a transcript, say; it stays in `.worklaude/docs` on that computer), then press **Apply with these**. It never invents anything, and it never creates accounts, types passwords or solves CAPTCHAs.

**Job sites that need a sign-in (Workday, iCIMS, Oracle and the like).** These jobs are listed in their own section, **Need your sign-in**. Apply still tailors your resume for them, opens each one in Chrome and stops at its sign-in page. Sign in there yourself (or make your account; Chrome's own password manager can fill it in), then press **I signed in** under the job. Claude looks at the tab, lets the site fill what it can from your resume (Workday's "Autofill with Resume", for example), fills in the rest page by page and stops on the review page, so you check it and press Submit yourself. It leaves the skills list to the site's own resume reader.

**Tabs in Chrome.** Each job keeps one tab from start to finish, so nothing has to be typed twice. The jobs that need a sign-in share one tab group and the other jobs share another. Claude starts a fresh pair of groups after an hour without use, or after 6 jobs, so it never has to read a long history first. If the tab is still on the sign-in page, the job says so and waits. Sign-ins on these sites run out fast, so press the button right after you sign in. The first time a form needs a box ticked that says you agree to its terms, Claude asks whether it may tick such boxes, and remembers your answer. If the site shows a bot check, Claude stops and tells you: you do the check yourself. Keep Worklaude open while it works; if Chrome asks to let Claude use a site, choose Allow.

Every job goes in your application log (`~/.worklaude/applications.csv` unless you point `APPLICATIONS_CSV` at your own), shown under Applications on Today. When you press **I submitted it**, that application's resume, cover letter and answers are also copied to an **Applications** folder in your Worklaude folder in Drive. A shortlist routine you made yourself can apply the same way: ask Claude to set `OPEN_CHROME_ON_PICKS` to `true` in the page and publish again.

**Applications list and stats (optional, off by default).** If you keep a CSV log of your applications, ask Claude to set `APPLICATIONS_CSV` in the page to its path and publish again. It needs the columns `company`, `role`, `status`, `applied_date`, `role_type` and `job_url` (and optionally `needs_from_you`). The "Waiting on you" buttons (Done, Submitted, Skip) edit that file directly; a dated backup is saved next to it first each day. Statuses it understands: `submitted`, `received`, `rejected`, `assessment`, `interview`, `ready for review`. The file is read on the computer that has it. Worklaude there also keeps one compressed copy of it (with `outreach.csv` and `outreach_messages.md`) in the feed folder in your Google Drive, so the app on your other computers shows the same lists. Buttons pressed on those computers save each change in that folder, and the computer with the log makes it the next time Worklaude is open there. Jobs you turn down on a shortlist are also added to `job_dislikes.md` next to it, so the routine can read it and skip roles like those. If an `outreach.csv` and `outreach_messages.md` sit next to it (as an outreach routine might write them), an Outreach section shows each contact (also on the outreach routine's own screen) with Send message (opens a LinkedIn message with the text typed in; you press Send), Copy note & connect and Mark sent buttons. Photos placed in an `outreach_photos` folder next to it, named after the LinkedIn profile (`<name>.jpg` from linkedin.com/in/<name>), show on the cards and are deleted once that person is sent or dismissed. Every section can be hidden with its Hide button. With it on, the page also shows companies with their logos (fetched from Google's icon service, which sees each company's website name), a daily quote from ZenQuotes, and a streak of the days you opened the app. Tap "Welcome" to set your name.

## The job scanner

The job shortlist starts every run with `scanner/find_jobs.py`: one Python file, with nothing to install. The routine downloads it from this repository on each run, so fixes reach you without updating Worklaude. The scanner:

1. Downloads the public lists of open internships kept on GitHub, and looks through the Greenhouse, Lever and Ashby job boards of the companies on them and of the employers in your field.
2. Keeps the internships that fit your roles, places and start term, and leaves out the ones you already saw, applied to or turned down.
3. Checks through its job board that each one is still open, then reads its wording against your answers: sponsorship, citizenship, graduation date, degree level and language.
4. Prints the next batch: up to 30 jobs with no sign-in, plus up to 10 that need one. The routine lists that whole batch, and searches the web only for what the scanner could not fill.

It works from your own setup answers ("Do you need visa sponsorship, now or later? Where?" and the rest). If you need no sponsorship, no job is left out for saying it doesn't sponsor. If you never answered, those jobs stay on the list with a note to read them. The top of every batch says how your answers were read, so a wrong reading shows.

**Any field, internships only.** The scanner looks for the roles you typed, whatever they are: a job is kept when its title has your words. Software, hardware, mechanical and aerospace engineering, and banking and finance also have lists of their own and ready-made title words, so "aerospace engineer" also finds propulsion, avionics and flight test internships, and "M&A analyst" finds investment banking summer analyst programs. For every other field it reads one list of internships on company job boards in all fields, plus the whole job board of each employer the routine names for your field. The setup form asks which employers you want to work for, and those come first.

Some fields are posted mostly where a script can't read: big banks and aerospace companies hire through Workday or their own sign-in sites. When the scanner can see only a few internships that fit, it says so with the numbers (a line that starts **THIN COVERAGE**) and names the companies whose job boards it could not read, so you can open their careers pages yourself. The routine then looks for your roles on those employers' own careers sites itself, on every run, and Worklaude shows a short note above the list when few internships were found. Under the list there is a box, **Anything else Claude should look for?** Type other kinds of jobs, places or employers and press Save: every search from then on also looks for them. It never shows a short or empty list without the reason, and it never fills the list with other kinds of jobs. Full-time jobs are not scanned yet: for those the routine searches the web, as it did before.

The scanner is polite. It says plainly that it's a script, reads only public pages, never signs in and never tries to get past a bot check. A site that refuses is left alone for the rest of the run. Workday refuses scripts at random, so some Workday jobs are listed as **Not checked** for you to open yourself. It finds internships, co-ops and student placements only.

**Running it yourself (optional).** You need Python 3.8 or newer on a Mac, Windows or Linux computer. Copy `scanner/scanner-settings.example.json` to `scanner/scanner-settings.json`, replace the example answers with yours (every value is optional), then run:

```bash
python3 scanner/find_jobs.py
```

On Windows: `py -3 scanner\find_jobs.py`. It reads `applications.csv` and `job_dislikes.md` from `~/.worklaude` when they're there, so it never lists a job from your log, and it saves what it has checked next to itself. `--status` prints the counts, `--again` prints the last batch again, and `--help` lists the rest. On a Mac with Python from python.org, if it says Python has no certificates, run **Install Certificates.command** in the Python folder in Applications.

The settings file takes your own words (`roles`, `locations`, `avoid`, `sponsorship`, `work_authorization`, `visa_status`, `citizenship`, `graduation`, `degree`, `year_of_study`, `languages`, `start`) and, where the words could be read two ways, exact values that win over them: `needs_sponsorship` (`true`, `false`, or one value each for `us`, `uk`, `eu`, `ca` and `other`), `us_citizen`, `us_permanent_resident`, `grad_year`, `terms`, `reads`, `degree_level`, `sponsorship_must_be_stated_in`, `favorite_places`, `lower_languages` (languages you read but want lower in the list), `never_companies`, `count`, `extra`, `startup_share` and `applications_csv`. For the kind of work: `companies` (employer names, or links to their Greenhouse, Lever or Ashby job boards: each board is read whole), `role_include` (words to look for in job titles), `role_exclude` (title words to leave out) and `role_focus` (ready-made fields instead of your typed roles: `software`, `tech`, `hardware`, `mechanical`, `aerospace`, `engineering`, `banking`, `finance`, `data`, `product`, `design`, `quant`).

To check the scanner on your computer: `python3 tests/test_scanner.py` (no network needed).

## Updating (3 minutes)

When a new version is out, Worklaude says **A new version of Worklaude is out** at the top of Today (it checks this page about twice a day). Updating keeps everything: your routines, answers, Drive folder, Claude Code and Chrome.

1. Download `worklaude.html` again (open the file in this repo, then the download button).
2. In the Claude app, start a new chat and drag `worklaude.html` from Downloads into the message box.
3. Paste this message and send it (the app's **Copy the message** button copies the same one):

   > Publish the attached file as a new version of my existing Worklaude artifact, exactly as it is: use the file itself, don't retype or change it. Find it with list_artifacts (its title is Worklaude) and republish that one; don't make a new artifact. Declare the mcp capability for "Google Drive" with the tools search_files, read_file_content, create_file and trash_file, for "Gmail" with list_labels, and for "Google Calendar" with list_calendars, plus the desktop capability. Keep it pinned.

4. Worklaude switches to the new version (or close and open it again). Press **Turn on full access**, then Allow.

An update can also improve the routines Worklaude made for you, in place: the next time the app opens, it updates their instructions and keeps your answers. For example, version 2 makes the job shortlist check that every job is still open, and version 5 makes it start with the job scanner.

Don't use the setup message from step 4 above to update: it makes a second Worklaude with a new link, and you'd install the app again.

## Files

- `worklaude.html`: the page, with the setup screens.
- `version.json`: the version number Worklaude checks to say an update is out. Raise it together with `KIT_VERSION` in the page.
- `starter-routines.md` and `feed-block.txt`: the starter routines' instructions and the feed step every routine ends with. The page keeps an exact copy of both; change them together.
- `scanner/find_jobs.py` and `scanner/scanner-settings.example.json`: the job scanner the shortlist runs first, and an example of its settings.
- `tests/test_scanner.py`: the scanner's checks (wording about sponsorship, citizenship and graduation, places, roles, whole runs). `tests/os-check.mjs`: the page's checks.
- `CLAUDE.md`: what Claude does if you ask it to set up the feed instead of pasting the message above.
