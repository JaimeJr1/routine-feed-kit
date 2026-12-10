// Runs the page's own Claude Code code on this computer (Windows or Mac) with a stand-in for the desktop app's API that
// behaves as its docs say: exec runs in cmd.exe on Windows (a shell elsewhere), and plain spawn refuses .cmd and .bat.
// The pieces are cut out of worklaude.html, so this checks the code people actually get.
//   node tests/os-check.mjs                   run the checks (exit code 1 if one fails)
//   node tests/os-check.mjs install-command   print the setup screen's install command for this computer
import fs from "node:fs";
import fsp from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import cp from "node:child_process";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
// a Windows checkout may turn line endings into \r\n; the cutting below works on \n
const page = fs.readFileSync(path.join(here, "..", "worklaude.html"), "utf8").replace(/\r\n/g, "\n");
const WIN = process.platform === "win32";

const inst = /const cmd = isWin\(\) \? "([^"]*install\.ps1[^"]*)" : "([^"]*install\.sh[^"]*)";/.exec(page);
if (!inst) throw new Error("install command not found in the page");
if (process.argv[2] === "install-command"){ process.stdout.write(WIN ? inst[1] : inst[2]); process.exit(0); }

// A one-line const ends with its line; a top-level function ends at the first line that is just "}".
function piece(start){
  const i = page.indexOf("\n" + start);
  if (i < 0) throw new Error("not in the page: " + start);
  const line = page.slice(i + 1, page.indexOf("\n", i + 1));
  if (/^(const|let) /.test(line) && line.trimEnd().endsWith(";")) return line;
  if (/^(async )?function /.test(line) && line.split("{").length === line.split("}").length) return line; // a one-line function
  const end = page.indexOf("\n}\n", i + 1);
  return page.slice(i + 1, end + 2);
}

// --- the desktop app's API, as desktop.d.ts describes it ---------------------------------------------------------
function spawnLike(command, args = [], o = {}){
  const L = {out: [], err: [], exit: [], close: [], error: []};
  const emit = (k, ...v) => L[k].forEach(f => f(...v));
  let child = null;
  try { child = cp.spawn(command, args, {cwd: o.cwd, shell: !!o.shell, windowsHide: true}); }
  catch (e){ setTimeout(() => emit("error", e), 0); } // "a refusal arrives as its error event"
  if (child){
    child.stdout.setEncoding("utf8"); child.stderr.setEncoding("utf8");
    child.stdout.on("data", c => emit("out", c)); child.stderr.on("data", c => emit("err", c));
    child.on("error", e => emit("error", e));
    child.on("exit", (c, s) => emit("exit", c, s)); child.on("close", (c, s) => emit("close", c, s));
  }
  return {
    pid: Promise.resolve(child ? child.pid : null),
    stdout: {on: (_, f) => L.out.push(f)}, stderr: {on: (_, f) => L.err.push(f)},
    stdin: {
      write: d => new Promise((res, rej) => child ? child.stdin.write(d, e => e ? rej(e) : res()) : rej(new Error("ESRCH: not running"))),
      end: () => new Promise(res => child ? child.stdin.end(res) : res()),
    },
    on: (ev, f) => (L[ev] || (L[ev] = [])).push(f),
    kill: () => Promise.resolve(child ? child.kill() : false),
  };
}
const makeDesk = (home = os.homedir()) => ({
  os: {platform: async () => process.platform, homedir: async () => home, tmpdir: async () => os.tmpdir()},
  fs: {
    exists: async p => fs.existsSync(p),
    readFile: (p, enc) => fsp.readFile(p, enc),
    writeFile: (p, d, enc) => fsp.writeFile(p, d, enc),
    mkdir: (p, o) => fsp.mkdir(p, o),
    rm: (p, o) => fsp.rm(p, o),
  },
  childProcess: {
    exec: (command, o = {}) => new Promise(res => cp.exec(command, {timeout: o.timeout, cwd: o.cwd, windowsHide: true},
      (e, stdout, stderr) => res({stdout, stderr, code: e ? (typeof e.code === "number" ? e.code : 1) : 0, signal: (e && e.signal) || null, truncated: false}))),
    spawn: spawnLike,
  },
});

// --- the page's code ------------------------------------------------------------------------------------------------
const store = new Map();
const src = [
  'let OS = "darwin";',
  piece("const CLAUDE_PATHS = "), piece("const CLAUDE_PATHS_WIN = "), piece("const isWin = "),
  piece("async function findClaude(){"), piece("const WIN_CMD_MAX = "), piece("const tooLongForWin = "),
  piece("function remoteTrigger(bin, args){"), piece("function runClaude(bin, args, opts, ms = 90000){"),
  piece("const CURL = "), piece("async function fetchLogo(domain){"),
  piece("const RUN_RE = "), piece("function runForFile(runs, f){"), piece("const CHROME_KEY = "), piece("const WIN_HAS_CHROME = "),
  piece("function parseCsv(text){"), piece("function csvGrid(text){"), piece("const csvCell = "), piece("function editText(text, match, change){"),
  piece("async function sha256(text){"), piece("async function gzipB64(text){"), piece("async function gunzipB64(b64){"),
  "return {setOS: v => { OS = v; }, findClaude, runClaude, remoteTrigger, CURL, fetchLogo, runForFile, CHROME_KEY, WIN_HAS_CHROME, parseCsv, editText, sha256, gzipB64, gunzipB64};",
].join("\n");
const load = desk => new Function("desk", "logoBusy", "canChat", "access", "lsSet", "render", "dayKey", src)(
  desk, new Set(), () => true, "granted", (k, v) => store.set(k, v), () => {}, () => "today");

const results = [];
const note = (st, name, detail = "") => { results.push({st, name, detail}); console.log(`${st.padEnd(4)} ${name}${detail ? ": " + detail : ""}`); };
async function check(name, fn){
  try { const d = await fn(); note(d && d.st || "PASS", name, d && d.detail !== undefined ? d.detail : (typeof d === "string" ? d : "")); }
  catch (e){ note("FAIL", name, String(e && e.message || e).slice(0, 300)); }
}
const must = (ok, msg) => { if (!ok) throw new Error(msg); };
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "worklaude-check-"));

