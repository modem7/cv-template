#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml", "python-docx", "playwright==1.66.1"]
# ///
"""Build the CV (DOCX, PDF, MD, TXT) from cv.yaml or another data file."""

import argparse
import copy
import html
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
SRC = HERE / "cv.yaml"
OUT = HERE / "out"
SECTION_KEYS = ["summary", "skills", "experience", "projects", "education", "volunteering", "languages"]
DEFAULT_TITLES = ["Summary", "Skills", "Experience", "Open Source & Homelab",
                  "Education & Certifications", "Volunteering", "Languages"]
VARIANT_KEYS = {"title", "tagline", "summary", "skill_order", "emphasise_tags"}
MAX_PAGES = 2
# Second gate: modem7/tooling's pdfcheck reads the finished PDF alone, so it does
# not depend on the YAML. Override with PDFCHECK_IMAGE (a local build, say).
PDFCHECK_IMAGE = os.environ.get("PDFCHECK_IMAGE", "ghcr.io/modem7/tooling-pdfcheck:0.1.0")
FONT = "Calibri"
ACCENT = "1F3864"
GREY = "555555"
# Writing checks run in modem7/tooling's cv-lint image. Override with CV_LINT_IMAGE (a local build, say).
CV_LINT_IMAGE = os.environ.get("CV_LINT_IMAGE", "ghcr.io/modem7/tooling-cv-lint:0.1.0")


class Problems:
    def __init__(self):
        self.errors, self.warnings = [], []

    def err(self, msg):
        self.errors.append(msg)

    def warn(self, msg):
        self.warnings.append(msg)


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


# ---------- data ----------

