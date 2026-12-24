"""Tests for web/bridge.py. All data here is fictional."""

import base64
import io
import json
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
ROOT = next(p for p in WEB.parents if (p / "build.py").is_file())
sys.path[:0] = [str(WEB), str(ROOT), str(WEB / "tests")]

import yaml  # noqa: E402

import bridge  # noqa: E402
import build  # noqa: E402
import linkedin_pdf  # noqa: E402

# In the source repo the root cv.yaml is private, so the fictional one is under public/.
# The published template has no public/ folder and its root cv.yaml is the example.
EXAMPLE = (ROOT / "public" if (ROOT / "public").is_dir() else ROOT) / "cv.yaml"


OFFICE = EXAMPLE.parent / "examples" / "office-administrator" / "cv.yaml"


def example():
    with EXAMPLE.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def complete():
    """A full fictional form, for tests that change it (cv.yaml belongs to whoever uses the template)."""
    return {
        "name": "Sam Example", "title": "Office Clerk", "summary": "Keeps an office running.",
        "contact": {"email": "sam@example.com"},
        "skills": [{"group": "Office", "items": ["Filing"]}],
        "experience": [{"role": "Clerk", "company": "Example Ltd", "start": "2020", "end": "Present",
                        "bullets": [{"text": "Filed the post."}]}],
        "education": ["GCSEs, Example School"],
    }


def errors(data):
    return json.loads(bridge.validate(json.dumps(data)))


def paths(data):
    return [e["path"] for e in errors(data)]


def made(data, fmt):
    return base64.b64decode(bridge.make(json.dumps(data), fmt))


def docx_text(data):
    with zipfile.ZipFile(io.BytesIO(made(data, "docx"))) as z:
        return z.read("word/document.xml").decode("utf-8")


class Clearance(unittest.TestCase):
    def test_a_bare_level_is_shown_as_cleared(self):
        for typed, shown in (("CTC", "CTC Cleared"), (" dv ", "dv Cleared"), ("eDV", "eDV Cleared"),
                             ("DV Cleared", "DV Cleared"), ("Basic DBS check", "Basic DBS check")):
            data = json.dumps({**complete(), "clearance": typed})
            for fmt in ("md", "txt", "html"):
                out = base64.b64decode(bridge.make(data, fmt)).decode()
                self.assertIn(shown, out, (typed, fmt))
                self.assertNotIn(f"{shown} Cleared", out, (typed, fmt))


