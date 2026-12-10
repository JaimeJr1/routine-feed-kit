#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
find_jobs.py - internship scanner for Worklaude (Python 3.8 or newer, standard library only).
Runs the same on macOS, Windows and Linux.

Every run:
  1. Downloads the public internship lists kept on GitHub that serve the kind of work you asked for and, a
     part each run, sweeps the Greenhouse / Lever / Ashby job boards of the companies you named ("companies"
     in the settings) and of the companies those lists and your application log mention.
  2. Keeps the internships that fit your settings (roles, term, places) and removes everything already in
     your application log, turned down before, or shown in the last 14 days.
  3. Checks each posting through its job board's public API: still open? Then reads its sponsorship,
     citizenship, degree-level and graduation wording against what you said about yourself.
  4. Prints the next batch, with the proof for each posting.

Settings: a JSON file, by default scanner-settings.json next to this script (scanner-settings.example.json
shows every value). All of them are optional. The plain-text ones are your own words, the answers you gave
Worklaude's setup form; the top of each batch says how the scanner read them.

Any field, internships only. The roles you typed are looked for in job titles. Software, hardware, mechanical
and aerospace engineering, and banking and finance also have ready-made title words and lists of their own
(sources_for, FAM). When little in your field is posted where a script can read it, the batch says so with the
numbers ("THIN COVERAGE") and names the companies it could not read, instead of a short list with no reason.

Commands (python3 on macOS and Linux; on Windows:  py -3  or  python):
  python3 find_jobs.py                       next batch: 30 no-sign-in postings + up to 10 that need a sign-in
  python3 find_jobs.py --count 5 --extra 0   5 more (replacements for jobs you turned down)
  python3 find_jobs.py --again               print the last batch again; changes nothing
  python3 find_jobs.py --status              counts only; changes nothing
  python3 find_jobs.py --scan-all            check the whole queue and sweep every board (slow); no batch
  python3 find_jobs.py --settings FILE --data FOLDER    another settings file / folder for what it saves

Where nothing is kept between runs (a cloud run), add --memory FILE. The scanner reads the "SCAN MEMORY"
line of the last run from that file (an empty or missing file is fine) and prints a new line to save.
--done FILE takes the links of jobs already applied to or turned down, one per line: never listed again.

If it prints "RUN AGAIN", run the same command again: it continues where it stopped.
If it prints "NO NETWORK", it could not reach the lists or the job boards; it still prints what it checked earlier.

It only reads public pages. It never signs in, and it never tries to get past a bot check: a site that
refuses is left alone for the rest of the run and its postings are marked for a person to open.
"""
import argparse
import csv
import hashlib
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

# ----------------------------------------------------------------------------- fixed values
RAW = "https://raw.githubusercontent.com/"
FLAG_ONLY = ("vansh", "zapply")       # used for their sponsorship flags, not for links
SOURCE_MAX_AGE = 6 * 3600
SWEEP_MAX_AGE = 24 * 3600
SHOWN_DAYS = 14
KEEP_FRESH = 36 * 3600                # re-check a kept posting after this long
DROP_FRESH = 14 * 86400
OFFLINE_FRESH = 6 * 86400             # with no network, checks this old are still listed (and labelled)
UA = "Mozilla/5.0 (compatible; job-scan/1.0)"   # says plainly that this is a script

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = time.time()


def iso(ts=None, fmt="%Y-%m-%d"):
    return datetime.fromtimestamp(ts if ts is not None else NOW, timezone.utc).strftime(fmt)


MONEY = {"banking", "markets", "finance", "quant"}      # kinds of work the finance list serves
SMALL_LISTS = ("tracker05", "thebargon", "sifter")   # newer lists with few followers: only their links to known job-board sites are used
LEFT_OUT = {}                         # list -> links it had to other sites, which were not used


def sources_for(year, kinds=(), tech=True):
    """The public lists of internships for that year, by kind of work. Every list here was fetched and read before it
    was added. A list that is not there (yet, or any more) is skipped."""
    y, before = str(year), str(year - 1)
    kinds = set(kinds)
    out = [
        ("simplify", RAW + "SimplifyJobs/Summer%s-Internships/dev/.github/scripts/listings.json" % y),   # software, data, hardware, quant, product
        ("vansh", RAW + "vanshb03/Summer%s-Internships/dev/.github/scripts/listings.json" % y),
        ("cooper", RAW + "CO0Oper/Internships-jobs/main/data/postings.json"),                              # internships on company job boards, any field
    ]
    if tech:
        out += [
            ("speedy", RAW + "speedyapply/%s-SWE-College-Jobs/main/README.md" % y),
            ("speedy_intl", RAW + "speedyapply/%s-SWE-College-Jobs/main/INTERN_INTL.md" % y),
            ("zshah", RAW + "zshah101/Automated-List-Of-Summer-%s-and-Fall-%s-Tech-Internships/main/README.md" % (y, before)),
            ("applyguy", RAW + "ApplyGuy/%s-Internships/main/README.md" % y),
            ("zapply", RAW + "zapplyjobs/Internships-%s/main/README.md" % y),
        ]
    if kinds & {"aerospace", "mechanical", "hardware"}:
        out += [
            ("tracker05", RAW + "Tracker05/mechanical-engineering-internships/main/README.md"),
            ("thebargon", RAW + "thebargon/%s-Mechanical-Engineering-Internships/main/README.md" % y),
        ]
    if kinds & MONEY:
        out += [("sifter", RAW + "sifterfinance/finance-internships/main/README.md")]
    return out


# ----------------------------------------------------------------------------- network
_sems = defaultdict(lambda: threading.Semaphore(4))
_sems["workday"] = threading.Semaphore(2)
_sems_guard = threading.Lock()
NET = Counter()
FINAL_URL = {}
BACKED_OFF = set()                    # sites that refused or asked us to slow down: left alone for the rest of the run
STRIKES = Counter()                   # host -> refusals in a row (403 or 429)
MISSED = Counter()                    # host -> requests that got no usable answer
COVER = {"fits": 0, "open": 0, "named": 0, "found": 0, "none": [], "pending": 0, "boards": 0}   # for the coverage lines


def _refused(host, workday):
    """A 403 or 429. Workday is left alone after the first one, any other site after three in a row."""
    with _sems_guard:
        STRIKES[host] += 1
        if STRIKES[host] >= (1 if workday else 3):
            BACKED_OFF.add(host)


def _wait_for(err, attempt):
    """Seconds to wait before the one retry: what the site asks for (Retry-After), at most 6."""
    try:
        asked = float((err.headers or {}).get("Retry-After") or 0)
    except (TypeError, ValueError):
        asked = 0
    return min(6.0, max(1.2 * (attempt + 1), asked))


def fetch(url, accept="application/json", timeout=10, tries=2, limit=16_000_000):
    """Returns (status, bytes). status 0 means the network call itself failed."""
    host = urllib.parse.urlparse(url).netloc
    workday = host.endswith("myworkdayjobs.com")
    if workday:
        tries = 1
    if host in BACKED_OFF:
        NET["left alone"] += 1
        return 429, b""
    with _sems_guard:
        sem = _sems["workday" if workday else host]
    last = (0, b"")
    for i in range(tries):
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept, "Accept-Language": "en-US,en;q=0.8"})
        try:
            with sem:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    body = r.read(limit)
                    FINAL_URL[url] = r.geturl()
                    NET["ok"] += 1
                    STRIKES[host] = 0
                    return r.status, body
        except urllib.error.HTTPError as e:
            last = (e.code, b"")
            if e.code in (429, 500, 502, 503, 504) and i + 1 < tries:
                time.sleep(_wait_for(e, i))
                continue
            if e.code in (404, 410):
                NET["ok"] += 1
                STRIKES[host] = 0
            elif e.code in (403, 429):
                _refused(host, workday)
                MISSED[host] += 1
                if not workday:
                    NET["fail"] += 1
            else:
                NET["fail"] += 1
                MISSED[host] += 1
            return last
        except Exception as e:  # DNS, TLS, timeout, proxy refusal
            if "CERTIFICATE_VERIFY_FAILED" in str(e):
                NET["cert"] += 1
            last = (0, str(e).encode()[:160])
            NET["fail"] += 1
            MISSED[host] += 1
            return last
    return last


# ----------------------------------------------------------------------------- text helpers
TAG = re.compile(r"<(script|style)\b.*?</\1>|<[^>]+>", re.S | re.I)
JUNK = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\U0001F1E6-\U0001F1FF]")
ZERO_WIDTH = re.compile("[\u200b-\u200f\u2060\ufeff\ufe0f\u00ad]")


def plain(s):
    if not s:
        return ""
    s = html.unescape(s)
    s = re.sub(r"<(br|/p|/li|/div|/h\d|/tr)\s*/?>", ". ", s, flags=re.I)
    s = TAG.sub(" ", s)
    s = html.unescape(s)
    return re.sub(r"\s+", " ", s).strip()


def clean_cell(c):
    c = ZERO_WIDTH.sub("", c or "")
    c = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", c)
    c = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", c)
    c = TAG.sub(" ", html.unescape(c))
    c = JUNK.sub(" ", c.replace("**", " ").replace("\u2713", " ").replace("\u2705", " "))
    return re.sub(r"\s+", " ", c).strip(" -|")


def norm_company(c):
    c = re.sub(r"\(.*?\)", " ", (c or "").lower())
    c = re.sub(r"[^a-z0-9&+ ]", " ", c)
    c = re.sub(r"\b(inc|llc|ltd|corp|corporation|co|company|gmbh|plc|the|holdings|group)\b", " ", c)
    return re.sub(r"\s+", " ", c).strip()


STOP = set("""intern internship interns summer spring fall winter autumn 2026 2027 2028 co op coop the of and for in a an
us usa undergrad undergraduate bs ms phd bachelor bachelors masters university student students program programme new grad
college campus early career term month months week weeks remote hybrid onsite hq i ii iii team""".split())


def title_tokens(t):
    out = set()
    for w in re.sub(r"[^a-z0-9+#]", " ", (t or "").lower()).split():
        if w in STOP or len(w) < 2:
            continue
        if len(w) > 5:
            w = re.sub(r"(ing|s)$", "", w)
        out.add(w)
    return frozenset(out)


def same_role(a, b):
    ta, tb = (a if isinstance(a, frozenset) else title_tokens(a)), (b if isinstance(b, frozenset) else title_tokens(b))
    if not ta or not tb:
        return ta == tb
    return len(ta & tb) / float(len(ta | tb)) >= 0.75


def co_match(a, b):
    if not a or not b:
        return False
    if a == b or a.replace(" ", "") == b.replace(" ", ""):
        return True
    return min(len(a), len(b)) >= 5 and (a.startswith(b + " ") or b.startswith(a + " "))


# ----------------------------------------------------------------------------- urls
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


def clean_url(u):
    u = html.unescape((u or "").strip())
    p = urllib.parse.urlparse(u)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
         if not re.match(r"(utm_|ref$|source$|src$|s$|gh_src$|lever-source|trk|embed$)", k, re.I)]
    path = re.sub(r"/(apply|application)/?$", "", p.path)
    return urllib.parse.urlunparse((p.scheme or "https", p.netloc, path, "", urllib.parse.urlencode(q), ""))


def jobkey(url):
    p = urllib.parse.urlparse((url or "").strip())
    host = p.netloc.lower().replace("www.", "")
    parts = [s for s in p.path.split("/") if s]
    q = urllib.parse.parse_qs(p.query)
    if "gh_jid" in q:
        return "gh:" + q["gh_jid"][0]
    if "greenhouse.io" in host:
        if "jobs" in parts and parts.index("jobs") + 1 < len(parts):
            return "gh:" + parts[parts.index("jobs") + 1]
        if "token" in q:
            return "gh:" + q["token"][0]
    if "ashbyhq.com" in host or "lever.co" in host:
        m = re.search(UUID, p.path)
        if m:
            return ("ashby:" if "ashby" in host else "lever:") + m.group(0)
    if "myworkdayjobs.com" in host and parts:
        last = [s for s in parts if s.lower() != "apply"][-1]
        return "wd:%s:%s" % (host.split(".")[0], re.sub(r"-\d+$", "", last.rsplit("_", 1)[-1]).lower())
    if "smartrecruiters.com" in host and len(parts) >= 2:
        return "sr:" + parts[1].split("-")[0]
    if "workable.com" in host and "j" in parts and parts.index("j") + 1 < len(parts):
        return "wk:" + parts[parts.index("j") + 1].lower()
    keep = sorted((k.lower(), v[0]) for k, v in q.items()
                  if re.search(r"(^|_)(id|jid|job|jobid|req|reqid|opportunityid|posting|pid)$", k, re.I))
    while parts and parts[-1].lower() in ("apply", "application", "job"):
        parts.pop()
    return "url:%s/%s%s" % (host, "/".join(parts).lower(), ("?" + urllib.parse.urlencode(keep)) if keep else "")


FORMS = [  # (label, substring of the url, needs a sign-in)
    ("Greenhouse", "greenhouse.io", False), ("Greenhouse", "gh_jid=", False), ("Ashby", "ashbyhq.com", False),
    ("Lever", "lever.co", False), ("SmartRecruiters", "smartrecruiters.com", False), ("Workable", "workable.com", False),
    ("Rippling", "ats.rippling.com", False), ("BambooHR", "bamboohr.com", False), ("Recruitee", "recruitee.com", False),
    ("Teamtailor", "teamtailor.com", False), ("Breezy", "breezy.hr", False), ("Personio", "personio.", False),
    ("Jobvite", "jobvite.com", False), ("Paylocity", "paylocity.com", False), ("Tesla", "tesla.com", False),
    ("Workday", "myworkdayjobs.com", True), ("Oracle", "oraclecloud.com", True), ("Oracle", "careers.oracle.com", True),
    ("iCIMS", "icims", True), ("Taleo", "taleo.net", True), ("SuccessFactors", "successfactors", True),
    ("Eightfold", "eightfold.ai", True), ("UKG", "ultipro.com", True), ("ADP", "adp.com", True),
    ("Dayforce", "dayforcehcm.com", True), ("Amazon", "amazon.jobs", True), ("Apple", "jobs.apple.com", True),
    ("Google", "google.com/about/careers", True), ("Microsoft", "careers.microsoft.com", True),
    ("Meta", "metacareers.com", True), ("Cisco", "careers.cisco.com", True), ("Phenom", "phenompeople", True),
    ("Oleeo", "tal.net", True), ("Yello", "recsolu.com", True),
]


BIG = re.compile(r"^(google|alphabet|waymo|meta|apple|amazon|microsoft|linkedin|github|netflix|nvidia|amd|intel|qualcomm|broadcom|marvell|micron|arm|samsung|sony|lg|bosch|siemens|philips|ibm|oracle|sap|salesforce|slack|adobe|cisco|vmware|dell|hp|hpe|hewlett|lenovo|tesla|spacex|rivian|lucid|ford|gm|general motors|toyota|honda|bmw|volkswagen|mercedes|stellantis|boeing|airbus|lockheed|northrop|raytheon|rtx|l3harris|general dynamics|ge|honeywell|caterpillar|john deere|deere|3m|abb|schneider|emerson|rockwell|texas instruments|analog devices|nxp|infineon|stmicro|asml|applied materials|lam research|kla|western digital|seagate|netapp|pure storage|nutanix|juniper|arista|palo alto networks|fortinet|crowdstrike|zscaler|okta|cloudflare|datadog|snowflake|databricks|mongodb|elastic|splunk|servicenow|workday|intuit|paypal|block|square|stripe|coinbase|robinhood|sofi|affirm|chime|plaid|visa|mastercard|american express|capital one|jpmorgan|jp morgan|goldman|morgan stanley|citi|bank of america|wells fargo|blackrock|fidelity|vanguard|bloomberg|two sigma|citadel|jane street|hudson river|hrt|imc|optiver|drw|jump|akuna|susquehanna|sig|de shaw|d e shaw|point72|millennium|virtu|tower research|uber|lyft|airbnb|doordash|instacart|pinterest|snap|reddit|discord|twitch|spotify|tiktok|bytedance|x|twitter|roblox|epic games|riot|electronic arts|ea|activision|blizzard|unity|nintendo|dropbox|box|zoom|atlassian|asana|notion|figma|canva|shopify|ebay|etsy|wayfair|chewy|zillow|expedia|booking|tripadvisor|duolingo|coursera|hubspot|twilio|gitlab|hashicorp|confluent|palantir|anduril|openai|anthropic|scale ai|cruise|zoox|aurora|nuro|mobileye|motional|verizon|at&t|t mobile|tmobile|comcast|charter|disney|warner|nbcuniversal|paramount|walmart|target|costco|home depot|lowe|nike|pepsico|coca cola|procter|johnson|pfizer|merck|abbvie|medtronic|abbott|intuitive|ge healthcare|siemens healthineers|thermo fisher|accenture|deloitte|pwc|ey|kpmg|capgemini|sopra|infosys|tcs|wipro|cognizant|ericsson|nokia|motorola|garmin|viasat|geico|state farm|progressive|allstate|smartsheet|qualtrics|autodesk|ansys|cadence|synopsys|mathworks|esri|sas|red hat|suse|canonical|akamai|f5|ciena|keysight|teradyne|zebra|trimble|ptc|dassault|thales|safran|leonardo|bae|rolls royce|shell|bp|exxon|chevron|schlumberger|slb|baker hughes|halliburton)(\b|$)")
STARTUP_FORMS = ("Ashby", "Lever", "Workable", "Rippling", "Breezy", "BambooHR", "Greenhouse", "Recruitee", "Teamtailor")


def company_kind(nc, form, log_kind):
    if log_kind:
        return log_kind
    if BIG.search(nc):
        return "larger"
    return "startup" if form in STARTUP_FORMS else "larger"


def form_type(url):
    low = url.lower()
    for label, pat, login in FORMS:
        if pat in low:
            return label, login
    return "Company site", None


# ----------------------------------------------------------------------------- where
US_STATE_NAMES = {
    "alabama": "AL", "alaska": "AK", "arizona": "AZ", "arkansas": "AR", "california": "CA", "colorado": "CO",
    "connecticut": "CT", "delaware": "DE", "florida": "FL", "georgia": "GA", "hawaii": "HI", "idaho": "ID",
    "illinois": "IL", "indiana": "IN", "iowa": "IA", "kansas": "KS", "kentucky": "KY", "louisiana": "LA",
    "maine": "ME", "maryland": "MD", "massachusetts": "MA", "michigan": "MI", "minnesota": "MN",
    "mississippi": "MS", "missouri": "MO", "montana": "MT", "nebraska": "NE", "nevada": "NV",
    "new hampshire": "NH", "new jersey": "NJ", "new mexico": "NM", "new york": "NY", "north carolina": "NC",
    "north dakota": "ND", "ohio": "OH", "oklahoma": "OK", "oregon": "OR", "pennsylvania": "PA",
    "rhode island": "RI", "south carolina": "SC", "south dakota": "SD", "tennessee": "TN", "texas": "TX",
    "utah": "UT", "vermont": "VT", "virginia": "VA", "washington": "WA", "west virginia": "WV",
    "wisconsin": "WI", "wyoming": "WY", "district of columbia": "DC",
}
US_STATES = set(US_STATE_NAMES.values())
US_WORDS = re.compile(r"\b(united states|u\.s\.a?\.?|usa|alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new hampshire|new jersey|new mexico|new york|north carolina|north dakota|ohio|oklahoma|oregon|pennsylvania|rhode island|south carolina|south dakota|tennessee|texas|utah|vermont|virginia|washington|wisconsin|wyoming|san francisco|bay area|nyc|seattle|boston|austin|chicago|los angeles|atlanta|denver|san jose|palo alto|mountain view|sunnyvale|menlo park|redwood city|san diego|pittsburgh|dallas|houston|miami|philadelphia|boulder|raleigh|durham|ann arbor|bellevue|redmond|cupertino|santa clara|irvine|salt lake|minneapolis|detroit|phoenix|nashville|charlotte|baltimore|san mateo|brooklyn|long beach|silicon valley|el segundo|hawthorne|culver city|santa monica|pasadena|oakland|berkeley|fremont|san francisco bay|new england|tri-state)\b", re.I)
UK = re.compile(r"\b(united kingdom|u\.k\.|uk|england|scotland|wales|northern ireland|london|manchester|edinburgh|bristol|oxford|glasgow|leeds|belfast|cambridge, (uk|england|gb|united kingdom))\b", re.I)
# "eu" here means the EU, the EEA and Switzerland. country -> (its names, its cities)
EU_COUNTRIES = {
    "spain": ("spain|españa", "madrid|barcelona|valencia|m[aá]laga|seville|bilbao|zaragoza|vigo|a coru[nñ]a"),
    "germany": ("germany|deutschland", "berlin|munich|m[uü]nchen|hamburg|frankfurt|stuttgart|cologne|k[oö]ln|dresden|karlsruhe|d[uü]sseldorf|nuremberg|n[uü]rnberg|leipzig|hannover|aachen|darmstadt|heidelberg|bonn"),
    "france": ("france", "paris|lyon|toulouse|grenoble|sophia antipolis|nantes|niort|lille|bordeaux|marseille|nice|rennes|strasbourg|montpellier|sophia"),
    "ireland": ("ireland", "dublin|cork|galway"),
    "netherlands": ("netherlands|holland", "amsterdam|rotterdam|eindhoven|delft|utrecht|the hague"),
    "switzerland": ("switzerland", "zurich|z[uü]rich|geneva|lausanne|basel|bern"),
    "sweden": ("sweden", "stockholm|gothenburg|malm[oö]|lund"),
    "denmark": ("denmark", "copenhagen|aarhus"),
    "norway": ("norway", "oslo|trondheim"),
    "finland": ("finland", "helsinki|espoo|tampere|oulu"),
    "poland": ("poland", "warsaw|krak[oó]w|wroc[lł]aw|gda[nń]sk|pozna[nń]"),
    "italy": ("italy|italia", "milan|rome|turin|bologna|padua|florence|naples|genoa|pisa|trieste"),
    "portugal": ("portugal", "lisbon|porto|braga|coimbra"),
    "austria": ("austria", "vienna|graz|linz|salzburg|innsbruck"),
    "belgium": ("belgium", "brussels|leuven|ghent|antwerp"),
    "czechia": ("czechia|czech republic|czech", "prague|brno"),
    "luxembourg": ("luxembourg", ""),
    "estonia": ("estonia", "tallinn"),
    "latvia": ("latvia", "riga"),
    "lithuania": ("lithuania", "vilnius"),
    "romania": ("romania", "bucharest|cluj"),
    "hungary": ("hungary", "budapest"),
    "greece": ("greece", "athens|thessaloniki"),
    "bulgaria": ("bulgaria", "sofia"),
    "croatia": ("croatia", "zagreb"),
    "slovenia": ("slovenia", "ljubljana"),
    "slovakia": ("slovakia", "bratislava"),
    "cyprus": ("cyprus", ""),
    "malta": ("malta", ""),
    "iceland": ("iceland", "reykjavik"),
    "liechtenstein": ("liechtenstein", ""),
}
EU_NAMES = "|".join(names for names, _c in EU_COUNTRIES.values())
EU = re.compile(r"\b(" + "|".join(names + ("|" + cities if cities else "") for names, cities in EU_COUNTRIES.values()) + r")\b", re.I)
CANADA = re.compile(r"\b(canada|toronto|vancouver|montr[eé]al|waterloo|ottawa|calgary|edmonton|ontario|quebec|british columbia)\b", re.I)
OTHER = re.compile(r"\b(india|bangalore|bengaluru|hyderabad|pune|mumbai|chennai|gurgaon|gurugram|noida|delhi|china|shanghai|beijing|shenzhen|hong kong|taiwan|taipei|hsinchu|japan|tokyo|korea|seoul|singapore|malaysia|penang|kuala lumpur|vietnam|philippines|manila|thailand|bangkok|indonesia|jakarta|australia|sydney|melbourne|new zealand|auckland|israel|tel aviv|haifa|ra'anana|herzliya|uae|dubai|abu dhabi|saudi|riyadh|qatar|doha|turkey|t[uü]rkiye|istanbul|egypt|cairo|south africa|nigeria|kenya|mexico|guadalajara|zapopan|brazil|s[aã]o paulo|argentina|buenos aires|colombia|bogot[aá]|chile|costa rica|puerto rico|serbia|belgrade|ukraine|kyiv|armenia|yerevan|pakistan|bangladesh|sri lanka|morocco|casablanca|rabat|oujda|tunisia|tunis|algeria|belarus|minsk|russia|moscow|botswana|ghana|ethiopia|uganda|tanzania|rwanda|senegal|peru|lima|ecuador|uruguay|montevideo|panama|guatemala|venezuela|dominican republic|jamaica|kazakhstan|uzbekistan|azerbaijan|baku|tbilisi|jordan|amman|lebanon|beirut|kuwait|bahrain|oman|nepal|cambodia|myanmar|mongolia|moldova|albania|bosnia|macedonia|montenegro|kosovo|worldwide|global|anywhere|americas|latam|apac|\bbra\b)\b", re.I)
US_ABBR = re.compile(r"\b(SF|LA|NYC|DC|USA|US)\b")
CA_PROV = re.compile(r",\s*(ON|BC|QC|AB|MB|SK|NS|NB)\b")
REG_LABEL = {"us": "US", "unknown": "US", "uk": "UK", "eu": "EU", "ca": "Canada", "other": "this country"}
BAY_AREA = "san francisco|bay area|palo alto|mountain view|sunnyvale|san jose|santa clara|menlo park|redwood city|cupertino|oakland|berkeley|san mateo|fremont|silicon valley"
PLACE_ALIASES = {  # what people type -> what postings say
    "bay area": BAY_AREA, "sf bay area": BAY_AREA, "san francisco bay area": BAY_AREA, "silicon valley": BAY_AREA,
    "sf": r"san francisco|\bsf\b", "nyc": "new york|nyc|brooklyn|manhattan", "new york city": "new york|nyc|brooklyn|manhattan",
    "la": "los angeles", "dc": r"washington,? d\.?c\.?|\bdc\b", "washington dc": r"washington,? d\.?c\.?|\bdc\b",
}


def regions(locs):
    """Which of us / uk / eu / ca / other / unknown a posting's locations are in."""
    out = set()
    for loc in locs or []:
        s = str(loc)
        found = False
        if UK.search(s):
            out.add("uk"); found = True
            s = re.sub(r"northern ireland", " ", s, flags=re.I)
        if EU.search(s):
            out.add("eu"); found = True
        if CANADA.search(s) or CA_PROV.search(s):
            out.add("ca"); found = True
        if OTHER.search(s):
            out.add("other"); found = True
        if not found or US_WORDS.search(s) or US_ABBR.search(s):
            m = re.findall(r"(?:,|-|\s)\s*([A-Z]{2})\b", s)
            if US_WORDS.search(s) or US_ABBR.search(s) or any(x in US_STATES for x in m):
                out.add("us")
            elif re.search(r"remote", s, re.I):
                out.add("us")
            elif not found:
                out.add("unknown")
    return out or {"unknown"}


