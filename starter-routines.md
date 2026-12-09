# Starter routines

The setup screens in `worklaude.html` use these. Each has the questions its form asks, a default schedule, and a prompt template. The page fills `<<...>>` with the person's answers by plain text replacement (no AI writes the prompt), and every created prompt ends with the feed block from `feed-block.txt` (with `{{FOLDER_ID}}` and `{{KEY}}` filled in). The page keeps an exact copy of each template and of the feed block (`STARTER_PROMPTS` and `FEED_BLOCK`): when you change one here, change it there too.

All of these run in the cloud, so the person's computer can be off. In the cloud, web search works but most websites can't be opened (the network is restricted), so every template works from search results and never fails just because a page won't open.

---

## job-shortlist: Daily job shortlist

**Ask:**
- What roles? (for example "software engineering internship")
- Where? Cities, countries, or remote.
- Anything to avoid? (companies, kinds of roles, unpaid, and so on)
- Is there a CV or resume in Google Drive? If yes, its exact file name.
- Application answers (all optional): a set of common application questions in groups, plus questions for their field (software and CS by default; for any other job the page looks up what those applications ask). Saved in the feed folder as saved answers, not in this prompt. Anything else a job needs is asked once on the page, under that job, and saved too.

**Default schedule:** every day 12:00 (always every day; the page's Find more jobs button starts extra searches). **Icon:** bag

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
3. Search the web for postings that match, published in the last week. Run several searches (different wordings, and the local language if I'm not in an English-speaking country). Prefer the company's own careers page over job boards.
4. Judge each posting from the search result itself (title, snippet, link). You may try opening a posting, but most websites are blocked here: if it won't open, don't retry and don't treat that as a failure, just rely on the search result. Skip anything that looks closed, old, or on my avoid list.
5. Pick the best 5 to 10. If you find fewer, list what you found.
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
