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

    def test_a_language_can_be_listed_lower(self):
        c = F.configure({"languages": "English, French", "lower_languages": ["fr"]})
        self.assertEqual(c.lower, ["fr"])
        self.assertIn("listed lower: titles in French", c.read)
        self.assertEqual(F.configure({"languages": "English, French"}).lower, [])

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

    def test_aerospace(self):
        c = F.configure({"roles": "aerospace engineer internship"})
        self.assertEqual([n for n, _p in c.want], ["aerospace", "mechanical"])
        aero = F.role_score("Aerospace Engineering Intern")
        for title in ("Propulsion Engineering Intern (Summer 2027)", "Flight Test Engineer Intern", "GNC Engineering Intern", "Avionics Hardware Engineer Intern"):
            self.assertGreater(F.role_score(title), F.role_score("Manufacturing Engineering Intern"), title)
            self.assertGreaterEqual(aero, F.role_score(title), title)
        self.assertGreater(F.role_score("Mechanical Engineering Intern"), 0)
        for title in ("HDD Test Engineer Intern", "System Engineer Intern", "FPGA Design Engineer Intern", "AI/ML Intern - Vehicle Infotainment"):
            self.assertEqual(F.role_score(title), 0, title)                                  # engineering, but not this kind
        self.assertGreater(F.role_score("Engineering Intern", "Aerospace & Defense"), 0)       # the list files it under aerospace
        for title in ("Quality Technician Intern", "Civil Engineering Intern", "Flight Software Engineer Intern", "Software Engineer Intern",
                      "Electrical Engineering Intern", "Marketing Intern", "Supply Chain Intern - Space", "Investment Banking Summer Analyst"):
            self.assertEqual(F.role_score(title), 0, title)

    def test_mergers_and_acquisitions(self):
        c = F.configure({"roles": "M&A analyst internship"})
        self.assertEqual([n for n, _p in c.want], ["banking", "markets"])                    # deals first, investing lower down
        for title in ("Mergers and Acquisitions Intern", "Investment Banking Summer Analyst", "2028 Investment Banking Summer Analyst",
                      "Corporate Development Intern", "Private Equity Summer Analyst", "Equity Research Intern", "Capital Markets Intern"):
            self.assertGreater(F.role_score(title), 0, title)                                # "analyst" is a business word too: it stays
        self.assertGreater(F.role_score("M&A Analyst Intern"), F.role_score("Investment Banking Summer Analyst"))
        self.assertGreater(F.role_score("Investment Banking Summer Analyst"), F.role_score("Equity Research Intern"))
        self.assertGreater(F.role_score("2028 Summer Analyst", "Investment banking"), 0)
        for title in ("Finance Intern", "Accounting Intern", "Wealth Management Intern", "Transaction Platform Software Engineer Intern",
                      "Data Analyst Intern", "Business Analyst Intern", "Quantitative Trading Intern", "Software Engineer Intern", "Strategy Intern",
                      "1L Summer Associate", "Summer Associate, Client Service, 2027", "Digital Asset Management Intern",
                      "Post-Investments Technology Intern", "Technology Summer Analyst Intern - Application Development",
                      "2027 Summer IT Operations & Asset Management Intern", "Real Estate Investment Accounting Intern"):
            self.assertEqual(F.role_score(title), 0, title)
        self.assertEqual(F.role_score("Client Advisor Intern", "Wealth management"), 0)
        for title in ("2028 Investment Banking Summer Analyst", "Off-Cycle Analyst, M&A", "Spring Week 2027"):
            self.assertTrue(F.INTERN.search(title), title)                                   # what banks call their internships
        self.assertFalse(F.INTERN.search("Investment Banking Analyst"))                      # a full-time job

    def test_any_other_field_is_typed_in(self):
        F.configure({"roles": "nursing internship"})
        for title in ("Nurse Intern", "Nursing Extern - Summer", "Student Nurse Intern"):
            self.assertGreater(F.role_score(title), 0, title)
        self.assertEqual(F.role_score("Software Engineer Intern"), 0)
        c = F.configure({"roles": "marine biology research internship"})
        self.assertIn("lower down", " ".join(c.read))
        for title in ("Marine Science Intern", "Biology Intern", "Marine Biologist Intern"):  # part of what was typed: listed, lower down
            self.assertGreater(F.role_score(title), 0, title)
            self.assertLess(F.role_score(title), F.role_score("Marine Biology Research Intern"), title)
        for title in ("Research Intern", "Marketing Intern", "Software Engineer Intern"):
            self.assertEqual(F.role_score(title), 0, title)

    def test_exact_role_words(self):
        c = F.configure({"roles": "journalism internship", "role_include": ["editorial", "reporter"], "role_exclude": ["content"]})
        for title in ("Editorial Intern", "Journalism Intern", "Staff Reporter Intern"):
            self.assertGreater(F.role_score(title), 0, title)
        self.assertEqual([t for t, _r in c.role_exclude], ["content"])
        self.assertIn("content", [x for x in c.read if x.startswith("left out")][0])

    def test_ready_made_fields(self):
        self.assertEqual([n for n, _p in F.configure({"role_focus": ["engineering"]}).want], ["hardware", "aerospace", "mechanical"])
        self.assertEqual([n for n, _p in F.configure({"role_focus": ["finance"]}).want], ["banking", "markets", "finance"])
        self.assertGreater(F.role_score("Financial Analyst Intern"), 0)
        self.assertEqual(F.role_score("Aerospace Engineering Intern"), 0)
        self.assertEqual([n for n, _p in F.configure({"role_focus": ["software"]}).want], ["software"])

    def test_each_field_gets_its_lists(self):
        def lists(**kw):
            return [n for n, _u in F.configure(kw).sources]
        tech = lists(roles="software engineering internship")
        self.assertIn("speedy", tech)
        self.assertFalse(set(tech) & set(F.SMALL_LISTS))
        aero = lists(roles="aerospace engineer internship")
        self.assertEqual(aero, ["simplify", "vansh", "cooper", "tracker05", "thebargon"])    # no software-only lists
        self.assertEqual(lists(roles="M&A analyst internship"), ["simplify", "vansh", "cooper", "sifter"])
        self.assertEqual(lists(roles="nursing internship"), ["simplify", "vansh", "cooper"])
        both = lists(roles="software engineering or investment banking internships")
        self.assertTrue({"speedy", "sifter"} <= set(both))

    def test_banks_hire_a_year_ahead(self):
        c = F.configure({"roles": "investment banking internship", "graduation": "May 2029"})
        self.assertIn("summer %d" % (c.year + 1), c.terms_low)                                 # the summer before graduating
        c = F.configure({"roles": "investment banking internship", "graduation": "May 2029", "terms": ["Summer 2027"]})
        self.assertEqual(c.terms, ["Summer 2027"])                                            # exact values win
        self.assertEqual(len(F.configure({"roles": "software engineering internship", "graduation": "May 2029"}).terms), 3)

    def test_degree_and_year(self):
        self.assertEqual(F.configure({"degree": "MSc Robotics, Example University"}).degree, "masters")
        self.assertEqual(F.configure({"degree": "BSc Computer Science"}).degree, "undergrad")
        self.assertTrue(F.configure({"year_of_study": "First year"}).early)
        self.assertFalse(F.configure({"year_of_study": "Third year"}).early)