class Validate(unittest.TestCase):
    def test_complete_example_has_no_errors(self):
        self.assertEqual(errors(example()), [])

    def test_blank_form_lists_each_required_field_once(self):
        self.assertEqual(sorted(paths({})), sorted(
            ["name", "title", "contact.email", "summary", "skills", "experience", "education"]))

    def test_messages_are_plain(self):
        for e in errors({}):
            self.assertTrue(e["message"])
            for word in ("YAML", "key", "mapping", "\u2014"):
                self.assertNotIn(word, e["message"])

    def test_blank_entries_count_as_nothing(self):
        data = {"skills": [{"group": " ", "items": [""]}],
                "experience": [{"role": "", "company": "", "start": "", "end": "", "bullets": [{"text": "- "}]}],
                "education": ["  "], "volunteering": [{"role": "", "start": "", "end": "", "text": ""}],
                "projects": [{"name": "", "url": "", "text": ""}],
                "contact": {"links": [{"label": "", "url": " "}]}}
        self.assertEqual(sorted(paths(data)), sorted(paths({})))

    def test_half_filled_volunteering_errors_on_each_missing_field(self):
        data = complete()
        data["volunteering"] = [{"role": "Treasurer"}]
        self.assertEqual(paths(data), ["volunteering.0.start", "volunteering.0.end", "volunteering.0.text"])

    def test_half_filled_project_and_link(self):
        data = complete()
        data["projects"] = [{"name": "Thing"}]
        data["contact"]["links"] = [{"url": "example.com"}]
        self.assertEqual(paths(data), ["contact.links.0.label", "projects.0.url", "projects.0.text"])

    def test_half_filled_skill_group_and_job(self):
        data = complete()
        data["skills"] = [{"group": "Office"}]
        data["experience"] = [{"role": "Clerk"}]
        self.assertEqual(paths(data), ["skills.0.items", "experience.0.company", "experience.0.start",
                                       "experience.0.end", "experience.0.bullets"])

    def test_paths_keep_the_position_in_the_form(self):
        data = complete()
        data["volunteering"] = [{}, {"role": "Treasurer", "start": "2020", "end": "2021"}]
        self.assertEqual(paths(data), ["volunteering.1.text"])

    def test_bad_link_schemes_are_refused(self):
        for url in ("javascript:alert(1)", "JavaScript:alert(1)", " data:text/html,x", "file:///c:/x",
                    "tel:12345", "java\tscript:alert(1)"):
            with self.subTest(url=url):
                data = complete()
                data["contact"]["links"] = [{"label": "Site", "url": url}]
                self.assertEqual(paths(data), ["contact.links.0.url"])
                data = complete()
                data["projects"] = [{"name": "Thing", "url": url, "text": "A thing."}]
                self.assertEqual(paths(data), ["projects.0.url"])

    def test_wrong_shapes_do_not_crash(self):
        for data in (None, [], "x", {"contact": "x", "skills": {}, "experience": ["x"], "education": 3,
                                     "projects": [None], "variants": []}):
            with self.subTest(data=data):
                self.assertIn("name", paths(data))


    def test_long_name_or_headline_is_reported(self):
        for change, path in (({"name": "n" * 256}, "name"), ({"name": "n" * 253}, "name"),
                             ({"title": "t" * 256}, "title"),
                             ({"title": "t" * 200, "tagline": "g" * 60}, "title")):
            with self.subTest(path=path, sizes=[len(v) for v in change.values()]):
                self.assertEqual(paths({**complete(), **change}), [path])

    def test_longest_name_and_headline_still_make_a_word_file(self):
        data = {**complete(), "name": "n" * 252, "title": "t" * 200, "tagline": "g" * 52}
        self.assertEqual(errors(data), [])
        made(data, "docx")

    def test_a_single_entry_of_the_wrong_shape_is_reported_not_dropped(self):
        for key, value, path in (("projects", ["Thing"], "projects.0.url"),
                                 ("projects", "Thing", "projects.0.url"),
                                 ("volunteering", [True], "volunteering.0.start"),
                                 ("experience", ["Clerk"], "experience.0.company"),
                                 ("skills", ["Office"], "skills.0.items"),
                                 ("contact", {"email": "a@example.com", "links": ["example.com"]},
                                  "contact.links.0.label"),
                                 ("section_titles", ["Profile"], "section_titles")):
            with self.subTest(key=key, value=value):
                self.assertIn(path, paths({**complete(), key: value}))
        self.assertIn("contact.email", paths({**complete(), "contact": "sam@example.com"}))


class WrongShapes(unittest.TestCase):
    """A YAML file can give a dict, list or true/false where text belongs."""

    def test_they_become_text_in_every_format(self):
        data = complete()
        data["name"] = ["Sam", "Example"]
        data["summary"] = {"Summary line": "keeps things running"}
        data["education"] = [{"Certificate": "First aid"}, True]
        data["skills"] = [{"group": {"Office": "admin"}, "items": [{"Excel": "advanced"}, True, ["a", "b"]]}]
        data["experience"][0]["bullets"] = [{"Cut costs": "by a tenth"}, {"text": ["Filed", "post"]}, True]
        data["experience"][0]["role"] = False
        data["languages"] = ["English", "French"]
        self.assertEqual(errors(data), [])
        text = made(data, "md").decode("utf-8")
        for want in ("# Sam, Example", "Summary line: keeps things running", "- Certificate: First aid",
                     "- true", "Office: admin", "Excel: advanced, true, a, b", "- Cut costs: by a tenth",
                     "- Filed, post", "### false |", "English, French"):
            self.assertIn(want, text)
        for fmt in ("txt", "html", "docx"):
            made(data, fmt)

    def test_a_single_value_where_a_list_belongs_is_kept(self):
        data = complete()
        data["education"] = "Night school"
        data["skills"][0]["items"] = "Typing"
        text = made(data, "md").decode("utf-8")
        self.assertIn("- Night school", text)
        self.assertIn("Typing", text)

    def test_default_variant_of_the_wrong_shape(self):
        data = {**complete(), "variants": {"default": {"title": ["Senior", "Clerk"]}}}
        self.assertIn("Senior, Clerk", made(data, "html").decode("utf-8"))