class Scope(object):
    """The places a person asked for."""

    def __init__(self):
        self.any = True          # no limit on place
        self.remote = False      # remote postings asked for
        self.remote_in = []      # "remote in the EU": (label, regions or None, test or None)
        self.regions = set()     # whole regions: us, uk, eu, ca, other
        self.terms = []          # (label, test(location text), regions it lies in)
        self.cities = []         # regex text of each city typed, used as favorites
        self.read = []           # how the text was read, for the top of the batch

    @property
    def reach(self):
        out = set(self.regions)
        for _label, _test, regs in self.terms:
            out |= regs
        return out


_PLACE_FILL = re.compile(r"\b(anywhere|everywhere|any|all|of|in|the|whole|entire|rest|across|nationwide|area|region|based|around|near|greater|metro|metropolitan|preferably|preferred|ideally|especially|mainly|mostly|also|open to|willing to relocate|relocation|relocate|on-?site|hybrid|jobs?|roles?|positions?|internships?|city|only|but|to|from|within)\b", re.I)
_PLACE_BROAD = re.compile(r"\b(anywhere|everywhere|any|all of|whole|entire|rest of|across|nationwide)\b", re.I)
_PLACE_ANY = re.compile(r"(|country|countries|place|places|location|locations|where|world|worldwide|globe|global(ly)?|international(ly)?|no preference|open|flexible|no limit)")
_PLACE_REGION = (
    (re.compile(r"(united states( america)?|u\.?s\.?a?\.?|america|states|stateside)"), {"us"}, "the whole US"),
    (re.compile(r"(united kingdom|u\.?k\.?|great britain|britain|gb)"), {"uk"}, "the whole UK"),
    (re.compile(r"(europe|european)"), {"eu", "uk"}, "all of Europe"),
    (re.compile(r"(european union|e\.?u\.?|eea|eu/eea|schengen)"), {"eu"}, "the whole EU"),
    (re.compile(r"canada"), {"ca"}, "all of Canada"),
    (re.compile(r"north america"), {"us", "ca"}, "the US and Canada"),
)


def _state_test(name, abbr):
    by_name = re.compile(r"\b%s\b" % re.escape(name), re.I)
    by_abbr = re.compile(r"(?:,|-|\s)\s*%s\b" % abbr)
    return lambda s: bool(by_name.search(s) or by_abbr.search(s))


def parse_places(text):
    """Reads "Where?" as typed ("anywhere in the US, Lisbon", "London, UK or remote", "Texas").
    A whole region, country or US state sets the limit; a city typed next to one that contains it is a favorite."""
    sc = Scope()
    raw = re.sub(r"\(.*?\)", " ", text or "")
    parts = re.split(r"(;|\n|/|\||,|\bor\b|\band\b|&|\+)", raw, flags=re.I)
    found = []                    # [kind, label, test, regions, regex text]
    prev, prev_sep = None, ""
    for i in range(0, len(parts), 2):
        chunk, sep = parts[i].strip(), (parts[i - 1] if i else "")
        if not chunk:
            continue
        broad = bool(_PLACE_BROAD.search(chunk))
        low = re.sub(r"\s+", " ", _PLACE_FILL.sub(" ", chunk.lower())).strip(" .-'")
        item = None
        if re.fullmatch(r"(fully )?remote(ly)?|work from home|wfh", low):
            sc.remote = True
            prev = None
            continue
        m = re.fullmatch(r"(?:fully )?remote(?:ly)?\s+(.+)", low)
        if m:                                # "remote in the EU", "remote in Spain"
            rest, hit = m.group(1), None
            for rx, regs, label in _PLACE_REGION:
                if rx.fullmatch(rest):
                    hit = (label, set(regs), None)
                    break
            if hit is None:
                for country, (names, cities) in EU_COUNTRIES.items():
                    if re.fullmatch(names, rest):
                        crx = re.compile(r"\b(%s)\b" % (names + ("|" + cities if cities else "")), re.I)
                        hit = (country.title(), {"eu"}, (lambda s, crx=crx: bool(crx.search(s))))
                        break
            if hit is None:
                sc.remote = True             # a place this does not know: remote inside the other places typed
            else:
                sc.remote_in.append(hit)
            prev = None
            continue
        if _PLACE_ANY.fullmatch(low):
            if broad or low:
                found.append(["any", "anywhere", None, set(), ""])
            prev = None
            continue
        for rx, regs, label in _PLACE_REGION:
            if rx.fullmatch(low):
                item = ["region", label, None, set(regs), ""]
                break
        if item is None:
            for country, (names, cities) in EU_COUNTRIES.items():
                if re.fullmatch(names, low):
                    crx = re.compile(r"\b(%s)\b" % (names + ("|" + cities if cities else "")), re.I)
                    item = ["country", country.title(), (lambda s, crx=crx: bool(crx.search(s))), {"eu"}, names]
                    break
        if item is None and (low in US_STATE_NAMES or (re.fullmatch(r"[A-Z]{2}", chunk) and chunk in US_STATES)):
            name = low if low in US_STATE_NAMES else next(n for n, a in US_STATE_NAMES.items() if a == chunk)
            item = ["state", name.title(), _state_test(name, US_STATE_NAMES[name]), {"us"}, ""]
        if item is None:
            typed = re.sub(r"^(in |around |near )?(the )?", "", chunk.lower()).strip(" .")
            rx_text = PLACE_ALIASES.get(typed) or PLACE_ALIASES.get(low) or (r"\b%s\b" % re.escape(low))
            crx = re.compile(rx_text, re.I)
            item = ["city", low.title(), (lambda s, crx=crx: bool(crx.search(s))), regions([chunk]) - {"unknown"}, rx_text]
        # "London, UK" or "Austin, Texas": the second part only says where the city is
        if prev is not None and prev[0] == "city" and sep == "," and item[0] in ("region", "country", "state") and not broad:
            if item[0] == "country":
                cities = EU_COUNTRIES[item[1].lower()][1]
                inside = (not prev[3]) or bool(cities and re.search(r"\b(%s)\b" % cities, prev[1], re.I))
            elif item[0] == "state" and chunk == "CA" and prev[3] == {"ca"}:
                inside = True                # "Toronto, CA"
            else:
                inside = (not prev[3]) or prev[3] <= item[3]
            if inside:
                if not prev[3]:
                    prev[3] = set(item[3])
                prev = None
                continue
        found.append(item)
        prev = item
    limits = [f for f in found if f[0] in ("region", "country", "state")]
    if any(f[0] == "any" for f in found) or (not found and not sc.remote and not sc.remote_in):
        sc.any = True
        sc.read.append("anywhere")
    else:
        sc.any = False
        for kind, label, test, regs, _rx in found:
            if kind == "region":
                sc.regions |= regs
                sc.read.append(label)
            elif kind in ("country", "state"):
                sc.terms.append((label, test, regs))
                sc.read.append("all of " + label)
            elif kind == "city":
                wide = sc_covers(limits, label, regs)
                if not wide:
                    sc.terms.append((label, test, regs))
                sc.read.append(label + (" (a favorite)" if wide else ""))
    if sc.remote:
        sc.read.append("remote")
    for label, _regs, _test in sc.remote_in:
        sc.read.append("remote in " + label)
    sc.cities = [f[4] for f in found if f[0] == "city" and f[4]]
    return sc


def sc_covers(limits, label, regs):
    """True when a whole region, country or state that was also typed already contains this city."""
    for kind, _label, test, lregs, _rx in limits:
        if kind == "region" and regs and regs <= lregs:
            return True
        if kind in ("country", "state") and test is not None and test(label):
            return True
    return False


def place_regs(locs):
    """The regions of a posting's locations that lie inside the places asked for. Empty: out of scope."""
    sc = CFG.scope
    out = set()
    for loc in (locs or [""]):
        s = str(loc or "")
        regs = regions([s]) if s.strip() else {"unknown"}
        if sc.any:
            out |= regs
            continue
        hit = regs & sc.regions
        if regs == {"unknown"} and "us" in sc.regions:
            hit = {"unknown"}            # the lists are mostly American: no place named usually means the US
        for _label, test, tregs in sc.terms:
            if test(s):
                hit |= (tregs & regs) or tregs or regs
        if re.search(r"\bremote\b", s, re.I):
            if sc.remote:
                reach = sc.reach
                hit |= (regs & reach) if reach else regs
            for _label, rregs, test in sc.remote_in:
                if test is not None:
                    if test(s):
                        hit |= (rregs & regs) or rregs
                elif regs == {"unknown"} and "us" in rregs:
                    hit |= {"unknown"}
                else:
                    hit |= regs & rregs
        out |= hit
    return out