MECH_LIST = """# Summer 2027 Mechanical Engineering Internships
| | | |
|---|---|---|
| **[Drop Radar](#drop-radar)** | A forecast. | x |

## Summer 2027  (3 employer-stated)
| Company | Role | Category | Location | Skills | Posted | Apply |
|---|---|---|---|---|---|---|
| Orbit Works ✓ | Propulsion Engineering Intern (Summer 2027) 🆕 | Aerospace & Defense | Hawthorne, CA | CFD | Dec 01, 2026 | [Apply](https://job-boards.greenhouse.io/orbitworks/jobs/3001) |
| Skyward Air | Structures Engineering Intern 🇺🇸 | Structures & Materials | Wichita, KS; Tulsa, OK | FEA | Dec 02, 2026 | [Apply](https://careers-skyward.icims.com/jobs/3002/job) |
| Tiny Shop | Mechanical Design Intern 🛂 | Design & CAD | Reno, NV | CAD | Dec 03, 2026 | [Apply](https://tinyshop.example.com/careers/3003) |

## Fall 2026  (1 employer-stated)
| Company | Role | Category | Location | Skills | Posted | Apply |
|---|---|---|---|---|---|---|
| Keel Marine | Manufacturing Engineering Co-op | Manufacturing & Process | Mobile, AL | Lean | Sep 01, 2026 | [Apply](https://jobs.lever.co/keel/3004) |

## Drop Radar
| Company | Typical opening | Expected this cycle | Status |
|---|---|---|---|
| Orbit Works | Jun 11 | dropped Jun 11 | [open now](https://job-boards.greenhouse.io/orbitworks/jobs/9999) |
"""
MECH_LIST_2 = """| Company | Discipline | Position | Location | Status | Posted | First found | Last verified | Link |
|---|---|---|---|---|---|---|---|---|
| Glide Aero | Aerospace | Aerodynamics Intern - Summer 2027 | Los Angeles, CA | open | 2026-11-30 | 2026-11-30 | 2026-12-10 | <a href="https://jobs.lever.co/glide/3005">View job</a> |
| Old Forge | Manufacturing | Mechanical Engineering Intern | Erie, PA | closed | 2026-08-31 | 2026-09-01 | 2026-12-10 | <a href="https://jobs.lever.co/oldforge/3006">View job</a> |
"""
BANK_LIST = """# Summer 2027 and 2028 finance internships, and first jobs
## New this week (2)
| Firm | Role | Location | Area | Class of | Opened | Apply by |
|---|---|---|---|---|---|---|
| Harbor Partners | [2028 Investment Banking Summer Analyst](https://harbor.wd1.myworkdayjobs.com/careers/job/NC/IB-Summer-Analyst_R4001) | Charlotte, NC | Investment banking | 2029 | Dec 8, 2026 | Rolling |

## Summer 2027 finance internships (2)
| Firm | Role | Location | Area | Class of | Apply by |
|---|---|---|---|---|---|
| Quay Advisors | [M&A Summer Analyst Intern](https://job-boards.greenhouse.io/quay/jobs/4002) | Chicago, IL | Investment banking | 2028 | Rolling |
| Ledger Bank | [Wealth Management Intern](https://ledgerbank.example.com/jobs/4003) | Boston, MA | Wealth management | 2028, 2029 | Dec 31, 2026 |

## Summer 2028 finance internships (1)
| Firm | Role | Location | Area | Class of | Apply by |
|---|---|---|---|---|---|
| Harbor Partners | [2028 Investment Banking Summer Analyst](https://harbor.wd1.myworkdayjobs.com/careers/job/NC/IB-Summer-Analyst_R4001) | Charlotte, NC | Investment banking | 2029 | Rolling |

## Open to sophomores, class of 2029 (1)
| Firm | Role | Location | Area | Class of | Apply by |
|---|---|---|---|---|---|
| Harbor Partners | [2028 Investment Banking Summer Analyst](https://harbor.wd1.myworkdayjobs.com/careers/job/NC/IB-Summer-Analyst_R4001) | Charlotte, NC | Investment banking | 2029 | Rolling |

## Full-time roles for new graduates (1)
| Firm | Role | Location | Area | Class of | Apply by |
|---|---|---|---|---|---|
| Quay Advisors | [Investment Banking Analyst](https://job-boards.greenhouse.io/quay/jobs/4004) | Chicago, IL | Investment banking | 2027 | Rolling |
"""