class Normalise(unittest.TestCase):
    def test_scheme_is_added(self):
        for given, want in (("example.com/x", "https://example.com/x"),
                            ("//example.com", "https://example.com"),
                            ("example.com:8080/x", "https://example.com:8080/x"),
                            ("http://example.com", "http://example.com"),
                            ("HTTPS://example.com", "HTTPS://example.com"),
                            ("mailto:a@example.com", "mailto:a@example.com")):
            with self.subTest(given=given):
                out = bridge.normalise({"contact": {"links": [{"label": "a", "url": given}]},
                                        "projects": [{"name": "a", "url": given, "text": "b"}]})
                self.assertEqual(out["contact"]["links"][0]["url"], want)
                self.assertEqual(out["projects"][0]["url"], want)

    def test_bullet_lines_are_cleaned(self):
        out = bridge.normalise({"experience": [{"role": " Clerk ", "bullets": [
            {"text": "  - Filed post.  "}, {"text": ""}, {"text": "• Answered calls."},
            {"text": "* Booked rooms.", "tags": []}, {"text": "  •  "}]}],
            "education": ["- GCSEs", " "]})
        self.assertEqual(out["experience"], [{"role": "Clerk", "bullets": [
            {"text": "Filed post."}, {"text": "Answered calls."}, {"text": "Booked rooms."}]}])
        self.assertEqual(out["education"], ["GCSEs"])

    def test_a_minus_before_a_figure_is_kept(self):
        out = bridge.normalise({"education": ["-40% build time.", "*2 awards", "- 5 GCSEs", "•3 A levels",
                                              "*nix admin", "-v flag", "**Bold** award"]})
        self.assertEqual(out["education"], ["-40% build time.", "*2 awards", "5 GCSEs", "3 A levels",
                                            "*nix admin", "-v flag", "**Bold** award"])

    def test_empty_optional_parts_are_omitted(self):
        out = bridge.normalise({"name": "A", "tagline": " ", "clearance": "", "languages": "",
                                "projects": [{}], "volunteering": [],
                                "contact": {"email": "a@example.com", "phone": "", "links": [{}]}})
        self.assertEqual(out, {"name": "A", "contact": {"email": "a@example.com"}})

    def test_numbers_become_text_and_control_characters_go(self):
        out = bridge.normalise({"summary": "One\x0btwo\x00", "experience": [{"start": 2019}]})
        self.assertEqual(out["summary"], "One two")
        self.assertEqual(out["experience"][0]["start"], "2019")

    def test_input_is_not_changed(self):
        data = {"education": [" - A "]}
        bridge.normalise(data)
        self.assertEqual(data, {"education": [" - A "]})