# ----------------------------------------------------------------------------- which roles
INTERN = re.compile(r"\b(intern(ship)?s?|co-?op|working student|werkstudent|stagiaire|praktik\w*|becari[oa]|pr[aá]cticas|industrial placement|summer (analyst|associate)s?|off[- ]cycle|spring week)\b", re.I)
GRAD_T = re.compile(r"\b(ph\.?d|doctoral|postdoc\w*|mba|master'?s?|ms|m\.s\.?|msc|graduate (student|intern\w*|research\w*)|grad intern\w*)\b", re.I)
PHD_T = re.compile(r"\b(ph\.?d|doctoral|postdoc\w*)\b", re.I)
MS_T = re.compile(r"\b(mba|master'?s?|ms|m\.s\.?|msc|graduate (student|intern\w*|research\w*)|grad intern\w*)\b", re.I)
UG_T = re.compile(r"\b(bs|b\.s\.?|ba|bsc|bachelor'?s?|undergrad(uate)?s?)\b", re.I)
EARLY_T = re.compile(r"\b(freshm[ae]n|first[- ]year|sophomores?|high school|step intern|explore (program|intern))\b", re.I)
FINAL_T = re.compile(r"fin d'[ée]tudes|\bpfe\b|final[- ]year|end[- ]of[- ]stud(y|ies)|\bthesis\b|\btfg\b|\btfm\b|bac ?\+ ?5|abschlussarbeit|masterarbeit|bachelorarbeit|graduation (internship|project)|alternance|apprenti", re.I)
LANG_TITLE = {  # title wording that shows the posting is written in that language
    "de": re.compile(r"werkstudent|praktik|\b[mwfd] ?/ ?[mwfd] ?/ ?[mwfdx]\b|entwickl|studentische", re.I),
    "it": re.compile(r"tirocinio|stagista", re.I),
    "pl": re.compile(r"sta[zż]ysta", re.I),
    "nl": re.compile(r"afstudeer|stagiair\b", re.I),
    "fr": re.compile(r"\bstage\b|stagiaire|développ|ingénieur|\b[fh] ?/ ?[fh]\b|\balternan", re.I),
}
LANG_NAME = {"en": "English", "fr": "French", "es": "Spanish", "de": "German", "it": "Italian", "pt": "Portuguese",
             "nl": "Dutch", "pl": "Polish", "sv": "Swedish"}
FUNDRAISE_T = re.compile(r"^\W*(20\d\d\W+)?(development|advancement) (intern|associate|assistant)|fundrais|donor", re.I)
ENG = re.compile(r"\b(engineer\w*|developer|software|programmer|swe|sde|sdet|firmware|embedded|architect\w*|devops|sre|full[- ]?stack|back[- ]?end|front[- ]?end|research\w*|coding|compilers?|kernel|machine learning|ml|deep learning|computer vision|perception|nlp|llm|robotics|autonomy)\b|\b(software|web|application|applications|app|apps|product|game|technology|systems?|tools?|platform|api|mobile|cloud|ai|ml|it)\s+(development|dev)\b", re.I)
R5_SOFT = re.compile(r"\b(systems?|platform|performance|edge|storage|networking|cloud)\b", re.I)


def _rx(words):
    return re.compile(r"\b(" + words + r")\b", re.I)


# Kinds of work, ready-made. "asks": words in what the person typed that mean this kind. "title": words in a job title.
# "match": the title words that count when this kind was asked for, where "title" is too wide for that.
# "strong": title words that keep a job even when the title also has words of a kind that was not asked for.
# "out": when this kind was not asked for, its title words rule a job out. "also": kinds listed too, lower down.
# "keeps": a title of this kind, when asked for, is ruled out by another kind's words only if they are in the rest
# of the title: "Investment Banking Analyst" stays ("analyst" is a business word too), "Asset Management IT Operations" goes.
# ENGINEERING kinds share words ("hardware", "test"): one asked for is not ruled out by the words of another.
# Any other field needs no entry here: the words the person typed are looked for in the titles (see parse_roles).
TECH = ("software", "systems", "ml", "web")
FAM = {
    "systems": dict(
        asks=_rx(r"systems?|infrastructure|infra|embedded|firmware|kernel|compilers?|distributed|low[- ]level|operating systems?|devops|sre|site reliability|backend|back[- ]end|platform|performance|hpc|gpu|cloud"),
        title=re.compile(r"\b(infrastructure|infra|embedded|firmware|kernel|compilers?|distributed|gpu|hpc|low[- ]latency|on[- ]device|operating systems?|runtime|databases?|virtualization|hypervisor|drivers?|rtos|linux|sre|site reliability|devops|backend|back[- ]end|systems? software|software systems?|(platform|performance|cloud|storage|network\w*) engineer\w*|edge ai)\b", re.I),
        strong=r"firmware|embedded|kernel|compilers?|backend|back[- ]end|devops|sre", out=False),
    "software": dict(
        asks=_rx(r"software|swe|sde|developers?|programm\w+|coding|computer science|cs|full[- ]?stack|tech"),
        title=re.compile(r"\b(software|swe|sde|sdet|developer|programmer|full[- ]?stack|c\+\+|rust|golang|python|java|tools?|api)\b|engineering intern", re.I),
        strong=r"software|developer|swe|sde|sdet|full[- ]?stack|programmer", out=False),
    "ml": dict(
        asks=_rx(r"machine learning|ml|ai|artificial intelligence|deep learning|computer vision|nlp|llm|robotics|autonom\w+|data engineer\w*"),
        title=_rx(r"machine learning|ml|ai|artificial intelligence|llm|deep learning|computer vision|perception|nlp|robotics|autonomy|autonomous|simulation|data engineer\w*|data platform|data infrastructure|research engineer|quant\w* (developer|dev|software|engineer\w*)|trading systems?"),
        strong=r"machine learning|ml|ai|deep learning|computer vision|nlp|llm", out=False),
    "web": dict(
        asks=_rx(r"security|cyber\w*|web|mobile|ios|android|front[- ]?end|qa|test(ing)?|automation"),
        title=_rx(r"security|cyber\w*|network|web|mobile|ios|android|front[- ]?end|automation|test|qa|technical|technology|computer (science|engineering)"),
        strong=r"security|cyber\w*|web|mobile|ios|android|front[- ]?end|qa", out=False),
    "data": dict(
        asks=_rx(r"data scien\w*|data analy\w*|analytics|business intelligence|statistic\w*"),
        title=_rx(r"data analy\w*|business intelligence|analytics|statistic\w*|data scien\w*"), strong=None, out=True),
    "hardware": dict(
        asks=_rx(r"hardware|electrical|electronics?|asic|rtl|fpga|analog|rf|pcb|semiconductors?|chip|circuits?|photonics?|optics|vlsi|ece"),
        title=_rx(r"analog|rf|asic|rtl|circuits?|pcb|optical|optics|photonic\w*|physical design|design verification|ic design|chip design|board design|hardware design|digital design\w*|electrical|electronics?|hardware|dsp|signal processing|laser|semiconductor|silicon|metrology|yield|fab|wafer|lithography"),
        strong=None, out=True),
    "mechanical": dict(
        asks=_rx(r"mechanical|mech ?e|mechatronics?|electromechanical|manufacturing|thermal|structur\w+|automotive"),
        title=_rx(r"mechanical|civil|chemical|materials?|manufacturing|industrial|process engineer\w*|quality|technician|construction|environmental|thermal|structur\w*|propulsion|flight|power systems?|controls? engineer\w*|plc|scada|hvac|substation|utility|nuclear|mining|petroleum|drilling|facilit\w+|field service|electromechanical|mechatronics?|industrialization|safety|avionics|aero\w*|battery|powertrain|packaging|test technician"),
        match=_rx(r"mechanical|mechatronics?|electromechanical|manufacturing|materials?|thermal|structur\w*|fluids?|cfd|fea|composites?|tooling|powertrain|propulsion|avionics|aero\w*|flight|mechanisms?|hvac|cad"),
        strong=None, out=True),
    "aerospace": dict(
        asks=_rx(r"aerospace|aeronautic\w*|astronautic\w*|aviation|aircraft|spacecraft|space|rockets?|propulsion|avionics|flight|satellites?|launch|gnc|aerodynamic\w*|uav|drones?"),
        title=_rx(r"aerospace|aeronautic\w*|astronautic\w*|astrodynamic\w*|aerodynamic\w*|aero|aviation|aircraft|airframe|spacecraft|spaceflight|space (systems?|vehicles?|flight|mission\w*|operations|engineer\w*|sciences?|technolog\w*)|satellites?|rockets?|launch (vehicles?|systems?|operations|engineer\w*|site)|propulsion|avionics|flight|gnc|guidance|orbital|payloads?|uav|uas|drones?|turbomachinery|hypersonic\w*|vehicle (engineer\w*|design|integration|dynamics)|mission (systems?|design|operations|engineer\w*)"),
        strong=None, out=False, also=("mechanical",)),
    "product": dict(
        asks=_rx(r"product manage\w*|pm|apm|program manage\w*|project manage\w*"),
        title=_rx(r"product manage\w*|program manage\w*|project manage\w*"), strong=None, out=True),
    "design": dict(
        asks=_rx(r"ux|ui|product design\w*|graphic design\w*|designer"),
        title=_rx(r"graphic|creative|ux|ui|product design\w*|designer"), strong=None, out=True),
    "quant": dict(
        asks=_rx(r"quant\w*|trading|trader"),
        title=_rx(r"quant\w*|trading|trader"), strong=None, out=False),
    # asked for by their own words only (see CFG.phrases): too mixed to ask for as a whole
    "business": dict(asks=None, strong=None, out=True,
                     title=_rx(r"sales|marketing|hr|human resources|people|recruit\w*|talent|communications?|content|social media|writer|business|strategy|governance|transformation|growth|operations|supply chain|procurement|logistics|customer|support|consult\w*|solutions? (engineer\w*|architect\w*)|analyst|supplier|assistant|work experience")),
    "banking": dict(
        asks=_rx(r"m&a|mergers?|acquisitions?|investment bank\w*|i-?banking|private equity|venture capital|vc|capital markets|leveraged finance|restructuring|corporate finance|corporate development|corp dev|deals?|transactions?|valuations?|summer analyst|buy[- ]?side|sell[- ]?side"),
        title=_rx(r"investment bank\w*|m&a|mergers? (and|&) acquisitions?|mergers|private equity|venture capital|growth equity|capital markets|leveraged finance|restructuring|corporate finance|corporate development|corp dev|transactions? (advisory|services)|deal advisory|financial advisory|strategic advisory|valuations?|summer analysts?|public finance|real estate (investments?|finance|private equity|capital)"),
        strong=None, out=False, keeps=True, also=("markets",)),
    "markets": dict(
        asks=_rx(r"equity research|sales (and|&) trading|asset management|hedge funds?|investing|investments?|portfolio management|fixed income|global markets"),
        title=_rx(r"equity research|sales (and|&) trading|(?<!digital )asset management|investment (analyst|associate|intern\w*|management|research|strategy|team|professional)s?|investments|investing|investors?|portfolio management|private credit|fixed income|global markets|hedge funds?|ventures"),
        strong=None, out=False, keeps=True),
    "finance": dict(asks=_rx(r"finance|financial|accounting|accountant|audit|tax|treasury|fp&a|actuar\w*|controller"), strong=None, out=True, keeps=True,
                    title=_rx(r"finance|financial|accounting|accountant|audit|tax|risk|actuar\w*|annuit\w*|underwrit\w*|investment|banking|wealth|equity research|economist")),
    "legal": dict(asks=None, strong=None, out=True, title=_rx(r"legal|counsel|paralegal|policy|compliance")),
    "science": dict(asks=None, strong=None, out=True, title=_rx(r"biolog\w*|chemist\w*|clinical|nurs\w*|pharma\w*|geolog\w*")),
    "research": dict(asks=None, strong=None, out=True, title=_rx(r"research scientist|research assistant")),
}
CAT_FAMILY = (("product", "product"), ("hardware", "hardware"), ("quant", "quant"), ("software", "software"),
              # the headings the mechanical and finance lists sort their rows under
              ("aerospace", "aerospace"), ("mechanical", "mechanical"), ("manufacturing", "mechanical"), ("design & cad", "mechanical"),
              ("test & quality", "mechanical"), ("structures", "mechanical"), ("robotics", "mechanical"), ("automotive", "mechanical"),
              ("thermal", "mechanical"), ("general engineering", "mechanical"),
              ("investment banking", "banking"), ("corporate finance", "banking"),
              ("sales & trading", "markets"), ("equity research", "markets"), ("asset management", "markets"),
              ("accounting", "finance"), ("credit", "finance"), ("wealth", "finance"), ("risk", "finance"))
ENGINEERING = ("hardware", "aerospace", "mechanical")
PRESETS = {"tech": TECH, "engineering": ENGINEERING, "finance": ("banking", "markets", "finance")}
ROLE_NOUNS = _rx(r"analysts?|associates?|research|strategy|sales|support|assistant")      # in titles of every field
LOOSE_STOP = set("""analyst analysis associate manager management assistant specialist coordinator senior lead staff
business development operations research design data product project technical general global services service systems
system support science sciences studies public international digital strategy""".split())
ROLE_STOP = set("""intern internship interns internships summer spring fall winter autumn co op coop the of and for in a an
engineering engineer engineers job jobs role roles position positions work entry level junior part full time paid
student students graduate new grad undergrad undergraduate program programme placement trainee or any""".split())


def phrase_hit(title):
    """True when the title has every word of one of the roles the person typed."""
    toks = re.sub(r"[^a-z0-9+#&]", " ", (title or "").lower()).split()
    return any(all(any(t.startswith(stem) for t in toks) for stem in stems) for stems in CFG.phrases)


def loose_hit(title):
    """True when the title has one telling word of a typed role that fits none of the ready-made kinds of work."""
    toks = re.sub(r"[^a-z0-9+#&]", " ", (title or "").lower()).split()
    return any(t.startswith(stem) for stem in CFG.loose for t in toks)


def role_score(title, cat=""):
    """0 = not a role to list. 1.5-5 = how close it is to the work the person asked for."""
    c = CFG
    t = title or ""
    direct = bool(c.phrases) and phrase_hit(t)
    strong = direct or bool(c.strong and c.strong.search(t))
    if FUNDRAISE_T.search(t) and not direct:
        return 0
    cl = (cat or "").lower()
    catfam = next((fam for start, fam in CAT_FAMILY if cl.startswith(start)), "")
    base, fam = 0, ""
    for name, score in c.want:
        if (FAM[name].get("match") or FAM[name]["title"]).search(t):
            base, fam = score, name
            break
    loose = bool(c.loose) and not base and loose_hit(t)
    # a row that a list files under a kind of work asked for by name stays in whatever its title says
    mine = bool(catfam) and catfam not in TECH and catfam in c.want_names
    if fam and FAM[fam].get("keeps") and not mine and c.out:
        rest = t
        for name in c.want_names:
            if FAM[name].get("keeps"):
                rest = FAM[name]["title"].sub(" ", rest)
        mine = not c.out.search(ROLE_NOUNS.sub(" ", rest))
    if c.out_soft and c.out_soft.search(t) and not strong:
        return 0
    if c.out and c.out.search(t) and not strong and not mine and not loose:
        if fam not in ENGINEERING or (c.out_rest and c.out_rest.search(t)):
            return 0
    if catfam == "product" and "product" not in c.want_names and not direct:
        return 0
    if catfam == "hardware" and not (c.want_names & set(ENGINEERING)) and not strong:
        return 0
    if catfam == "quant" and not (c.want_names & MONEY) and not direct and not (c.tech and re.search(r"software|engineer|developer|systems", t, re.I)):
        return 0
    if c.sys_score and R5_SOFT.search(t):
        base = c.sys_score if (strong or base == c.sys_score) else max(base, c.sys_score - 2)
        fam = fam or "systems"
    if not base and catfam and catfam in c.want_names and (catfam == "software" or catfam not in TECH):
        base, fam = 1.5, catfam
    if base and fam in TECH and not ENG.search(t):
        base -= 1.5
    if direct:
        base = max(base, 5)
    if not base and loose:
        base = 2
    return base if base >= 1.5 else 0


def term_of(rec):
    """(ok, label)"""
    c = CFG
    terms = [x for x in (rec.get("terms") or []) if x and x != "N/A"]
    t = (rec.get("title") or "").lower()
    years = set(re.findall(r"\b(20\d\d)\b", t))
    if terms:
        good = [x for x in terms if x.strip().lower() in c.terms_low]
        return (True, good[0]) if good else (False, terms[0])
    if years and not (years & c.term_years):
        return False, "/".join(sorted(years))
    seasons = set(s.replace("autumn", "fall") for s in re.findall(r"\b(summer|spring|winter|fall|autumn)\b", t))
    if seasons and not (seasons & c.term_seasons):
        return False, sorted(seasons)[0].title()
    hit = next((s for s in ("summer", "spring", "winter", "fall") if s in seasons and s in c.term_seasons), None)
    year = min(years & c.term_years) if (years & c.term_years) else None
    return True, ("%s %s" % (hit.title(), year) if hit and year else "not stated")


# ----------------------------------------------------------------------------- settings
class Cfg(object):
    """What the scanner knows about the person, worked out from the settings file by configure()."""


CFG = Cfg()
MY_WORDS = {  # very common words of each language, to tell what a posting is written in
    "en": ("the", "and", "with", "for", "you", "our", "will", "are"),
    "fr": ("les", "des", "pour", "avec", "vous", "nous", "une", "est", "dans"),
    "es": ("los", "las", "para", "con", "una", "que", "por", "del", "nuestro"),
    "de": ("und", "der", "die", "das", "mit", "für", "wir", "sie", "ist", "eine"),
    "it": ("che", "per", "con", "una", "gli", "della", "sono", "nel", "alla"),
    "pt": ("para", "com", "uma", "que", "dos", "não", "você", "nossa", "são"),
    "nl": ("het", "een", "van", "voor", "met", "bij", "wij", "zijn", "naar"),
    "pl": ("oraz", "dla", "jest", "nie", "się", "przy", "nasz", "pracy", "lub"),
    "sv": ("och", "att", "för", "med", "som", "är", "vi", "till", "eller"),
}
_LANG_ASKS = (("en", r"english|ingl[eé]s|anglais"), ("fr", r"french|fran[cç]ais"), ("es", r"spanish|espa[nñ]ol|castellano"),
              ("de", r"german|deutsch"), ("it", r"italian|italiano"), ("pt", r"portuguese|portugu[eê]s"),
              ("nl", r"dutch|nederlands"), ("pl", r"polish|polski"), ("sv", r"swedish|svenska"))
