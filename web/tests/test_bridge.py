"""Tests for web/bridge.py. All data here is fictional."""

import base64
import io
import json
import sys
import unittest
import zipfile
from pathlib import Path

WEB = Path(__file__).resolve().parents[1]
ROOT = next(p for p in WEB.parents if (p / "build.py").is_file())
sys.path[:0] = [str(WEB), str(ROOT)]

import yaml  # noqa: E402

import bridge  # noqa: E402
import build  # noqa: E402

# In the source repo the root cv.yaml is private, so the fictional one is under public/.
# The published template has no public/ folder and its root cv.yaml is the example.
EXAMPLE = (ROOT / "public" if (ROOT / "public").is_dir() else ROOT) / "cv.yaml"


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
            {"text": "*Booked rooms.", "tags": []}, {"text": "  •  "}]}],
            "education": ["- GCSEs", " "]})
        self.assertEqual(out["experience"], [{"role": "Clerk", "bullets": [
            {"text": "Filed post."}, {"text": "Answered calls."}, {"text": "Booked rooms."}]}])
        self.assertEqual(out["education"], ["GCSEs"])

    def test_a_minus_before_a_figure_is_kept(self):
        out = bridge.normalise({"education": ["-40% build time.", "*2 awards", "- 5 GCSEs", "•3 A levels"]})
        self.assertEqual(out["education"], ["-40% build time.", "*2 awards", "5 GCSEs", "3 A levels"])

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


if __name__ == "__main__":
    unittest.main()