def load(src):
    if not src.is_file():
        die(f"data file not found: {src}")
    with src.open(encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    if not isinstance(raw, dict):
        die(f"{src}: expected a mapping at the top level")
    return raw


def titles(cv):
    """Section headings in SECTION_KEYS order, with any section_titles overrides."""
    over = cv.get("section_titles") or {}
    return [over.get(k) or d for k, d in zip(SECTION_KEYS, DEFAULT_TITLES)]


def apply_variant(raw, name):
    variants = raw.get("variants") or {"default": {}}
    if name not in variants:
        die(f"unknown variant '{name}'. Valid: {', '.join(variants)}")
    v = variants[name] or {}
    bad = set(v) - VARIANT_KEYS
    if bad:
        die(f"variant '{name}' has unknown keys: {', '.join(sorted(bad))}")
    cv = copy.deepcopy(raw)
    cv.pop("variants", None)
    for k in ("title", "tagline", "summary"):
        if v.get(k):
            cv[k] = v[k]
    order = v.get("skill_order") or []
    groups = {g["group"]: g for g in cv["skills"]}
    missing = [g for g in order if g not in groups]
    if missing:
        die(f"variant '{name}' skill_order names unknown groups: {', '.join(missing)}")
    cv["skills"] = [groups[g] for g in order] + [g for g in cv["skills"] if g["group"] not in order]
    emph = set(v.get("emphasise_tags") or [])
    if emph:
        for job in cv["experience"]:
            job["bullets"] = sorted(job["bullets"], key=lambda b: not emph & set(b.get("tags") or []))
    return cv


def dates(item):
    return f"{item['start']} – {item['end']}"


def bare(url):
    return re.sub(r"^(https?://)?(www\.)?", "", url).rstrip("/")


# A bare level is shown with the word after it: "DV" as "DV Cleared". Other text stays as typed.
CLEARANCE_LEVELS = {"bpss", "ctc", "sc", "esc", "dv", "edv", "nsv"}


def clearance(cv):
    text = str(cv.get("clearance") or "")
    return f"{text.strip()} Cleared" if text.strip().lower() in CLEARANCE_LEVELS else text


def contact_items(cv):
    """(text, url or None) pairs for the contact line."""
    c = cv["contact"]
    items = [(c["email"], f"mailto:{c['email']}")]
    items += [(c[k], None) for k in ("phone", "location") if c.get(k)]
    items += [(bare(link["url"]), link["url"]) for link in c.get("links") or []]
    return items


def headline(cv):
    return " | ".join(x for x in (cv.get("title"), cv.get("tagline")) if x)


# ---------- DOCX ----------

def build_docx(cv, path):
    from docx import Document
    from docx.enum.style import WD_STYLE_TYPE
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Mm, Pt, RGBColor

    sect = titles(cv)
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Inches(0.7))
    text_width = sec.page_width - sec.left_margin - sec.right_margin

    def set_font(style, size, bold=None, color=None, italic=None):
        rpr = style.element.get_or_add_rPr()
        fonts = rpr.get_or_add_rFonts()
        for a in ("w:asciiTheme", "w:hAnsiTheme", "w:eastAsiaTheme", "w:cstheme"):
            fonts.attrib.pop(qn(a), None)
        for a in ("w:ascii", "w:hAnsi", "w:eastAsia", "w:cs"):
            fonts.set(qn(a), FONT)
        style.font.size = Pt(size)
        style.font.bold = bold
        style.font.italic = italic
        for el in rpr.findall(qn("w:color")):
            rpr.remove(el)
        if color:
            style.font.color.rgb = RGBColor.from_string(color)

    def spacing(style, before=0, after=0):
        pf = style.paragraph_format
        pf.space_before, pf.space_after, pf.line_spacing = Pt(before), Pt(after), 1.0

    def bottom_border(style, color=ACCENT):
        ppr = style.element.get_or_add_pPr()
        for el in ppr.findall(qn("w:pBdr")):
            ppr.remove(el)
        bdr, b = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
        for k, val in (("val", "single"), ("sz", "6"), ("space", "1"), ("color", color)):
            b.set(qn(f"w:{k}"), val)
        bdr.append(b)
        ppr.append(bdr)

    st = doc.styles
    set_font(st["Normal"], 10.5)
    spacing(st["Normal"], 0, 2)
    title = st["Title"]
    set_font(title, 22, bold=True, color=ACCENT)
    spacing(title, 0, 0)
    tppr = title.element.get_or_add_pPr()
    for el in tppr.findall(qn("w:pBdr")):
        tppr.remove(el)
    title.font.all_caps = False
    sub = st["Subtitle"]
    set_font(sub, 12, bold=False, color="333333", italic=False)
    spacing(sub, 0, 2)
    sub.font.all_caps = False
    h1 = st["Heading 1"]
    set_font(h1, 11.5, bold=True, color=ACCENT)
    spacing(h1, 8, 3)
    h1.font.all_caps = True
    bottom_border(h1)
    h2 = st["Heading 2"]
    set_font(h2, 10.5, bold=True, color="000000")
    spacing(h2, 5, 1)
    h2.paragraph_format.tab_stops.add_tab_stop(text_width, WD_TAB_ALIGNMENT.RIGHT)
    lb = st["List Bullet"]
    set_font(lb, 10.5)
    spacing(lb, 0, 1)
    for style in (st["Normal"], lb):
        style.paragraph_format.widow_control = True
        style.paragraph_format.keep_together = True
    contact_style = st.add_style("Contact", WD_STYLE_TYPE.PARAGRAPH)
    contact_style.base_style = st["Normal"]
    set_font(contact_style, 9.5, color=GREY)
    spacing(contact_style, 2, 2)
    meta = st.add_style("Role Meta", WD_STYLE_TYPE.PARAGRAPH)
    meta.base_style = st["Normal"]
    set_font(meta, 10, italic=True, color=GREY)
    spacing(meta, 0, 1)
    meta.paragraph_format.keep_with_next = True
    link_style = st.add_style("Hyperlink", WD_STYLE_TYPE.CHARACTER)
    link_style.font.color.rgb = RGBColor.from_string("1F4E79")
    link_style.font.underline = True

    def link(par, text, url, bold=False):
        rid = par.part.relate_to(url, RT.HYPERLINK, is_external=True)
        hl = OxmlElement("w:hyperlink")
        hl.set(qn("r:id"), rid)
        run = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        rs = OxmlElement("w:rStyle")
        rs.set(qn("w:val"), "Hyperlink")
        rpr.append(rs)
        if bold:
            rpr.append(OxmlElement("w:b"))
        run.append(rpr)
        t = OxmlElement("w:t")
        t.text = text
        t.set(qn("xml:space"), "preserve")
        run.append(t)
        hl.append(run)
        par._p.append(hl)

    def role_line(left_bold, left_rest, right):
        p = doc.add_paragraph(style="Heading 2")
        p.add_run(left_bold)
        if left_rest:
            p.add_run(left_rest).bold = False
        p.add_run(f"\t{right}")
        p.paragraph_format.keep_with_next = True
        return p

    doc.add_paragraph(cv["name"], style="Title")
    if headline(cv):
        doc.add_paragraph(headline(cv), style="Subtitle")
    p = doc.add_paragraph(style="Contact")
    for i, (text, url) in enumerate(contact_items(cv)):
        if i:
            p.add_run("  |  ")
        link(p, text, url) if url else p.add_run(text)
    if cv.get("clearance"):
        doc.add_paragraph(clearance(cv), style="Contact").runs[0].bold = True

    doc.add_heading(sect[0], level=1)
    doc.add_paragraph(cv["summary"])

    doc.add_heading(sect[1], level=1)
    for g in cv["skills"]:
        p = doc.add_paragraph()
        p.add_run(f"{g['group']}: ").bold = True
        p.add_run(", ".join(g["items"]))

    doc.add_heading(sect[2], level=1)
    for job in cv["experience"]:
        role_line(job["role"], None, dates(job))
        doc.add_paragraph(" | ".join(x for x in (job["company"], job.get("location")) if x), style="Role Meta")
        last = len(job["bullets"]) - 1
        for i, b in enumerate(job["bullets"]):
            bp = doc.add_paragraph(b["text"], style="List Bullet")
            # never strand one bullet alone on a page, at the foot or the head
            bp.paragraph_format.keep_with_next = last > 0 and i in (0, last - 1)

    if cv.get("projects"):
        doc.add_heading(sect[3], level=1)
        for pr in cv["projects"]:
            p = doc.add_paragraph(style="List Bullet")
            link(p, pr["name"], pr["url"], bold=True)
            p.add_run(f": {pr['text']}")

    if cv.get("education"):
        doc.add_heading(sect[4], level=1)
        for e in cv["education"]:
            doc.add_paragraph(e, style="List Bullet")

    if cv.get("volunteering"):
        doc.add_heading(sect[5], level=1)
        for v in cv["volunteering"]:
            role_line(v["role"], None, dates(v))
            doc.add_paragraph(v["text"])

    if cv.get("languages"):
        doc.add_heading(sect[6], level=1)
        doc.add_paragraph(cv["languages"])

    cp = doc.core_properties
    cp.title = f"{cv['name']} CV"
    cp.author = cv["name"]
    cp.subject = headline(cv)
    kw = ", ".join(i for g in cv["skills"] for i in g["items"])
    cp.keywords = kw if len(kw) <= 255 else kw[:255].rsplit(", ", 1)[0]
    cp.comments = ""
    doc.save(path)


