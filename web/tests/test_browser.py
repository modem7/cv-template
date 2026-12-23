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
import sys
import tempfile
import threading
import unittest
import zipfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "build.py").is_file())
sys.path.insert(0, str(ROOT))

from playwright.sync_api import expect, sync_playwright  # noqa: E402

import build  # noqa: E402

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

    def download(self, fmt):
        with self.page.expect_download() as info:
            self.page.click(f"#dl-{fmt}")
        self.assertEqual(info.value.suggested_filename, f"{STEM}.{fmt}")
        return Path(info.value.path()).read_bytes()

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
