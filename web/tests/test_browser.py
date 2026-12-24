# /// script
# requires-python = ">=3.10"
# dependencies = ["playwright==1.66.1", "pyyaml", "python-docx==1.2.0"]
# ///
"""The assembled site in a real browser, with real Pyodide under the page's CSP. All data is fictional.

    uv run --script web/tests/test_browser.py --site DIR

DIR is a folder that web/assemble.py wrote. It is served on 127.0.0.1 for the run.
"""

import argparse
import functools
import io
import json
import re
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "build.py").is_file())
sys.path[:0] = [str(ROOT), str(Path(__file__).resolve().parent)]

import yaml  # noqa: E402
from playwright.sync_api import expect, sync_playwright  # noqa: E402

import build  # noqa: E402
import linkedin_pdf  # noqa: E402

READY_MS = 120_000
DRAFT_KEY = "cv-web-form:draft"
NAME = "Zoë O'Brien-Núñez"
STEM = "Zoë_O'Brien-Núñez_CV"
SUMMARY = 'Bakes bread & "keeps" <script>alert(1)</script> books for Müller & Sons.'

# What the CV should hold once the form has tidied what is typed into it.
CV = {
    "name": NAME, "title": "Office Administrator", "tagline": "Orders, diaries and invoices",
    "contact": {"email": "zoe@example.com", "phone": "01632 960123", "location": "Exampleton",
                "links": [{"label": "Portfolio", "url": "https://example.com/zoe"}]},
    "summary": SUMMARY,
    "skills": [{"group": "Office", "items": ["Filing", "Bookkeeping"]},
               {"group": "Languages of work", "items": ["Ελληνικά", "日本語"]}],
    "experience": [
        {"role": "Administrator", "company": "Example Bakery", "location": "Exampleton",
         "start": "March 2022", "end": "Present",
         "bullets": [{"text": "Ran the office diary."}, {"text": "Cut late invoices by half."}]},
        {"role": "Clerk", "company": "Sample Ltd", "start": "2019", "end": "2022",
         "bullets": [{"text": "Filed the post."}]},
    ],
    "projects": [{"name": "Recipe book", "url": "https://example.com/recipes", "text": "Wrote it up."}],
    "education": ["GCSEs, Example School", "Level 3 Business Administration, Example College"],
    "volunteering": [{"role": "Treasurer, Example Club", "start": "2021", "end": "Present",
                      "text": "Kept the accounts."}],
    "languages": "English (native), French (conversational)",
    "clearance": "Basic DBS check",
    "section_titles": {"projects": "Projects"},
}

# A file written by hand, with keys and tags the form does not show.
OWN_FILE = """
name: Sam Example
title: Baker
nickname: Sammy
contact:
  email: sam@example.com
  pager: "123"
summary: Bakes bread.
skills:
  - group: Ovens
    items: [Deck ovens]
    level: high
  - group: Dough
    items: [Sourdough]
  - group: Counter
    items: [Till]
experience:
  - role: Baker
    company: Example Bakery
    start: "2020"
    end: Present
    note:
    bullets:
      - text: Baked the bread.
        tags: [bread]
        source: diary
      - text: Served customers.
        tags: [service]
  - role: Assistant
    company: Sample Cafe
    start: "2018"
    end: "2020"
    bullets:
      - text: Washed up.
        tags: [kitchen]
education: [Food hygiene certificate]
section_titles:
  projects: Projects
  hobbies: Pastimes
variants:
  default: {}
  front:
    skill_order: [Counter, Ovens]
    emphasise_tags: [service]
  back:
    skill_order: [Dough, Counter]
"""


class Handler(SimpleHTTPRequestHandler):
    extensions_map = {**SimpleHTTPRequestHandler.extensions_map,
                      ".js": "text/javascript", ".mjs": "text/javascript", ".wasm": "application/wasm"}

    def log_message(self, *args):
        pass