# ---------- HTML / PDF ----------

CSS = """
@page { size: A4; margin: 0.62in 0.7in; }
* { box-sizing: border-box; }
body { margin: 0; font-family: Calibri, Carlito, Arial, "Liberation Sans", sans-serif;
  font-size: 10.5pt; line-height: 1.2; color: #000; }
a { color: #1F4E79; text-decoration: underline; }
h1 { font-size: 22pt; color: #ACCENT; margin: 0; line-height: 1.1; }
.sub { font-size: 12pt; color: #333; margin: 1pt 0 2pt; }
.contact { font-size: 9.5pt; color: #GREY; margin: 2pt 0 2pt; }
.contact .sep { margin: 0 0.4em; }
.contact .item { white-space: nowrap; }
h2 { font-size: 11.5pt; color: #ACCENT; text-transform: uppercase; margin: 8pt 0 3pt;
  padding-bottom: 1pt; border-bottom: 0.75pt solid #ACCENT; break-after: avoid; }
.role { display: flex; justify-content: space-between; gap: 1em; font-weight: bold;
  margin: 5pt 0 1pt; break-after: avoid; }
.role span:last-child { white-space: nowrap; }
.meta { font-style: italic; color: #GREY; font-size: 10pt; margin: 0 0 1pt; break-after: avoid; }
p { margin: 0 0 2pt; }
ul { margin: 0; padding-left: 0.25in; }
li { margin: 0 0 1pt; }
li, .role { break-inside: avoid; }
""".replace("ACCENT", ACCENT).replace("GREY", GREY)


