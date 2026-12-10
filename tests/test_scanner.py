#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Checks for scanner/find_jobs.py. Standard library only; no internet needed (the network is replaced by
stand-ins, and the "polite" checks talk to a tiny server started on this computer).

    python3 tests/test_scanner.py        (on Windows:  py -3 tests\\test_scanner.py)
"""
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scanner"))
import find_jobs as F  # noqa: E402

# People with different answers. The plain-text values are written the way someone types them in the setup form.
STUDENT_VISA = {"sponsorship": "Yes for the US, no in the EU", "citizenship": "Italian", "visa_status": "F-1 student visa", "graduation": "May 2028"}
US_CITIZEN = {"sponsorship": "No", "citizenship": "American", "graduation": "May 2028"}
GREEN_CARD = {"sponsorship": "No", "citizenship": "Indian", "visa_status": "US permanent resident (green card)", "graduation": "June 2027"}
SAID_NOTHING = {}

NO_SPONSORSHIP = [
    "We are unable to sponsor visas for this position.",
    "This role is not eligible for visa sponsorship.",
    "Applicants must be authorized to work in the United States without sponsorship now or in the future.",
    "No visa sponsorship is available for this internship.",
    "We do not accept CPT or OPT for this position.",
    "Candidates must have permanent work authorization in the US.",
    "Sponsorship is not available for this role.",
]
CITIZENS_ONLY = [
    "US citizenship is required for this position.",
    "Applicants must be a U.S. citizen.",
    "This position requires an active security clearance.",
    "Due to federal contract requirements, United States citizenship is mandatory.",
    "U.S. citizens only.",
]
US_PERSON_ONLY = [
    "This position is subject to ITAR, so you must be a U.S. person.",
    "Applicants must be a US person as defined by export control law.",
]
WELCOME = [
    "CPT and OPT candidates are welcome to apply.",
    "Visa sponsorship is available for this role.",
    "We will sponsor work visas for exceptional candidates.",
    "International students are encouraged to apply.",
    "Students on F-1 status are eligible for this internship.",
]
FILLER = " You will build software with a small team, learn from mentors and ship real features."


def judge(person, sentence, regs=("us",), fast=False):
    F.configure(person)
    return F.judge(sentence + FILLER, set(regs), fast)


class Wording(unittest.TestCase):
    def test_no_sponsorship_drops_someone_who_needs_it(self):
        for s in NO_SPONSORSHIP:
            got = judge(STUDENT_VISA, s)
            self.assertEqual((got["verdict"], got["reason"]), ("drop", "no sponsorship"), s)
            self.assertEqual(got["stated"], "no", s)
            self.assertTrue(got["ev"], s)

    def test_no_sponsorship_never_drops_someone_who_needs_none(self):
        for person in (US_CITIZEN, GREEN_CARD):
            for s in NO_SPONSORSHIP:
                got = judge(person, s)
                self.assertEqual(got["verdict"], "keep", "%s / %s" % (person["citizenship"], s))
                self.assertFalse(got["notes"], s)

    def test_no_sponsorship_is_a_double_check_when_nothing_was_said(self):
        for s in NO_SPONSORSHIP:
            got = judge(SAID_NOTHING, s)
            self.assertEqual(got["verdict"], "check", s)
            self.assertTrue(any("does not sponsor" in n for n in got["notes"]), s)

    def test_citizens_only(self):
        for s in CITIZENS_ONLY:
            self.assertEqual(judge(STUDENT_VISA, s)["reason"], "US citizenship or clearance required", s)
            self.assertEqual(judge(GREEN_CARD, s)["verdict"], "drop", s)           # a green card is not citizenship
            self.assertEqual(judge(US_CITIZEN, s)["verdict"], "keep", s)
            self.assertEqual(judge(SAID_NOTHING, s)["verdict"], "check", s)

    def test_us_person_wording_lets_permanent_residents_through(self):
        for s in US_PERSON_ONLY:
            self.assertEqual(judge(STUDENT_VISA, s)["verdict"], "drop", s)
            self.assertEqual(judge(GREEN_CARD, s)["verdict"], "keep", s)
            self.assertEqual(judge(US_CITIZEN, s)["verdict"], "keep", s)

    def test_cpt_opt_and_sponsorship_welcome(self):
        for s in WELCOME:
            got = judge(STUDENT_VISA, s)
            self.assertEqual(got["verdict"], "keep", s)
            self.assertTrue(got["pos"], s)
            self.assertEqual(got["stated"], "yes", s)

    def test_says_both_is_a_double_check(self):
        got = judge(STUDENT_VISA, "We do not provide visa sponsorship. CPT and OPT candidates are welcome to apply.")
        self.assertEqual(got["verdict"], "check")
        self.assertTrue(any("read the quote" in n for n in got["notes"]))

    def test_boilerplate_is_not_a_refusal(self):
        for s in ("We are an equal opportunity employer and consider all applicants without regard to citizenship status.",
                  "We participate in E-Verify to confirm work authorization.",
                  "You will work on visa payment systems and authorization flows."):
            got = judge(STUDENT_VISA, s)
            self.assertEqual(got["verdict"], "keep", s)
            self.assertFalse(got["pos"], s)

    def test_graduation_dates(self):
        fits = ["Must be graduating between December 2027 and June 2028.",
                "Expected graduation date of May 2028.",
                "Students graduating in 2027 or later may apply.",
                "Open to the class of 2028 and the class of 2029."]
        misses = ["Must be graduating between December 2026 and June 2027.",
                  "Open to students in the class of 2027 only.",
                  "Expected graduation in 2029 or 2030."]
        for s in fits:
            self.assertEqual(judge(STUDENT_VISA, s)["verdict"], "keep", s)
        for s in misses:
            got = judge(STUDENT_VISA, s)
            self.assertEqual(got["verdict"], "check", s)
            self.assertTrue(any("2028" in n for n in got["notes"]), s)
        for s in misses:                                  # no graduation year given: nothing to compare with
            self.assertEqual(judge(SAID_NOTHING, s)["verdict"], "keep", s)
        self.assertEqual(judge(GREEN_CARD, misses[0])["verdict"], "keep")      # graduates June 2027

    def test_masters_and_phd_only(self):
        s = "You are currently pursuing a PhD in computer science or a related field."
        self.assertEqual(judge(STUDENT_VISA, s)["reason"], "MS/PhD students only")
        self.assertEqual(judge(dict(STUDENT_VISA, degree="PhD in Computer Science"), s)["verdict"], "keep")
        self.assertEqual(judge(STUDENT_VISA, "Currently pursuing a Master's or Bachelor's degree.")["verdict"], "keep")


class Regions(unittest.TestCase):
    def test_eu_citizen_in_the_eu(self):
        got = judge(STUDENT_VISA, NO_SPONSORSHIP[0], regs=("eu",))
        self.assertEqual(got["verdict"], "keep")
        got = judge(STUDENT_VISA, NO_SPONSORSHIP[0], regs=("us", "eu"))
        self.assertEqual(got["verdict"], "keep")
        self.assertTrue(any("US location blocked" in n and "EU location is fine" in n for n in got["notes"]))

    def test_uk_only_when_asked_to_be_strict(self):
        person = dict(STUDENT_VISA, needs_sponsorship={"uk": True})
        self.assertEqual(judge(person, "Join our London office for the summer.", regs=("uk",))["verdict"], "keep")
        strict = dict(person, sponsorship_must_be_stated_in=["uk"])
        got = judge(strict, "Join our London office for the summer.", regs=("uk",))
        self.assertEqual((got["verdict"], got["reason"]), ("drop", "UK role and the posting does not offer sponsorship"))
        self.assertEqual(judge(strict, "Visa sponsorship is available for this role.", regs=("uk",))["verdict"], "keep")

    def test_auto_reject_history_only_matters_with_sponsorship(self):
        self.assertEqual(judge(STUDENT_VISA, "Join our team.", fast=True)["verdict"], "drop")
        self.assertEqual(judge(US_CITIZEN, "Join our team.", fast=True)["verdict"], "keep")
        self.assertEqual(judge(STUDENT_VISA, WELCOME[0], fast=True)["verdict"], "keep")


class Answers(unittest.TestCase):
    def needs(self, **kw):
        return F.parse_sponsorship(kw.get("spons", ""), kw.get("allowed", ""), kw.get("status", ""), kw.get("citz", ""))

    def test_sponsorship_answers(self):
        n, cit, _p = self.needs(spons="Yes for the US, no in the EU")
        self.assertEqual((n["us"], n["eu"], n["uk"], cit), (True, False, None, None))
        n, _c, _p = self.needs(spons="No")
        self.assertTrue(all(v is False for v in n.values()))
        n, _c, _p = self.needs(spons="Yes", citz="Portuguese")
        self.assertEqual((n["us"], n["uk"], n["eu"]), (True, True, False))
        n, _c, _p = self.needs(spons="I don't need sponsorship in the EU but I do in the US")
        self.assertEqual((n["us"], n["eu"]), (True, False))
        n, _c, _p = self.needs(spons="Only in the UK")
        self.assertEqual((n["us"], n["uk"], n["eu"]), (False, True, False))
        n, cit, person = self.needs(citz="American")
        self.assertEqual((n["us"], cit, person), (False, True, True))
        n, cit, _p = self.needs(citz="Irish")
        self.assertEqual((n["eu"], n["uk"], n["us"], cit), (False, False, None, False))
        n, cit, person = self.needs(status="Green card holder", citz="Brazilian")
        self.assertEqual((n["us"], cit, person), (False, False, True))
        n, _c, _p = self.needs(status="F-1 (CPT, then OPT)")
        self.assertEqual(n["us"], True)
        n, cit, _p = self.needs(allowed="EU (citizen)")
        self.assertEqual((n["eu"], n["us"], cit), (False, None, None))
        n, cit, _p = self.needs(allowed="US citizen")
        self.assertEqual((n["us"], cit), (False, True))

    def test_explicit_values_win(self):
        c = F.configure({"sponsorship": "No", "needs_sponsorship": {"us": True}, "us_citizen": False, "grad_year": 2029, "graduation": "May 2028"})
        self.assertEqual((c.needs["us"], c.needs["eu"], c.us_citizen, c.grad_year), (True, False, False, 2029))
        self.assertTrue(all(v is False for v in F.configure({"needs_sponsorship": False}).needs.values()))

    def test_terms(self):
        self.assertEqual(F.parse_terms("June 2027, 12 weeks"), ["Summer 2027"])
        self.assertEqual(F.parse_terms("summer 2027 or fall 2027"), ["Summer 2027", "Fall 2027"])
        self.assertEqual(F.parse_terms("January 2027"), ["Winter 2027", "Spring 2027"])
        c = F.configure({}, today=F.datetime(2026, 12, 10, tzinfo=F.timezone.utc))
        self.assertEqual(c.terms, ["Summer 2027", "Spring 2027", "Winter 2027"])
        self.assertIn("Summer2027-Internships", c.sources[0][1])
        c = F.configure({"start": "June 2028"})
        self.assertEqual(c.terms, ["Summer 2028"])
        self.assertIn("Summer2028-Internships", c.sources[0][1])
        self.assertEqual(F.term_of({"title": "Software Engineer Intern", "terms": ["Summer 2028"]}), (True, "Summer 2028"))
        self.assertEqual(F.term_of({"title": "Software Engineer Intern", "terms": ["Fall 2027"]})[0], False)
        self.assertEqual(F.term_of({"title": "Software Engineer Intern (Fall 2028)"})[0], False)
        self.assertEqual(F.term_of({"title": "Software Engineer Intern - Summer 2028"}), (True, "Summer 2028"))
        self.assertEqual(F.term_of({"title": "Software Engineer Intern 2027"})[0], False)
        self.assertEqual(F.term_of({"title": "Software Engineer Intern"}), (True, "not stated"))

    def test_languages(self):
        self.assertEqual(F.parse_languages("English (fluent), French (basic), Spanish"), {"en", "es"})
        german = ("Wir suchen eine Werkstudentin oder einen Werkstudenten f\u00fcr unser Team und bieten die M\u00f6glichkeit, "
                  "mit erfahrenen Kolleginnen und Kollegen an der Entwicklung der Plattform zu arbeiten. Sie ist ein Teil der Abteilung. ") * 8
        F.configure({"languages": "English, Spanish"})
        self.assertTrue(F.other_language(german))
        self.assertEqual(F.judge(german, {"eu"}, False)["verdict"], "drop")
        F.configure({"languages": "English, German"})
        self.assertFalse(F.other_language(german))
        F.configure({})                                    # languages not given: nothing is left out for its language
        self.assertFalse(F.other_language(german))

    def test_avoid(self):
        self.assertEqual(F.parse_avoid("Acme, defense companies, unpaid roles and sales"), ["acme", "defense", "unpaid", "sales"])
        self.assertEqual(F.parse_avoid("nothing in particular"), [])


class Places(unittest.TestCase):
    def regs(self, where, *locs):
        F.configure({"locations": where})
        return F.place_regs(list(locs))

    def test_whole_regions(self):
        self.assertEqual(self.regs("anywhere in the US", "Austin, TX"), {"us"})
        self.assertEqual(self.regs("anywhere in the US", "Remote"), {"us"})
        self.assertEqual(self.regs("anywhere in the US", "London, UK"), set())
        self.assertEqual(self.regs("anywhere in the US", "Toronto, ON, Canada"), set())
        self.assertEqual(self.regs("US, Canada", "Toronto, ON, Canada"), {"ca"})
        self.assertEqual(self.regs("Europe", "Berlin, Germany", "London, UK"), {"eu", "uk"})
        self.assertEqual(self.regs("EU", "London, UK"), set())
        self.assertEqual(self.regs("", "Bangalore, India"), {"other"})          # nothing typed: anywhere
        self.assertEqual(self.regs("anywhere", "Tokyo, Japan"), {"other"})

    def test_countries_states_and_cities(self):
        self.assertEqual(self.regs("Spain", "Barcelona"), {"eu"})
        self.assertEqual(self.regs("Spain", "Berlin, Germany"), set())
        self.assertEqual(self.regs("Texas or California", "Austin, TX"), {"us"})
        self.assertEqual(self.regs("Texas or California", "Sunnyvale, CA"), {"us"})
        self.assertEqual(self.regs("Texas or California", "New York, NY"), set())
        self.assertEqual(self.regs("London", "London, UK"), {"uk"})
        self.assertEqual(self.regs("London", "Manchester, UK"), set())
        self.assertEqual(self.regs("London, UK", "Manchester, UK"), set())         # "UK" only says where London is
        self.assertEqual(self.regs("Madrid, Spain", "Barcelona"), set())
        self.assertEqual(self.regs("Austin, Texas", "Dallas, TX"), set())
        self.assertEqual(self.regs("Bay Area", "Palo Alto, CA"), {"us"})
        self.assertEqual(self.regs("NYC", "New York, NY"), {"us"})
        self.assertEqual(self.regs("Toronto, CA", "Toronto, ON, Canada"), {"ca"})

    def test_remote(self):
        self.assertEqual(self.regs("London or remote", "Remote, UK"), {"uk"})
        self.assertEqual(self.regs("London or remote", "Remote"), set())             # "Remote" alone is read as the US
        self.assertEqual(self.regs("remote", "Remote in USA"), {"us"})
        self.assertEqual(self.regs("remote", "Austin, TX"), set())
        where = "Lisbon, Porto, remote in the EU"                                   # remote only inside the place named
        self.assertEqual(self.regs(where, "Remote - Germany"), {"eu"})
        self.assertEqual(self.regs(where, "Berlin, Germany"), set())
        self.assertEqual(self.regs(where, "Remote, US"), set())
        self.assertEqual(self.regs("remote in Spain", "Remote, Spain"), {"eu"})
        self.assertEqual(self.regs("remote in Spain", "Madrid, Spain"), set())

    def test_cities_next_to_a_whole_region_are_favorites(self):
        c = F.configure({"locations": "anywhere in the US, ideally San Francisco or NYC"})
        self.assertEqual(c.scope.regions, {"us"})
        self.assertFalse(c.scope.terms)
        self.assertTrue(c.favorite.search("New York, NY") and c.favorite.search("San Francisco, CA"))
        self.assertFalse(c.favorite.search("Austin, TX"))
        self.assertEqual(F.place_regs(["Austin, TX"]), {"us"})


class Roles(unittest.TestCase):
    def test_software(self):
        c = F.configure({"roles": "software engineering internship"})
        self.assertEqual([n for n, _p in c.want], ["software", "systems", "ml", "web"])
        self.assertGreater(F.role_score("Software Engineer Intern"), 0)
        self.assertGreater(F.role_score("Embedded Firmware Engineering Intern"), 0)
        self.assertGreater(F.role_score("Machine Learning Engineer Intern"), 0)
        for title in ("Marketing Intern", "Mechanical Engineering Intern", "Financial Analyst Intern", "Data Analyst Intern", "Product Manager Intern"):
            self.assertEqual(F.role_score(title), 0, title)
        self.assertGreater(F.role_score("Software Engineer Intern, Marketing Technology"), 0)

    def test_what_was_typed_first_ranks_first(self):
        F.configure({"roles": "embedded systems internship"})
        embedded, plain = F.role_score("Embedded Software Engineer Intern"), F.role_score("Software Engineer Intern")
        self.assertGreater(embedded, plain)
        F.configure({"roles": "machine learning internship"})
        self.assertGreater(F.role_score("Machine Learning Engineer Intern"), F.role_score("Software Engineer Intern"))
        self.assertGreater(F.role_score("Machine Learning Research Scientist Intern"), 0)

    def test_other_fields(self):
        F.configure({"roles": "marketing internship"})
        self.assertGreater(F.role_score("Marketing Intern"), 0)
        self.assertGreater(F.role_score("Product Marketing Intern"), 0)
        for title in ("Software Engineer Intern", "Sales Intern", "Customer Support Intern"):
            self.assertEqual(F.role_score(title), 0, title)
        F.configure({"roles": "mechanical engineering internship"})
        self.assertGreater(F.role_score("Mechanical Engineer Intern"), F.role_score("Manufacturing Engineering Intern"))
        self.assertGreater(F.role_score("Manufacturing Engineering Intern"), 0)
        self.assertEqual(F.role_score("Software Engineer Intern"), 0)
        for title in ("Manufacturing Software Engineer Intern", "Backend Developer Intern, Digital Manufacturing"):
            self.assertEqual(F.role_score(title), 0, title)                # software was not asked for
        self.assertEqual(F.role_score("Hardware Test Intern", "Hardware Engineering"), 0)
        F.configure({"roles": "data science internship"})
        self.assertGreater(F.role_score("Data Scientist Intern"), 0)
        self.assertEqual(F.role_score("Marketing Intern"), 0)
        F.configure({"roles": "software engineering or product management internships"})
        self.assertGreater(F.role_score("Product Manager Intern", "Product Management"), 0)
        self.assertGreater(F.role_score("Software Engineer Intern", "Software Engineering"), 0)

    def test_degree_and_year(self):
        self.assertEqual(F.configure({"degree": "MSc Robotics, Example University"}).degree, "masters")
        self.assertEqual(F.configure({"degree": "BSc Computer Science"}).degree, "undergrad")
        self.assertTrue(F.configure({"year_of_study": "First year"}).early)
        self.assertFalse(F.configure({"year_of_study": "Third year"}).early)


SIMPLIFY = [  # the shape of the public lists' rows
    ("Acme Robotics", "Software Engineer Intern", "San Francisco, CA", "https://job-boards.greenhouse.io/acme/jobs/1001", "This is a paid internship. CPT and OPT candidates are welcome to apply."),
    ("Bolt Systems", "Backend Engineer Intern", "New York, NY", "https://job-boards.greenhouse.io/bolt/jobs/1002", "We are unable to sponsor visas for this position."),
    ("Cedar Labs", "Software Engineering Intern", "Austin, TX", "https://job-boards.greenhouse.io/cedar/jobs/1003", "US citizenship is required for this position."),
    ("Delta Cloud", "Platform Engineer Intern", "Milan, Italy", "https://job-boards.greenhouse.io/delta/jobs/1004", "We are unable to sponsor visas for this position."),
    ("Echo Health", "Marketing Intern", "Boston, MA", "https://job-boards.greenhouse.io/echo/jobs/1005", "Join our marketing team."),
    ("Fjord Data", "Software Engineer Intern", "Seattle, WA", "https://job-boards.greenhouse.io/fjord/jobs/1006", "CLOSED"),
    ("Gamma AI", "Machine Learning Engineer Intern", "Remote", "https://job-boards.greenhouse.io/gamma/jobs/1007", "Join our team and train models."),
    ("Helix Bio", "Software Developer Intern", "Toronto, ON, Canada", "https://job-boards.greenhouse.io/helix/jobs/1008", "Join our team."),
]
BODY = dict((url.rsplit("/", 1)[1], text) for _c, _t, _l, url, text in SIMPLIFY)


def fake_fetch(url, accept="application/json", timeout=10, tries=2, limit=0):
    """Stands in for the internet: one list on GitHub, and Greenhouse's API for the postings above."""
    F.NET["ok"] += 1
    if "SimplifyJobs" in url:
        rows = [{"company_name": c, "title": t, "locations": [loc], "url": u, "date_posted": int(F.NOW - 86400), "active": True,
                 "is_visible": True, "terms": ["Summer 2027"], "category": "Software Engineering", "sponsorship": "Other", "degrees": ["Bachelor's"]}
                for c, t, loc, u, _x in SIMPLIFY]
        return 200, json.dumps(rows).encode()
    if "boards-api.greenhouse.io" in url and "/jobs/" in url:
        jid = url.split("/jobs/")[1].split("?")[0]
        if BODY.get(jid, "CLOSED") == "CLOSED":
            return 404, b""
        return 200, json.dumps({"content": "<p>%s</p><p>%s</p>" % (BODY[jid], FILLER * 3), "first_published": "2026-12-09T10:00:00Z", "questions": []}).encode()
    return 404, b""