class Make(unittest.TestCase):
    def test_text_formats_match_build(self):
        cv = build.apply_variant(example(), "default")
        for fmt, fn in (("md", build.build_md), ("txt", build.build_txt), ("html", build.build_html)):
            with self.subTest(fmt=fmt):
                self.assertEqual(made(example(), fmt).decode("utf-8"), fn(cv))

    def test_docx_is_a_word_file_with_the_name(self):
        self.assertIn(str(example()["name"]).strip(), docx_text(example()))

    def test_untidy_data_is_cleaned(self):
        data = complete()
        data["experience"][0]["bullets"] = [{"text": "- Filed the post."}, {"text": " "}]
        data["experience"].append({"role": "", "company": "", "bullets": []})
        data["skills"].append({"group": "", "items": [""]})
        data["projects"] = [{"name": "Thing", "url": "example.com/x", "text": "A thing."}, {}]
        text = made(data, "md").decode("utf-8")
        self.assertIn("\n- Filed the post.\n\n", text)
        self.assertNotIn("- - ", text)
        self.assertNotIn("- \n", text)
        self.assertNotIn("**:**", text)
        self.assertEqual(text.count("### "), 1)
        self.assertIn("**[Thing](https://example.com/x)**", text)

    def test_a_broken_default_variant_is_refused(self):
        for variants in ({"other": {}}, {"default": {"skill_order": ["Gone"]}},
                         {"default": {"colour": "red"}}, ["x"]):
            with self.subTest(variants=variants), self.assertRaises(ValueError):
                bridge.make(json.dumps({**complete(), "variants": variants}), "md")

    def test_awkward_text_is_kept_literally(self):
        data = complete()
        data["name"] = "Zoë O'Brien Łukasz"
        data["summary"] = '<script>alert("x")</script> & more'
        self.assertIn(data["summary"], made(data, "md").decode("utf-8"))
        self.assertIn(data["summary"], made(data, "txt").decode("utf-8"))
        page = made(data, "html").decode("utf-8")
        self.assertNotIn("<script>", page)
        self.assertIn("&lt;script&gt;", page)
        xml = docx_text(data)
        self.assertIn("&lt;script&gt;", xml)
        self.assertIn("Zoë O'Brien Łukasz", xml)

    def test_incomplete_data_is_refused(self):
        with self.assertRaises(ValueError):
            bridge.make("{}", "md")

    def test_unknown_format_is_refused(self):
        with self.assertRaises(ValueError):
            bridge.make(json.dumps(example()), "pdf")


def opened(text):
    return json.loads(bridge.open_yaml(text))


def saved(data):
    return bridge.save_yaml(json.dumps(data))


def without_blanks(node):
    """A saved file leaves blank things out, so "clearance: ''" and no clearance are the same data."""
    if isinstance(node, dict):
        return {k: without_blanks(v) for k, v in node.items() if v != ""}
    return [without_blanks(v) for v in node] if isinstance(node, list) else node