def build_html(cv):
    e = html.escape

    def a(text, url, bold=False):
        t = f"<strong>{e(text)}</strong>" if bold else e(text)
        return f'<a href="{e(url)}">{t}</a>'

    def role(left, right):
        return f'<div class="role"><span>{e(left)}</span><span>{e(right)}</span></div>'

    sect = titles(cv)
    out = [f"<h1>{e(cv['name'])}</h1>"]
    if headline(cv):
        out.append(f'<div class="sub">{e(headline(cv))}</div>')
    sep = '<span class="sep">|</span>'
    out.append('<div class="contact">' + sep.join(f'<span class="item">{a(t, u) if u else e(t)}</span>' for t, u in contact_items(cv)) + "</div>")
    if cv.get("clearance"):
        out.append(f'<div class="contact"><strong>{e(clearance(cv))}</strong></div>')
    out.append(f"<h2>{e(sect[0])}</h2><p>{e(cv['summary'])}</p>")
    out.append(f"<h2>{e(sect[1])}</h2>")
    out += [f"<p><strong>{e(g['group'])}:</strong> {e(', '.join(g['items']))}</p>" for g in cv["skills"]]
    out.append(f"<h2>{e(sect[2])}</h2>")
    for job in cv["experience"]:
        out.append(role(job["role"], dates(job)))
        out.append(f'<div class="meta">{e(" | ".join(x for x in (job["company"], job.get("location")) if x))}</div>')
        out.append("<ul>" + "".join(f"<li>{e(b['text'])}</li>" for b in job["bullets"]) + "</ul>")
    if cv.get("projects"):
        out.append(f"<h2>{e(sect[3])}</h2><ul>")
        out += [f"<li>{a(p['name'], p['url'], True)}: {e(p['text'])}</li>" for p in cv["projects"]]
        out.append("</ul>")
    if cv.get("education"):
        out.append(f"<h2>{e(sect[4])}</h2><ul>" + "".join(f"<li>{e(x)}</li>" for x in cv["education"]) + "</ul>")
    if cv.get("volunteering"):
        out.append(f"<h2>{e(sect[5])}</h2>")
        for v in cv["volunteering"]:
            out.append(role(v["role"], dates(v)) + f"<p>{e(v['text'])}</p>")
    if cv.get("languages"):
        out.append(f"<h2>{e(sect[6])}</h2><p>{e(cv['languages'])}</p>")
    return (f'<!doctype html><html lang="en-GB"><head><meta charset="utf-8">'
            f"<title>{e(cv['name'])} CV</title><style>{CSS}</style></head>"
            f"<body>{''.join(out)}</body></html>")


def chromium_path(pw):
    default = Path(pw.chromium.executable_path)
    if default.exists():
        return None
    cache = Path.home() / ".cache" / "ms-playwright"
    found = sorted(cache.glob("chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell"),
                   key=lambda p: int(p.parts[-3].rsplit("-", 1)[1]))
    found += sorted(cache.glob("chromium-*/chrome-linux*/chrome"),
                    key=lambda p: int(p.parts[-3].rsplit("-", 1)[1]))
    if not found:
        die(f"no Chromium found (expected {default}); run: uvx playwright install chromium-headless-shell", 1)
    return str(found[-1])


def build_pdf(cv, path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium_path(pw))
        page = browser.new_page()
        page.set_content(build_html(cv), wait_until="load")
        page.evaluate("document.fonts.ready")
        page.pdf(path=str(path), format="A4", print_background=True, prefer_css_page_size=True,
                 margin={"top": "0.62in", "bottom": "0.62in", "left": "0.7in", "right": "0.7in"})
        browser.close()


# ---------- MD / TXT ----------

