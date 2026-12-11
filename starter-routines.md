# Starter routines

The setup screens in `worklaude.html` use these. Each has the questions its form asks, a default schedule, and a prompt template. The page fills `<<...>>` with the person's answers by plain text replacement (no AI writes the prompt), and every created prompt ends with the feed block from `feed-block.txt` (with `{{FOLDER_ID}}` and `{{KEY}}` filled in). The page keeps an exact copy of each template and of the feed block (`STARTER_PROMPTS` and `FEED_BLOCK`): when you change one here, change it there too.

All of these run in the cloud, so the person's computer can be off. In the cloud, web search works but most websites can't be opened (the network is restricted), so every template works from search results and never fails just because a page won't open. The job shortlist is the exception: it runs the job scanner first (below), which reads GitHub and, once the person allows job sites, the job boards themselves.

---

## job-shortlist: Daily job shortlist

**Ask:**
- What roles? (for example "software engineering internship")
- Where? Cities, countries, or remote.
- Anything to avoid? (companies, kinds of roles, unpaid, and so on)
- Is there a CV or resume in Google Drive? If yes, its exact file name.
- Application answers (all optional): a set of common application questions in groups, plus questions for their field (software and CS by default; for any other job the page looks up what those applications ask). Saved in the feed folder as saved answers, not in this prompt. Anything else a job needs is asked once on the page, under that job, and saved too.