class OpenAndSave(unittest.TestCase):
    def test_round_trip_of_the_examples(self):
        for path in (EXAMPLE, OFFICE):
            with self.subTest(path=path.parent.name):
                text = path.read_text(encoding="utf-8")
                out = saved(opened(text)["data"])
                self.assertEqual(yaml.safe_load(out), without_blanks(yaml.safe_load(text)))
                self.assertEqual(list(yaml.safe_load(out)), [k for k in yaml.safe_load(text) if k != "clearance"])

    def test_unknown_keys_keep_their_values_and_types(self):
        extra = {"number": 7, "ratio": 1.5, "flag": True, "none": None, "empty": "", "list": [1, "1", []],
                 "padded": "  x  "}
        data = complete()
        data.update(extra, variants={"default": {}, "other": {"tagline": "T", "emphasise_tags": []}})
        data["contact"].update(extra)
        data["skills"][0].update(extra)
        data["experience"][0].update(extra)
        data["experience"][0]["bullets"][0].update(extra, tags=["a"])
        data["projects"] = [{"name": "Thing", "url": "https://example.com", "text": "A.", **extra}]
        data["section_titles"] = {"other": 3}
        got = opened(yaml.safe_dump(data, sort_keys=False))["data"]
        self.assertEqual(got, data)
        back = yaml.safe_load(saved(got))
        self.assertEqual(back, data)
        self.assertIs(type(back["number"]), int)
        self.assertIs(back["experience"][0]["flag"], True)

    def test_hand_written_values_load_as_text(self):
        got = opened("name: Sam\nexperience:\n- role: Clerk\n  start: 2019\n  end: 2020-05-01\n"
                     "  bullets:\n  - Filed post.\n  - Cut costs: by a tenth\n"
                     "skills:\n- group: Office\n  items: Filing\n"
                     "since: 2020-01-02\nwhen: {2021-01-01: 2021-02-03 10:00:00}\nbig: .nan\n")["data"]
        job = got["experience"][0]
        self.assertEqual((job["start"], job["end"]), ("2019", "2020-05-01"))
        self.assertEqual(job["bullets"], [{"text": "Filed post."}, {"text": "Cut costs: by a tenth"}])
        self.assertEqual(got["skills"][0]["items"], ["Filing"])
        self.assertEqual(got["since"], "2020-01-02")
        self.assertEqual(got["when"], {"2021-01-01": "2021-02-03 10:00:00"})
        self.assertEqual(got["big"], ".nan")

    def test_a_line_break_inside_one_line_of_the_form_becomes_a_space(self):
        cv = complete()
        cv["experience"][0]["bullets"] = [{"text": "- Filed the post\nand the invoices.\n", "tags": ["admin"]}]
        cv["skills"][0]["items"] = ["Filing \n\n  and  sorting"]
        cv["education"] = ["GCSEs,\nExample School"]
        data = json.loads(bridge.open_yaml(yaml.safe_dump(cv)))["data"]
        self.assertEqual(data["experience"][0]["bullets"],
                         [{"text": "Filed the post and the invoices.", "tags": ["admin"]}])
        self.assertEqual(data["skills"][0]["items"], ["Filing and  sorting"])
        self.assertEqual(data["education"], ["GCSEs, Example School"])

    def test_files_that_cannot_be_opened(self):
        aliases = "name: x\na: &a [1,1,1,1,1,1,1,1,1,1]\n" + "".join(
            f"{n}: &{n} [{', '.join(['*' + p] * 10)}]\n" for p, n in zip("abcdefgh", "bcdefghi"))
        for label, text in (("big", "name: " + "x" * 1_000_001), ("parse", "name: [unclosed"),
                            ("bad date", "name: 2020-13-45"), ("bad tag", "name: !!bool maybe"),
                            ("two documents", "name: a\n---\nname: b"), ("list", "- name"), ("text", "hello"),
                            ("empty", ""), ("unrelated", "services: {}"), ("self", "name: x\na: &a [*a]"),
                            ("aliases", aliases), ("deep", "name: " + "[" * 5000 + "]" * 5000)):
            with self.subTest(label):
                got = opened(text)
                self.assertEqual(list(got), ["error"])
                for word in ("YAML", "key", "mapping", "\u2014"):
                    self.assertNotIn(word, got["error"])

    def test_known_fields_read_as_they_were_written(self):
        got = opened("name: NO\ntitle: 1_000\nclearance: no\ncontact:\n  phone: +441234567890\n  location: 0123\n"
                     "skills:\n- group: 2020.10\n  items: [2:1, yes]\neducation:\n- 007\n"
                     "section_titles:\n  summary: on\nvariants:\n  default:\n    skill_order: [2020.10]\n"
                     "mine: [007, no]\nno: kept\n")["data"]
        self.assertEqual((got["name"], got["title"], got["clearance"]), ("NO", "1_000", "no"))
        self.assertEqual(got["contact"], {"phone": "+441234567890", "location": "0123"})
        self.assertEqual(got["skills"], [{"group": "2020.10", "items": ["2:1", "yes"]}])
        self.assertEqual(got["education"], ["007"])
        self.assertEqual(got["section_titles"], {"summary": "on"})
        self.assertEqual(got["variants"]["default"]["skill_order"], ["2020.10"])
        self.assertEqual(got["mine"], [7, False])
        self.assertEqual(got["no"], "kept")

    def test_section_headings_that_are_not_a_list_of_headings_are_refused(self):
        for titles in ("[Profile]", "Profile", "3"):
            with self.subTest(titles=titles):
                self.assertIn("section headings", opened(f"name: Sam\nsection_titles: {titles}\n")["error"])
        for titles in ("", "{}", "[]"):
            with self.subTest(titles=titles):
                self.assertEqual(opened(f"name: Sam\nsection_titles: {titles}\n")["data"], {"name": "Sam"})

    def test_deeply_nested_text_is_quick(self):
        text = "name: " + "{a: " * 45 + "x" + "}" * 45
        started = time.monotonic()
        self.assertTrue(opened(text)["data"]["name"].endswith("x"))
        self.assertLess(time.monotonic() - started, 5)

    def test_a_number_too_big_for_the_browser_keeps_its_digits(self):
        got = opened("name: Sam\nstaff_id: 12345678901234567890\nsmall: 9007199254740991\n")["data"]
        self.assertEqual((got["staff_id"], got["small"]), ("12345678901234567890", 9007199254740991))

    def test_long_runs_of_spaces_are_quick(self):
        spaces = " " * 100_000
        started = time.monotonic()
        got = opened(f"name: Sam\neducation:\n- 'a{spaces}b'\n")["data"]
        self.assertLess(time.monotonic() - started, 5)
        self.assertEqual(got["education"], [f"a{spaces}b"])

    def test_one_known_field_is_enough(self):
        self.assertEqual(opened("title: Clerk")["data"], {"title": "Clerk"})

    def test_unicode_is_written_as_is_and_blanks_are_left_out(self):
        data = {**complete(), "name": "Zo\u00eb \u0141ukasz", "clearance": " ", "projects": [{}]}
        out = saved(data)
        self.assertIn("name: Zo\u00eb \u0141ukasz\n", out)
        self.assertNotIn("clearance", out)
        self.assertNotIn("projects", out)

    def test_saved_file_builds_with_build_py(self):
        data = {**complete(), "variants": {"default": {"skill_order": [2020]}}}
        data["skills"] = [{"group": 2020, "items": ["Filing"]}]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cv.yaml"
            path.write_text(saved(data), encoding="utf-8")
            build.apply_variant(build.load(path), "default")

    def test_incomplete_form_is_not_saved(self):
        with self.assertRaises(ValueError):
            saved({})