def build_md(cv):
    sect = titles(cv)
    L = [f"# {cv['name']}", ""]
    if headline(cv):
        L += [f"**{headline(cv)}**", ""]
    L += [" | ".join(f"[{t}]({u})" if u else t for t, u in contact_items(cv)), ""]
    if cv.get("clearance"):
        L += [f"**{clearance(cv)}**", ""]
    L += [f"## {sect[0]}", "", cv["summary"], "", f"## {sect[1]}", ""]
    L += [f"- **{g['group']}:** {', '.join(g['items'])}" for g in cv["skills"]]
    L += ["", f"## {sect[2]}", ""]
    for job in cv["experience"]:
        L += [f"### {job['role']} | {dates(job)}", "",
              f"*{' | '.join(x for x in (job['company'], job.get('location')) if x)}*", ""]
        L += [f"- {b['text']}" for b in job["bullets"]] + [""]
    if cv.get("projects"):
        L += [f"## {sect[3]}", ""] + [f"- **[{p['name']}]({p['url']})**: {p['text']}" for p in cv["projects"]] + [""]
    if cv.get("education"):
        L += [f"## {sect[4]}", ""] + [f"- {x}" for x in cv["education"]] + [""]
    if cv.get("volunteering"):
        L += [f"## {sect[5]}", ""]
        for v in cv["volunteering"]:
            L += [f"### {v['role']} | {dates(v)}", "", v["text"], ""]
    if cv.get("languages"):
        L += [f"## {sect[6]}", "", cv["languages"], ""]
    return "\n".join(L)


def build_txt(cv):
    def head(s):
        return ["", s.upper(), "-" * len(s)]

    sect = titles(cv)
    L = [cv["name"].upper()]
    if headline(cv):
        L.append(headline(cv))
    L.append(" | ".join(u.removeprefix("mailto:") if u else t for t, u in contact_items(cv)))
    if cv.get("clearance"):
        L.append(clearance(cv))
    L += head(sect[0]) + [cv["summary"]] + head(sect[1])
    L += [f"{g['group']}: {', '.join(g['items'])}" for g in cv["skills"]]
    L += head(sect[2])
    for i, job in enumerate(cv["experience"]):
        L += ([""] if i else []) + [f"{job['role']}, {job['company']}, {job.get('location', '')}".rstrip(", "), dates(job)]
        L += [f"- {b['text']}" for b in job["bullets"]]
    if cv.get("projects"):
        L += head(sect[3]) + [f"- {p['name']} ({p['url']}): {p['text']}" for p in cv["projects"]]
    if cv.get("education"):
        L += head(sect[4]) + [f"- {x}" for x in cv["education"]]
    if cv.get("volunteering"):
        L += head(sect[5])
        for v in cv["volunteering"]:
            L += [v["role"], dates(v), v["text"]]
    if cv.get("languages"):
        L += head(sect[6]) + [cv["languages"]]
    text = "\n".join(L) + "\n"
    return text.replace(" · ", ", ").replace("–", "-")


# ---------- check ----------