class WholeRun(unittest.TestCase):
    def setUp(self):
        self.real_fetch, F.fetch = F.fetch, fake_fetch
        for counter in (F.NET, F.MISSED, F.STRIKES):
            counter.clear()
        F.BACKED_OFF.clear()
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "scan data")        # a space in the path, as on many Windows computers
        os.makedirs(self.data)

    def tearDown(self):
        F.fetch = self.real_fetch
        self.tmp.cleanup()

    def run_scan(self, settings, *args, **kw):
        folder = kw.get("data") or self.data
        path = os.path.join(self.tmp.name, "settings.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(settings, f)
        out = io.StringIO()
        with redirect_stdout(out):
            code = F.main(["--settings", path, "--data", folder, "--apps", folder] + list(args))
        return code, out.getvalue()

    def companies(self, folder=None):
        with open(os.path.join(folder or self.data, "last_batch_items.json"), encoding="utf-8") as f:
            return [x["company"] for x in json.load(f)]

    def test_someone_who_needs_sponsorship(self):
        person = dict(STUDENT_VISA, roles="software engineering internship", locations="anywhere in the US, Italy", terms=["Summer 2027"])
        code, text = self.run_scan(person)
        self.assertEqual(code, 0, text)
        got = self.companies()
        self.assertEqual(set(got), {"Acme Robotics", "Delta Cloud", "Gamma AI"})    # Delta is in Italy: no sponsorship needed there
        self.assertIn("no sponsorship 1", text)
        self.assertIn("US citizenship or clearance required 1", text)
        self.assertIn("closed 1", text)
        self.assertIn("place out of scope 1", text)
        self.assertIn("not a role you asked for 1", text)
        self.assertIn("sponsorship needed: yes in US; no in EU", text)
        self.assertIn('Sponsorship stated: yes \u2014 "CPT and OPT candidates are welcome to apply', text)
        self.assertNotIn("NO NETWORK", text)                                       # lists that are not on GitHub are not a network problem
        code, text = self.run_scan(person)                                         # the next run never repeats a posting
        self.assertEqual((code, self.companies()), (0, []))
        self.assertIn("NOTHING LEFT IN THE QUEUE", text)

    def test_someone_who_needs_none_keeps_the_no_sponsorship_postings(self):
        person = dict(US_CITIZEN, roles="software engineering internship", locations="anywhere in the US", terms=["Summer 2027"])
        code, text = self.run_scan(person)
        self.assertEqual(code, 0, text)
        self.assertEqual(set(self.companies()), {"Acme Robotics", "Bolt Systems", "Cedar Labs", "Gamma AI"})
        self.assertNotIn("no sponsorship 1", text)
        self.assertNotIn("Sponsorship stated", text)

    def test_log_and_thumbs_down_are_left_out(self):
        with open(os.path.join(self.data, "applications.csv"), "w", encoding="utf-8", newline="") as f:
            f.write("date,company,role,location,job_url,application_url,status\n2026-12-01,Acme Robotics,Software Engineer Intern,SF,https://job-boards.greenhouse.io/acme/jobs/1001,,submitted\n")
        with open(os.path.join(self.data, "job_dislikes.md"), "w", encoding="utf-8") as f:
            f.write("# Jobs I said no to\n- 2026-12-02: Gamma AI \u2014 Machine Learning Engineer Intern (Remote). Why: Wrong place\n")
        person = dict(US_CITIZEN, roles="software engineering internship", locations="anywhere in the US", terms=["Summer 2027"])
        code, text = self.run_scan(person)
        self.assertEqual(set(self.companies()), {"Bolt Systems", "Cedar Labs"})
        self.assertIn("already in your log 1", text)
        self.assertIn("you turned it down 1", text)

    def test_memory_line_stands_in_for_saved_files(self):
        person = dict(US_CITIZEN, roles="software engineering internship", locations="anywhere in the US", terms=["Summer 2027"])
        memory = os.path.join(self.tmp.name, "memory.txt")
        done = os.path.join(self.tmp.name, "done.txt")
        with open(done, "w", encoding="utf-8") as f:
            f.write("https://job-boards.greenhouse.io/bolt/jobs/1002\n")
        code, text = self.run_scan(person, "--memory", memory, "--done", done, "--count", "2", "--extra", "0")
        self.assertEqual(code, 0, text)
        first = self.companies()
        self.assertEqual(len(first), 2)
        self.assertNotIn("Bolt Systems", first)
        line = [x for x in text.splitlines() if x.startswith("SCAN MEMORY")][-1]
        with open(memory, "w", encoding="utf-8") as f:                              # what a cloud run saves and gives back
            f.write("Here is the line:\n" + line.split(": ", 1)[1].upper().lower() + "\n")
        fresh = os.path.join(self.tmp.name, "another computer")
        os.makedirs(fresh)
        code, text = self.run_scan(person, "--memory", memory, data=fresh)
        second = self.companies(fresh)
        self.assertEqual(len(second), 1, text)                                     # 4 fit; 2 were shown, 1 was applied to
        self.assertFalse(set(first) & set(second))
        self.assertNotIn("Bolt Systems", second)
        self.assertIn("done:", [x for x in text.splitlines() if x.startswith("SCAN MEMORY")][-1])

    def test_fixing_the_settings_and_redo(self):
        wrong = dict(roles="software engineering internship", locations="anywhere in the US", terms=["Summer 2027"], sponsorship="Yes", citizenship="Italian")
        code, text = self.run_scan(wrong)
        self.assertEqual(set(self.companies()), {"Acme Robotics", "Gamma AI"})
        self.assertIn("no sponsorship 1", text)
        right = dict(wrong, needs_sponsorship=False, us_citizen=True)
        code, text = self.run_scan(right, "--redo")                               # same folder, minutes later
        self.assertEqual(code, 0, text)
        self.assertEqual(set(self.companies()), {"Acme Robotics", "Bolt Systems", "Cedar Labs", "Gamma AI"})
        self.assertNotIn("no sponsorship 1", text)                                # read again under the new answers
        code, text = self.run_scan(right)                                         # and without --redo nothing repeats
        self.assertEqual(self.companies(), [])

    def test_blocked_job_sites_are_said_plainly(self):
        def blocked(url, accept="application/json", timeout=10, tries=2, limit=0):
            if "SimplifyJobs" in url:
                return fake_fetch(url)
            F.NET["fail"] += 1                                                     # what a cloud that blocks job sites answers
            F.MISSED[url.split("/")[2]] += 1
            return 403, b""
        F.fetch = blocked
        person = dict(US_CITIZEN, roles="software engineering internship", locations="anywhere in the US", terms=["Summer 2027"])
        code, text = self.run_scan(person)
        self.assertEqual(code, 0, text)
        self.assertIn("NO NETWORK", text)
        self.assertIn("boards-api.greenhouse.io", text)
        self.assertNotIn("Sponsorship stated: yes", text)                         # nothing was read, so nothing is claimed

    def test_again_and_bad_settings(self):
        code, text = self.run_scan({}, "--again")
        self.assertEqual((code, text.strip()), (0, "No batch yet. Run without --again."))
        bad = os.path.join(self.tmp.name, "bad.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{not json")
        out = io.StringIO()
        with redirect_stdout(out):
            code = F.main(["--settings", bad, "--data", self.data])
        self.assertEqual(code, 4)
        self.assertIn("SETTINGS FILE NOT READ", out.getvalue())


class Refuser(BaseHTTPRequestHandler):
    hits = []

    def do_GET(self):
        Refuser.hits.append(self.path)
        code = 429 if self.path.startswith("/slow") else 403
        self.send_response(code)
        if code == 429:
            self.send_header("Retry-After", "1")
        self.end_headers()

    def log_message(self, *a):
        pass


class Polite(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Refuser)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Refuser.hits[:] = []
        F.BACKED_OFF.clear()
        F.STRIKES.clear()

    def test_a_site_that_refuses_is_left_alone(self):
        for i in range(3):
            self.assertEqual(F.fetch(self.base + "/blocked/%d" % i)[0], 403)
        self.assertEqual(len(Refuser.hits), 3)                       # a 403 is never asked twice
        for i in range(5):
            F.fetch(self.base + "/blocked/again/%d" % i)
        self.assertEqual(len(Refuser.hits), 3, "kept asking a site that refused three times in a row")
        self.assertTrue(F.BACKED_OFF)

    def test_too_many_requests_waits_then_stops(self):
        started = time.time()
        self.assertEqual(F.fetch(self.base + "/slow/1")[0], 429)
        self.assertEqual(len(Refuser.hits), 2)                       # one retry, after the wait the site asked for
        self.assertGreaterEqual(time.time() - started, 1.0)

    def test_says_what_it_is(self):
        self.assertIn("job-scan", F.UA)
        self.assertNotIn("Chrome", F.UA)
        self.assertNotIn("Safari", F.UA)


class Small(unittest.TestCase):
    def test_job_keys(self):
        self.assertEqual(F.jobkey("https://job-boards.greenhouse.io/acme/jobs/1001?gh_src=x"), "gh:1001")
        self.assertEqual(F.jobkey("https://boards.greenhouse.io/acme/jobs/1001"), "gh:1001")
        self.assertEqual(F.jobkey("https://jobs.lever.co/acme/0f8fad5b-d9cb-469f-a165-70867728950e/apply"), "lever:0f8fad5b-d9cb-469f-a165-70867728950e")

    def test_memory_round_trip(self):
        state = {"shown": {"gh:1": {"t": F.NOW}, "gh:2": {"t": F.NOW - 3 * 86400}, "gh:3": {"t": F.NOW - 30 * 86400}}, "done": [F.short_hash("gh:9")]}
        line = F.write_memory(state)
        shown, done = F.read_memory("SCAN MEMORY: " + line)
        self.assertEqual(set(shown), {F.short_hash("gh:1"), F.short_hash("gh:2")})      # 30 days ago has expired
        self.assertEqual(done, {F.short_hash("gh:9")})
        self.assertEqual(F.read_memory("nonsense with no memory in it"), ({}, set()))

    def test_no_personal_settings_in_the_script(self):
        with open(os.path.join(os.path.dirname(os.path.abspath(F.__file__)), "find_jobs.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("/Users/", src)
        self.assertNotIn("C:\\\\Users", src)


KIT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def kit_file(*name):
    with open(os.path.join(KIT, *name), encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")        # a Windows checkout may change line endings


class Kit(unittest.TestCase):
    """The routine that runs the scanner: its instructions exist twice and must say the same."""

    def prompts(self):
        md, page = kit_file("starter-routines.md"), kit_file("worklaude.html")
        a = md.index("```\n", md.index("## job-shortlist")) + 4
        mark = '"job-shortlist": `'
        b = page.index(mark) + len(mark)
        return md[a:md.index("\n```", a)], page[b:page.index("`", b)]

    def test_the_page_and_starter_routines_say_the_same(self):
        md, page = self.prompts()
        self.assertEqual(md, page)

    def test_the_routine_runs_the_scanner_first_with_flags_it_has(self):
        prompt = self.prompts()[0]
        self.assertLess(prompt.index("run the job scanner"), prompt.index("Search the web"))
        repo = kit_file("worklaude.html").split('KIT_REPO = "', 1)[1].split('"', 1)[0]
        self.assertIn("https://raw.githubusercontent.com/%s/main/scanner/find_jobs.py" % repo, prompt)
        src = kit_file("scanner", "find_jobs.py")
        for flag in ("--settings", "--memory", "--count", "--extra", "--budget", "--again", "--status", "--redo"):
            self.assertIn(flag, prompt)
            self.assertIn('"%s"' % flag, src)
        for key in ("roles", "locations", "avoid", "sponsorship", "work_authorization", "visa_status", "citizenship", "graduation",
                    "degree", "year_of_study", "languages", "start", "needs_sponsorship", "us_citizen", "grad_year", "terms", "reads"):
            self.assertIn('"%s"' % key, prompt)
            self.assertIn('"%s"' % key, src)
        for said in ("RUN AGAIN", "NO NETWORK", "SCAN MEMORY", "NOT CHECKED", "COULD NOT READ", "Your settings", "last_batch_items.json"):
            self.assertIn(said, prompt)
            self.assertIn(said, src)
        self.assertNotIn("<<", prompt.split("STEPS", 1)[1])                      # the page refuses a prompt with an unfilled part

    def test_the_example_settings_are_read(self):
        c = F.configure(json.loads(kit_file("scanner", "scanner-settings.example.json")))
        self.assertEqual((c.needs["eu"], c.needs["us"], c.us_citizen, c.grad_year), (False, True, False, 2028))
        self.assertEqual(c.reads, {"pt", "en", "fr"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