class Notes(unittest.TestCase):
    def notes(self, default, **change):
        return json.loads(bridge.notes(json.dumps({**complete(), **change, "variants": {"default": default}})))

    def test_nothing_to_say(self):
        self.assertEqual(json.loads(bridge.notes(json.dumps(complete()))), [])
        for default in ({}, None, {"title": "Office Clerk"}, {"skill_order": ["Office"]},
                        {"emphasise_tags": ["x"]}, {"skill_order": ["Gone"]}, {"colour": "red"}, 5):
            with self.subTest(default=default):
                self.assertEqual(self.notes(default), [])
        self.assertEqual(json.loads(bridge.notes("{}")), [])

    def test_each_change_is_named(self):
        two = [{"group": "Office", "items": ["Filing"]}, {"group": "Other", "items": ["Tea"]}]
        job = {**complete()["experience"][0], "bullets": [{"text": "A."}, {"text": "B.", "tags": ["x"]}]}
        for default, word in (({"title": "Boss"}, "job title"), ({"tagline": "Tidy"}, "tagline"),
                              ({"summary": "Other."}, "summary"), ({"skill_order": ["Other"]}, "order of skills"),
                              ({"emphasise_tags": ["x"]}, "order of job points")):
            with self.subTest(word=word):
                out = self.notes(default, skills=two, experience=[job])
                self.assertEqual(len(out), 1)
                self.assertIn(word, out[0])