_NO = re.compile(r"\b(no|not|don'?t|doesn'?t|won'?t|never|none|without|n/?a|nope)\b")
_YES = re.compile(r"\b(yes|yep|yeah|need|needs|needed|require|requires|required|will|do|would)\b")
_REG_WORDS = {
    "us": re.compile(r"\b(u\.?s\.?a?\.?|united states|america|american|stateside)\b"),
    "uk": re.compile(r"\b(u\.?k\.?|united kingdom|britain|british|england)\b"),
    "eu": re.compile(r"\b(e\.?u\.?|europe\w*|eea|schengen|" + EU_NAMES + r")\b"),
    "ca": re.compile(r"\b(canada|canadian)\b"),
}
_EU_PEOPLE = re.compile(r"\b(spanish|portuguese|german|french|italian|irish|dutch|swedish|danish|finnish|polish|austrian|belgian|czech|greek|hungarian|romanian|bulgarian|croatian|slovenian|slovak|estonian|latvian|lithuanian|luxembourg\w*|maltese|cypriot|norwegian|icelandic|swiss|european|e\.?u\.?|" + EU_NAMES + r")\b")
_US_VISA = re.compile(r"\b(f-?1|j-?1|h-?1b|opt|cpt|stem opt)\b")
_MONTHS = {"jan": ("winter", "spring"), "feb": ("winter", "spring"), "mar": ("spring",), "apr": ("spring",), "may": ("summer",),
           "jun": ("summer",), "jul": ("summer",), "aug": ("summer",), "sep": ("fall",), "oct": ("fall",), "nov": ("fall",), "dec": ("winter",)}


def _home(text):
    """Regions whose passport or permanent status the text names."""
    low = (text or "").lower()
    out = set()
    if re.search(r"\b(u\.?s\.?a?\.?|united states|american)\b", low):
        out.add("us")
    if _EU_PEOPLE.search(low):
        out.add("eu")
    if re.search(r"\b(british|u\.?k\.?|united kingdom|english|scottish|welsh)\b", low):
        out.add("uk")
    if re.search(r"\b(irish|ireland)\b", low):
        out |= {"eu", "uk"}           # Irish citizens can also work in the UK
    if re.search(r"\bcanad(a|ian)\b", low):
        out.add("ca")
    return out


def parse_sponsorship(spons="", allowed="", status="", citizenship=""):
    """Reads the work-authorization answers as typed. Returns (needs, us_citizen, us_person).
    needs: region -> True (needs sponsorship there), False (does not) or None (not said)."""
    needs = {"us": None, "uk": None, "eu": None, "ca": None, "other": None}
    us_citizen = None
    us_person = False
    low_status = (status or "").lower()
    if _US_VISA.search(low_status) or _US_VISA.search((allowed or "").lower()):
        needs["us"] = True
    if re.search(r"green card|permanent resident|\blpr\b", low_status + " " + (allowed or "").lower()):
        needs["us"], us_person = False, True
    if (citizenship or "").strip():
        home = _home(citizenship)
        us_citizen = "us" in home
        for reg in home:
            needs[reg] = False
    for clause in re.split(r"[,;.\n]|\band\b|\bbut\b", (allowed or "").lower()):
        if not clause.strip() or _US_VISA.search(clause) or re.search(r"\bvisa\b|sponsor", clause):
            continue
        said_no = bool(_NO.search(clause))
        for reg, rx in _REG_WORDS.items():
            if rx.search(clause):
                needs[reg] = True if said_no else False
                if reg == "us" and "citizen" in clause and not said_no:
                    us_citizen = True
    bare = None
    cur = None
    for clause in re.split(r"[,;.\n]|\bbut\b|\band\b", (spons or "").lower()):
        if not clause.strip():
            continue
        pol = False if _NO.search(clause) else True if _YES.search(clause) else None
        regs = [reg for reg, rx in _REG_WORDS.items() if rx.search(clause)]
        if pol is not None:
            cur = pol
        if regs and re.search(r"\bonly\b", clause) and pol is not False:
            for reg in needs:
                needs[reg] = reg in regs
            bare = None
            continue
        if regs and cur is not None:
            for reg in regs:
                needs[reg] = cur
            bare = None
        elif pol is not None and not regs:
            bare = pol
    if bare is True:
        for reg in needs:
            if needs[reg] is None:
                needs[reg] = True
    elif bare is False:
        for reg in needs:
            needs[reg] = False
    if us_citizen:
        us_person = True
    return needs, us_citizen, us_person