class Page(unittest.TestCase):
    site = None  # set by main()

    @classmethod
    def setUpClass(cls):
        handler = functools.partial(Handler, directory=str(cls.site))
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_address[1]}/"
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=build.chromium_path(cls.pw))

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.pw.stop()
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        self.context = self.browser.new_context(accept_downloads=True)
        self.requests, self.problems, self.downloads, self.dialogs = [], [], [], []
        self.context.on("request", lambda r: self.requests.append(r.url))
        self.page = self.context.new_page()
        # A CSP violation is a console error too.
        self.page.on("console", lambda m: m.type == "error" and self.problems.append(m.text))
        self.page.on("pageerror", lambda e: self.problems.append(str(e)))
        self.accept = True  # how the next dialogs are answered
        self.page.on("download", self.downloads.append)
        self.page.on("dialog", self.dialog)

    def tearDown(self):
        self.context.close()
        local = (self.base, f"blob:{self.base}", "data:")
        self.assertEqual([u for u in self.requests if not u.startswith(local)], [], "request to another host")
        self.assertIn(self.base, self.requests, "no request was recorded")
        self.assertEqual(self.problems, [], "errors in the page")

    def dialog(self, dialog):
        self.dialogs.append(dialog.type)
        if self.accept:
            dialog.accept()
        else:
            dialog.dismiss()

    # ---------- helpers ----------

    def open(self):
        self.page.goto(self.base)
        self.ready()

    def reload(self):
        self.page.reload()
        self.ready()

    def ready(self):
        expect(self.page.locator("body")).to_have_attribute("data-ready", "true", timeout=READY_MS)

    def field(self, path):
        return self.page.locator(f'[data-field="{path}"]')

    def fill(self, path, value):
        self.field(path).fill(value)

    def add(self, name):
        self.page.click(f'[data-add="{name}"]')

    def fill_form(self):
        for path in ("name", "title", "tagline", "summary"):
            self.fill(path, CV[path])
        for key in ("email", "phone", "location"):
            self.fill(f"contact.{key}", CV["contact"][key])
        self.add("links")
        self.fill("contact.links.0.label", "Portfolio")
        self.fill("contact.links.0.url", "example.com/zoe")  # the form adds https://
        self.fill("skills.0.group", "Office")
        self.fill("skills.0.items", "  Filing  \n\nBookkeeping\n")
        self.add("skills")
        self.fill("skills.1.group", "Languages of work")
        self.fill("skills.1.items", "Ελληνικά\n日本語")
        for i, job in enumerate(CV["experience"]):
            if i:
                self.add("experience")
            for key in ("role", "company", "location", "start", "end"):
                self.fill(f"experience.{i}.{key}", job.get(key, ""))
        self.fill("experience.0.bullets", "- Ran the office diary.\n\n  • Cut late invoices by half.  \n")
        self.fill("experience.1.bullets", "Filed the post.")
        self.add("projects")
        for key, value in CV["projects"][0].items():
            self.fill(f"projects.0.{key}", value)
        self.fill("education", "\n".join(CV["education"]))
        self.add("volunteering")
        for key, value in CV["volunteering"][0].items():
            self.fill(f"volunteering.0.{key}", value)
        self.fill("languages", CV["languages"])
        self.page.click("summary")
        self.fill("clearance", CV["clearance"])

    def download(self, fmt, stem=STEM):
        with self.page.expect_download() as info:
            self.page.click("#save" if fmt == "yaml" else f"#dl-{fmt}")
        self.assertEqual(info.value.suggested_filename, f"{stem}.{fmt}")
        return Path(info.value.path()).read_bytes()

    def open_file(self, content, name="cv.yaml"):
        data = content if isinstance(content, bytes) else content.encode("utf-8")
        self.page.set_input_files("#file", files=[{"name": name, "mimeType": "text/yaml", "buffer": data}])

    def open_pdf(self, content):
        self.page.set_input_files("#linkedin-file",
                                  files=[{"name": "Profile.pdf", "mimeType": "application/pdf", "buffer": content}])

    def open_own_file(self):
        self.open()
        self.open_file(OWN_FILE)
        expect(self.field("name")).to_have_value("Sam Example")

    def saved(self):
        return yaml.safe_load(self.download("yaml", "Sam_Example_CV"))

    def click_card(self, name, index, action):
        self.page.click(f'[data-list="{name}"][data-index="{index}"][data-action="{action}"]')

    def rename(self, index, name):
        box = self.field(f"skills.{index}.group")
        box.fill("")
        box.press_sequentially(name)  # one input event a letter, then one change
        box.press("Tab")

    def example(self):
        return yaml.safe_load((self.site / "example.yaml").read_text(encoding="utf-8"))

    def expected(self):
        return build.apply_variant(CV, "default")

    def restore_from_back_forward_cache(self):
        self.page.evaluate("dispatchEvent(new PageTransitionEvent('pageshow', {persisted: true}))")

    # ---------- tests ----------

    def test_md_and_txt_match_build_py(self):
        self.open()
        self.fill_form()
        for fmt, make in (("md", build.build_md), ("txt", build.build_txt)):
            with self.subTest(fmt):
                got = self.download(fmt).decode("utf-8").replace("\r\n", "\n")
                self.assertIn("<script>alert(1)</script>", got)
                self.assertEqual(got, make(self.expected()))
        self.assertEqual(self.dialogs, [])

    def test_docx_matches_build_py(self):
        def members(data):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                return {name: z.read(name) for name in z.namelist()}

        self.open()
        self.fill_form()
        got = members(self.download("docx"))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cv.docx"
            build.build_docx(self.expected(), path)
            wanted = members(path.read_bytes())
        self.assertEqual(sorted(got), sorted(wanted))
        for name in wanted:
            with self.subTest(name):
                self.assertEqual(got[name], wanted[name])

    def test_empty_form_lists_errors_and_saves_nothing(self):
        self.open()
        for fmt in ("pdf", "docx", "txt", "md"):
            with self.subTest(fmt):
                self.page.click(f"#dl-{fmt}")
                expect(self.page.locator("#errors")).to_be_visible()
                expect(self.page.locator("#errors")).to_contain_text("Enter your name.")
                expect(self.page.locator(f"#dl-{fmt}")).to_be_enabled()
        self.page.wait_for_timeout(500)
        self.assertEqual(self.downloads, [])

    def test_pdf_prints_the_cv_in_the_frame(self):
        self.open()
        self.fill_form()
        # Added before the page's own load listener, so it runs first and print is stubbed in time.
        self.page.evaluate("""() => {
            const frame = document.querySelector('#print-frame');
            window.printed = [];
            frame.addEventListener('load', () => {
                frame.contentWindow.print = () => {
                    window.printed.push({
                        text: frame.contentDocument.body.innerText,
                        frameTitle: frame.contentDocument.title,
                        title: document.title,
                        fonts: [...frame.contentDocument.fonts].filter((f) => f.status === 'loaded').length,
                    });
                    document.body.dataset.printed = window.printed.length;
                };
            });
        }""")
        self.page.click("#dl-pdf")
        # Not wait_for_function: it needs eval, which the page's CSP blocks.
        expect(self.page.locator("body")).to_have_attribute("data-printed", "1")
        printed = self.page.evaluate("window.printed[0]")
        self.assertIn(NAME, printed["text"])
        self.assertIn("<script>alert(1)</script>", printed["text"])
        self.assertEqual((printed["frameTitle"], printed["title"]), (STEM, STEM))
        self.assertGreater(printed["fonts"], 0, "no CV font loaded in the print frame")
        expect(self.page).to_have_title("CV builder")
        self.assertEqual(self.dialogs, [])

    def test_reload_restores_the_draft_and_clear_empties_it(self):
        self.open()
        self.fill_form()
        self.reload()
        expect(self.field("name")).to_have_value(NAME)
        expect(self.field("summary")).to_have_value(SUMMARY)
        expect(self.field("experience.1.company")).to_have_value("Sample Ltd")
        self.page.click("#clear")
        self.assertEqual(self.dialogs, ["confirm"])
        expect(self.field("name")).to_have_value("")
        expect(self.field("experience.1.company")).to_have_count(0)
        self.assertIsNone(self.page.evaluate(f"localStorage.getItem('{DRAFT_KEY}')"))
        self.reload()
        expect(self.field("name")).to_have_value("")

    def test_removing_an_empty_card_does_not_ask(self):
        self.open()
        self.add("projects")
        self.fill("projects.0.name", "   ")
        for name in ("projects", "skills", "experience"):
            with self.subTest(name):
                self.page.click(f'[data-list="{name}"][data-action="remove"]')
                expect(self.page.locator(f'[data-list="{name}"]')).to_have_count(0)
        self.assertEqual(self.dialogs, [])

    def test_removing_a_card_with_text_asks_first(self):
        self.open()
        self.add("projects")
        for name, path in (("projects", "projects.0.url"), ("skills", "skills.0.items"),
                           ("experience", "experience.0.bullets")):
            with self.subTest(name):
                remove = self.page.locator(f'[data-list="{name}"][data-action="remove"]')
                self.fill(path, "Typed")
                self.dialogs.clear()
                self.accept = False
                remove.click()
                self.assertEqual(self.dialogs, ["confirm"])
                expect(self.field(path)).to_have_value("Typed")
                self.accept = True
                remove.click()
                self.assertEqual(self.dialogs, ["confirm", "confirm"])
                expect(self.field(path)).to_have_count(0)

    def test_projects_heading_starts_as_projects_and_keeps_what_was_typed(self):
        heading = "section_titles.projects"
        self.open()
        expect(self.field(heading)).to_have_value("Projects")
        for draft in ('{"name": "Old"}', '{"section_titles": {"skills": "Tools"}}'):
            with self.subTest(draft):
                self.page.evaluate("([k, v]) => localStorage.setItem(k, v)", [DRAFT_KEY, draft])
                self.reload()
                expect(self.field(heading)).to_have_value("Projects")
        for typed in ("Side work", ""):
            with self.subTest(typed=typed):
                self.page.click("summary")  # a reload folds "More options" away again
                self.fill(heading, typed)
                self.reload()
                expect(self.field(heading)).to_have_value(typed)
        self.page.click("#clear")
        expect(self.field(heading)).to_have_value("Projects")

    def test_an_emptied_projects_heading_still_gives_projects(self):
        self.open()
        self.fill_form()
        box = self.field("section_titles.projects")
        expect(box).to_have_attribute("placeholder", "Projects")
        for typed in ("", "  "):
            with self.subTest(typed=typed):
                box.fill(typed)
                got = self.download("md").decode("utf-8").replace("\r\n", "\n")
                self.assertEqual(got, build.build_md(self.expected()))
                expect(box).to_have_value(typed)

    def test_corrupt_draft_still_loads(self):
        self.open()
        for draft in ("{not json", '{"name": 7}', "[1, 2]", "null"):
            with self.subTest(draft):
                self.page.evaluate("([k, v]) => localStorage.setItem(k, v)", [DRAFT_KEY, draft])
                self.reload()
                expect(self.field("name")).to_have_value("")
                expect(self.field("experience.0.role")).to_be_visible()

    def test_page_from_the_back_forward_cache_reads_the_draft_again(self):
        self.open()
        self.fill("name", "Old Name")
        # A change in the same tab sends no storage event: it stands for one missed while cached.
        self.page.evaluate("""(key) => {
            const draft = JSON.parse(localStorage.getItem(key));
            draft.name = 'New Name';
            localStorage.setItem(key, JSON.stringify(draft));
        }""", DRAFT_KEY)
        self.restore_from_back_forward_cache()
        expect(self.field("name")).to_have_value("New Name")

    def test_page_from_the_back_forward_cache_keeps_what_could_not_be_saved(self):
        self.page.add_init_script("Storage.prototype.setItem = () => { throw new Error('full'); };")
        self.open()
        self.fill("name", "Only On Screen")
        self.restore_from_back_forward_cache()
        expect(self.field("name")).to_have_value("Only On Screen")

    def test_another_tab_saving_keeps_what_could_not_be_saved(self):
        self.page.add_init_script("Storage.prototype.setItem = () => { throw new Error('full'); };")
        self.open()
        self.fill("name", "Only On Screen")
        self.page.evaluate("(key) => dispatchEvent(new StorageEvent('storage', {key}))", DRAFT_KEY)
        expect(self.field("name")).to_have_value("Only On Screen")

    # ---------- preview ----------

    def preview(self):
        return self.page.frame_locator("#preview-frame")

    def test_typed_name_appears_in_the_preview(self):
        self.open()
        expect(self.page.locator("#preview-frame")).to_have_attribute("title", "Preview of your CV")
        self.fill("name", NAME)
        expect(self.preview().locator("h1")).to_have_text(NAME)
        self.add("links")
        self.fill("contact.links.0.url", "example.com/zoe")
        link = self.preview().locator(".contact a", has_text="zoe")
        expect(link).to_have_text("example.com/zoe")
        self.assertIsNone(link.get_attribute("href"), "a click would take the preview to another page")
        self.page.click("#blank")
        expect(self.preview().locator("h1")).to_have_text("")

    def test_a_long_cv_warns_and_a_short_one_does_not(self):
        self.open()
        warning = self.page.locator("#long-warning")
        self.page.click("#example")
        expect(self.preview().locator("h1")).to_have_text("Emily Parker")
        self.page.wait_for_timeout(1000)
        expect(warning).to_be_hidden()
        short = self.field("experience.0.bullets").input_value()
        self.fill("experience.0.bullets", "\n".join(f"Point {i} of a long list." for i in range(120)))
        expect(warning).to_be_visible()
        expect(warning).to_have_text(re.compile(r"^Too long: cut about \d+ lines"))
        expect(warning).to_contain_text("two pages at most")
        expect(self.preview().locator(".page-gap").first).to_have_text("Page 2")
        expect(self.preview().locator(".page-over")).to_have_count(1)
        # No bullet lies across the space between two pages.
        self.assertEqual(self.page.evaluate("""() => {
            const doc = document.querySelector("#preview-frame").contentDocument;
            const boxes = (s) => [...doc.querySelectorAll(s)].map((n) => n.getBoundingClientRect());
            return boxes("li").filter((li) => boxes(".page-gap")
                .some((gap) => li.top < gap.bottom && li.bottom > gap.top)).length;
        }"""), 0)
        self.assertIn(b"Point 119", self.download("md", "Emily_Parker_CV"), "a warning never blocks")
        self.fill("experience.0.bullets", short)
        expect(warning).to_be_hidden()
        expect(self.preview().locator(".page-over")).to_have_count(0)

    def test_jobs_without_bullets_are_not_moved_as_one_block(self):
        self.open()
        self.page.click("#example")
        expect(self.preview().locator("h1")).to_have_text("Emily Parker")
        for _ in range(20):
            self.add("experience")
        for i in range(2, 22):
            self.fill(f"experience.{i}.company", f"Company {i}")
            self.fill(f"experience.{i}.role", "Clerk")
        expect(self.preview().locator(".role", has_text="Clerk")).to_have_count(20)
        self.page.wait_for_timeout(1000)
        # Each job starts just under the one before it, or at the top of the next page.
        self.assertLess(self.page.evaluate("""() => {
            const doc = document.querySelector("#preview-frame").contentDocument;
            return Math.max(...[...doc.querySelectorAll(".page-space")].map((n) => n.offsetHeight), 0);
        }"""), 250)

    def test_an_empty_list_turns_its_boxes_red_until_typed_in(self):
        self.open()
        self.page.click("#save")
        section = self.page.locator("#s-skills")
        expect(section).to_have_attribute("data-missing", "")
        expect(self.field("skills.0.group")).to_have_attribute("aria-invalid", "true")
        expect(self.field("skills.0.items")).to_have_attribute("aria-invalid", "true")
        self.add("links")
        expect(section).to_have_attribute("data-missing", "")
        expect(self.field("name")).to_have_attribute("aria-invalid", "true")
        expect(self.field("contact.links.0.url")).not_to_have_attribute("aria-invalid", "true")
        self.fill("skills.0.group", "Office")
        expect(section).not_to_have_attribute("data-missing", "")
        expect(self.field("skills.0.group")).not_to_have_attribute("aria-invalid", "true")

    def test_a_linkedin_import_turns_what_is_missing_red(self):
        self.open()
        pages = [[piece for piece in page if piece[4] not in ("Top Skills", "Bookkeeping", "Filing")]
                 for page in linkedin_pdf.PROFILE]
        self.open_pdf(linkedin_pdf.make(pages))
        expect(self.field("name")).to_have_value("Zoe Example")
        expect(self.field("skills.0.items")).to_have_attribute("aria-invalid", "true")
        expect(self.field("name")).not_to_have_attribute("aria-invalid", "true")
        expect(self.page.locator("#errors")).to_be_hidden()

    def test_no_script_runs_in_the_preview(self):
        self.open()
        self.fill("name", SUMMARY)
        expect(self.preview().locator("h1")).to_have_text(SUMMARY)
        expect(self.preview().locator("script")).to_have_count(0)
        frame = self.page.locator("#preview-frame")
        expect(frame).to_have_attribute("sandbox", "allow-same-origin")
        frame.evaluate("""(frame) => new Promise((resolve) => {
            frame.addEventListener('load', resolve, { once: true });
            frame.srcdoc = '<script>parent.document.body.dataset.ran = "1"</scr' + 'ipt><p>loaded</p>';
        })""")
        expect(self.preview().locator("p")).to_have_text("loaded")
        self.assertIsNone(self.page.locator("body").get_attribute("data-ran"))
        # The browser reports the script it refused.
        self.problems[:] = [p for p in self.problems if "Blocked script execution" not in p
                            and "Content Security Policy" not in p]

    def test_clear_leaves_nothing_of_the_cv_in_the_preview(self):
        self.open()
        self.fill("name", "Shared Computer")
        self.reload()  # the first preview after a load is the one that used to stay in the frame's source
        expect(self.preview().locator("h1")).to_have_text("Shared Computer")
        font = self.preview().locator("h1").evaluate("(h) => getComputedStyle(h).fontFamily")
        self.assertIn("Carlito", font, "the preview has the CV's own styles")
        self.page.click("#clear")
        expect(self.preview().locator("h1")).not_to_contain_text("Shared")
        frame = self.page.locator("#preview-frame")
        self.assertNotIn("Shared Computer", frame.get_attribute("srcdoc") or "")
        self.assertNotIn("Shared Computer", frame.evaluate("(f) => f.contentDocument.documentElement.outerHTML"))

    def test_preview_sits_beside_the_form_when_wide_and_below_when_narrow(self):
        self.page.set_viewport_size({"width": 1440, "height": 900})
        self.open()
        self.page.click("#example")
        expect(self.preview().locator("h1")).to_have_text("Emily Parker")
        form, pane, frame = (self.page.locator(s) for s in ("#cv-form", "#preview", "#preview-frame"))
        self.assertGreaterEqual(pane.bounding_box()["x"], form.bounding_box()["x"] + form.bounding_box()["width"])
        for width in (1440, 420):
            with self.subTest(width=width):
                self.page.set_viewport_size({"width": width, "height": 900})
                self.page.wait_for_timeout(300)
                box, outer = frame.bounding_box(), pane.bounding_box()
                self.assertGreater(box["width"], 250)
                self.assertLessEqual(box["x"] + box["width"], outer["x"] + outer["width"], "not scaled to fit")
                self.assertTrue(self.page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
        self.assertGreaterEqual(pane.bounding_box()["y"], form.bounding_box()["y"] + form.bounding_box()["height"])

    # ---------- saved files ----------

    def test_example_opens_and_md_matches_build_py(self):
        self.open()
        self.page.click("#example")
        expect(self.field("name")).to_have_value("Emily Parker")
        self.assertEqual(self.dialogs, [], "a blank form is replaced without asking")
        got = self.download("md", "Emily_Parker_CV").decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(got, build.build_md(build.apply_variant(self.example(), "default")))
        expect(self.page.locator("#notes")).to_be_hidden()

    def test_open_save_and_reopen_give_the_same_file(self):
        self.open()
        self.page.click("#example")
        expect(self.field("name")).to_have_value("Emily Parker")
        first = self.download("yaml", "Emily_Parker_CV")
        source, saved = self.example(), yaml.safe_load(first)
        self.assertEqual(saved["variants"], source["variants"])
        self.assertEqual(saved["experience"], source["experience"])
        self.page.click("#blank")
        expect(self.field("name")).to_have_value("")
        self.open_file(first)
        expect(self.field("name")).to_have_value("Emily Parker")
        self.assertEqual(self.download("yaml", "Emily_Parker_CV"), first)

    def test_unknown_keys_and_tags_survive_reload_typing_and_reorder(self):
        self.open_own_file()
        self.reload()
        self.fill("summary", "Bakes good bread.")
        self.fill("experience.0.role", "Head baker")
        self.click_card("experience", 0, "down")
        self.click_card("skills", 0, "down")
        data = self.saved()
        self.assertEqual(data["nickname"], "Sammy")
        self.assertEqual(data["contact"]["pager"], "123")
        self.assertEqual(data["section_titles"]["hobbies"], "Pastimes")
        self.assertEqual(data["skills"][1], {"group": "Ovens", "items": ["Deck ovens"], "level": "high"})
        job = data["experience"][1]
        self.assertEqual(job["role"], "Head baker")
        self.assertIn("note", job)
        self.assertEqual(job["bullets"][0], {"text": "Baked the bread.", "tags": ["bread"], "source": "diary"})
        self.assertEqual(data["variants"]["back"], {"skill_order": ["Dough", "Counter"]})
        self.click_card("experience", 0, "remove")  # a card with an empty unknown key can be removed
        expect(self.field("experience.1.role")).to_have_count(0)

    def test_a_bullet_keeps_its_tags_by_text_or_position(self):
        self.open_own_file()
        box = self.field("experience.0.bullets")
        baked = {"text": "Baked the bread.", "tags": ["bread"], "source": "diary"}
        served = {"text": "Served customers.", "tags": ["service"]}

        def bullets():
            return self.saved()["experience"][0]["bullets"]

        box.fill("Served customers.\nBaked the bread.")  # moved
        self.assertEqual(bullets(), [served, baked])
        box.fill("Served customers.\nBaked all the bread.")  # reworded in place
        self.assertEqual(bullets(), [served, {**baked, "text": "Baked all the bread."}])
        box.fill("New point.\nServed customers.\nBaked all the bread.")  # added
        self.assertEqual(bullets(), [{"text": "New point."}, served, {**baked, "text": "Baked all the bread."}])
        box.fill("Served customers.")  # removed
        self.assertEqual(bullets(), [served])

    def test_undoing_a_line_break_or_moving_a_line_keeps_the_tags(self):
        self.open_own_file()
        box = self.field("experience.0.bullets")
        baked = {"text": "Baked the bread.", "tags": ["bread"], "source": "diary"}
        served = {"text": "Served customers.", "tags": ["service"]}

        def press(*keys):
            for key in keys:
                box.press(key)

        box.click()
        press("Control+Home", *["ArrowRight"] * len("Baked the"), "Enter", "Backspace", "Tab")
        self.assertEqual(self.saved()["experience"][0]["bullets"], [baked, served])
        box.click()
        press("Control+Home", "Shift+ArrowDown", "Control+x", "Control+End", "Enter", "Control+v", "Backspace")
        expect(box).to_have_value("Served customers.\nBaked the bread.")
        press("Tab")
        self.assertEqual(self.saved()["experience"][0]["bullets"], [served, baked])

    def test_a_line_typed_after_a_new_one_keeps_the_tags(self):
        self.open_own_file()
        box = self.field("experience.0.bullets")
        box.click()
        box.press("Control+End")
        box.press("Enter")
        box.press_sequentially("New point.")
        box.press("Control+Home")
        box.press("Delete")
        box.press_sequentially("M")
        self.assertEqual([b.get("tags") for b in self.saved()["experience"][0]["bullets"]],
                         [["bread"], ["service"], None])

    def test_renaming_a_skill_group_updates_the_variants(self):
        self.open_own_file()
        self.rename(0, "Baking")
        self.rename(2, "Shop")
        data = self.saved()
        self.assertEqual(data["variants"]["front"]["skill_order"], ["Shop", "Baking"])
        self.assertEqual(data["variants"]["back"]["skill_order"], ["Dough", "Shop"])

    def test_a_group_renamed_after_being_left_empty_updates_the_variants(self):
        self.open_own_file()
        box = self.field("skills.0.group")
        box.fill("")
        box.press("Tab")
        self.click_card("skills", 0, "down")
        self.rename(1, "Baking")
        self.assertEqual(self.saved()["variants"]["front"]["skill_order"], ["Counter", "Baking"])

    def test_passing_through_another_groups_name_keeps_the_variants(self):
        self.open_own_file()
        self.rename(0, "Dough")
        self.rename(0, "Baking")
        data = self.saved()
        self.assertEqual(data["variants"]["back"]["skill_order"], ["Dough", "Counter"])
        self.assertEqual(data["variants"]["front"]["skill_order"], ["Counter", "Baking"])

    def orders(self):
        variants = self.saved()["variants"]
        return variants["front"]["skill_order"], variants["back"]["skill_order"]

    def test_a_waiting_rename_happens_when_the_other_group_is_removed(self):
        self.open_own_file()
        self.rename(0, "Dough")
        self.click_card("skills", 1, "remove")
        self.assertEqual(self.orders(), (["Counter", "Dough"], ["Counter"]))

    def test_a_waiting_rename_happens_when_the_other_group_is_renamed(self):
        self.open_own_file()
        self.rename(0, "Dough")
        self.rename(1, "Rye")
        self.assertEqual(self.orders(), (["Counter", "Dough"], ["Rye", "Counter"]))

    def test_two_groups_can_swap_names(self):
        self.open_own_file()
        self.rename(0, "Dough")
        self.rename(1, "Ovens")
        self.assertEqual(self.orders(), (["Counter", "Dough"], ["Ovens", "Counter"]))

    def test_removing_a_group_with_a_waiting_rename_leaves_the_other_alone(self):
        self.open_own_file()
        self.rename(0, "Dough")
        self.click_card("skills", 0, "remove")
        self.assertEqual(self.orders(), (["Counter"], ["Dough", "Counter"]))

    def test_a_broken_default_variant_is_named_on_download(self):
        self.open()
        self.open_file(OWN_FILE.replace("default: {}", "default: {skill_order: [Gone]}"))
        expect(self.field("name")).to_have_value("Sam Example")
        for fmt in ("pdf", "docx", "txt", "md"):
            with self.subTest(fmt):
                self.page.click(f"#dl-{fmt}")
                expect(self.page.locator("#status")).to_contain_text(
                    "The default variant in this file cannot be used.")
                expect(self.page.locator(f"#dl-{fmt}")).to_be_enabled()
        self.assertEqual(self.downloads, [])

    def test_loading_is_announced_above_the_buttons_until_ready(self):
        held = []
        self.page.route("**/pyodide/pyodide.js", held.append)
        self.page.goto(self.base, wait_until="commit")
        banner = self.page.locator("#loading")
        expect(banner).to_be_visible()
        expect(banner).to_contain_text("Getting ready")
        expect(self.page.locator("#example")).to_be_disabled()
        self.assertLess(banner.bounding_box()["y"], self.page.locator("#open-buttons").bounding_box()["y"])
        for _ in range(200):
            if held:
                break
            self.page.wait_for_timeout(50)
        self.assertTrue(held, "the page asks for Pyodide")
        held[0].continue_()
        self.ready()
        expect(banner).to_be_hidden()
        expect(self.page.locator("#example")).to_be_enabled()

    def test_a_failed_load_is_said_above_the_buttons(self):
        self.page.route("**/pyodide/pyodide.js", lambda route: route.fulfill(status=404, body=""))
        self.page.goto(self.base)
        banner = self.page.locator("#loading")
        expect(banner).to_contain_text("could not load. Check your connection")
        expect(banner).to_be_visible()
        expect(banner.locator(".spinner")).to_have_count(0)
        expect(self.page.locator("#status")).to_contain_text("could not load")
        expect(self.page.locator("#example")).to_be_disabled()
        self.problems.clear()  # the browser reports the failed request itself

    def test_the_open_button_says_which_file_it_takes(self):
        self.open()
        hint = self.page.locator("#open-hint")
        expect(hint).to_be_visible()
        for words in (".yaml", "Save my details", "PDF"):
            expect(hint).to_contain_text(words)
        expect(self.page.locator("#open")).to_have_attribute("aria-describedby", "open-hint")
        expect(self.page.locator("#linkedin-hint")).to_contain_text("Save to PDF")
        expect(self.page.locator("#linkedin")).to_have_attribute("aria-describedby", "linkedin-hint")

    def test_an_example_that_cannot_be_fetched_is_not_called_damaged(self):
        self.open()
        self.fill("name", "Typed Name")
        self.page.route("**/example.yaml", lambda route: route.fulfill(status=404, body=""))
        self.page.click("#example")
        message = self.page.locator("#open-message")
        expect(message).to_contain_text("The example could not load. Check your connection")
        expect(message).not_to_contain_text("damaged")
        expect(self.field("name")).to_have_value("Typed Name")
        self.assertEqual(self.dialogs, [])
        # The browser reports the failed request itself.
        self.problems[:] = [p for p in self.problems if "404" not in p]

    def test_removing_a_skill_group_removes_it_from_the_variants(self):
        self.open_own_file()
        self.click_card("skills", 2, "remove")
        data = self.saved()
        self.assertEqual(data["variants"]["front"]["skill_order"], ["Ovens"])
        self.assertEqual(data["variants"]["back"]["skill_order"], ["Dough"])

    def test_replacing_a_form_with_text_asks_and_cancel_keeps_it(self):
        self.open()
        self.fill("name", "Typed Name")
        self.accept = False
        for action in ("#blank", "#example", "file"):
            with self.subTest(action):
                self.dialogs.clear()
                if action == "file":
                    self.open_file(OWN_FILE)
                else:
                    self.page.click(action)
                expect(self.page.locator("#open-buttons button:disabled")).to_have_count(0)
                self.page.wait_for_timeout(200)
                self.assertEqual(self.dialogs, ["confirm"])
                expect(self.field("name")).to_have_value("Typed Name")
        self.accept = True
        self.open_file(OWN_FILE)
        expect(self.field("name")).to_have_value("Sam Example")
        self.page.click("#blank")
        expect(self.field("name")).to_have_value("")
        self.dialogs.clear()
        self.page.click("#blank")
        self.assertEqual(self.dialogs, [], "nothing to lose")

    def test_an_opened_file_without_a_projects_heading_gets_the_command_lines(self):
        heading = "section_titles.projects"
        self.open()
        self.open_file(OWN_FILE.replace("  projects: Projects\n", ""))
        expect(self.field(heading)).to_have_value("Open Source & Homelab")
        self.reload()
        expect(self.field(heading)).to_have_value("Open Source & Homelab")
        self.assertEqual(self.saved()["section_titles"]["projects"], "Open Source & Homelab")
        self.page.click("#clear")
        expect(self.field(heading)).to_have_value("Projects")

    def test_a_bad_file_shows_a_message_and_keeps_the_form(self):
        self.open()
        self.fill("name", "Typed Name")
        message = self.page.locator("#open-message")
        for content, wanted in (("name: [unclosed", "could not be read"),
                                ("- just\n- a list", "does not look like a saved CV"),
                                (b"name: Zo\xeb\ntitle: Baker", "could not be read"),
                                ("name: x\n" + "#" * 1_000_001, "too big")):
            with self.subTest(wanted):
                self.open_file(content)
                expect(message).to_contain_text(wanted)
                expect(self.field("name")).to_have_value("Typed Name")
        self.assertEqual(self.dialogs, [])

    def test_saving_an_unfinished_form_lists_errors(self):
        self.open()
        self.page.click("#save")
        expect(self.page.locator("#errors")).to_contain_text("Enter your name.")
        expect(self.page.locator("#errors")).to_contain_text("before saving")
        self.page.wait_for_timeout(500)
        self.assertEqual(self.downloads, [])

    def test_a_linkedin_pdf_fills_the_form(self):
        self.open()
        self.open_pdf(linkedin_pdf.make())
        want = linkedin_pdf.EXPECTED
        expect(self.field("name")).to_have_value(want["name"])
        expect(self.field("contact.links.1.url")).to_have_value("https://example.com/zoe")
        expect(self.field("experience.2.company")).to_have_value("Sample Ltd")
        expect(self.field("education")).to_have_value("\n".join(want["education"]))
        expect(self.field("section_titles.projects")).to_have_value("Projects")
        expect(self.page.locator("#open-message")).to_contain_text("add the others")
        expect(self.field("skills.0.group")).to_have_value("Top skills")
        expect(self.field("skills.0.items")).to_have_value("Bookkeeping\nFiling")
        self.assertEqual(self.dialogs, [], "nothing to lose")
        self.fill("skills.0.group", "Office")
        self.fill("skills.0.items", "Filing")
        got = self.download("md", "Zoe_Example_CV").decode("utf-8").replace("\r\n", "\n")
        data = {**want, "skills": [{"group": "Office", "items": ["Filing"]}],
                "section_titles": {"projects": "Projects"}}
        self.assertEqual(got, build.build_md(data))

    def test_a_linkedin_pdf_asks_before_replacing_typed_details(self):
        self.open()
        self.fill("name", "Typed Name")
        self.accept = False
        self.open_pdf(linkedin_pdf.make())
        expect(self.page.locator("#linkedin")).to_be_enabled()
        self.page.wait_for_timeout(200)
        self.assertEqual(self.dialogs, ["confirm"])
        expect(self.field("name")).to_have_value("Typed Name")
        self.accept = True
        self.open_pdf(linkedin_pdf.make())
        expect(self.field("name")).to_have_value("Zoe Example")

    def test_another_pdf_shows_a_message_and_keeps_the_form(self):
        self.open()
        self.fill("name", "Typed Name")
        message = self.page.locator("#open-message")
        for content, wanted in ((linkedin_pdf.make([[(72, 700, 12, "0 g", "A letter")]]), "does not look like"),
                                (b"not a pdf", "could not be read as a PDF"),
                                (b"%PDF-1.4\n" + b" " * 5_000_000, "too big")):
            with self.subTest(wanted):
                self.open_pdf(content)
                expect(message).to_contain_text(wanted)
                expect(self.field("name")).to_have_value("Typed Name")
        self.assertEqual(self.dialogs, [])

    def test_a_default_variant_that_changes_the_form_is_noted(self):
        self.open()
        self.open_file(OWN_FILE.replace("default: {}", "default: {title: Head Baker}"))
        expect(self.page.locator("#notes")).to_contain_text("job title")
        self.page.click("#blank")
        expect(self.page.locator("#notes")).to_be_hidden()

    def test_a_draft_from_the_first_release_loads(self):
        self.open()
        self.page.evaluate("([k, v]) => localStorage.setItem(k, v)", [DRAFT_KEY, json.dumps(CV)])
        self.reload()
        got = self.download("md").decode("utf-8").replace("\r\n", "\n")
        self.assertEqual(got, build.build_md(self.expected()))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--site", required=True, type=Path, help="folder that web/assemble.py wrote")
    args, rest = parser.parse_known_args()
    if not (args.site / "pyodide" / "wheels.json").is_file():
        parser.error(f"{args.site} is not an assembled site")
    Page.site = args.site.resolve()
    unittest.main(argv=[sys.argv[0], *rest], verbosity=2)


if __name__ == "__main__":
    main()