const desk = makeDesk(), P = load(desk);
P.setOS(await desk.os.platform());
let bin = null;

await check("Platform", async () => process.platform + " " + os.release());
await check("Finds the claude command where the installer puts it", async () => {
  bin = await P.findClaude();
  if (WIN) must(bin.toLowerCase() === path.join(os.homedir(), ".local", "bin", "claude.exe").toLowerCase(), "found " + bin);
  return bin;
});
if (!bin){ finish(); }

await check("claude --version runs", async () => {
  const r = await P.runClaude(bin, ["--version"]);
  must(r.code === 0 && /\d+\.\d+/.test(r.out), `code ${r.code}: ${(r.err || r.out).trim().slice(0, 200)}`);
  return r.out.trim();
});
await check("Sign-in check reads claude auth status", async () => {
  const r = await P.runClaude(bin, ["auth", "status"]);
  let st = null; try { st = JSON.parse(String(r.out).trim()); } catch {}
  const signedIn = !!(st && st.loggedIn && (!st.authMethod || st.authMethod === "claude.ai"));
  return `the setup step would show ${signedIn ? "signed in" : "the sign-in step"} (exit code ${r.code}, ${st ? "JSON" : "not JSON: " + String(r.out || r.err).trim().slice(0, 120)})`;
});
await check("The sign-in command's flag exists", async () => {
  const r = await P.runClaude(bin, ["auth", "login", "--help"]);
  must(/--claudeai/.test(r.out + r.err), "auth login --help doesn't mention --claudeai: " + (r.out + r.err).trim().slice(0, 200));
  return "auth login --claudeai";
});
await check("Talking to claude mcp serve settles (no hang)", async () => {
  const t0 = Date.now();
  let res;
  try { const d = await P.remoteTrigger(bin, {action: "list"}); res = `answered, ${((d && d.data) || []).length} routines`; }
  catch (e){ res = "refused: " + String(e && e.message || e).slice(0, 160); }
  const s = Math.round((Date.now() - t0) / 1000);
  must(!/no answer after 60 seconds/.test(res), "it hung for 60 seconds");
  return `${res} (${s} s)`;
});
await check("Text with quotes, &, %, backslashes and new lines arrives unchanged", async () => {
  const echo = path.join(tmp, "echo.js");
  fs.writeFileSync(echo, "process.stdout.write(JSON.stringify(process.argv.slice(2)))");
  const tricky = 'He said "hi" & left; 50% off %PATH% ^caret | pipe\nnew line\ttab C:\\dir\\ end\\ "quoted\\"" trailing\\';
  const r = await P.runClaude(process.execPath, [echo, "-p", "--", tricky]);
  let got = null; try { got = JSON.parse(r.out); } catch {}
  must(got && got[2] === tricky, "got " + JSON.stringify(got));
  return "same text back";
});
if (WIN){
  await check("A .cmd program is refused (why the page only uses claude.exe)", async () => {
    const c = path.join(tmp, "x.cmd"); fs.writeFileSync(c, "@echo hi\r\n");
    let msg = "";
    try { await P.runClaude(c, []); } catch (e){ msg = String(e && e.message || e); }
    must(msg, "it ran");
    return "refused: " + msg.slice(0, 80);
  });
  await check("Very long messages get a clear error instead of a crash", async () => {
    let msg = "";
    try { await P.runClaude(bin, ["-p", "--", "x".repeat(40000)]); } catch (e){ msg = String(e && e.message || e); }
    must(/too long/.test(msg), "got: " + (msg || "it ran"));
    return msg;
  });
  await check("Finds claude.exe on the Path when it's somewhere else (WinGet)", async () => {
    const fakeHome = path.join(tmp, "home"); fs.mkdirSync(fakeHome);
    const was = process.env.PATH;
    process.env.PATH = path.dirname(bin) + ";" + was;
    try {
      const Q = load(makeDesk(fakeHome)); Q.setOS("win32");
      const got = await Q.findClaude();
      must(got.toLowerCase() === bin.toLowerCase(), "found " + got);
      return got;
    } finally { process.env.PATH = was; }
  });
  await check("The sign-in command is valid PowerShell", async () => {
    const t = /const cmd = isWin\(\) \? `([^`]*auth login[^`]*)`/.exec(page);
    must(t, "sign-in command not found in the page");
    const line = t[1].replace(/\$\{(?:cc\.)?bin\}/, bin);
    must(!line.includes("${"), "the sign-in command has a placeholder this check doesn't fill: " + t[1]);
    const f = path.join(tmp, "signin.ps1"); fs.writeFileSync(f, line);
    const r = cp.spawnSync("powershell", ["-NoProfile", "-Command",
      `$e = $null; [void][System.Management.Automation.Language.Parser]::ParseFile('${f}', [ref]$null, [ref]$e); $e.Count`], {encoding: "utf8"});
    must(r.stdout.trim() === "0", "parse errors: " + (r.stdout + r.stderr).trim().slice(0, 200));
    return line.replace(os.homedir(), "%USERPROFILE%");
  });
  await check("Installer and the Path (README says it isn't added)", async () => {
    const r = cp.spawnSync("powershell", ["-NoProfile", "-Command", "[Environment]::GetEnvironmentVariable('Path','User')"], {encoding: "utf8"});
    const added = r.stdout.toLowerCase().includes(path.dirname(bin).toLowerCase());
    return {st: "INFO", detail: added ? "the installer DID add .local\\bin to the user Path" : "not on the user Path, as the README says"};
  });
}
await check("The log copy for other computers comes back unchanged, and changes keep the file's format", async () => {
  const log = "\ufeffdate,company,role,status,notes\r\n2026-12-01,\"Acme, Inc.\",Software Intern,submitted,\"said \"\"hi\"\"\"\r\n" +
    "2026-12-02,Café Ünïcode,Intern — Systems,ready for review,\"two\nlines\"\r\n";
  const body = JSON.stringify({log, outreach: "company,contact_name\nX,Y\n"});
  const gz = await P.gzipB64(body), back = await P.gunzipB64(gz);
  must(back === body, "the copy changed on the way back");
  must((await P.sha256(back)) === (await P.sha256(body)) && (await P.sha256(body)).length === 64, "fingerprints differ");
  const out = P.editText(log, x => x.company === "Café Ünïcode", () => ({status: "submitted"}));
  must(out.changed === 1, "changed " + out.changed + " cells");
  must(out.text.startsWith("\ufeff") && out.text.endsWith("\r\n") && !/[^\r]\n(?!lines)/.test(out.text.replace("two\nlines", "")), "BOM or line endings changed");
  const rows = P.parseCsv(out.text);
  must(rows.length === 2 && rows[1].status === "submitted" && rows[0].company === "Acme, Inc." && rows[0].notes === 'said "hi"' && rows[1].notes === "two\nlines", JSON.stringify(rows));
  must(P.editText(log, () => false, () => ({})).changed === 0, "a change with no matching row changed something");
  return `${body.length} characters -> ${gz.length} compressed, same text back; a change keeps the BOM, line endings and quoting`;
});
await check("A result file with no run link is matched to the run that saved it", async () => {
  const run = (id, from, to) => ({id: "cse_" + id, created_at: from, last_event_at: to, url: "https://claude.ai/code/session_" + id});
  const runs = [run("B", "2026-12-09T17:26:56Z", "2026-12-09T17:33:22Z"), run("A", "2026-12-09T14:59:14Z", "2026-12-09T15:05:34Z")];
  const pick = t => (P.runForFile(runs, {createdTime: t}) || {}).id || "none";
  const got = [pick("2026-12-09T17:33:17Z"), pick("2026-12-09T15:05:23Z"), pick("2026-12-09T16:30:00Z"), pick("2026-12-09T12:00:00Z")].join(" ");
  must(got === "cse_B cse_A none none", "got " + got);
  return got;
});
if (WIN){
  await check("Chrome lookup before opening it (no Windows error box when it's missing)", async () => {
    const t0 = Date.now(), r = await desk.childProcess.exec(P.WIN_HAS_CHROME, {timeout: 10000});
    const fake = P.WIN_HAS_CHROME.split(P.CHROME_KEY).join(P.CHROME_KEY.replace("chrome.exe", "no-such-browser-xyz.exe"));
    const m = await desk.childProcess.exec(fake + ' && start "" no-such-browser-xyz', {timeout: 10000});
    must(m.code !== 0 && Date.now() - t0 < 9000, "a missing browser should fail fast, got code " + m.code);
    return {st: r.code === 0 ? "PASS" : "INFO", detail: (r.code === 0 ? "Chrome found" : "Chrome isn't installed on this computer") + "; a missing one fails in " + (Date.now() - t0) + " ms, no error box"};
  });
}
await check("curl is there", async () => {
  const r = await desk.childProcess.exec(`${P.CURL()} --version`, {timeout: 10000});
  must(r.code === 0, `${P.CURL()} --version exited ${r.code}`);
  return r.stdout.split(/\r?\n/)[0];
});
await check("Company logos download", async () => {
  await P.fetchLogo("github.com");
  const v = store.get("logo:github.com") || "";
  must(v && !v.startsWith("none:"), "no logo saved (" + (v || "nothing") + ")");
  return `${v.length} characters of base64`;
});
await check("Daily quote downloads", async () => {
  const m = /exec\(`\$\{CURL\(\)\} (-sf -m 15 https:\/\/zenquotes\.io\/[^`]*)`/.exec(page);
  must(m, "quote command not found in the page");
  const r = await desk.childProcess.exec(`${P.CURL()} ${m[1]}`, {timeout: 20000});
  let q = null; try { q = JSON.parse(r.stdout); } catch {}
  if (!(Array.isArray(q) && q[0] && q[0].q)) return {st: "WARN", detail: `the quote service didn't answer here (exit ${r.code}); the command itself ran`};
  return "got a quote";
});
await check("Job links: closed jobs are hidden, open pages stay", async () => {
  const one = s => { const i = page.indexOf("\n" + s); return page.slice(i + 1, page.indexOf("\n", i + 1)); };
  const block = s => { const i = page.indexOf("\n" + s); return page.slice(i + 1, page.indexOf("\n}\n", i) + 2); };
  const L = new Function("desk", "CURL", [one("const LINK_OK_RE"), one("const CLOSED_RE"), one("const ENTITIES"), block("function pageText(h){"), one("function curlUrl(u){"),
    one("const linkOk"), block("function curlGet(url){"), block("async function checkLink(u){"), "return {linkOk, curlGet, checkLink, pageText, CLOSED_RE};"].join("\n"))(desk, P.CURL);
  must(!L.linkOk("https://localhost/x") && !L.linkOk("https://192.168.1.1/x") && !L.linkOk("https://printer.local/x") && !L.linkOk("http://jobs.lever.co/a/b")
    && !L.linkOk("https://me@jobs.lever.co/a") && L.linkOk("https://jobs.lever.co/a/b") && L.linkOk("https://jobs.dlr.de/job/K%C3%B6ln-(wmd)/1/"), "local addresses must never be opened, and job links with % or ( must be");
  for (const t of ["Sie können diese Stelle nicht anzeigen, da sie derzeit nicht verfügbar ist.", "Cette offre n’est plus disponible.", "Esta oferta ya no está disponible.",
    "There are currently no open position matching your search", "This job posting has closed."]) must(L.CLOSED_RE.test(t), "a closed job's words weren't spotted: " + t);
  for (const t of ["Die Stelle ist in Teilzeit möglich, Homeoffice ist nicht verfügbar.", "Cette offre est ouverte aux personnes en situation de handicap.", "Apply now. This role closes on 31 January."])
    must(!L.CLOSED_RE.test(t), "an open job's words were read as closed: " + t);
  must(L.pageText('<p>nicht mehr verf&uuml;gbar</p><script>"no longer available"</script>') === "nicht mehr verfügbar", "page words are read wrong");
  const odd = await L.curlGet('https://example.com/worklaude-check?a=%PATH%&b=$HOME&c="x"'); // no shell: nothing in a link is expanded or run
  const gone = await L.checkLink("https://job-boards.greenhouse.io/worklaude-check-no-such-company/jobs/1");
  const missing = await L.checkLink("https://github.com/worklaude-check-no-such-page");
  const ok = await L.checkLink("https://github.com/");
  if (!odd.code && gone === null && missing === null && ok === null) return {st: "WARN", detail: "the sites didn't answer here"};
  must(odd.last.includes("%PATH%") && odd.last.includes("$HOME") && odd.last.includes('"x"'), "a link reached curl changed: " + odd.last);
  must(gone === "dead", "a closed Greenhouse job came back " + gone);
  must(missing === "dead", "a missing page came back " + missing);
  must(ok === "open", "an open page came back " + ok);
  return "closed Greenhouse job and missing page hidden, open page kept, closed words read in 4 languages, links reach curl unchanged";
});
await check("Update check: version.json matches the page and downloads", async () => {
  const v = JSON.parse(fs.readFileSync(path.join(here, "..", "version.json"), "utf8"));
  const k = /const KIT_VERSION = (\d+), KIT_REPO = "([^"]+)"/.exec(page);
  must(k, "KIT_VERSION not found in the page");
  must(v.version === Number(k[1]), `version.json says ${v.version}, the page says ${k[1]}: change them together`);
  const r = await desk.childProcess.exec(`${P.CURL()} -sf -m 10 https://raw.githubusercontent.com/${k[2]}/main/version.json`, {timeout: 15000});
  let x = null; try { x = JSON.parse(r.stdout); } catch {}
  if (!x || typeof x.version !== "number") return {st: "WARN", detail: `both say ${v.version}; GitHub's copy didn't answer here (exit ${r.code})`};
  return `both say ${v.version}; GitHub's copy says ${x.version}`;
});
finish();

function finish(){
  fs.rmSync(tmp, {recursive: true, force: true});
  const failed = results.filter(x => x.st === "FAIL").length;
  if (process.env.GITHUB_STEP_SUMMARY){
    fs.appendFileSync(process.env.GITHUB_STEP_SUMMARY, `### ${process.platform}: ${failed ? failed + " failed" : "all passed"}\n\n| | Check | Detail |\n|---|---|---|\n` +
      results.map(x => `| ${x.st} | ${x.name} | ${String(x.detail).replace(/\|/g, "\\|").replace(/\n/g, " ")} |`).join("\n") + "\n");
  }
  console.log(failed ? `\n${failed} failed` : "\nall passed");
  process.exit(failed ? 1 : 0);
}