def parse_terms(text):
    """"Summer 2027", "June 2027, 12 weeks" -> ["Summer 2027"]"""
    low = (text or "").lower()
    out = []
    for m in re.finditer(r"\b(summer|spring|winter|fall|autumn)\s*(?:of\s+)?'?(20\d\d)\b", low):
        out.append("%s %s" % (m.group(1).replace("autumn", "fall").title(), m.group(2)))
    for m in re.finditer(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(20\d\d)\b", low):
        year = int(m.group(2)) + (1 if m.group(1) == "dec" else 0)
        for season in _MONTHS[m.group(1)]:
            out.append("%s %d" % (season.title(), year))
    seen = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return seen


def parse_languages(text):
    """Languages named as ones the person can read (not "basic" ones). English is always kept."""
    out = {"en"}
    for chunk in re.split(r"[,;\n/]|\band\b", (text or "").lower()):
        if re.search(r"basic|beginner|\ba[12]\b|elementary|learning|a little|some\b", chunk):
            continue
        for code, names in _LANG_ASKS:
            if re.search(r"\b(%s)\b" % names, chunk):
                out.add(code)
    return out


_AVOID_FILL = re.compile(r"\b(companies|company|firms?|employers?|roles?|jobs?|positions?|internships?|work|anything|any|related|types?|kinds?|of|industry|sector|the|a|an|no|not|non|that|which|are|is|in|at|with|for|like|such as|etc|please|avoid|nothing|particular|none)\b")


def parse_avoid(text):
    """"Acme, defense companies, unpaid" -> ["acme", "defense", "unpaid"]"""
    out = []
    for chunk in re.split(r"[,;\n/|]|\band\b|\bor\b", text or "", flags=re.I):
        c = _AVOID_FILL.sub(" ", re.sub(r"\(.*?\)", " ", chunk.lower()))
        c = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9&+ .'-]", " ", c)).strip(" .-'")
        if len(c) >= 3 and c not in out:
            out.append(c)
    return out


def _stems(words):
    return [w[:5] if len(w) >= 8 else w[:4] if len(w) >= 6 else w for w in words]


def parse_roles(text, focus=None, include=None):
    """Reads "What job are you applying for?". Returns (want, phrases, asked, typed, loose): want is [(kind of work, points)],
    phrases the typed roles as word stems (a title with every word of one is a direct hit), asked the kinds named in the
    person's own words, typed those roles as written, loose the telling words of typed roles that fit no ready-made kind
    (a title with any one of them is listed too, lower down)."""
    asked, phrases, typed, loose = [], [], [], []
    for chunk in re.split(r"[,;\n/|]|\band\b|\bor\b", (text or "").lower()):
        chunk = chunk.strip()
        if not chunk:
            continue
        hits = [name for name in FAM if FAM[name]["asks"] is not None and FAM[name]["asks"].search(chunk)]
        tech = [n for n in hits if n in TECH]
        if tech:
            first = min(tech, key=lambda n: FAM[n]["asks"].search(chunk).start())
            for n in [first] + tech:
                if n not in asked:
                    asked.append(n)
            continue
        for n in hits:
            if n not in asked:
                asked.append(n)
        words = [w for w in re.sub(r"[^a-z0-9+#&]", " ", chunk).split() if w not in ROLE_STOP and not re.fullmatch(r"20\d\d", w)]
        stems = _stems(words)
        if stems and stems not in phrases:
            phrases.append(stems)
            typed.append(" ".join(words))
        if not hits and len(words) >= 2:
            loose += [st for w, st in zip(words, stems) if len(w) >= 5 and w not in LOOSE_STOP and st not in loose]
    for item in include or []:        # exact words to look for in titles
        words = re.sub(r"[^a-z0-9+#&]", " ", str(item).lower()).split()
        if words and _stems(words) not in phrases:
            phrases.append(_stems(words))
            typed.append(" ".join(words))
    if focus:
        asked = []
        for n in focus:
            asked += [m for m in PRESETS.get(n, (n,)) if m in FAM and m not in asked]
    if not asked and not phrases:
        asked = ["software"]          # nothing typed: software internships
    want = []
    tech = [n for n in asked if n in TECH]
    if tech:
        order = tech + ([] if focus else [n for n in TECH if n not in tech])
        want = [(n, max(2, 5 - i)) for i, n in enumerate(order)]
    other = [n for n in asked if n not in TECH]
    want += [(n, 3 if tech else 4 if i == 0 else 3.5) for i, n in enumerate(other)]   # a title with the typed words themselves gets 5
    for n in other:
        for m in FAM[n].get("also", ()):
            if m not in [x for x, _p in want]:
                want.append((m, 2))
    return want, phrases, asked, typed, loose


def configure(settings=None, today=None):
    """Works out CFG from the settings (a dict, see scanner-settings.example.json)."""
    global CFG
    s = dict(settings or {})
    c = Cfg()
    now = today or datetime.now(timezone.utc)
    txt = lambda k: str(s.get(k) or "").strip()
    c.read = []

    # graduation and degree
    c.grad_year = None
    if str(s.get("grad_year") or "").strip().isdigit():
        c.grad_year = int(s["grad_year"])
    else:
        m = re.search(r"\b(20\d\d)\b", txt("graduation"))
        c.grad_year = int(m.group(1)) if m else None
    study = (txt("degree") + " ; " + txt("year_of_study")).lower()
    c.degree = txt("degree_level").lower() or ("phd" if re.search(r"ph\.?d|doctora", study) else "masters" if re.search(r"master|\bm\.?s\.?c?\b|\bmba\b|\bm\.?eng\b|graduate student|postgrad", study) else "undergrad")
    c.early = bool(re.search(r"first|1st|fresh|second|2nd|sophomore", txt("year_of_study").lower()))

    # terms
    terms = [str(x).strip() for x in (s.get("terms") or []) if str(x).strip()] if isinstance(s.get("terms"), list) else parse_terms(txt("terms"))
    if not terms:
        terms = parse_terms(txt("start")) or parse_terms(txt("roles"))
    own_terms = bool(terms)
    if not terms:
        year = now.year + (1 if now.month >= 7 else 0)
        terms = ["Summer %d" % year, "Spring %d" % year, "Winter %d" % year]

    def set_terms(terms):
        c.terms = terms
        c.terms_low = set(t.lower() for t in terms)
        c.term_years = set(re.findall(r"20\d\d", " ".join(terms)))
        c.term_seasons = set(re.findall(r"summer|spring|winter|fall", " ".join(terms).lower()))
    set_terms(terms)
    c.year = max(int(y) for y in c.term_years) if c.term_years else now.year
    c.final_year = bool(c.grad_year and c.grad_year <= c.year)

    # work authorization
    c.needs, c.us_citizen, c.us_person = parse_sponsorship(txt("sponsorship"), txt("work_authorization"), txt("visa_status"), txt("citizenship"))
    ns = s.get("needs_sponsorship")
    if isinstance(ns, bool):
        c.needs = dict((reg, ns) for reg in c.needs)
    elif isinstance(ns, dict):
        for reg, v in ns.items():
            if str(reg).lower() in c.needs and (v is None or isinstance(v, bool)):
                c.needs[str(reg).lower()] = v
    if isinstance(s.get("us_citizen"), bool):
        c.us_citizen = s["us_citizen"]
        c.us_person = c.us_person or c.us_citizen
        if c.us_citizen:
            c.needs["us"] = False
    if isinstance(s.get("us_permanent_resident"), bool) and s["us_permanent_resident"]:
        c.us_person = True
        c.needs["us"] = False
    c.strict = set(str(x).lower() for x in (s.get("sponsorship_must_be_stated_in") or []) if str(x).lower() in c.needs)
    c.matters = any(v is not False for v in c.needs.values())    # sponsorship wording matters somewhere

    # languages
    if isinstance(s.get("reads"), list) and s["reads"]:
        c.reads = set(str(x).lower()[:2] for x in s["reads"]) & set(MY_WORDS) or None
    else:
        c.reads = parse_languages(txt("languages")) if txt("languages") else None

    # what to leave out
    c.never = [str(x).strip().lower() for x in (s.get("never_companies") or []) if str(x).strip()]
    c.avoid = [(term, re.compile(r"\b%s\b" % re.escape(term), re.I)) for term in parse_avoid(txt("avoid")) if not re.fullmatch(r"start-?ups?|unpaid", term)]
    c.avoid_startups = bool(re.search(r"\bstart-?ups?\b", txt("avoid").lower()))

    # places
    c.scope = parse_places(txt("locations"))
    favs = [PLACE_ALIASES.get(str(x).strip().lower()) or re.escape(str(x).strip().lower()) for x in (s.get("favorite_places") or []) if str(x).strip()]
    favs += c.scope.cities
    c.favorite = re.compile("|".join(favs), re.I) if favs else None
    # languages the person reads but would rather see lower in the list: postings with a title in one of them
    c.lower = [str(x).lower()[:2] for x in s["lower_languages"]] if isinstance(s.get("lower_languages"), list) else []

    # roles
    focus = [str(x).lower() for x in s.get("role_focus")] if isinstance(s.get("role_focus"), list) and s.get("role_focus") else None
    include = [str(x) for x in s["role_include"] if str(x).strip()] if isinstance(s.get("role_include"), list) else None
    c.want, c.phrases, asked, typed, c.loose = parse_roles(txt("roles"), focus, include)
    c.role_exclude = [(str(x).strip().lower(), re.compile(r"\b%s\b" % re.escape(str(x).strip().lower()), re.I))
                      for x in (s["role_exclude"] if isinstance(s.get("role_exclude"), list) else []) if str(x).strip()]
    named = s.get("companies")
    if isinstance(named, str):
        named = re.split(r"[,;\n]", named)
    c.companies = [str(x).strip() for x in (named if isinstance(named, list) else []) if str(x).strip()][:60]
    c.want_names = set(n for n, _p in c.want)
    c.tech = any(n in TECH for n in c.want_names)
    # outside software, how close a title is to the typed role counts double: a close older posting goes above a wider new one
    c.role_weight = 1 if c.tech else 2
    c.sys_score = dict(c.want).get("systems", 0)
    strong = []
    if c.tech:
        tech_strong = [FAM["systems"]["strong"], FAM["software"]["strong"]]
        if c.want[0][0] in ("ml", "web"):
            tech_strong.append(FAM[c.want[0][0]]["strong"])
        strong.append(r"\b(?:%s)\b" % "|".join(tech_strong))
    c.strong = re.compile("|".join(strong), re.I) if strong else None
    outs = [FAM[n]["title"].pattern for n in FAM if FAM[n]["out"] and n not in c.want_names]
    if c.want_names and c.want_names <= {"banking", "markets", "finance"}:
        outs.append(r"\b(?:technology|engineer\w*|developers?)\b")      # a bank's technology internships are another job
    c.out = re.compile("|".join(outs), re.I) if outs else None
    rest = [FAM[n]["title"].pattern for n in FAM if FAM[n]["out"] and n not in c.want_names and n not in ENGINEERING]
    c.out_rest = re.compile("|".join(rest), re.I) if rest else None
    # software was not asked for: software titles are out too, whatever else they say
    c.out_soft = None if c.tech else re.compile(r"\b(?:%s|%s)\b" % (FAM["systems"]["strong"], FAM["software"]["strong"]), re.I)
    # banks hire the interns of the summer before graduation more than a year ahead
    if not own_terms and c.grad_year and (c.want_names & MONEY) and c.grad_year - 1 > c.year:
        set_terms(c.terms + ["Summer %d" % (c.grad_year - 1)])
    c.sources = sources_for(c.year, c.want_names, c.tech)

    # batch
    def num(key, default, low, high):
        try:
            return max(low, min(high, type(default)(s.get(key, default))))
        except (TypeError, ValueError):
            return default
    c.count = num("count", 30, 1, 200)
    c.extra = num("extra", 10, 0, 100)
    c.startup_share = num("startup_share", 0.5, 0.0, 1.0)
    c.applications_csv = txt("applications_csv")

    # how it was read, in plain words
    label = lambda r: "elsewhere" if r == "other" else REG_LABEL[r]
    yes = [label(r) for r in ("us", "uk", "eu", "ca", "other") if c.needs[r] is True]
    no = [label(r) for r in ("us", "uk", "eu", "ca", "other") if c.needs[r] is False]
    if len(no) == 5:
        spons = "no, nowhere"
    elif len(yes) == 5:
        spons = "yes, everywhere"
    else:
        spons = "; ".join((["yes in " + ", ".join(yes)] if yes else []) + (["no in " + ", ".join(no)] if no else [])) or "not said"
        if (yes or no) and any(v is None for v in c.needs.values()):
            spons += "; not said for the rest"
    roles = ", ".join([n for n, _p in c.want] + ["titles with \"%s\"" % t for t in typed]) or "software"
    if c.loose:
        roles += " (a title with only part of a typed role is listed too, lower down)"
    c.read = [
        "roles: " + roles,
        "terms: " + ", ".join(c.terms),
        "places: " + (", ".join(c.scope.read) or "anywhere"),
        "sponsorship needed: " + spons,
        "US citizen: " + {True: "yes", False: "no", None: "not said"}[c.us_citizen],
        "graduation: " + (str(c.grad_year) if c.grad_year else "not said") + (", " + c.degree if c.degree != "undergrad" else ""),
        "reads: " + (", ".join(LANG_NAME[x] for x in sorted(c.reads)) if c.reads else "not said (no posting is left out for its language)"),
    ]
    if c.never or c.avoid or c.avoid_startups or c.role_exclude:
        c.read.append("left out: " + ", ".join(c.never + [t for t, _r in c.avoid] + [t for t, _r in c.role_exclude] + (["startups"] if c.avoid_startups else [])))
    if c.lower:
        c.read.append("listed lower: titles in " + ", ".join(LANG_NAME.get(x, x) for x in c.lower))
    if c.companies:
        c.read.append("companies named: %d" % len(c.companies))
    # checks saved under other answers about the person are done again
    about = json.dumps([sorted(c.needs.items(), key=str), c.us_citizen, c.us_person, sorted(c.strict), c.grad_year, c.degree, sorted(c.reads or []), sorted(c.scope.read)], default=str)
    c.fp = hashlib.sha1(about.encode("utf-8")).hexdigest()[:8]
    CFG = c
    return c


configure({})


# ----------------------------------------------------------------------------- sources
LINK = re.compile(r'href="([^"]+)"|\]\((https?://[^)\s]+)\)')
SKIP_HOSTS = ("imgur.com", "applyguy.ai", "simplify.jobs", "github.com", "shields.io", "zapply.jobs", "bingocareer.com",
              "wobo.ai", "useno.app", "githubusercontent.com", "discord.gg", "linkedin.com", "softwarejobs.dev")


def parse_age(cells):
    for c in reversed(cells):
        raw = clean_cell(c)
        low = raw.lower()
        m = re.fullmatch(r"(\d+)\s*(m|min|h|hr|d|w|mo)", low)
        if m:
            n = int(m.group(1))
            return NOW - {"m": 0, "min": 0, "h": 0, "hr": 0, "d": n, "w": 7 * n, "mo": 30 * n}[m.group(2)] * 86400
        if low in ("today", "new"):
            return NOW
        if low == "yesterday":
            return NOW - 86400
        try:
            return datetime.strptime(raw, "%b %d, %Y").replace(tzinfo=timezone.utc).timestamp()
        except ValueError:
            pass
    return None


def rec(company, title, locs, url, posted, src, **kw):
    d = {"company": clean_cell(company), "title": clean_cell(title), "locs": [clean_cell(x) for x in locs if x],
         "url": clean_url(url), "posted": posted, "src": [src], "terms": [], "cat": "", "spons": "", "degrees": []}
    d.update(kw)
    return d


def parse_source(name, body):
    """Returns (records, flags). flags: [(norm_company, title_tokens_list, flag)]"""
    recs, flags = [], []
    text = body.decode("utf-8", "replace")
    if name in ("simplify", "vansh"):
        for x in json.loads(text):
            if not x.get("active") or not x.get("is_visible", True):
                continue
            sp = x.get("sponsorship") or ""
            if name == "vansh":
                if sp and sp != "Other":
                    flags.append((norm_company(x.get("company_name")), sorted(title_tokens(x.get("title"))), sp))
                continue
            recs.append(rec(x.get("company_name"), x.get("title"), x.get("locations") or [], x.get("url"),
                            x.get("date_posted"), name, terms=x.get("terms") or [], cat=x.get("category") or "",
                            spons=sp if sp != "Other" else "", degrees=x.get("degrees") or []))
    elif name == "cooper":
        for x in json.loads(text):
            try:
                ts = datetime.strptime(x.get("posted") or "", "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
            except ValueError:
                ts = None
            recs.append(rec(x.get("company"), x.get("title"), [x.get("location")], x.get("url"), ts, name))
    elif name in SMALL_LISTS:
        term, take = [], name != "sifter"
        for line in text.splitlines():
            if line.startswith("#"):
                head = line.strip("# ").lower()
                m = re.search(r"\b(summer|spring|winter|fall) (20\d\d)\b", head)
                term = ["%s %s" % (m.group(1).title(), m.group(2))] if m else []
                if name == "sifter":      # its other headings repeat these rows, or hold full-time jobs
                    take = "internship" in head and not head.startswith("open to")
                continue
            if not take or not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if name == "sifter":          # Firm | Role (link) | Location | Area | Class of | Apply by
                links = [x or y for x, y in LINK.findall(cells[1])] if len(cells) == 6 else []
                if links:
                    recs.append(rec(cells[0], cells[1], [cells[2]], links[0], None, name, terms=list(term), cat=clean_cell(cells[3]),
                                    classes=[int(y) for y in re.findall(r"20\d\d", cells[4])]))
            elif name == "tracker05":     # Company | Role | Category | Location | Skills | Posted | Apply (link)
                links = [x or y for x, y in LINK.findall(cells[6])] if len(cells) == 7 else []
                if links:
                    company, title, marks = clean_cell(cells[0]), clean_cell(cells[1]), cells[0] + cells[1]
                    for mark, flag in (("✓", "h1b"), ("\U0001F6C2", "list: no sponsorship"), ("\U0001F1FA\U0001F1F8", "list: citizenship")):
                        if mark in marks:
                            flags.append((norm_company(company), sorted(title_tokens(title)), flag))
                    recs.append(rec(company, title, [x.strip() for x in cells[3].split(";")][:6], links[-1], parse_age(cells), name,
                                    terms=list(term), cat=clean_cell(cells[2])))
            else:                         # Company | Discipline | Position | Location | Status | Posted | First found | Last verified | Link
                links = [x or y for x, y in LINK.findall(cells[8])] if len(cells) == 9 else []
                if links and cells[4].lower() != "closed":
                    try:
                        ts = datetime.strptime(cells[5], "%Y-%m-%d").replace(tzinfo=timezone.utc).timestamp()
                    except ValueError:
                        ts = None
                    recs.append(rec(cells[0], cells[2], [x.strip() for x in cells[3].split(";")][:6], links[-1], ts, name, cat=clean_cell(cells[1])))
        kept = [r for r in recs if form_type(r["url"])[0] != "Company site"]
        LEFT_OUT[name] = len(recs) - len(kept)
        recs = kept
    else:
        skip = False
        for line in text.splitlines():
            if line.startswith("#"):
                skip = bool(re.search(r"product management|new grad", line, re.I))
                continue
            if skip or not line.startswith("|"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 4 or not cells[0] or set(cells[0]) <= set("-: "):
                continue
            company, title = clean_cell(cells[0]), clean_cell(cells[1])
            if name == "zapply":
                if "Sponsor" in line:
                    flags.append((norm_company(company), sorted(title_tokens(title)), "h1b"))
                continue
            if name == "zshah":
                if "\u2713" in cells[0]:
                    flags.append((norm_company(company), sorted(title_tokens(title)), "h1b"))
                if "\U0001F6C2" in cells[1]:
                    flags.append((norm_company(company), sorted(title_tokens(title)), "list: no sponsorship"))
                if "\U0001F1FA\U0001F1F8" in cells[1]:
                    flags.append((norm_company(company), sorted(title_tokens(title)), "list: citizenship"))
            home = set(a or b for a, b in LINK.findall(cells[0]))
            links = [a or b for a, b in LINK.findall(line)]
            links = [u for u in links if u not in home and not any(h in u for h in SKIP_HOSTS)]
            if not links or not title:
                continue
            loc = cells[3] if name == "zshah" else cells[2]
            terms = []
            if name == "applyguy" and re.search(r"20\d\d", cells[3]):
                terms = [clean_cell(cells[3])]
            recs.append(rec(company, title, [re.sub(r"\s*\+\d+( more)?$", "", clean_cell(loc))], links[-1], parse_age(cells), name, terms=terms))
    return recs, flags


def load_sources(data_dir, allow_net=True):
    """Downloads each list (or uses the saved copy). Returns (records, flags, report lines, network_ok)."""
    cache = os.path.join(data_dir, "cache")
    os.makedirs(cache, exist_ok=True)
    all_recs, all_flags, report, net_ok = [], [], [], True

    def one(name, url):
        path = os.path.join(cache, "src_%s.json" % name)
        saved = None
        if os.path.exists(path):
            saved = load_json(path, None)
        if saved and NOW - saved.get("at", 0) < SOURCE_MAX_AGE:
            return name, saved, "saved %dh ago" % ((NOW - saved["at"]) // 3600), True
        if allow_net:
            st, body = fetch(url, accept="*/*", timeout=25, limit=40_000_000)
            if st == 200:
                try:
                    recs, flags = parse_source(name, body)
                    fresh = {"at": NOW, "recs": recs, "flags": flags, "left": LEFT_OUT.pop(name, 0)}
                    save_json(path, fresh)
                    return name, fresh, "fresh", True
                except Exception as e:
                    return name, saved, "could not be read (%s)" % str(e)[:60], True
            if st in (404, 410):           # that list is not on GitHub (any more, or not yet): the network itself is fine
                return name, saved, "not there (status %s)%s" % (st, (", using copy from %s" % iso(saved["at"])) if saved else ""), True
            if saved:
                return name, saved, "NOT REACHED (status %s), using copy from %s" % (st, iso(saved["at"])), False
            return name, None, "NOT REACHED (status %s), no saved copy" % st, False
        return name, saved, ("offline, copy from %s" % iso(saved["at"])) if saved else "offline, no saved copy", True

    with ThreadPoolExecutor(max_workers=6) as ex:
        results = list(ex.map(lambda nu: one(*nu), CFG.sources))
    sweep_path = os.path.join(cache, "src_boards.json")
    sw = load_json(sweep_path, None) if os.path.exists(sweep_path) else None
    if isinstance(sw, dict) and "recs" in sw:
        results.append(("boards", sw, "company boards, last look %s" % iso(sw.get("at", 0)), True))
    reached = 0
    for name, data, note, ok in results:
        n = len(data["recs"]) if data else 0
        if data:
            all_recs.extend(data["recs"])
            all_flags.extend(data.get("flags") or [])
        if not ok:
            net_ok = False
        if note == "fresh" or note.startswith("saved"):
            reached += 1
        if name in FLAG_ONLY:
            report.append("%s (flags only, %s)" % (name, note))
        else:
            left = (data or {}).get("left") or 0
            report.append("%s %d (%s%s)" % (name, n, note, (", %d links to other sites not used" % left) if left else ""))
    return all_recs, all_flags, report, net_ok


# ----------------------------------------------------------------------------- the log
def load_log(apps):
    path = os.path.join(apps, "applications.csv")
    rows = []
    if os.path.exists(path):
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
    keys, by_co, fast, kinds = set(), defaultdict(list), set(), {}
    for r in rows:
        for col in ("job_url", "application_url"):
            u = (r.get(col) or "").strip()
            if u.startswith("http"):
                keys.add(jobkey(clean_url(u)))
        nc = norm_company(r.get("company"))
        ctype = (r.get("company_type") or "").lower()
        if ctype:
            kinds[nc] = "startup" if "stage" in ctype or "startup" in ctype else "larger"
        by_co[nc].append((title_tokens(r.get("role")), (r.get("status") or "").split(":")[0].strip(), r.get("date") or ""))
        try:
            days = int((r.get("days_to_first_response") or "").strip())
        except ValueError:
            days = None
        if days is not None and days <= 2 and (r.get("first_response_type") or "").lower().startswith("reject"):
            fast.add(nc)
    dislikes = []
    dpath = os.path.join(apps, "job_dislikes.md")
    if os.path.exists(dpath):
        with open(dpath, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
        for line in lines:      # "- 2027-01-05: Company \u2014 Role (Place). Why: reason"
            line = line.strip()
            m = re.match(r"^- \d{4}-\d\d-\d\d:\s*(.+?)\s+[\u2014\u2013-]\s+(.+?)(?:\s+\((.*?)\))?\s*$", re.sub(r"\.\s+Why:.*$", "", line))
            if m:
                dislikes.append((norm_company(m.group(1)), title_tokens(m.group(2)), line[2:]))
    return {"rows": len(rows), "keys": keys, "by_co": by_co, "fast": fast, "dislikes": dislikes, "kinds": kinds}


def log_company_rows(log, nc):
    out = []
    for c, rows in log["by_co"].items():
        if co_match(c, nc):
            out.extend(rows)
    return out


# ----------------------------------------------------------------------------- reading one posting
NEG_WORD = r"(not|unable to|cannot|can ?not|can't|won't|will not|does not|do not|doesn't|don't|no longer|never)"
NO_SPONSOR = [re.compile(p) for p in (
    NEG_WORD + r"\s+(be able to\s+)?(currently\s+)?(offer|provide|sponsor|support|consider|accept)\w*[^.;]{0,80}?(sponsorship|visas?\b|work authori[sz]ation|\bcpt\b|\bopt\b|\bf-?1\b)",
    NEG_WORD + r"\s+(be able to\s+)?(currently\s+|be\s+)?sponsor",
    r"(without|not require|no need for|not need)\b[^.;]{0,70}?sponsorship",
    r"not eligible for[^.;]{0,60}?sponsorship",
    r"sponsorship[^.;]{0,60}?\b(unavailable|not\s+(be\s+)?(available|offered|provided|supported|possible))",
    r"\bno (visa |immigration |employment |work )?sponsorship",
    r"\bno\s+(cpt|opt|f-?1|h-?1b)\b",
    r"\b(cpt|opt|f-?1)\b[^.;]{0,60}?(not (be )?(accepted|eligible|supported|considered)|ineligible)",
    r"(permanent(ly)?|unrestricted)\s+(work\s+)?(authori[sz]ation|authori[sz]ed|right to work)",
    r"authori[sz]ed to work[^.;]{0,90}?(without|with no)\b[^.;]{0,40}?(sponsorship|restrictions?)",
    r"authori[sz]ed to work[^.;]{0,80}?now (and|or) in the future",
)]
# wording that asks for US citizenship (a clearance does too), and wording a US permanent resident also meets
CITIZEN = [re.compile(p) for p in (
    r"(u\.?s\.?a?\.?|united states)\s+citizen(ship)?\b[^.;]{0,40}?(required|only|mandatory|needed|is a must)",
    r"(must|need to|required to|shall)\s+be\s+(a |an )?(u\.?s\.?a?\.?|united states|american)\s+(citizen|national)",
    r"(require[sd]?|requiring|proof of|due to)\b[^.;]{0,40}?(u\.?s\.?a?\.?|united states)\s+citizenship",
    r"(u\.?s\.?|united states)\s+citizens?\s+only",
    r"(security|secret|top secret|ts/sci|dod|government)\s+clearance",
)]
US_PERSON = [re.compile(p) for p in (
    r"(must|need to|required to|shall)\s+be\s+(a |an )?(u\.?s\.?a?\.?|united states|american)\s+person",
    r"\bu\.?s\.? persons?\b",
    r"\bitar\b",
)]
POS = re.compile(r"(visa |immigration )?sponsorship (is |may be |can be |will be )?(available|provided|offered|possible|considered)|(will|can|able to|happy to|do|does) (provide |offer )?sponsor|\bwe sponsor|eligible for (visa |immigration )?sponsorship|international students? (are )?(welcome|encouraged|eligible)")
POS_CS = re.compile(r"\bCPT\b|\bOPT\b(?!-)|\bF-1\b|\bF1[- ](visa|student|status)", re.I)
POS_CS_STRICT = re.compile(r"\bCPT\b|\bOPT\b(?!-)|\bF-1\b|\bF1[- ]([Vv]isa|[Ss]tudent|[Ss]tatus)")
POS_WORD = re.compile(r"welcome|accept|eligible|consider|support|encourag|may apply|can apply|able to|authori[sz]")
GRAD_ONLY = re.compile(r"(pursuing|enrolled in|working towards?|candidate for|completing)\s+(a |an |your |their )?(ph\.?d|doctora\w+|master'?s?|m\.?s\.?c?\b|mba|graduate degree)")
UG_OK = re.compile(r"bachelor|undergrad|\bb\.?s\.?\b|\bbsc\b|\bb\.?eng\b|sophomore|\bjunior|\bsenior\b|penultimate|all (degree )?levels|college student|university student")
KEYWORD = re.compile(r"(?i:sponsor|visa\b|authori[sz]ed to work|work authori[sz]ation|right to work|citizen|clearance|export control|permanent resident|green card)|\bCPT\b|\bOPT\b|\bF-1\b|\bITAR\b")
BOILER = re.compile(r"e-verify|equal opportunity|without regard to|accommodation|privacy|fair employment|fair chance|embargo|sanction|criminal|arrest", re.I)
GRAD_AT = re.compile(r"\b(graduat\w*|class of)\b")
LATER = re.compile(r"or later|or after|and beyond|at least|no earlier|not before|\bafter\b")


def other_language(text):
    """True when the posting is written in a language the person did not say they read."""
    if not CFG.reads:
        return False
    words = re.findall(r"[a-zà-ÿĀ-ſ']+", text.lower())
    if len(words) < 120:
        return False
    c = Counter(words)
    return max(sum(c[w] for w in MY_WORDS[code]) for code in CFG.reads) / float(len(words)) < 0.03


def snip(s, m=None, width=220):
    if m is not None and len(s) > width:
        a = max(0, m.start() - 80)
        s = ("…" if a else "") + s[a:a + width]
    return (s[:width] + "…") if len(s) > width + 5 else s


def judge(text, regs, fast):
    """Reads a posting's text against CFG. regs: the regions of its locations that the person asked for.
    Returns dict(verdict, reason, ev, pos, notes, stated). verdict: keep, check (a person should read the quote) or drop."""
    c = CFG
    text = text.replace("’", "'").replace("‘", "'").replace(" ", " ")
    text = re.sub(r"\bU\.\s?S\.(A\.)?", "US", text)
    if other_language(text):
        return {"verdict": "drop", "reason": "posting not in a language you read (%s)" % ", ".join(LANG_NAME[x] for x in sorted(c.reads)),
                "ev": [], "pos": False, "notes": [], "stated": "unknown"}
    sents = [s.strip() for s in re.split(r"(?<=[.!?;])\s+|\s[•·▪●]\s", text) if len(s.strip()) > 8]
    neg, cit, pos, grad, other = [], [], [], [], []
    citizens_only = False
    for s in sents:
        low = s.lower()
        mneg = next((m for m in (r.search(low) for r in NO_SPONSOR) if m), None)
        mcit = next((m for m in (r.search(low) for r in CITIZEN) if m), None)
        mper = None if mcit else next((m for m in (r.search(low) for r in US_PERSON) if m), None)
        if mcit or mper:
            cit.append(snip(s, mcit or mper))
            citizens_only = citizens_only or bool(mcit)
        elif mneg:
            neg.append(snip(s, mneg))
        else:
            mp = POS.search(low)
            if not mp:
                m2 = POS_CS_STRICT.search(s)
                if m2 and POS_WORD.search(low) and "not limited to" not in low:
                    mp = m2
            if mp:
                pos.append(snip(s, mp))
            else:
                mk = KEYWORD.search(s)
                if mk and not BOILER.search(s):
                    other.append(snip(s, mk))
        if c.grad_year:
            miss = None                   # a sentence is a miss only when none of its graduation dates fits
            for m in GRAD_AT.finditer(low):
                yrs = [int(y) for y in re.findall(r"\b(20[2-3]\d)\b", low[m.start():m.end() + 70])]
                if not yrs:
                    continue
                if (min(yrs) <= c.grad_year <= max(yrs)) or (max(yrs) < c.grad_year and LATER.search(low)):
                    miss = None
                    break
                miss = miss or m
            if miss:
                grad.append(snip(s, miss))
    low_all = text.lower()
    grad_only = c.degree == "undergrad" and bool(GRAD_ONLY.search(low_all)) and not UG_OK.search(low_all)
    regs = set(regs) or {"unknown"}
    # does the citizenship wording stop this person? "no" for a citizen (or a permanent resident, when a "US person" is enough)
    if not cit or c.us_citizen is True or (c.us_person and not citizens_only):
        cit_stops = "no"
    else:
        cit_stops = "yes" if c.us_citizen is False else "maybe"
    blocked, unsure = {}, []
    for reg in sorted(regs):
        usish = reg in ("us", "unknown")
        need = c.needs.get("us" if usish else reg)
        why = None
        if usish and cit_stops == "yes":
            why = "US citizenship or clearance required"
        elif neg and not pos and need is True:
            why = "no sponsorship"
        elif usish and fast and not pos and need is True:
            why = "this company turned you down within 48h before, and the posting does not say it sponsors"
        elif not usish and need is True and reg in c.strict and not pos:
            why = "%s role and the posting does not offer sponsorship" % REG_LABEL[reg]
        if why:
            blocked[reg] = why
            continue
        if usish and cit_stops == "maybe":
            unsure.append("asks for US citizenship or a clearance: fine only if you have it")
        if neg and not pos and need is None:
            unsure.append("says it does not sponsor: fine only if you need no sponsorship in %s" % REG_LABEL[reg])
    notes, verdict, reason = [], "keep", ""
    open_regs = [r for r in sorted(regs) if r not in blocked]
    if blocked and not open_regs:
        first = next((r for r in ("us", "unknown") if r in blocked), sorted(blocked)[0])
        verdict, reason = "drop", blocked[first]
    elif blocked:
        for reg in sorted(blocked):
            notes.append("%s location blocked (%s); %s location is fine" % (REG_LABEL[reg], blocked[reg], REG_LABEL[open_regs[0]]))
    if cit and cit_stops != "no" and not (regs & {"us", "unknown"}):
        notes.append("mentions US citizenship or a clearance: read it")
    mixed = bool(neg and pos) and any(c.needs.get("us" if r in ("us", "unknown") else r) is not False for r in regs)
    if mixed:
        notes.append("says no sponsorship but also mentions CPT/OPT or sponsorship: read the quote")
    if verdict == "keep" and grad_only:
        verdict, reason = "drop", "MS/PhD students only"
    if verdict == "keep" and (grad or mixed or unsure):
        verdict = "check"
        if grad:
            notes.append("graduation wording may not fit %d: read the quote" % c.grad_year)
        for u in unsure:
            if u not in notes:
                notes.append(u)
    ev = (cit[:1] + neg[:2] + pos[:2] + grad[:1])[:4]
    if not (cit or neg or pos):
        ev = (other[:2] + ev)[:3]
    return {"verdict": verdict, "reason": reason, "ev": ev, "pos": bool(pos), "notes": notes,
            "stated": "yes" if pos else ("no" if (neg or cit) else "not stated")}


_ashby, _ashby_lock = {}, threading.Lock()


def ashby_board(board):
    with _ashby_lock:
        ent = _ashby.get(board)
        owner = ent is None
        if owner:
            ent = _ashby[board] = {"ev": threading.Event(), "jobs": None, "st": None}
    if owner:
        st, b = fetch("https://api.ashbyhq.com/posting-api/job-board/" + urllib.parse.quote(board), timeout=25)
        jobs = None
        if st == 200:
            try:
                jobs = dict((j.get("id"), j) for j in json.loads(b.decode("utf-8", "replace")).get("jobs", []))
            except Exception:
                st = 0
        ent["jobs"], ent["st"] = jobs, st
        ent["ev"].set()
    else:
        ent["ev"].wait(45)
    return ent["st"], ent["jobs"]


def _ts(s):
    if not s:
        return None
    if isinstance(s, (int, float)):
        return s / 1000.0 if s > 1e11 else float(s)
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def read_posting(r):
    """Fetches one posting. Returns dict(open, text, via, posted, q)."""
    url = r["url"]
    p = urllib.parse.urlparse(url)
    host = p.netloc.lower()
    parts = [s for s in p.path.split("/") if s]
    q = urllib.parse.parse_qs(p.query)
    key = r["key"]
    out = {"open": None, "text": "", "via": "", "posted": None, "q": False, "link": ""}

    def gh(board, jid, eu=False):
        st, b = fetch("https://boards-api.greenhouse.io/v1/boards/%s/jobs/%s?questions=true" % (urllib.parse.quote(board), jid))
        if st == 200:
            try:
                j = json.loads(b.decode("utf-8", "replace"))
            except Exception:
                return False
            labels = " ".join(str(x.get("label") or "") for x in (j.get("questions") or []))
            out.update(open=True, via="Greenhouse API", text=plain(j.get("content")), posted=_ts(j.get("first_published") or j.get("updated_at")),
                       q=bool(re.search(r"sponsor|visa|authori[sz]", labels, re.I)))
            if "greenhouse.io" not in host:      # a link on the company's own site: list the job board's link, which can be checked again later
                out["link"] = "https://job-boards.greenhouse.io/%s/jobs/%s" % (urllib.parse.quote(board), jid)
            return True
        if st in (404, 410) and not eu:
            out.update(open=False, via="Greenhouse API")
            return True
        return False

    if key.startswith("gh:"):
        jid = key[3:]
        eu = ".eu." in host
        if "greenhouse.io" in host:
            board = q["for"][0] if "for" in q else (parts[0] if parts and parts[0] != "embed" else "")
            if board and gh(board, jid, eu):
                return out
        else:
            squash = re.sub(r"[^a-z0-9]", "", r["company"].lower())
            for guess in (squash, norm_company(r["company"]).split(" ")[0] if r["company"] else ""):
                if guess and gh(guess, jid) and out["open"]:
                    return out
            out.update(open=None, via="")
    elif key.startswith("ashby:") and parts:
        st, jobs = ashby_board(parts[0])
        if st == 200 and jobs is not None:
            j = jobs.get(key[6:])
            if j is None or j.get("isListed") is False:
                out.update(open=False, via="Ashby API")
            else:
                out.update(open=True, via="Ashby API", text=j.get("descriptionPlain") or plain(j.get("descriptionHtml")), posted=_ts(j.get("publishedAt")))
            return out
        if st in (404, 410):
            out.update(open=False, via="Ashby API")
            return out
    elif key.startswith("lever:") and parts:
        st, b = fetch("https://api%s.lever.co/v0/postings/%s/%s" % (".eu" if ".eu." in host else "", urllib.parse.quote(parts[0]), key[6:]))
        if st == 200:
            try:
                j = json.loads(b.decode("utf-8", "replace"))
                text = " ".join([j.get("descriptionPlain") or ""] + [plain(x.get("text", "") + ". " + x.get("content", "")) for x in (j.get("lists") or [])] + [j.get("additionalPlain") or ""])
                out.update(open=True, via="Lever API", text=text, posted=_ts(j.get("createdAt")))
                return out
            except Exception:
                pass
        if st in (404, 410):
            out.update(open=False, via="Lever API")
            return out
    elif key.startswith("wd:"):
        ps = [s for s in parts if not re.fullmatch(r"[a-z]{2}-[A-Za-z]{2}", s) and s.lower() != "apply"]
        if len(ps) >= 2:
            st, b = fetch("https://%s/wday/cxs/%s/%s/%s" % (p.netloc, host.split(".")[0], ps[0], "/".join(ps[1:])))
            if st == 200:
                try:
                    info = json.loads(b.decode("utf-8", "replace")).get("jobPostingInfo") or {}
                    if info:
                        out.update(open=True, via="Workday API", text=plain(info.get("jobDescription")), posted=_ts(info.get("startDate")))
                        return out
                except Exception:
                    pass
            if st in (404, 410):
                out.update(open=False, via="Workday API")
                return out
    elif key.startswith("sr:") and len(parts) >= 2:
        st, b = fetch("https://api.smartrecruiters.com/v1/companies/%s/postings/%s" % (urllib.parse.quote(parts[0]), key[3:]))
        if st == 200:
            try:
                j = json.loads(b.decode("utf-8", "replace"))
                secs = ((j.get("jobAd") or {}).get("sections") or {})
                out.update(open=True, via="SmartRecruiters API", text=" ".join(plain(v.get("text")) for v in secs.values() if isinstance(v, dict)), posted=_ts(j.get("releasedDate")))
                return out
            except Exception:
                pass
        if st in (404, 410):
            out.update(open=False, via="SmartRecruiters API")
            return out
    elif key.startswith("wk:") and parts:
        st, b = fetch("https://apply.workable.com/api/v2/accounts/%s/jobs/%s" % (urllib.parse.quote(parts[0]), key[3:].upper()))
        if st == 200:
            try:
                j = json.loads(b.decode("utf-8", "replace"))
                out.update(open=(j.get("state") in (None, "published")), via="Workable API",
                           text=" ".join(plain(j.get(k)) for k in ("description", "requirements", "benefits")), posted=_ts(j.get("published")))
                return out
            except Exception:
                pass
        if st in (404, 410):
            out.update(open=False, via="Workable API")
            return out
    elif "oraclecloud.com" in host and "sites" in parts and "job" in parts:
        try:
            site, jid = parts[parts.index("sites") + 1], parts[parts.index("job") + 1]
            st, b = fetch("https://%s/hcmRestApi/resources/latest/recruitingCEJobRequisitionDetails?expand=all&onlyData=true&finder=ById;Id=%%22%s%%22,siteNumber=%s" % (p.netloc, jid, site))
            if st == 200:
                items = json.loads(b.decode("utf-8", "replace")).get("items") or []
                if not items:
                    out.update(open=False, via="Oracle API")
                else:
                    it = items[0]
                    out.update(open=True, via="Oracle API", posted=_ts(it.get("ExternalPostedStartDate")),
                               text=" ".join(plain(it.get(k)) for k in ("ExternalDescriptionStr", "ExternalQualificationsStr", "ExternalResponsibilitiesStr", "ShortDescriptionStr")))
                return out
        except Exception:
            pass
    if "bamboohr.com" in host and "careers" in parts and parts.index("careers") + 1 < len(parts):
        st, b = fetch("https://%s/careers/%s/detail" % (p.netloc, parts[parts.index("careers") + 1]))
        if st == 200:
            try:
                j = (json.loads(b.decode("utf-8", "replace")).get("result") or {}).get("jobOpening") or {}
                if j:
                    out.update(open=(j.get("jobOpeningStatus") in (None, "Open")), via="BambooHR API", text=plain(j.get("description")), posted=_ts(j.get("datePosted")))
                    return out
            except Exception:
                pass
        if st in (404, 410):
            out.update(open=False, via="BambooHR API")
            return out
    eu_gh = key.startswith("gh:") and ".eu.greenhouse.io" in host
    if not eu_gh and (key.split(":")[0] in ("ashby", "lever", "wd", "sr", "wk") or (key.startswith("gh:") and "greenhouse.io" in host) or "oraclecloud.com" in host):
        out.update(open=None, via="not reached")
        return out
    # anything else: read the page itself
    page = url
    if "icims.com" in host and "in_iframe" not in url:
        page = url + ("&" if "?" in url else "?") + "in_iframe=1"
    st, b = fetch(page, accept="text/html,application/xhtml+xml", timeout=12)
    if st in (404, 410):
        out.update(open=False, via="page")
        return out
    if st == 200 and "error=true" in FINAL_URL.get(page, ""):
        out.update(open=False, via="page")
        return out
    if st == 200:
        raw = b.decode("utf-8", "replace")
        text = ""
        for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', raw, re.S | re.I):
            try:
                j = json.loads(m.group(1))
            except Exception:
                continue
            for node in (j if isinstance(j, list) else [j]):
                if isinstance(node, dict) and node.get("@type") == "JobPosting":
                    text = plain(node.get("description"))
                    out["posted"] = _ts(node.get("datePosted"))
        if len(text) < 500:
            text = plain(raw)
        if len(text) < 500:
            loose = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw).replace("\\n", " ").replace('\\"', '"')
            loose = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(loose))))
            if KEYWORD.search(loose) and len(loose) > 1500:
                text = loose
        if len(text) >= 500:
            out.update(open=True, via="page", text=text[:60000])
        else:
            out.update(open=None, via="page (needs a browser)")
    return out


def screen(r, log):
    got = read_posting(r)
    res = {"at": NOW, "open": got["open"], "via": got["via"], "q": got["q"], "posted": got["posted"], "link": got.get("link") or "", "cfg": CFG.fp,
           "verdict": "unread", "reason": "", "ev": [], "pos": False, "notes": [], "stated": "unknown"}
    if got["open"] is False:
        res.update(verdict="drop", reason="closed")
    elif got["text"]:
        res.update(judge(got["text"], set(r["regs"]), r["nc"] in log["fast"]))
    elif got["open"] is None and not got["via"]:
        res["via"] = "not reached"
    return res


def sq(nc):
    return nc.replace(" ", "")


# ----------------------------------------------------------------------------- board sweeps (--scan-all)
def board_slugs(name):
    """How a company's name may be written in its job-board links: "Orbit Works USA, Inc." -> orbitworksusa, orbit-works-usa."""
    plain = re.sub(r"[^a-z0-9 ]", "", re.sub(r"[&+/]", " ", (name or "").lower())).split()
    short = re.sub(r"[^a-z0-9 ]", "", norm_company(name)).split()
    out = []
    for words in (short, plain):
        for slug in ("".join(words), "-".join(words)):
            if len(slug) >= 2 and slug not in out:
                out.append(slug)
    return out


def find_boards(name):
    """The public job boards under a company's name: ["gh:<name>", "lever:<name>", "ashby:<name>"]. [] when it has
    none (it hires through a sign-in site or its own site). None when a board did not answer, to ask again later."""
    out, unsure = [], False
    for slug in board_slugs(name):
        q = urllib.parse.quote(slug)
        for kind, url in (("gh", "https://boards-api.greenhouse.io/v1/boards/" + q),
                          ("lever", "https://api.lever.co/v0/postings/%s?mode=json&limit=1" % q),
                          ("ashby", "")):
            st = fetch(url, timeout=12)[0] if url else ashby_board(slug)[0]
            if st == 200:
                out.append("%s:%s" % (kind, slug))
            elif st not in (404, 410):
                unsure = True
        if out:
            break
    return out if out or not unsure else None


def sweep_boards(recs, apps, data_dir, deadline):
    """Lists every job on the Greenhouse / Lever / Ashby boards of the companies the person named and of the companies
    the lists and the log mention, and keeps the internships. Each run refreshes the boards not looked at for 20 hours,
    the named companies' first, then oldest first, until its time is up."""
    path = os.path.join(data_dir, "cache", "src_boards.json")
    saved = load_json(path, {})
    known = saved.get("boards") or {}
    names = saved.get("names") or {}
    boards, mine = {}, set()
    urls = [(r.get("url") or "", r.get("company") or "") for r in recs]
    todo = []
    for name in CFG.companies:
        if re.match(r"https?://", name):          # a link to the company's job board
            urls.insert(0, (name, ""))
            continue
        ent = names.get(norm_company(name))
        if ent and ent.get("boards") is not None and NOW - ent.get("at", 0) < (14 if ent["boards"] else 7) * 86400:
            continue
        todo.append(name)

    def look(name):
        return None if time.time() > deadline else find_boards(name)

    if todo:
        with ThreadPoolExecutor(max_workers=10) as ex:
            futs = dict((ex.submit(look, name), name) for name in todo)
            for f in as_completed(futs):
                try:
                    got = f.result()
                except Exception:
                    got = None
                if got is not None:
                    names[norm_company(futs[f])] = {"at": NOW, "boards": got}
    found, none, unresolved = 0, [], 0
    for name in CFG.companies:
        if re.match(r"https?://", name):
            continue
        ent = names.get(norm_company(name))
        if not ent or ent.get("boards") is None:
            unresolved += 1
        elif ent["boards"]:
            found += 1
            for bid in ent["boards"]:
                boards[bid] = name
                mine.add(bid)
        else:
            none.append(name)
    log_path = os.path.join(apps, "applications.csv")
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if (r.get("job_url") or "").startswith("http"):
                    urls.append((r["job_url"], r.get("company") or ""))
    asked = dict((norm_company(n), n) for n in CFG.companies if not re.match(r"https?://", n))
    via_lists = set()
    for u, company in urls:
        p = urllib.parse.urlparse(u)
        host, parts = p.netloc.lower(), [s for s in p.path.split("/") if s]
        if not parts or parts[0] in ("embed", "jobs", "v1"):
            continue
        bid = ""
        if host.endswith("greenhouse.io") and host.split(".")[0] in ("boards", "job-boards"):
            bid = "gh:" + parts[0].lower()
        elif host in ("jobs.lever.co", "jobs.eu.lever.co"):
            bid = ("lever.eu:" if ".eu." in host else "lever:") + parts[0]
        elif host == "jobs.ashbyhq.com":
            bid = "ashby:" + parts[0]
        if bid:
            boards.setdefault(bid, company or parts[0].replace("-", " ").title())
            if not company:               # a board link the person gave
                mine.add(bid)
                found += 1
            elif asked:                   # a company the person named, on a board the lists link to
                nc = norm_company(company)
                for key, name in asked.items():
                    if co_match(key, nc):
                        mine.add(bid)
                        via_lists.add(name)
    found += len([n for n in none if n in via_lists])
    none = [n for n in none if n not in via_lists]
    due = sorted((bid for bid in boards if NOW - (known.get(bid) or {}).get("at", 0) > 20 * 3600),
                 key=lambda bid: (bid not in mine, (known.get(bid) or {}).get("at", 0)))

    def cover():
        waiting = unresolved + sum(1 for bid in mine if bid not in known)
        saved["waits"] = (saved.get("waits", 0) + 1) if waiting else 0
        COVER.update(named=len(CFG.companies), found=found, none=none, boards=len(known),
                     pending=waiting if saved["waits"] <= 4 else 0)     # never ask for more than four more runs

    if not due:
        cover()
        if CFG.companies:
            save_json(path, dict(saved, names=names))
        return ""
    done = Counter()

    def one(bid):
        if time.time() > deadline:
            return None
        kind, board = bid.split(":", 1)
        company, out = boards[bid], []
        if kind == "gh":
            st, body = fetch("https://boards-api.greenhouse.io/v1/boards/%s/jobs" % urllib.parse.quote(board), timeout=15)
            if st != 200:
                return [] if st in (404, 410) else None
            for j in json.loads(body.decode("utf-8", "replace")).get("jobs", []):
                if INTERN.search(j.get("title") or ""):
                    out.append(rec(company, j.get("title"), [(j.get("location") or {}).get("name")], j.get("absolute_url"),
                                   _ts(j.get("first_published") or j.get("updated_at")), "boards"))
        elif kind.startswith("lever"):
            st, body = fetch("https://api%s.lever.co/v0/postings/%s?mode=json" % (kind[5:], urllib.parse.quote(board)), timeout=20)
            if st != 200:
                return [] if st in (404, 410) else None
            for j in json.loads(body.decode("utf-8", "replace")):
                cat = j.get("categories") or {}
                if INTERN.search(j.get("text") or "") or re.search(r"intern", cat.get("commitment") or "", re.I):
                    out.append(rec(company, j.get("text"), [cat.get("location")], j.get("hostedUrl"), _ts(j.get("createdAt")), "boards"))
        else:
            st, jobs = ashby_board(board)
            if st != 200 or jobs is None:
                return [] if st in (404, 410) else None
            for j in jobs.values():
                if j.get("isListed") is False:
                    continue
                if INTERN.search(j.get("title") or "") or (j.get("employmentType") or "") == "Intern":
                    locs = [j.get("location")] + [x.get("location") for x in (j.get("secondaryLocations") or []) if isinstance(x, dict)]
                    out.append(rec(company, j.get("title"), locs, j.get("jobUrl"), _ts(j.get("publishedAt")), "boards"))
        return [x for x in out if (x.get("url") or "").startswith("http")]

    with ThreadPoolExecutor(max_workers=12) as ex:
        futs = dict((ex.submit(one, bid), bid) for bid in due)
        for f in as_completed(futs):
            try:
                got = f.result()
            except Exception:
                got = None
            if got is not None:
                known[futs[f]] = {"at": NOW, "recs": got}
                done[futs[f].split(":")[0].split(".")[0]] += 1
    for bid in list(known):
        if bid not in boards and NOW - known[bid].get("at", 0) > 10 * 86400:
            del known[bid]
    flat = [x for v in known.values() for x in v.get("recs", [])]
    cover()
    save_json(path, {"at": NOW, "recs": flat, "flags": [], "boards": known, "names": names, "waits": saved.get("waits", 0)})
    return "company boards looked at this run: %d of %d due (%d Greenhouse, %d Lever, %d Ashby), %d on file" % (
        sum(done.values()), len(due), done["gh"], done["lever"], done["ashby"], len(known))


def coverage_lines(count, total):
    """What a run says about how much it could look through. When little fits, it says so with the numbers: a short or
    empty list is never left unexplained."""
    out = []
    if COVER["named"]:
        line = "- Companies you named: %d. %d have a job board the scanner can read whole (Greenhouse, Lever or Ashby)" % (COVER["named"], COVER["found"])
        none = COVER["none"]
        if none:
            line += "; %d do not (they hire through a sign-in site or their own site), so open their careers pages yourself: %s%s" % (
                len(none), ", ".join(none[:15]), (" and %d more" % (len(none) - 15)) if len(none) > 15 else "")
        if COVER["pending"]:
            line += "; %d still to look at" % COVER["pending"]
        out.append(line + ".")
    fits, easy = COVER["fits"], COVER["open"]
    if fits < 3 * count:
        how = ("no open internship that fits your roles, places and dates" if not fits else
               "only %d open internship%s that fit%s your roles, places and dates (%d with no sign-in, %d behind a sign-in or on a company's own site)" % (
                   fits, "" if fits == 1 else "s", "s" if fits == 1 else "", easy, fits - easy))
        out.append("- THIN COVERAGE: %s in the %d postings the scanner could look through (public lists and %s). "
                   "Many employers post only on Workday or their own sign-in sites, which a script cannot list. "
                   "To widen it: name employers in \"companies\" (their Greenhouse, Lever and Ashby boards are read whole), add role words in \"role_include\", or add places." % (
                       how, total, ("%d company job boards" % COVER["boards"]) if COVER["boards"] else "company job boards"))
    return out


# ----------------------------------------------------------------------------- memory for runs that keep no files
B36 = "0123456789abcdefghijklmnopqrstuvwxyz"


def b36(n, width=0):
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = B36[r] + out
    return (out or "0").rjust(width, "0")


def short_hash(key):
    """Six letters or digits that stand for one posting."""
    return b36(int.from_bytes(hashlib.sha1(key.encode("utf-8")).digest()[:5], "big") % (36 ** 6), 6)


def read_memory(text):
    """Reads a SCAN MEMORY line. Returns ({hash: time shown}, set of hashes never to list again).
    A damaged part only loses the postings in that part."""
    shown, done = {}, set()
    body = text.split("v1", 1)[1] if "v1" in text else text
    for group in body.split("|"):
        label, _, rest = group.strip().partition(":")
        hashes = re.findall(r"\b[0-9a-z]{6}\b", rest)
        label = label.strip().lower()
        if label == "done":
            done.update(hashes)
        elif re.fullmatch(r"[0-9a-z]{2,5}", label):
            try:
                day = int(label, 36)
            except ValueError:
                continue
            if 0 <= NOW / 86400 - day <= 400:
                for h in hashes:
                    shown[h] = max(shown.get(h, 0), day * 86400.0)
    return shown, done


def write_memory(state):
    """One line holding what was shown in the last SHOWN_DAYS days and what must never be listed again."""
    by_day = defaultdict(set)
    for key, v in (state.get("shown") or {}).items():
        if NOW - v.get("t", 0) < SHOWN_DAYS * 86400:
            by_day[int(v["t"] // 86400)].add(short_hash(key))
    for h, t in (state.get("mem") or {}).items():
        if NOW - t < SHOWN_DAYS * 86400:
            by_day[int(t // 86400)].add(h)
    parts, room = ["v1"], 600
    for day in sorted(by_day, reverse=True):
        hashes = sorted(by_day[day])[:room]
        room -= len(hashes)
        if hashes:
            parts.append("%s: %s" % (b36(day), " ".join(hashes)))
    done = sorted(state.get("done") or [])[-400:]
    if done:
        parts.append("done: " + " ".join(done))
    return " | ".join(parts)


# ----------------------------------------------------------------------------- queue
def build_queue(recs, flags, log, state):
    """Merges, filters and ranks. Returns (queue, funnel Counter, total unique)."""
    c = CFG
    fl = defaultdict(list)
    for nc, toks, flag in flags:
        fl[nc].append((frozenset(toks), flag))
    merged, by_role = {}, {}
    order = {"simplify": 0, "tracker05": 1, "sifter": 1, "thebargon": 1, "boards": 2, "cooper": 3, "zshah": 4, "speedy": 5, "speedy_intl": 5, "applyguy": 6}
    COVER["fits"] = COVER["open"] = 0
    for r in sorted(recs, key=lambda x: order.get(x["src"][0], 9)):
        if not r.get("url", "").startswith("http") or not r.get("title"):
            continue
        key = jobkey(r["url"])
        nc = norm_company(r["company"])
        toks = title_tokens(r["title"])
        role_key = (nc.replace(" ", ""), toks, (r["locs"][0].lower() if r["locs"] else ""))
        hit = merged.get(key) or by_role.get(role_key)
        if hit:
            hit["src"] = sorted(set(hit["src"]) | set(r["src"]))
            for field in ("posted", "classes"):
                if not hit.get(field) and r.get(field):
                    hit[field] = r[field]
            continue
        r = dict(r, key=key, nc=nc, toks=toks)
        merged[key] = r
        by_role[role_key] = r
    funnel = Counter()
    queue = []
    shown = state.get("shown", {})
    mem = state.get("mem") or {}
    done = set(state.get("done") or [])
    us_need = c.needs.get("us")
    for r in merged.values():
        low_co = r["company"].lower()
        title = r["title"]
        if any(n in low_co for n in c.never) or any(rx.search(low_co) or rx.search(title) for _t, rx in c.avoid):
            funnel["on your avoid list"] += 1; continue
        if any(rx.search(title) for _t, rx in c.role_exclude):
            funnel["a kind of job you left out"] += 1; continue
        if r["src"] == ["cooper"] or r["src"] == ["boards"]:
            if not INTERN.search(title):
                funnel["not an internship"] += 1; continue
        ok, term = term_of(r)
        if not ok:
            funnel["another term or year"] += 1; continue
        deg = [d.lower() for d in (r.get("degrees") or []) if d]
        if c.degree == "undergrad":
            if (GRAD_T.search(title) and not UG_T.search(title)) or (deg and not any("bachelor" in d or "associate" in d for d in deg)):
                funnel["MS/PhD only"] += 1; continue
        elif c.degree == "masters":
            if (PHD_T.search(title) and not MS_T.search(title) and not UG_T.search(title)) or (deg and not any("bachelor" in d or "associate" in d or "master" in d for d in deg)):
                funnel["PhD only"] += 1; continue
        if EARLY_T.search(title) and not c.early and not re.search(r"junior|senior", title, re.I):
            funnel["freshman/sophomore program"] += 1; continue
        if FINAL_T.search(title) and not c.final_year:
            funnel["final-year or thesis students only"] += 1; continue
        if r.get("classes") and c.grad_year and c.grad_year not in r["classes"]:
            funnel["another graduating class"] += 1; continue
        if c.reads and any(rx.search(title) for code, rx in LANG_TITLE.items() if code not in c.reads):
            funnel["posting in a language you did not list"] += 1; continue
        rs = role_score(title, r.get("cat"))
        if not rs:
            funnel["not a role you asked for"] += 1; continue
        regs = place_regs(r["locs"])
        if not regs:
            funnel["place out of scope"] += 1; continue
        sp = r.get("spons") or ""
        myflags = [f for toks, f in fl.get(r["nc"], []) if same_role(toks, r["toks"])]
        for f in myflags:
            if f in ("Does Not Offer Sponsorship", "U.S. Citizenship is Required") and not sp:
                sp = f
        # the lists' flags are about US work authorization: they count only where every place asked for needs it
        usish = [x for x in regs if x in ("us", "unknown")]
        elsewhere_ok = any(c.needs.get(x) is False for x in regs if x not in ("us", "unknown"))
        if usish and not elsewhere_ok and us_need is True and sp == "Does Not Offer Sponsorship":
            funnel["list says no sponsorship"] += 1; continue
        if usish and len(usish) == len(regs) and c.us_citizen is False and sp == "U.S. Citizenship is Required":
            funnel["list says citizenship required"] += 1; continue
        label, login = form_type(r["url"])
        COVER["fits"] += 1
        COVER["open"] += login is False
        if r["key"] in log["keys"]:
            funnel["already in your log"] += 1; continue
        co_rows = log_company_rows(log, r["nc"])
        if any(same_role(toks, r["toks"]) for toks, _s, _d in co_rows):
            funnel["already in your log"] += 1; continue
        if any(co_match(dc, r["nc"]) and same_role(dt, r["toks"]) for dc, dt, _l in log["dislikes"]):
            funnel["you turned it down"] += 1; continue
        h = short_hash(r["key"])
        if h in done:
            funnel["applied to or turned down before"] += 1; continue
        sh = shown.get(r["key"]) or ({"t": mem[h]} if h in mem else None)
        if sh and (NOW - sh.get("t", 0)) < SHOWN_DAYS * 86400:
            funnel["shown in the last %d days" % SHOWN_DAYS] += 1; continue
        log_kind = next((k for co, k in log["kinds"].items() if co_match(co, r["nc"])), "")
        kind = company_kind(r["nc"], label, log_kind)
        if c.avoid_startups and kind == "startup":
            funnel["on your avoid list"] += 1; continue
        age = (NOW - r["posted"]) / 86400.0 if r.get("posted") else None
        score = float(rs) * c.role_weight
        if age is not None:
            score += 4 if age <= 3 else 3 if age <= 7 else 2 if age <= 14 else 1 if age <= 30 else 0 if age <= 60 else -1 if age <= 120 else -2
        if c.favorite and any(c.favorite.search(x) for x in r["locs"]):
            score += 1.5
        elif regs <= {"unknown", "other"}:
            score -= 2
        if any(LANG_TITLE[code].search(title) for code in c.lower if code in LANG_TITLE):
            score -= 2
        if us_need is not False:
            if sp == "Offers Sponsorship":
                score += 2
            if "h1b" in myflags:
                score += 0.5
            if any(f.startswith("list:") for f in myflags):
                score -= 4
        if term.lower() == c.terms[0].lower():
            score += 1
        r["kind"] = kind
        r["kind_sure"] = bool(log_kind)
        statuses = Counter(s for _t, s, _d in co_rows)
        r.update(regs=sorted(regs), term=term, rs=rs, score=score, age=age, form=label, login=login,
                 in_log=", ".join("%d %s" % (n, s) for s, n in statuses.most_common(3)) if co_rows else "",
                 list_flags=[f for f in myflags if f.startswith("list:")] if us_need is not False else [],
                 list_spons=sp, seen_before=bool(sh))
        r.pop("toks", None)
        queue.append(r)
    queue.sort(key=lambda x: -x["score"])
    return queue, funnel, len(merged)


# ----------------------------------------------------------------------------- output
def final_score(r, s):
    sc = r["score"] + (3 if s.get("pos") and CFG.matters else 0) - (2 if s.get("verdict") == "check" else 0) - (1.5 if s.get("verdict") == "unread" else 0)
    if s.get("posted"):
        age = (NOW - s["posted"]) / 86400.0
        if r.get("age") is None:
            sc += 4 if age <= 3 else 3 if age <= 7 else 2 if age <= 14 else 1 if age <= 30 else 0
    return sc


def _need(reg):
    return CFG.needs.get("us" if reg in ("us", "unknown") else reg)


def describe(n, r, s):
    posted = s.get("posted") or r.get("posted")
    when = "%s (%dd ago)" % (iso(posted), max(0, int((NOW - posted) / 86400))) if posted else "date unknown"
    open_txt = {True: "yes", False: "no", None: "NOT CHECKED: open it"}[s.get("open")]
    form = r["form"] + (" (no sign-in)" if r["login"] is False else " (sign-in)" if r["login"] else " (form type unknown)")
    if CFG.tech or r.get("kind_sure"):    # outside software, "startup" is a poor guess for a bank or a hospital: say nothing
        form += " | Type: %s%s" % ("startup" if r.get("kind") == "startup" else "larger company", "" if r.get("kind_sure") else " (guess)")
    lines = ["%d. %s — %s" % (n, r["company"], r["title"]),
             "   Where: %s | Posted: %s | Term: %s | Form: %s" % ("; ".join(r["locs"][:3]) or "not stated", when, r["term"], form),
             "   Link: %s" % (s.get("link") or r["url"]),
             "   Open: %s%s%s" % (open_txt, (" (%s, %s)" % (s.get("via"), iso(s.get("at"), "%b %d %H:%MZ"))) if s.get("via") else "",
                                  " — CHECKED %d DAYS AGO: open it again" % ((NOW - s.get("at", NOW)) // 86400) if NOW - s.get("at", NOW) > 2 * 86400 else "")]
    ev = " | ".join('"%s"' % e for e in (s.get("ev") or [])[:2])
    if s.get("verdict") == "unread":
        lines.append("   Work authorization: COULD NOT READ THE POSTING automatically: open it and check")
    elif CFG.matters:
        lines.append("   Sponsorship stated: %s%s" % (s.get("stated"), (" — " + ev) if ev else " (no visa, sponsorship or citizenship wording in the posting)"))
    elif ev and s.get("stated") == "no" and CFG.us_citizen is not True:
        lines.append("   Work authorization wording: " + ev)
    notes = list(s.get("notes") or [])
    if s.get("q") and CFG.matters:
        notes.append("form asks a sponsorship / work-authorization question")
    if r.get("in_log"):
        notes.append("other roles at this company in your log: " + r["in_log"])
    if r.get("list_flags"):
        notes.append("a list flags it (%s) but the posting text did not confirm" % ", ".join(r["list_flags"]))
    if r.get("seen_before"):
        notes.append("shown more than %d days ago, still open" % SHOWN_DAYS)
    if any(v is True for v in CFG.needs.values()):
        for reg in r["regs"]:
            if reg != "unknown" and _need(reg) is False:
                notes.append("%s location: no sponsorship needed" % REG_LABEL[reg])
    if notes:
        lines.append("   Notes: " + "; ".join(notes))
    return "\n".join(lines)


def feed_note(r, s):
    bits = []
    if s.get("verdict") == "unread":
        bits.append("Not checked: open it")
    elif CFG.matters:
        free = [reg for reg in r["regs"] if _need(reg) is False]
        bits.append("CPT/OPT or sponsorship OK" if s.get("pos") else "%s, no visa needed" % REG_LABEL[free[0]] if free and len(free) == len(r["regs"]) else "Sponsorship not stated")
    bits.append(r["form"] + (", no sign-in" if r["login"] is False else ", sign-in" if r["login"] else ""))
    posted = s.get("posted") or r.get("posted")
    if posted:
        bits.append("posted %dd ago" % max(0, int((NOW - posted) / 86400)))
    return "; ".join(bits)[:80]


def save_json(path, obj):
    text = json.dumps(obj)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def find_settings(arg, data_dir):
    """(settings dict, where they came from, error text)"""
    home = os.path.expanduser("~")
    tried = [arg] if arg else [os.path.join(data_dir, "scanner-settings.json"), os.path.join(HERE, "scanner-settings.json"),
                               os.path.join(home, ".worklaude", "scanner-settings.json")]
    for path in tried:
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, encoding="utf-8-sig") as f:
                got = json.load(f)
            if not isinstance(got, dict):
                raise ValueError("it must hold one { ... } object")
            return got, path, ""
        except Exception as e:
            return None, path, "SETTINGS FILE NOT READ: %s is not valid JSON (%s). Fix it and run again." % (path, str(e)[:120])
    if arg:
        return None, arg, "SETTINGS FILE NOT FOUND: %s" % arg
    return {}, "", ""


def find_apps(arg, data_dir):
    """The folder that holds applications.csv and job_dislikes.md."""
    if arg:
        return os.path.expanduser(arg)
    if CFG.applications_csv:
        return os.path.dirname(os.path.abspath(os.path.expanduser(CFG.applications_csv)))
    for folder in (os.path.join(os.path.expanduser("~"), ".worklaude"), os.path.dirname(HERE), data_dir, HERE):
        if os.path.isfile(os.path.join(folder, "applications.csv")):
            return folder
    return data_dir


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):      # Windows consoles are not UTF-8 by default
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    ap = argparse.ArgumentParser(description="Internship scanner for Worklaude")
    ap.add_argument("--count", type=int, default=None, help="no-sign-in postings wanted (default 30, or \"count\" in the settings)")
    ap.add_argument("--extra", type=int, default=None, help="sign-in postings to add (default 10, or \"extra\" in the settings)")
    ap.add_argument("--budget", type=int, default=45, help="seconds this run may spend on the network")
    ap.add_argument("--again", action="store_true", help="print the last batch again")
    ap.add_argument("--status", action="store_true", help="counts only")
    ap.add_argument("--scan-all", action="store_true", help="check the whole queue and sweep every board; no batch")
    ap.add_argument("--partial", action="store_true", help="print what is ready even if the batch is not full")
    ap.add_argument("--redo", action="store_true", help="forget the batch printed last (after fixing the settings) and print a new one")
    ap.add_argument("--settings", default="", help="settings file (default: scanner-settings.json next to this script)")
    ap.add_argument("--apps", default="", help="folder with applications.csv and job_dislikes.md")
    ap.add_argument("--data", default=HERE, help="folder for what the scanner saves (default: next to this script)")
    ap.add_argument("--memory", default="", help="file holding the SCAN MEMORY line of the last run (for runs that keep no files)")
    ap.add_argument("--done", default="", help="file with links of jobs applied to or turned down, one per line")
    a = ap.parse_args(argv)
    a.data = os.path.abspath(os.path.expanduser(a.data))
    os.makedirs(os.path.join(a.data, "cache"), exist_ok=True)
    os.makedirs(os.path.join(a.data, "batches"), exist_ok=True)
    last_path = os.path.join(a.data, "last_batch.md")
    if a.again:
        if os.path.exists(last_path):
            with open(last_path, encoding="utf-8") as f:
                print(f.read())
        else:
            print("No batch yet. Run without --again.")
        return 0
    settings, settings_path, problem = find_settings(a.settings, a.data)
    if problem:
        print(problem)
        return 4
    configure(settings)
    c = CFG
    if a.count is None:
        a.count = c.count
    if a.extra is None:
        a.extra = c.extra
    apps = find_apps(a.apps, a.data)
    start = time.time()
    deadline = start + (3600 if a.scan_all else a.budget)
    state = load_json(os.path.join(a.data, "state.json"), {"shown": {}})
    state.setdefault("shown", {})
    if a.memory and os.path.isfile(os.path.expanduser(a.memory)):
        with open(os.path.expanduser(a.memory), encoding="utf-8-sig", errors="replace") as f:
            mem, done = read_memory(f.read())
        old = state.get("mem") or {}
        state["mem"] = dict((h, max(t, old.get(h, 0))) for h, t in list(old.items()) + list(mem.items()))
        state["done"] = sorted(set(state.get("done") or []) | done)
    if a.done and os.path.isfile(os.path.expanduser(a.done)):
        with open(os.path.expanduser(a.done), encoding="utf-8-sig", errors="replace") as f:
            links = re.findall(r"https?://[^\s\"'<>)\]]+", f.read())
        state["done"] = sorted(set(state.get("done") or []) | set(short_hash(jobkey(clean_url(u))) for u in links))
    if a.redo and state["shown"]:
        last = max((v.get("b") or "") for v in state["shown"].values())
        for key in [k for k, v in state["shown"].items() if (v.get("b") or "") == last]:
            del state["shown"][key]
        state["last_t"] = state["last_n"] = 0
    seen = load_json(os.path.join(a.data, "cache", "screen.json"), {})
    log = load_log(apps)
    recs, flags, report, net_ok = load_sources(a.data)
    if not recs:
        print("NO NETWORK and no saved lists: nothing to scan. Lists tried: " + "; ".join(report))
        if NET["cert"]:
            print("This Python has no certificates to check secure sites with. On a Mac with Python from python.org, open the Python folder in Applications and run \"Install Certificates.command\", then run this again.")
        return 3
    queue, funnel, total = build_queue(recs, flags, log, state)
    sweep_note = ""
    if net_ok and not a.status:
        sweep_note = sweep_boards(recs, apps, a.data, start + (900 if a.scan_all else max(6, a.budget // (2 if c.companies else 4))))
        if sweep_note:
            recs, flags, report, net_ok = load_sources(a.data)
            queue, funnel, total = build_queue(recs, flags, log, state)

    offline = [False]
    lists_ok = net_ok
    tried, stale_ok = set(), set()

    def fresh(r):
        s = seen.get(r["key"])
        if not s:
            return None
        if r["key"] in stale_ok:
            return s
        if s.get("cfg") not in (None, c.fp) and s.get("verdict") != "unread" and s.get("reason") != "closed":
            return None                  # judged under other answers about the person: read it again
                                         # (a check saved before settings existed has no "cfg": it stands)
        ttl = DROP_FRESH if s.get("verdict") == "drop" else KEEP_FRESH
        if s.get("verdict") == "unread" and s.get("via") == "not reached":
            ttl = 6 * 3600 if r["key"].startswith("wd:") else 1800
        if offline[0] and s.get("verdict") in ("keep", "check"):
            ttl = OFFLINE_FRESH
        return s if NOW - s.get("at", 0) < ttl else None

    def ready(login_wanted):
        out, per_co = [], Counter()
        ranked = sorted(((final_score(r, seen[r["key"]]), i, r) for i, r in enumerate(queue)
                         if fresh(r) and seen[r["key"]]["verdict"] in ("keep", "check", "unread") and (bool(r["login"] is not False) == login_wanted)),
                        key=lambda x: (-x[0], x[1]))
        for _sc, _i, r in ranked:
            if per_co[sq(r["nc"])] >= 2:
                continue
            per_co[sq(r["nc"])] += 1
            out.append(r)
        return out

    ran_out = False
    ok0, fail0, alone0 = NET["ok"], NET["fail"], NET["left alone"]
    if not a.status:
        todo_a = [r for r in queue if r["login"] is False]
        todo_b = [r for r in queue if r["login"] is not False]
        while True:
            have_a = len([r for r in ready(False) if seen[r["key"]]["verdict"] != "unread"])
            need_a = a.scan_all or have_a < a.count
            more_a = any(not fresh(r) and r["key"] not in tried for r in todo_a)
            # when the no-sign-in postings run out, sign-in ones fill the batch
            need_b = a.scan_all or len(ready(True)) < a.extra + (0 if more_a else max(0, a.count - have_a))
            wave = []
            if need_a:
                wave += [r for r in todo_a if not fresh(r) and r["key"] not in tried][:40]
            if need_b:
                wave += [r for r in todo_b if not fresh(r) and r["key"] not in tried][:(60 if a.scan_all else 14)]
            if not wave:
                break
            if time.time() > deadline:
                ran_out = True
                break
            with ThreadPoolExecutor(max_workers=12) as ex:
                futs = dict((ex.submit(screen, r, log), r) for r in wave)
                for f in as_completed(futs):
                    r = futs[f]
                    old = seen.get(r["key"])
                    tried.add(r["key"])
                    try:
                        new = f.result()
                        if (new["verdict"] == "unread" and old and old.get("verdict") in ("keep", "check")
                                and old.get("cfg") in (None, c.fp) and NOW - old.get("at", 0) < OFFLINE_FRESH):
                            stale_ok.add(r["key"])
                            continue
                        seen[r["key"]] = new
                    except Exception as e:
                        seen[r["key"]] = {"at": NOW, "open": None, "via": "not reached", "verdict": "unread", "reason": str(e)[:80], "ev": [], "pos": False, "notes": [], "q": False, "posted": None, "stated": "unknown"}
            save_json(os.path.join(a.data, "cache", "screen.json"), seen)
            if NET["ok"] == ok0 and (NET["fail"] - fail0) + (NET["left alone"] - alone0) >= min(8, len(wave)):
                offline[0] = True
                break

    live = set(r["key"] for r in queue)
    checked = [seen[k] for k in live if k in seen]
    verdicts = Counter(s["verdict"] for s in checked)
    drops = Counter(s["reason"] for s in checked if s["verdict"] == "drop")
    head = ["SCAN %s — log has %d applications" % (iso(NOW, "%Y-%m-%d %H:%MZ"), log["rows"]),
            "- Your settings%s, as read: %s" % ((" (%s)" % os.path.basename(settings_path)) if settings_path else " (no settings file: the defaults)", " | ".join(c.read)),
            "- Lists: " + " | ".join(report) + (" | " + sweep_note if sweep_note else ""),
            "- Unique postings found: %d" % total,
            "- Removed before checking (%d): %s" % (sum(funnel.values()), "; ".join("%s %d" % (k, v) for k, v in funnel.most_common()) or "none"),
            "- Queue (fits you, not in your log, not shown yet): %d (%d close to the roles you typed, %d wider)" % (
                len(queue), sum(r["rs"] >= 3.5 for r in queue), sum(r["rs"] < 3.5 for r in queue)),
            "- Checked so far: %d -> kept %d, to double-check %d, unreadable %d, dropped %d%s" % (
                len(checked), verdicts["keep"], verdicts["check"], verdicts["unread"], verdicts["drop"],
                (" (" + "; ".join("%s %d" % (k, v) for k, v in drops.most_common()) + ")") if drops else ""),
            "- Not checked yet: %d" % (len(queue) - len(checked))]
    head += coverage_lines(a.count if a.count >= c.count else c.count, total)
    if MISSED:
        head.append("- Sites that did not answer from this shell: " + ", ".join("%s x%d" % (h, n) for h, n in MISSED.most_common(8)))
    if BACKED_OFF:
        head.append("- Left alone for the rest of this run after they refused (their postings are marked for you to open): " + ", ".join(sorted(BACKED_OFF)[:8]))
    if offline[0] or not lists_ok:
        head.append("- NO NETWORK from this shell for some or all job sites: the postings below could not be checked from here, or were checked earlier (each \"Open\" line says which). They come from lists of open internships. Someone has to open each one.")
        if NET["cert"]:
            head.append("- This Python has no certificates to check secure sites with. On a Mac with Python from python.org, run \"Install Certificates.command\" in the Python folder in Applications.")
    if a.status or a.scan_all:
        print("\n".join(head))
        print("- Ready to show now: %d no-sign-in, %d sign-in" % (len(ready(False)), len(ready(True))))
        return 0
    got_a, got_b = ready(False), ready(True)
    clean_a = [r for r in got_a if seen[r["key"]]["verdict"] != "unread"]
    if (ran_out or COVER["pending"]) and len(clean_a) < a.count and not a.partial and not offline[0]:
        print("\n".join(head))
        print("\nRUN AGAIN: only %d of %d no-sign-in postings are ready (%s). Run the same command again; it continues." % (
            len(clean_a), a.count, "time budget used" if ran_out else "%d of the companies you named are still to look at" % COVER["pending"]))
        return 2
    half = int(round(a.count * c.startup_share))
    want = [r for r in clean_a if r["kind"] == "startup"][:half] + [r for r in clean_a if r["kind"] != "startup"][:a.count - half]
    chosen = set(r["key"] for r in want)
    rest = [r for r in clean_a if r["key"] not in chosen] + [r for r in got_a if seen[r["key"]]["verdict"] == "unread"]
    chosen |= set(r["key"] for r in rest[:max(0, a.count - len(want))])
    pick_a = [r for r in clean_a + [r for r in got_a if seen[r["key"]]["verdict"] == "unread"] if r["key"] in chosen][:a.count]
    pick_b = ([r for r in got_b if seen[r["key"]]["verdict"] != "unread"] + [r for r in got_b if seen[r["key"]]["verdict"] == "unread"])[:a.extra + max(0, a.count - len(pick_a))]
    batch_id = iso(NOW, "%Y-%m-%dT%H%M%SZ")
    more = a.count < c.count and NOW - state.get("last_t", 0) < 6 * 3600
    out, items, n = list(head), [], (state.get("last_n", 0) if more else 0)
    out.append("- This batch: %d no-sign-in%s + %d sign-in. Left for later batches: %d ready, %d not checked yet." % (
        len(pick_a), (" (%d startups, %d larger companies)" % (sum(r["kind"] == "startup" for r in pick_a), sum(r["kind"] != "startup" for r in pick_a))) if c.tech else "", len(pick_b),
        len(got_a) + len(got_b) - len(pick_a) - len(pick_b), len(queue) - len(checked)))
    if log["dislikes"]:
        out.append("- Thumbs-down on file (leave out roles like these): " + " | ".join(d[2] for d in log["dislikes"][-8:]))
    for title, group in (("NO SIGN-IN (%d)" % len(pick_a), pick_a), ("NEEDS SIGN-IN OR UNKNOWN FORM (%d) — list these separately" % len(pick_b), pick_b)):
        out.append("\n== " + title)
        for r in group:
            n += 1
            s = seen[r["key"]]
            out.append(describe(n, r, s))
            items.append({"n": n, "company": r["company"], "role": r["title"], "location": "; ".join(r["locs"][:2]), "url": s.get("link") or r["url"], "note": feed_note(r, s)})
            state["shown"][r["key"]] = {"t": NOW, "b": batch_id}
    items_path = os.path.join(a.data, "last_batch_items.json")
    dropped_path = os.path.join(a.data, "last_dropped.md")
    out.append("\nFeed file items are in %s (add a short \"fit\" to each; replacements asked for later are added to it). Dropped postings and why: %s" % (items_path, dropped_path))
    text = "\n".join(out)
    if not (pick_a or pick_b):
        text += "\n\nNOTHING LEFT IN THE QUEUE: every posting that fits is in your log, was shown already, or was dropped." + (
            " See THIN COVERAGE above for how little there was to look through." if COVER["fits"] < 3 * c.count else "")
    if more:
        with open(last_path, "a", encoding="utf-8") as f:
            f.write("\n\n==== MORE (asked %s) ====\n" % iso(NOW, "%H:%MZ") + text)
        save_json(items_path, load_json(items_path, []) + items)
    else:
        with open(last_path, "w", encoding="utf-8") as f:
            f.write(text)
        save_json(items_path, items)
    with open(os.path.join(a.data, "batches", "batch_%s.md" % batch_id), "w", encoding="utf-8") as f:
        f.write(text)
    state["last_t"], state["last_n"] = NOW, n
    for key in [k for k, v in state["shown"].items() if NOW - v.get("t", 0) > 400 * 86400]:
        del state["shown"][key]
    by_key = dict((r["key"], r) for r in queue)
    dropped = sorted(((k, s) for k, s in seen.items() if k in by_key and s["verdict"] == "drop"), key=lambda x: -x[1].get("at", 0))
    with open(dropped_path, "w", encoding="utf-8") as f:
        f.write("# Dropped after checking (%d)\n" % len(dropped))
        for k, s in dropped[:400]:
            r = by_key[k]
            f.write("- %s — %s (%s): %s%s\n  %s\n" % (r["company"], r["title"], "; ".join(r["locs"][:1]), s["reason"], (' — "%s"' % s["ev"][0]) if s.get("ev") else "", s.get("link") or r["url"]))
    save_json(os.path.join(a.data, "state.json"), state)
    print(text)
    if a.memory:
        print("\nSCAN MEMORY (save this whole line, exactly, as \"scan\" in the feed result; the next run gives it back with --memory): " + write_memory(state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
