# Routine Feed kit: instructions for Claude

This folder holds a page, `routine-feed.html`, that shows what the user's Claude routines did today. When the user asks to set up the routine feed (in any words), do the steps below for them. They pick what they want, answer a few questions about any new routines, and click one button at the end. You do everything else.

Files: `feed-block.txt` is the final step every routine needs. `starter-routines.md` holds ready-made routines to set up for people who have none.

## 0. Get the kit

If you're reading this from the web (the user pasted a link to github.com/JaimeJr1/routine-feed-kit), clone it into the current folder first with Bash: `git clone https://github.com/JaimeJr1/routine-feed-kit`. Then work from that folder, so the Artifact tool can publish `routine-feed-kit/routine-feed.html` from disk. If git isn't available, download each file with `curl -fsSLO https://raw.githubusercontent.com/JaimeJr1/routine-feed-kit/main/<file>` for `routine-feed.html`, `feed-block.txt` and `starter-routines.md`.

Keep messages to the user short and plain. They may not be technical. Don't show them JSON, IDs or file contents unless they ask.

## 1. Check the tools (no output to the user unless something is missing)

- **Artifact** tool: needed to publish the page.
- **Google Drive** connector tools (names end in `search_files`, `create_file`, `read_file_content`, `trash_file`; load them with ToolSearch if deferred). If they're missing, tell the user: "Connect Google Drive in claude.ai → Settings → Connectors, then start a new session here and ask again." Stop there.
- **RemoteTrigger** tool (it's usually deferred: load it with ToolSearch `select:RemoteTrigger`; if that finds nothing, also try the keyword search `RemoteTrigger routine trigger`). If it's still missing, do steps 2 and 3, skip 4 to 5N, and use the fallback in step 7.

## 2. Publish the page

First check whether they already have one: Artifact `action: "list"`. If an artifact titled "Routine Feed" exists, don't publish a second one. Use its link (and skip to step 3).

Otherwise read `routine-feed.html` in full (the Artifact tool requires reading a file before publishing it; it's one self-contained page). Then publish it unchanged with the Artifact tool, with `capabilities`:

```json
{"mcp": {"servers": [{"server": "Google Drive", "tools": ["search_files", "read_file_content", "create_file", "trash_file"]}]}, "desktop": {}}
```

Use `icon: "chart"` and pass `pin: true`. The README they followed says the page gets pinned to their sidebar, so that's part of what they asked for. Keep the link to give the user at the end.

## 3. Create the feed folder in Google Drive

1. Search: `title = 'Routine feed' and mimeType = 'application/vnd.google-apps.folder' and trashed = false and owner = 'me'`. If one or more exist, use the oldest one's id. Don't create another.
2. Otherwise create it: `create_file` with title `Routine feed` and contentMimeType `application/vnd.google-apps.folder`, no parent. Keep its `id` (FOLDER_ID).
3. List what's already in it (`parentId = '<FOLDER_ID>' and trashed = false`). Titles starting `config__<key>__` are routines already on the page. Read them: their `routine_url` ends in the trigger id. Don't add those routines twice; in step 4, mark them "already on your feed" instead of offering them.

## 4. Ask what goes on the feed

Call RemoteTrigger `list`. Skip routines that are one-off runs that already fired (`ended_reason: "run_once_fired"`) or whose name says test.

Ask with AskUserQuestion if available (multiSelect), otherwise in plain text. Show their existing routines (name, and when they run in plain words like "Weekdays 12:05") and the starter routines from `starter-routines.md` (Daily job shortlist, Inbox watch, Morning brief, Weekly review, plus "Something else"):
"Which should be on your feed? Existing ones get a short final step added so they report there. New ones I'll set up with you now."

If they have no routines yet, show only the starters. If they pick a starter that looks like a routine they already have (for example a job shortlist when they already have a "Job shortlist"), say so in one line and ask if they want a second one.

Picking an existing routine is consent to edit that routine and nothing else. Existing routines go to step 5; new ones to step 5N.

## 5. For each chosen routine

### 5a. Add it to the page (a config file)

- **key**: the name lowercased, every run of characters outside a-z0-9 replaced by `-`, trimmed of leading/trailing `-`, cut to 30 chars. Compare it with every key already on the page (from the config files):
  - If it equals one, add `-2`, `-3`, and so on.
  - If it ends with an existing key, or an existing key ends with it (for example `daily-job-shortlist` and `shortlist`), the routines' cleanup searches would overlap. Pick a different key that doesn't, for example `jobs-daily`.
- **schedule** from `cron_expression`:
  - If it starts with `CRON_TZ=<zone> `, that's `tz`; drop it before parsing. Otherwise the cron is in UTC, so `tz` is `"UTC"`.
  - Fields: minute hour day-of-month month day-of-week.
  - `days`: day-of-week expanded to numbers 0 to 6 (0 = Sunday; treat 7 as 0). `*` means `[0,1,2,3,4,5,6]`. Handle lists `1,3`, ranges `1-5`, and steps.
  - `times`: every [hour, minute] pair from the hour and minute fields, expanded the same way (for example `0 */6` gives [[0,0],[6,0],[12,0],[18,0]]). If there are more than 12, keep the first 12.
  - If the routine has no cron (one-off `run_once_at`), don't add it. Tell the user it only runs once.
- **icon**: the best fit from `mail, book, bag, chart, send, bell, star, calendar` (jobs → bag, email → mail, reports → chart, outreach → send, calendar → calendar, otherwise bell).
- **tint**: `blue, violet, green, amber, pink, teal` in that order, continuing from the number of routines already on the page (the 6th routine gets teal, the 7th blue again).
- **routine_url**: `https://claude.ai/code/routines/<trigger id>`.
- **cta**: always set a button, so the card can open the routine even if a run doesn't report its own link: `{"label":"Open routine","url":"<routine_url>","hint":""}`. For a job shortlist use the label `"Pick jobs"`.

Write it with `create_file`:
- parentId FOLDER_ID
- title `config__<key>__<UTC now as YYYY-MM-DDTHH-MM-SS-mmmZ>.json`
- contentMimeType `application/json`, disableConversionToGoogleType true
- textContent: one line of JSON, for example:

```json
{"key":"morning-news","name":"Morning news","icon":"book","tint":"blue","tz":"Europe/Madrid","days":[1,2,3,4,5],"times":[[8,0]],"routine_url":"https://claude.ai/code/routines/trig_...","cta":{"label":"Open routine","url":"https://claude.ai/code/routines/trig_...","hint":""}}
```

`name` is at most 40 characters.

### 5b. Make the routine report to the page

Build the block: read `feed-block.txt` in this folder, and trim the trailing newline. Replace every `{{FOLDER_ID}}` with FOLDER_ID and every `{{KEY}}` with the key. Change nothing else.

If the routine's prompt already contains `FINAL STEP — WRITE TO THE ROUTINE FEED`, it's already set up. Skip it.

**Automatic edit.** Only do this when all of these are true:
- the routine's `job_config` has exactly one top-level key, `ccr`;
- `job_config.ccr.events` has exactly one event, and the prompt is its `data.message.content`;
- the whole `job_config` is small, under about 15,000 characters.

Then:
1. Keep an exact copy of the original `job_config`.
2. Call RemoteTrigger `update` with body `{"job_config": <the same job_config with "\n\n" + block appended to that content>}`. Copy every other field exactly as it was.
3. Call `get` and check:
   - `derived_state.prompt` ends with the block;
   - `environment_id`, `session_context` and `mcp_connections` are unchanged.
4. If any check fails, call `update` again with the original `job_config` to put it back, then use the assisted paste below.

**Assisted paste.** Use this for every other routine; large routines made in the claude.ai editor need it:
1. Write the block to a temporary file and copy it with Bash: `pbcopy < <file>`. On a non-Mac, show the block in a code block instead.
2. Open the routine in the Claude app with Bash: `open "claude://claude.ai/code/routines/<trigger id>"`.
3. Tell the user: "I copied a short block and opened '<name>'. Click Edit, paste it at the very end of the instructions, and click Save. Tell me when it's done."
4. When they say done, call `get` and check that `derived_state.prompt` contains `FINAL STEP — WRITE TO THE ROUTINE FEED`. If not, ask them to try once more.

Do routines one at a time and say which one you're on ("2 of 4: Morning news").

## 5N. Set up each new routine with them

For each starter they picked (or "something else"), one at a time:

1. **Ask its questions.** Ask the **Ask** questions from `starter-routines.md` in one go, plus: "Is <default schedule> OK, or what days and times?" For "something else", ask what it should do, what it should never do, and when.
2. **Time zone.** Run `readlink /etc/localtime` (macOS; the part after `zoneinfo/`) or `cat /etc/timezone`. Fall back to asking.
3. **Write the prompt.** Fill the template's `<<...>>` parts with their answers, in their words. Leave nothing in `<<>>`. Don't invent facts about them. If they skipped a question, use the template's "or ..." default.
4. **Read it back** in two or three plain lines, including the time zone ("Every weekday at 12:00 Madrid time I'll find 5–10 software internships in Madrid or remote, skip unpaid ones, and list them on your feed."). Fix anything they correct.
5. **Pick the key** (same rule as 5a), then append `"\n\n"` + the feed block (`feed-block.txt` with `{{FOLDER_ID}}` and `{{KEY}}` filled) to the prompt.
6. **Create it** with RemoteTrigger `create`:
   ```json
   {"name": "<plain name, e.g. Daily job shortlist>",
    "cron_expression": "CRON_TZ=<their time zone> <minute> <hour> * * <days>",
    "enabled": true,
    "job_config": {"ccr": {
      "environment_id": "<their environment id>",
      "session_context": {"model": "claude-sonnet-5-5", "allowed_tools": ["Bash","Read","Write","Edit","Glob","Grep","WebSearch","WebFetch"]},
      "events": [{"data": {"uuid": "<new lowercase v4 uuid>", "session_id": "", "type": "user", "parent_tool_use_id": null,
                            "message": {"role": "user", "content": "<the full prompt with the feed block>"}}}]}}}
   ```
   - **Environment id:** take `job_config.ccr.environment_id` from one of their existing routines in the `list` output (prefer one whose `job_config` has only `ccr`). If they have none, load the `schedule` skill only to read its "Environments" list, and use the default cloud environment it names. Ignore the rest of that skill's workflow (its questions, its UTC-only cron note); this file's steps replace it.
   - Leave out `mcp_connections`. The routine then gets their connected connectors (Gmail, Google Drive, Google Calendar), which the starters need.
   - The `CRON_TZ=<zone>` prefix is accepted by the API (tested), and the routine then runs at local time all year. If `create` ever rejects it, convert the time to UTC, drop the prefix, and set the config's `tz` to `"UTC"`.
   - Two run times on different hours with the same minute go in one cron (`0 9,18 * * *`). If they want times with different minutes, suggest the nearest shared minute; if they insist, create one routine per time.
   - If `create` fails, show the error in one plain line and offer to retry once.
7. **Add it to the page:** write its config file exactly as in 5a, with `routine_url` = `https://claude.ai/code/routines/<new trigger id>`.
8. **Offer a test run:** "Want me to run it once now so you see a first card?" If yes, call RemoteTrigger `run`. The card shows on the page within a few minutes.

If a routine needs their computer (filling forms on websites, using desktop apps), don't create it here. Tell them that kind is made at claude.ai/code/routines by choosing their computer, and that once it exists they can ask you again to put it on the feed.

## 6. Finish

Tell the user, in at most six short lines:
1. The feed link, which is also pinned in their sidebar.
2. "Open it in the Claude desktop app and click Install as app in the setup checklist. Then right-click its Dock icon → Options → Keep in Dock."
3. "Each routine gets a ✓ on the page after its next run."
4. If they set up the job shortlist: "Tap it, give a thumbs down to any job you don't want, and press the button at the bottom. It drafts cover letters for the rest into your Drive and finds new jobs to replace the ones you turned down."
5. "In the installed app you can message a routine's run. The first time, it asks for full access, which lets the page run programs and change files on your computer. It uses that to send your messages and open runs."

Before you finish, run `command -v claude` and `claude auth status` with Bash. If the command is missing or not signed in, add one line: messaging from the app needs Claude Code installed and signed in on this computer. Everything else works without it.

## 7. Fallback when RemoteTrigger isn't available

You can still publish the page and set up the folder (steps 2 and 3). For routines:
- **Existing routines:** say the page's setup checklist walks them through adding each one (Add a routine → Copy block → paste at the end of the routine).
- **New routines:** do the questions and prompt-writing from 5N (steps 1 to 5, using a key and FOLDER_ID as usual). Then copy the full prompt with `pbcopy` and tell them: "Go to claude.ai/code/routines → New routine. Name it '<name>', paste the instructions, set it to run <schedule>, and save. Then add it on the feed page with Add a routine." Do one routine at a time.

Don't edit any routine that wasn't chosen. Don't change anything in the user's Drive outside the "Routine feed" folder.