def walk(node, path=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from walk(v, f"{path}.{k}" if path else str(k))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from walk(v, f"{path}[{i}]")
    elif isinstance(node, str):
        yield path, node


def page_breaks(raw, pdf, pr):
    """Flag widows and orphans: a paragraph split across pages, or one bullet stranded alone under its heading."""
    def norm(t):
        return re.sub(r"\s+", " ", t).strip()

    def key(t):
        return norm(t)[:24].lower()

    paras, heads = set(), {n.upper() for n in titles(raw)}
    texts = [raw.get("summary", ""), raw.get("languages", "")]
    texts += [f"{g['group']}: {', '.join(g['items'])}" for g in raw.get("skills") or []]
    texts += list(raw.get("education") or [])
    texts += [f"{p['name']}: {p['text']}" for p in raw.get("projects") or []]
    for job in raw.get("experience") or []:
        texts += [b["text"] for b in job.get("bullets") or []]
        heads |= {norm(job["role"]), norm(" | ".join(x for x in (job["company"], job.get("location")) if x))}
    for v in raw.get("volunteering") or []:
        texts.append(v["text"])
        heads.add(norm(v["role"]))
    paras = {key(t) for t in texts if t}
    heads = {h.lower() for h in heads}

    def kind(line):
        if line.lower() in heads or re.match(r"^\d{4}\b", line):
            return "head"
        return "start" if key(line) in paras else "cont"

    n = int(re.search(r"^Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout, re.M).group(1))
    pages = []
    for i in range(1, n + 1):
        txt = subprocess.run(["pdftotext", "-f", str(i), "-l", str(i), str(pdf), "-"], capture_output=True, text=True, check=True).stdout
        pages.append([(norm(l), kind(norm(l))) for l in txt.splitlines() if l.strip()])
    for i in range(1, n):
        prev, cur = pages[i - 1], pages[i]
        if not prev or not cur:
            continue
        where = f"{pdf.name} page {i + 1}"
        if prev[-1][1] == "head":
            pr.err(f"{where}: heading stranded at the foot of page {i}: {prev[-1][0][:50]}")
        if cur[0][1] == "cont":
            pr.err(f"{where}: starts mid-paragraph (widow/orphan line): {cur[0][0][:60]}")
        elif cur[0][1] == "start":
            run = 0
            for text, k in cur:
                if k == "head":
                    break
                run += k == "start"
            if run == 1:
                pr.err(f"{where}: opens with one bullet cut off from its role: {cur[0][0][:60]}")
        if cur[0][1] != "head":
            run = 0
            for text, k in reversed(prev):
                if k == "head":
                    break
                run += k == "start"
            else:
                run = 0
            if run == 1:
                pr.err(f"{pdf.name} page {i}: ends with one bullet cut off from its role")


def lint_content(path, pr):
    """Writing checks (dashes, full stops, tags, spacing) come from the cv-lint image."""
    if not shutil.which("docker"):
        pr.warn("content checks skipped: docker not found (they run in the cv-lint image)")
        return
    path = Path(path).resolve()
    cmd = ["docker", "run", "--rm", "-v", f"{path.parent}:/work:ro", CV_LINT_IMAGE,
           "--json", "--no-config", path.name]
    detail = "could not run"
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        detail = (res.stderr.strip().splitlines() or ["no output"])[-1]
        data = json.loads(res.stdout)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        pr.warn(f"content checks skipped: {CV_LINT_IMAGE} failed ({detail})")
        return
    for f in data["findings"]:
        msg = f"{path.name}:{f['line']}: {f['message']} [{f['check']}]"
        (pr.err if f["severity"] == "error" else pr.warn)(msg)


def pdfcheck(pdf, pr):
    """Run pdfcheck on the PDF: widows, orphans, a stranded heading, a near-empty page."""
    if not shutil.which("docker"):
        pr.warn(f"docker not found, {pdf.name} not checked with pdfcheck")
        return
    cmd = ["docker", "run", "--rm", "-v", f"{pdf.parent.resolve()}:/work:ro", PDFCHECK_IMAGE,
           "--json", "--max-pages", str(MAX_PAGES), pdf.name]
    try:
        run = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except subprocess.TimeoutExpired:
        pr.err(f"{pdf.name}: pdfcheck timed out")
        return
    try:
        res = json.loads(run.stdout)["files"][0]
    except (ValueError, KeyError, IndexError):
        lines = run.stderr.strip().splitlines()
        why = next((x for x in lines if "rror" in x), lines[-1] if lines else f"exit {run.returncode}")
        pr.err(f"{pdf.name}: pdfcheck could not run ({why[:160]})")
        return
    if res.get("error"):
        pr.err(f"{pdf.name}: pdfcheck could not read the PDF ({res['error']})")
    for f in res.get("findings", []):
        pr.err(f"{pdf.name}: pdfcheck [{f['check']}] {f['message']}" + (f": {f['text']}" if f.get("text") else ""))


def check(raw, pdf, pr):
    for k in ("name", "title", "contact", "summary", "skills", "experience", "education"):
        if not raw.get(k):
            pr.err(f"missing required key: {k}")
    if not (raw.get("contact") or {}).get("email"):
        pr.err("missing required key: contact.email")
    st = raw.get("section_titles")
    if st is not None:
        if not isinstance(st, dict):
            pr.err("section_titles must be a mapping of section key to heading")
        else:
            for k, v in st.items():
                if k not in SECTION_KEYS:
                    pr.err(f"section_titles has unknown key '{k}'. Valid: {', '.join(SECTION_KEYS)}")
                elif not isinstance(v, str) or not v.strip():
                    pr.err(f"section_titles.{k} must be a non-empty string")
    for i, g in enumerate(raw.get("skills") or []):
        if not g.get("group") or not g.get("items"):
            pr.err(f"skills[{i}] needs group and items")
    for i, job in enumerate(raw.get("experience") or []):
        for k in ("company", "role", "start", "end", "bullets"):
            if not job.get(k):
                pr.err(f"experience[{i}] missing {k}")
        for j, b in enumerate(job.get("bullets") or []):
            where = f"experience[{i}] ({job.get('company')}) bullet {j + 1}"
            if not isinstance(b, dict) or not b.get("text"):
                pr.err(f"{where}: needs a text key")
                continue
    for i, p in enumerate(raw.get("projects") or []):
        for k in ("name", "url", "text"):
            if not p.get(k):
                pr.err(f"projects[{i}] missing {k}")
    if pdf is None:
        pr.warn("PDF skipped, page count not checked")
    elif not pdf.exists():
        pr.warn(f"{pdf.name} not found, page count not checked")
    else:
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
        pages = int(re.search(r"^Pages:\s+(\d+)", info, re.M).group(1))
        if pages > MAX_PAGES:
            pr.err(f"{pdf.name}: {pages} pages, over the {MAX_PAGES}-page limit")
        else:
            print(f"{pdf.name}: {pages} page(s)")
            page_breaks(raw, pdf, pr)
            pdfcheck(pdf, pr)


def report(pr):
    for w in pr.warnings:
        print(f"warning: {w}")
    for e in pr.errors:
        print(f"error: {e}", file=sys.stderr)
    print(f"check: {len(pr.errors)} error(s), {len(pr.warnings)} warning(s)")
    return 1 if pr.errors else 0


def build_variant(raw, variant, args):
    """Build and check one variant; return the exit code."""
    cv = apply_variant(raw, variant)
    stem = "_".join(cv["name"].split()) + "_CV" + ("" if variant == "default" else f"_{variant}")
    pdf = None if args.no_pdf else OUT / f"{stem}.pdf"
    pr = Problems()

    if not args.check:
        OUT.mkdir(exist_ok=True)
        build_docx(cv, OUT / f"{stem}.docx")
        (OUT / f"{stem}.md").write_text(build_md(cv), encoding="utf-8")
        (OUT / f"{stem}.txt").write_text(build_txt(cv), encoding="utf-8")
        built = ["docx", "md", "txt"]
        if pdf:
            build_pdf(cv, pdf)
            built.append("pdf")
        print(f"built {stem}.{{{','.join(built)}}} in {OUT}")
    check(raw, pdf, pr)
    return report(pr)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--file", default=str(SRC), metavar="PATH",
                    help="data file to build (default: cv.yaml); output goes to out/, named after the person")
    which = ap.add_mutually_exclusive_group()
    which.add_argument("--variant", default="default")
    which.add_argument("--all", action="store_true", help="build and check every variant")
    ap.add_argument("--no-pdf", action="store_true", help="skip the PDF")
    ap.add_argument("--check", action="store_true", help="only run checks against existing output")
    ap.add_argument("--no-lint", action="store_true", help="skip the cv-lint content checks (they need docker)")
    args = ap.parse_args()

    raw = load(Path(args.file).expanduser())
    pre = Problems()
    check(raw, None, pre)
    if not args.no_lint:
        lint = Problems()
        lint_content(Path(args.file).expanduser(), lint)
        for w in lint.warnings:
            print(f"warning: {w}")
        for e in lint.errors:
            print(f"error: {e}", file=sys.stderr)
        pre.errors += lint.errors
    if pre.errors:
        sys.exit(report(pre))
    if not args.all:
        sys.exit(build_variant(raw, args.variant, args))
    names = list(raw.get("variants") or {"default": {}})
    failed = []
    for name in names:
        print(f"== {args.file} variant {name}")
        if build_variant(raw, name, args):
            failed.append(name)
    if failed:
        print(f"error: {len(failed)} of {len(names)} variant(s) failed: {', '.join(failed)}", file=sys.stderr)
        sys.exit(1)
    print(f"all {len(names)} variant(s) passed")


if __name__ == "__main__":
    main()