class Lists(unittest.TestCase):
    """The lists for mechanical, aerospace and finance internships, in the shape they are written in."""
    def setUp(self):
        F.configure({})

    def test_mechanical_list(self):
        recs, flags = F.parse_source("tracker05", MECH_LIST.encode("utf-8"))
        self.assertEqual([r["company"] for r in recs], ["Orbit Works", "Skyward Air", "Keel Marine"])     # the heading tables are not rows
        self.assertEqual(F.LEFT_OUT["tracker05"], 1)                    # a link to a site that is not a known job board is not used
        first = recs[0]
        self.assertEqual((first["title"], first["cat"], first["terms"]), ("Propulsion Engineering Intern (Summer 2027)", "Aerospace & Defense", ["Summer 2027"]))
        self.assertEqual(recs[1]["locs"], ["Wichita, KS", "Tulsa, OK"])
        self.assertEqual(recs[2]["terms"], ["Fall 2026"])
        self.assertEqual(sorted(f for _c, _t, f in flags), ["h1b", "list: citizenship", "list: no sponsorship"])
        self.assertTrue(first["posted"])

    def test_second_mechanical_list(self):
        recs, _flags = F.parse_source("thebargon", MECH_LIST_2.encode("utf-8"))
        self.assertEqual([(r["company"], r["cat"], r["url"]) for r in recs], [("Glide Aero", "Aerospace", "https://jobs.lever.co/glide/3005")])   # closed rows are left out

    def test_finance_list(self):
        recs, _flags = F.parse_source("sifter", BANK_LIST.encode("utf-8"))
        self.assertEqual([(r["company"], r["terms"], r["classes"]) for r in recs],
                         [("Quay Advisors", ["Summer 2027"], [2028]), ("Harbor Partners", ["Summer 2028"], [2029])])   # once each, no full-time jobs
        self.assertEqual(F.LEFT_OUT["sifter"], 1)
        self.assertEqual(recs[0]["cat"], "Investment banking")
        self.assertEqual(F.form_type(recs[1]["url"]), ("Workday", True))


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