class Preview(unittest.TestCase):
    def test_any_form_state(self):
        for data in ({}, None, [], "x", {"skills": [{}], "experience": [{}], "projects": [{}],
                                         "volunteering": [{}], "contact": {"links": [{}]}},
                     {"experience": [{"note": 1}], "skills": [{"note": 1}], "projects": [{"note": 1}],
                      "volunteering": [{"note": 1}], "contact": {"links": [{"note": 1}]}},
                     {"variants": {"default": {"skill_order": ["Gone"]}}, "section_titles": ["x"]},
                     {"variants": ["default"]}, {"variants": "default"}, {"variants": {"default": 5}}):
            with self.subTest(data=data):
                self.assertIn("<h2>Summary</h2>", bridge.preview(json.dumps(data)))

    def test_it_is_what_the_download_shows(self):
        data = {**example(), "variants": {"default": {"title": "Boss"}}}
        self.assertEqual(bridge.preview(json.dumps(data)), made(data, "html").decode("utf-8"))

    def test_typed_text_shows_and_unsafe_links_are_dropped(self):
        page = bridge.preview(json.dumps({
            "name": "Sam <b>", "contact": {"links": [{"label": "a", "url": "javascript:alert(1)"}]},
            "projects": [{"name": "Thing", "url": "data:text/html,x"}]}))
        self.assertIn("Sam &lt;b&gt;", page)
        self.assertIn("Thing", page)
        self.assertNotIn("javascript:", page)
        self.assertNotIn("data:text", page)


class Filename(unittest.TestCase):
    def name(self, name, ext="docx"):
        return bridge.filename(json.dumps({"name": name}), ext)

    def test_accents_and_apostrophes_are_kept(self):
        self.assertEqual(self.name("  Zoë   O'Brien "), "Zoë_O'Brien_CV.docx")

    def test_illegal_characters_are_removed(self):
        self.assertEqual(self.name('A<b>:"/\\|?*\x01 Smith', "md"), "Ab_Smith_CV.md")

    def test_tabs_and_line_breaks_separate_words(self):
        self.assertEqual(self.name("Sam\tAnn\r\n  Example"), "Sam_Ann_Example_CV.docx")

    def test_nothing_left(self):
        for name in ("///", "", "  ", "..", None):
            with self.subTest(name=name):
                self.assertEqual(self.name(name, "txt"), "CV.txt")