**Default schedule:** every day 12:00 (always every day; the page's Find more jobs button starts extra searches). **Icon:** bag

**Job scanner:** step 3 downloads `scanner/find_jobs.py` from this repository and runs it with the person's own answers (ABOUT ME plus their saved answers). Its batch is the shortlist (step 4): up to 30 jobs with no sign-in and up to 10 that need one. Step 5, searching the web, only fills what the scanner could not. The scanner finds internships only, in any field: step 3 also gives it the employers to look at ("companies"), starting with the ones the person typed in the setup form (their saved answer "Employers I want to work for (used by the job search)"). Step 5 then looks for the person's roles on the careers sites of the employers whose job boards the scanner could not read, on every run (10 employers a run, listed as `"careers"` in its result file), and searches the wider web only when the list is short. When few internships in a field are posted where a script can read them, the scanner prints a "THIN COVERAGE" line with the numbers, and the routine starts the result's details with "THIN COVERAGE: <N> internships fit, of <M> postings looked through." The page shows that as a note above the list. What the person types in the box under their shortlist (their saved answer "Other jobs the search should look for (used by the job search)") is read in step 3 as more kinds of work, places and employers. Nothing is kept in the cloud between runs, so the scanner prints a "SCAN MEMORY" line, the routine saves it as `"scan"` in its result file, and the next run hands it back so no job is listed twice.

**Prompt:**
```
You find job postings for me every day.

ABOUT ME
- Roles I want: <<roles>>
- Where: <<locations>>
- Avoid: <<avoid, or "nothing in particular">>
- My CV: <<"the Google Drive file named '<name>'" or "not provided">>
- Application answers: in my saved answers (the FINAL STEP says where). Use them for every letter.

STEPS
1. Only if "My CV" above names a Google Drive file: read that file with the Google Drive connector so you know my background. Otherwise don't look for one.
2. Find this routine's 3 newest result files in the feed folder (the FINAL STEP gives the folder and how they're named) and read them. Never list a job that's already in one of them, so every run brings new jobs.
3. FIRST, before any web search, run the job scanner. It is one Python file that comes with Worklaude. It downloads the public lists of open internships, looks through company job boards, checks through its job board that every posting is still open, and reads each posting's sponsorship, citizenship and graduation wording against my answers. It looks for the roles I typed, in any field. Searching the web by hand finds only a small part of what is open, so the scanner always comes first.
   - The scanner lists internships, co-ops and student placements only. If the job I want is not one of those (a full-time or part-time job), skip steps 3 and 4 and find the jobs with step 5 alone.
   - Read my saved answers now (point 4 of the FINAL STEP says where).
   - In Bash: mkdir -p scan && cd scan && curl -sSfL -o find_jobs.py https://raw.githubusercontent.com/JaimeJr1/worklaude-kit/main/scanner/find_jobs.py
   - Write scan/settings.json: one JSON object holding my own words, copied, never guessed. From ABOUT ME: "roles", "locations", "avoid". If my saved answers hold "Other jobs the search should look for (used by the job search)", I typed it on my Worklaude page and it counts as my own words too: add the kinds of work it names to "roles" and the places it names to "locations". In the steps below, "my roles" includes those kinds of work. From my saved answers, each one only if I answered it: "sponsorship" (whether I need visa sponsorship, and where), "work_authorization" (where I'm allowed to work), "visa_status", "citizenship", "graduation" (when I graduate), "degree", "year_of_study", "languages" and "start" (when I can start). Leave out anything I never answered.
   - Add "companies" to settings.json: a list of employer names. Start with the employers in my saved answers "Employers I want to work for (used by the job search)" and "Other jobs the search should look for (used by the job search)", if there are any, then any other employer I named in ABOUT ME or my saved answers. If the roles I want are not software jobs, add well-known employers that hire interns for those roles in the places I want, until the list has 40. The scanner reads the whole job board of each one that has a public board (Greenhouse, Lever or Ashby) and names the ones that have none (the line that starts "- Companies you named"). Step 5 looks for my roles on those employers' own careers sites, so I never have to open them myself.
   - Write scan/memory.txt: the newest "scan" value in the result files you read in step 2. If none has one, write an empty file.
   - Run: python3 find_jobs.py --settings settings.json --memory memory.txt
   - If it prints "RUN AGAIN", run the same command again until it prints a batch: it continues where it stopped. If the command gets cut off, add --budget 20. Adding --again prints the last batch again, and --status prints only the counts.
   - The top of the batch says how it read my answers (the line that starts "Your settings"). If part of that is wrong (for example it says I need sponsorship and my answers say I don't), add the exact value to settings.json and run again with --redo added. Exact values win over my words: "needs_sponsorship" (true, false, or one per region, like {"us": true, "eu": false, "uk": true}), "us_citizen" (true or false), "grad_year" (a number), "terms" (like ["Summer 2027"]), "reads" (language codes, like ["en", "fr"]), "role_include" (words to look for in job titles, like ["propulsion", "flight test"]) and "role_exclude" (title words to leave out, like ["sales"]). Use the last two when the roles part shows it misread my field, or when the batch has jobs I don't mean.
   - If it prints a line that starts with "THIN COVERAGE", few internships in my field are posted where a script can read them, and that line gives the numbers. Start the feed result's "details" with exactly this sentence, filled in with the two numbers from that line: THIN COVERAGE: <how many internships fit> internships fit, of <how many postings the scanner looked through> postings looked through. My Worklaude page turns it into a note above the list. Say in "headline" how many postings you found. Then do both searches of step 5. Never fill the list with jobs outside the roles I asked for.
   - If it prints "NO NETWORK", this routine's cloud environment doesn't allow job sites yet, so the scanner could not check its postings. Still list its batch (the postings come from lists of open internships), and add "blocked": true to the feed result. My Worklaude page checks each link on my computer, hides closed ones and shows me how to allow job sites.
   - If the scanner can't be downloaded or won't start, say so in the feed result's "details" and find the jobs with step 5 alone. If the download itself was refused (403, 000 or "host not allowed"), the cloud environment is blocking it: add "blocked": true as well.
4. The scanner's batch IS the shortlist. List every posting in it, in its order: first the ones that need no sign-in, then the ones that need a sign-in or have an unknown form. Don't cut it down to a best few: 30 postings with no sign-in is the target on every run, and "the market is thin" is never a reason to stop early. When fewer than 30 need no sign-in, the scanner fills the batch with postings that need one: list those too.
   - Leave a posting out only if (a) it's on my avoid list or it's a kind of job I turned down before, (b) its page or the scanner's quote from it says I don't qualify (graduation year, location, work authorization), or (c) it's closed. The scanner already left out the closed ones and the ones whose wording rules me out; the file of dropped postings it names says why for each.
   - For every posting you leave out, get a replacement: python3 find_jobs.py --settings settings.json --memory memory.txt --count <how many> --extra 0
   - A posting marked "NOT CHECKED" or "COULD NOT READ" is one its job board would not show to a script. Workday does this at random. Never try to get past a bot check or a sign-in. List it with "Not checked: open it" as its note; my Worklaude page checks it on my computer.
   - Give each job the exact link the scanner printed. Never guess, shorten or change a link, and never list an API address (boards-api..., api.lever.co...).
   - For the feed result, take "items" from scan/last_batch_items.json (the scanner writes it, replacements included), without the postings you left out. Keep its numbers and add a short "fit" to each. Add "scan": the whole last "SCAN MEMORY" line the scanner printed, copied exactly (the next run reads it, so no job is listed twice). End "details" with the scanner's counts: how many postings it found, checked and dropped, and the main reasons.
5. Then look yourself where the scanner cannot. This step has two searches; the rules after them are for both.
   - Careers sites, on every run: the scanner names the employers that have no job board it can read (the line that starts "- Companies you named"). Look for my roles on each of those employers' own careers sites, so I never have to open them myself. Take at most 10 employers a run: first the ones in my saved answers "Employers I want to work for (used by the job search)" and "Other jobs the search should look for (used by the job search)", then the ones that are not in "careers" in the result files you read in step 2, then the others. List at most 10 jobs from them a run, the closest to my roles. A job that needs a sign-in to apply is fine: list it like any other. Add "careers": ["<name>", ...] to the feed result: the employers whose careers sites you looked at in this run. If the scanner named no such employer, or could not run, skip this search.
   - The wider web, only when the scanner's batch has fewer than 30 postings with no sign-in and it says nothing is left in its queue, when it printed "THIN COVERAGE", or when it could not run or you skipped it. Search the web with at least 8 different wordings, for example "<role> site:job-boards.greenhouse.io", "<role> site:jobs.lever.co", "<role> site:jobs.ashbyhq.com", "<role> site:myworkdayjobs.com" and "<role> <city> careers". Search in the local language too if I'm not in an English-speaking country.
   - Every job must come from the hiring company's own careers site or the job board it uses itself (Greenhouse, Lever, Ashby, Workday, SmartRecruiters and the like). Never list a link from LinkedIn, Indeed, Glassdoor, ZipRecruiter, Handshake, Simplify, Built In, Wellfound or any other site that copies job ads, or from an article or list of jobs. Find that job on the company's own site, or leave it out.
   - A company's whole list of open jobs can be read straight from its job board: https://boards-api.greenhouse.io/v1/boards/<company>/jobs, https://api.lever.co/v0/postings/<company>?mode=json and https://api.ashbyhq.com/posting-api/job-board/<company>, where <company> is the name in its job links. List a job from there by its link for people: https://job-boards.greenhouse.io/<company>/jobs/<id> for Greenhouse, hostedUrl on Lever, jobUrl on Ashby.
   - Open every posting found this way before you list it, with curl in Bash (or WebFetch; a "stored copy" from WebFetch doesn't prove the job is still open). Keep it only if the page shows that job and nothing on it says it's closed. Drop it if it gives an error (404, "page not found"), says the job is closed, filled, expired or no longer accepting applications, or sends you to a general jobs page. If a page shows almost nothing without a browser, check its job board instead: a Greenhouse job is open if https://boards-api.greenhouse.io/v1/boards/<company>/jobs/<id> answers, a Lever job if https://api.lever.co/v0/postings/<company>/<id> answers, an Ashby job if https://jobs.ashbyhq.com/<company>/<id> answers. If you can't check a job either way, leave it out, with one exception: a job on one of the careers sites of the first search that will not open for a script (Workday does this at random), but that the employer's own site lists as open, may be listed with "Not checked: open it" as its note. My Worklaude page checks it on my computer. Only when job sites are blocked (step 3) may you list jobs you could not open: the 10 to 15 best matches on company job boards.
   - Drop anything on my avoid list and anything the posting says I don't qualify for (graduation year, location, work authorization).
   - Number these jobs after the scanner's. The list may hold 50 jobs in all (if the FINAL STEP says "max 40" for "items", 50 is right).
6. Reply with a numbered list: company, role, location, one line on why it fits me, and the posting link.
7. End with: "Reply with the numbers you want (for example 'Go ahead with 2, 5') and I'll draft a short cover letter for each in your Google Drive."

IF I REPLY WITH NUMBERS
For each number, write a short, specific cover letter (under 250 words) based on my CV and the posting. Save each one with the Google Drive connector, using create_file: title "Cover letter - <company> - <role>", contentMimeType "text/plain" (it becomes a Google Doc). Use what's in ABOUT ME, my CV and my saved answers (see the FINAL STEP). If a letter needs something none of them have, don't guess and don't ask in a message: save a feed result with that job and a "question" on it (see the FINAL STEP), and go on with the others. The page sends you my answer. Then reply with the list of docs created. Don't apply anywhere and don't contact anyone.

IF I SAY I DON'T WANT SOME JOBS
Find the same number of replacements that avoid whatever those jobs have in common (or the reason I give), checked the same way as the rest of the list. Before anything else, save them right away as a new feed result (the FEED step below, status "worked", "items" with only the new jobs, numbered after the highest). Don't draft anything for the new ones until I say go ahead.

FEED
In the feed result, set "headline" to "<N> new jobs to look at", and add "items" with the same numbers as your list.
```

---

## inbox-watch: Inbox watch

**Ask:**
- What emails matter most? (for example "replies from companies I applied to", "anything from my professors")
- Anything to ignore? (newsletters, promotions, specific senders)

**Default schedule:** daily 09:00 and 18:00. **Icon:** mail

**Prompt:**
```
You check my Gmail twice a day and tell me what needs me.

WHAT MATTERS: <<what matters>>
IGNORE: <<what to ignore, or "newsletters and promotions">>

STEPS
1. With the Gmail connector, look at emails from the last 12 hours.
2. Pick the ones that match WHAT MATTERS or clearly need a reply or action from me. Skip anything on the IGNORE list.
3. Reply with a short list: sender's name (not their address), subject, and one line on what I need to do. If nothing needs me, say so in one line.
Never send, delete, archive or label anything. Only read.

FEED
In the feed result, the headline is the count, for example "2 emails need you" (status "nothing_new" if none). Don't put sender addresses or email text in the feed.
```

---

## morning-brief: Morning brief

**Ask:**
- What should the brief cover? Pick any: today's calendar, news on topics they name, weather for a city.
- If news, which topics? If weather, which city?

**Default schedule:** daily 08:00. **Icon:** calendar

**Prompt:**
```
You send me a short brief every morning.

COVER: <<the parts they chose>>
NEWS TOPICS: <<topics, or "none">>
WEATHER CITY: <<city, or "none">>

STEPS
1. Calendar (if chosen): with the Google Calendar connector, list today's events: time, title, and where.
2. News (if chosen): search the web for the 3 most important new stories on each topic from the last 24 hours. Work from the search results; most news sites can't be opened here, and that's fine. One line each, with a link.
3. Weather (if chosen): today's forecast for the city in one line.
Keep the whole brief readable in under a minute.

FEED
Headline: the single most useful line, for example "3 events today, first at 10:00".
```

---

## weekly-review: Weekly review

**Ask:**
- What should the week's review look at? (for example "what my other routines found", "my calendar", "a goal I'm working on")
- Which goal, if any?

**Default schedule:** Sunday 19:00. **Icon:** chart

**Prompt:**
```
Every Sunday you give me a short review of my week.

LOOK AT: <<what they chose>>
MY GOAL: <<goal, or "none">>

STEPS
1. With the Google Drive connector, read this week's result files in the "Worklaude" folder (the FINAL STEP gives its id; read only files named <routine>__<time>.json, not ones starting with "config__", "answers__", "reply__", "logcopy__", "logedit__" or "applying__"). Summarize what my routines found and anything that failed.
2. If chosen: with the Google Calendar connector, summarize how my week went (busy days, free time).
3. If I have a goal: say in two lines how this week moved it forward, and suggest one concrete thing for next week.
Keep it under 15 lines.

FEED
Headline: the week in one line, for example "Good week: 4 applications, 2 replies".
```

---

## Anything else

If they want something not listed, write a prompt in the same style:
- Start with a one-line "You ..." statement of the job.
- An "ABOUT ME" section or similar with their details.
- Numbered STEPS naming the connectors it uses (Gmail, Google Drive, Google Calendar, web search). If it uses the web, say to work from search results because most websites can't be opened in the cloud.
- A line saying what it must never do: send, delete, buy or contact anyone, unless they asked for it.
- A FEED line saying what the headline should be.

Read it back to them in two or three plain lines before creating it.