BODY.update({"3001": "Join our propulsion team for the summer.", "4002": "Join our mergers and acquisitions team for the summer.",
             "5001": "Join our avionics team for the summer."})


def field_fetch(url, accept="application/json", timeout=10, tries=2, limit=0):
    """The internet for someone outside software: the mechanical and finance lists, one company's job board, one careers page."""
    if "Tracker05" in url:
        return 200, MECH_LIST.encode("utf-8")
    if "thebargon" in url:
        return 200, MECH_LIST_2.encode("utf-8")
    if "sifterfinance" in url:
        return 200, BANK_LIST.encode("utf-8")
    if url.endswith("/v1/boards/vegalaunch"):
        return 200, b'{"name": "Vega Launch"}'
    if url.endswith("/v1/boards/vegalaunch/jobs"):
        jobs = [{"title": "Avionics Engineering Intern", "location": {"name": "Long Beach, CA"}, "first_published": "2026-12-05T10:00:00Z",
                 "absolute_url": "https://job-boards.greenhouse.io/vegalaunch/jobs/5001"},
                {"title": "Senior Propulsion Engineer", "location": {"name": "Long Beach, CA"}, "first_published": "2026-12-05T10:00:00Z",
                 "absolute_url": "https://job-boards.greenhouse.io/vegalaunch/jobs/5002"}]
        return 200, json.dumps({"jobs": jobs}).encode()
    if "icims.com" in url:
        return 200, ("<html><body><h1>Structures Engineering Intern</h1><p>%s</p></body></html>" % (FILLER * 12)).encode()
    return fake_fetch(url, accept, timeout, tries, limit)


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

    def test_aerospace_with_named_companies(self):
        F.fetch = field_fetch
        person = dict(US_CITIZEN, roles="aerospace engineer internship", locations="anywhere in the US", terms=["Summer 2027"],
                      companies=["Vega Launch", "Big Prime Aerospace"])
        code, text = self.run_scan(person, "--extra", "0")
        self.assertEqual(code, 0, text)
        got = self.companies()
        self.assertEqual(set(got), {"Orbit Works", "Vega Launch", "Skyward Air"})   # the list's rows, and the internship on the named company's board
        self.assertEqual(got[-1], "Skyward Air")                                     # behind a sign-in: listed last, to fill a short batch
        self.assertIn("NEEDS SIGN-IN OR UNKNOWN FORM (1)", text)
        self.assertIn("Companies you named: 2. 1 have a job board the scanner can read whole", text)
        self.assertIn("1 do not (they hire through a sign-in site or their own site), so open their careers pages yourself: Big Prime Aerospace.", text)
        self.assertRegex(text, r"THIN COVERAGE: only 4 open internships that fit your roles, places and dates \(3 with no sign-in, 1 behind")
        self.assertIn("tracker05 3 (", text)
        self.assertIn("1 links to other sites not used", text)
        self.assertIn("another term or year 1", text)                               # the fall co-op
        self.assertIn("closed 1", text)                                              # the posting its board no longer has
        self.assertNotIn("startups", text)
        self.assertNotIn("Senior Propulsion Engineer", text)                         # internships only

    def test_mergers_and_acquisitions_says_how_little_there_is(self):
        F.fetch = field_fetch
        person = dict(US_CITIZEN, roles="M&A analyst internship", locations="anywhere in the US", terms=["Summer 2027", "Summer 2028"])
        code, text = self.run_scan(person)
        self.assertEqual(code, 0, text)
        self.assertEqual(self.companies(), ["Quay Advisors"])
        self.assertIn("another graduating class 1", text)                           # the list says class of 2029, this person graduates in 2028
        self.assertRegex(text, r"THIN COVERAGE: only 1 open internship that fits your roles, places and dates \(1 with no sign-in, 0 behind")
        self.assertIn("Many employers post only on Workday or their own sign-in sites", text)
        self.assertNotIn("Investment Banking Analyst\n", text)                      # the list's full-time jobs are not read

    def test_a_field_with_nothing_says_so(self):
        person = dict(US_CITIZEN, roles="nursing internship", locations="anywhere in the US", terms=["Summer 2027"])
        code, text = self.run_scan(person)
        self.assertEqual((code, self.companies()), (0, []))
        self.assertIn("THIN COVERAGE: no open internship that fits your roles, places and dates in the 8 postings the scanner could look through", text)
        self.assertIn("NOTHING LEFT IN THE QUEUE", text)
        code, text = self.run_scan(person, "--status")
        self.assertIn("THIN COVERAGE: no open internship", text)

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
                    "degree", "year_of_study", "languages", "start", "needs_sponsorship", "us_citizen", "grad_year", "terms", "reads",
                    "companies", "role_include", "role_exclude"):
            self.assertIn('"%s"' % key, prompt)
            self.assertIn('"%s"' % key, src)
        for said in ("RUN AGAIN", "NO NETWORK", "SCAN MEMORY", "NOT CHECKED", "COULD NOT READ", "Your settings", "last_batch_items.json", "THIN COVERAGE"):
            self.assertIn(said, prompt)
            self.assertIn(said, src)
        self.assertNotIn("<<", prompt.split("STEPS", 1)[1])                      # the page refuses a prompt with an unfilled part
        self.assertIn("internships, co-ops and student placements only", prompt)

    def test_routines_made_by_the_last_version_are_brought_up_to_date(self):
        page = kit_file("worklaude.html")
        old = page.split("const SHORTLIST_V5_STEPS = `", 1)[1].split("`;", 1)[0]     # steps 3 to 5 as version 5 wrote them
        self.assertTrue(old.startswith("3. FIRST, before any web search") and old.rstrip().endswith("never list more than 40 jobs in all."))
        self.assertNotIn("THIN COVERAGE", old)
        self.assertNotIn(old, self.prompts()[0])                                  # today's steps are not the old ones
        last = page.split("const SHORTLIST_V6_STEPS = `", 1)[1].split("`;", 1)[0]    # steps 3 to 5 as version 6 wrote them
        self.assertTrue(last.startswith("3. FIRST, before any web search") and last.rstrip().endswith("never list more than 40 jobs in all."))
        self.assertIn("THIN COVERAGE", last)
        self.assertNotIn(last, self.prompts()[0])
        self.assertNotEqual(last, old)
        v7 = page.split("const SHORTLIST_V7_STEPS = `", 1)[1].split("`;", 1)[0]      # steps 3 to 5 as version 7 wrote them
        self.assertTrue(v7.startswith("3. FIRST, before any web search") and v7.rstrip().endswith("never list more than 40 jobs in all."))
        self.assertIn('"no_board"', v7)
        self.assertNotIn(v7, self.prompts()[0])
        self.assertNotIn('"no_board"', self.prompts()[0])                         # the page no longer shows employers to open by hand
        self.assertIn('"careers"', self.prompts()[0])                             # the routine reads those careers sites itself
        self.assertNotIn(v7, (old, last))
        v9 = page.split("const SHORTLIST_V9_STEPS = `", 1)[1].split("`;", 1)[0]      # steps 3 to 5 as version 9 wrote them
        self.assertTrue(v9.startswith("3. FIRST, before any web search") and '"careers"' in v9)
        self.assertNotIn("Other jobs the search should look for", v9)
        self.assertNotIn(v9, self.prompts()[0])
        self.assertIn('"Other jobs the search should look for (used by the job search)"', self.prompts()[0])  # the box under the shortlist
        self.assertNotIn(v9, (old, last, v7))
        self.assertIn("[SHORTLIST_V9_STEPS, SHORTLIST_V7_STEPS, SHORTLIST_V6_STEPS, SHORTLIST_V5_STEPS, SHORTLIST_V2_STEPS, SHORTLIST_OLD_STEPS]", page)
        today = self.prompts()[0]                                                 # what the page swaps in: today's steps 3 to 5
        self.assertLess(today.index("3. FIRST, before any web search"), today.index("6. Reply with a numbered list"))
        for bad in ("${", "\\"):
            self.assertNotIn(bad, old)
            self.assertNotIn(bad, last)
            self.assertNotIn(bad, v7)
            self.assertNotIn(bad, v9)

    def test_the_example_settings_are_read(self):
        c = F.configure(json.loads(kit_file("scanner", "scanner-settings.example.json")))
        self.assertEqual((c.needs["eu"], c.needs["us"], c.us_citizen, c.grad_year), (False, True, False, 2028))
        self.assertEqual(c.reads, {"pt", "en", "fr"})


if __name__ == "__main__":
    unittest.main(verbosity=1)