class LinkedInTest(unittest.TestCase):
    def opened(self, content):
        return json.loads(bridge.open_linkedin(content))

    def test_a_profile_fills_the_form(self):
        self.assertEqual(self.opened(linkedin_pdf.make())["data"], linkedin_pdf.EXPECTED)

    def test_what_it_gives_builds_once_skills_are_added(self):
        data = self.opened(linkedin_pdf.make())["data"]
        data["skills"] = [{"group": "Office", "items": ["Filing"]}]
        self.assertEqual(errors(data), [])
        bridge.make(json.dumps(data), "md")

    def test_another_pdf_is_refused(self):
        page = [(72, 700, 26, "0 g", "Meeting notes"), (72, 660, 15.75, "0 g", "Summary"),
                (72, 640, 12, "0 g", "Nothing to report.")]
        for content in (linkedin_pdf.make([page]), linkedin_pdf.make([[]]),
                        linkedin_pdf.make([[]] * 41)):
            self.assertIn("does not look like a LinkedIn profile", self.opened(content)["error"])

    def test_a_file_that_is_not_a_pdf_is_refused(self):
        for content in (b"", b"name: Sam Example\n", b"%PDF-1.4\nbroken"):
            with self.subTest(content):
                self.assertIn("could not be read as a PDF", self.opened(content)["error"])

    def test_a_big_file_is_refused(self):
        self.assertIn("too big", self.opened(b"%PDF" + b" " * bridge.PDF_LIMIT)["error"])

    def profile(self, side=(), main=()):
        """A profile holding only what is given under Contact and under Experience."""
        page = [(22, 738, 13, "1 g", "Contact"), (224, 726, 26, "0 g", "Zoe Example"),
                (224, 502, 15.75, "0 g", "Experience")]
        page += [(22, 718 - 12 * i, 10.5, "1 g", text) for i, text in enumerate(side)]
        page += [(224, 480 - 18 * i, size, colour, text) for i, (size, colour, text) in enumerate(main)]
        return self.opened(linkedin_pdf.make([page]))["data"]

    def test_a_line_that_is_not_understood_takes_nothing_with_it(self):
        data = self.profile(side=["12 High Street", "zoe@example.com", "01632 960123 ext 5",
                                  "www.linkedin.com/in/zoe (LinkedIn)"])
        self.assertEqual(data["contact"], {"email": "zoe@example.com", "links": [
            {"label": "LinkedIn", "url": "https://www.linkedin.com/in/zoe"}]})

    def test_an_email_over_two_lines_is_put_together(self):
        for first, second in (("zoe.anne-", "marie@example.com"), ("zoe.anne-marie@exam", "ple.com")):
            with self.subTest(first):
                data = self.profile(side=[first, second])
                self.assertEqual(data["contact"]["email"], first + second)

    def test_a_line_on_its_own_is_not_glued_to_the_next(self):
        data = self.profile(side=["12 High Street", "Exampleton", "zoe@example.com", "Sampletown",
                                  "www.linkedin.com/in/zoe (LinkedIn)", "example.com/notes",
                                  "www.example.com/@zoe (Blog)"])
        self.assertEqual(data["contact"], {"email": "zoe@example.com", "links": [
            {"label": "LinkedIn", "url": "https://www.linkedin.com/in/zoe"},
            {"label": "Blog", "url": "https://www.example.com/@zoe"}]})

    def test_an_email_that_wraps_before_its_ending_is_whole(self):
        data = self.profile(side=["zoe@example.co", ".uk", "www.linkedin.com/in/zoe (LinkedIn)"])
        self.assertEqual(data["contact"]["email"], "zoe@example.co.uk")
        self.assertEqual(data["contact"]["links"][0]["url"], "https://www.linkedin.com/in/zoe")

    def test_two_roles_far_apart_stay_two(self):
        data = self.profile(main=[(12, "0 g", "Example Bakery"), (11.5, "0 g", "Clerk"), (10.5, "0 g", " "),
                                  (10.5, "0 g", " "), (11.5, "0 g", "Manager")])
        self.assertEqual([job["role"] for job in data["experience"]], ["Clerk", "Manager"])

    def test_a_job_without_the_optional_lines_and_a_location_over_two(self):
        data = self.profile(main=[(12, "0 g", "Example"), (12, "0 g", "Bakery"), (11.5, "0 g", "Clerk"),
                                  (10.5, "0 g", "2018 - 2020"), (10.5, "0.69 g", "Exampleton, United"),
                                  (10.5, "0.69 g", "Kingdom"), (10.5, "0 g", "Filed the post.")])
        self.assertEqual(data["experience"], [{"company": "Example Bakery", "role": "Clerk", "start": "2018",
                                               "end": "2020", "location": "Exampleton, United Kingdom",
                                               "bullets": [{"text": "Filed the post."}]}])
        self.assertNotIn("contact", data)
        self.assertNotIn("summary", data)

    def test_a_colour_set_aside_does_not_stay(self):
        data = self.profile(main=[(12, "0 g", "Example Bakery"), (11.5, "0 g", "Clerk"),
                                  (10.5, "0 g q 0.69 g Q", "Filed the post.")])
        self.assertNotIn("location", data["experience"][0])

    def test_far_more_text_than_a_profile_is_refused(self):
        page = linkedin_pdf.PROFILE[0] + [(224, 300 - 20 * (i % 2), 12, "0 g", "word") for i in range(3001)]
        self.assertIn("does not look like", self.opened(linkedin_pdf.make([page]))["error"])

    def test_what_cannot_be_placed_is_left_out(self):
        pages = [list(linkedin_pdf.PROFILE[0]), linkedin_pdf.PROFILE[1]]
        pages[0] += [(22, 200, 13, "1 g", "Honors-Awards"), (22, 180, 10.5, "1 g", "Tidiest desk"),
                     (22, 700, 10.5, "1 g", "not an address")]
        data = self.opened(linkedin_pdf.make(pages))["data"]
        self.assertNotIn("Tidiest", json.dumps(data))
        self.assertNotIn("not an address", json.dumps(data))


if __name__ == "__main__":
    unittest.main()
