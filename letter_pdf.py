#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["playwright==1.65.3"]
# ///
"""Render a cover letter (Markdown) to a one-page A4 PDF, signed by default."""

import argparse
import base64
import html
import re
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIGNATURE = HERE / "cover-letter" / "signature.png"
OUT_NAME = "Cover-letter.pdf"
MAX_PAGES = 1
MARGIN = "22mm"
ACCENT = "1F3864"
GREY = "555555"
EM_DASH = "\u2014"
# The signature is cropped tight, so its height follows the width and the PNG's shape.
SIG_WIDTH_MM = 38
SIG_FALLBACK_RATIO = 0.5  # height/width when there is no PNG to measure (unsigned)
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
SIGN_OFF = re.compile(r"^(yours (sincerely|faithfully)|(kind |best |warm )?regards|many thanks),$", re.I)


def die(msg, code=1):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"warning: {msg}")


def png_size(path):
    """(width, height) from the PNG IHDR chunk."""
    head = path.read_bytes()[:24]
    if len(head) < 24 or head[:8] != PNG_MAGIC or head[12:16] != b"IHDR":
        die(f"not a PNG file: {path}")
    w, h = struct.unpack(">II", head[16:24])
    if not w or not h:
        die(f"PNG has zero size: {path}")
    return w, h


def sig_height_mm(path):
    if path.is_file():
        w, h = png_size(path)
        return round(SIG_WIDTH_MM * h / w, 1)
    return round(SIG_WIDTH_MM * SIG_FALLBACK_RATIO, 1)


def bare(url):
    return re.sub(r"^(https?://|mailto:)?(www\.)?", "", url).rstrip("/")


# ---------- parse ----------

def clean(text):
    """Drop the proof bank tail (from the first ---) and > guidance lines."""
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if l.strip() == "---":
            lines = lines[:i]
            break
    return [l.rstrip() for l in lines if not l.lstrip().startswith(">")]


def blocks(lines):
    out, cur = [], []
    for l in lines:
        if l.strip():
            cur.append(l.strip())
        elif cur:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    return out


def split_sign_off(lines):
    """(body lines, sign-off line, name, lines after the name)."""
    hits = [i for i, l in enumerate(lines) if SIGN_OFF.match(l.strip())]
    if not hits:
        die("no sign-off line found (expected 'Yours sincerely,' on its own line)")
    i = hits[-1]
    j = i + 1
    while j < len(lines) and not lines[j].strip():
        j += 1
    if j == len(lines):
        die(f"no name after '{lines[i].strip()}'")
    return lines[:i], lines[i].strip(), lines[j].strip(), lines[j + 1:]


# ---------- inline Markdown ----------

LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
AUTOLINK = re.compile(r"&lt;((?:https?://|mailto:)[^\s&]+)&gt;")
BOLD = re.compile(r"\*\*(?=\S)(.+?)(?<=\S)\*\*|__(?=\S)(.+?)(?<=\S)__")
ITALIC = re.compile(r"(?<![*\w])\*(?=\S)(.+?)(?<=\S)\*(?![*\w])|(?<!\w)_(?=\S)(.+?)(?<=\S)_(?!\w)")


def inline(text):
    """Escape first, then turn a small Markdown subset into HTML."""
    s = html.escape(text, quote=False)

    def link(m):
        label, url = m.group(1), html.unescape(m.group(2))
        shown = label if bare(url) == bare(html.unescape(label)) else f"{label} ({html.escape(bare(url), quote=False)})"
        return f'<a href="{html.escape(url)}">{shown}</a>'

    s = LINK.sub(link, s)
    s = AUTOLINK.sub(lambda m: f'<a href="{html.escape(html.unescape(m.group(1)))}">{html.escape(bare(html.unescape(m.group(1))), quote=False)}</a>', s)
    s = BOLD.sub(lambda m: f"<strong>{m.group(1) or m.group(2)}</strong>", s)
    s = ITALIC.sub(lambda m: f"<em>{m.group(1) or m.group(2)}</em>", s)
    return s


def block_html(lines, cls=None):
    attr = f' class="{cls}"' if cls else ""
    if all(re.match(r"^[-*] ", l) for l in lines):
        return f"<ul{attr}>" + "".join(f"<li>{inline(l[2:])}</li>" for l in lines) + "</ul>"
    lines = [re.sub(r"^#{1,6}\s+", "", l) for l in lines]
    return f"<p{attr}>" + "<br>".join(inline(l) for l in lines) + "</p>"


# ---------- HTML / PDF ----------

CSS = """
@page { size: A4; margin: MARGIN; }
* { box-sizing: border-box; }
body { margin: 0; font-family: Calibri, Carlito, Arial, "Liberation Sans", sans-serif;
  font-size: 10.5pt; line-height: 1.35; color: #000; }
a { color: #1F4E79; text-decoration: none; }
p, ul { margin: 0 0 8pt; }
ul { padding-left: 0.25in; }
.name { font-size: 18pt; font-weight: bold; color: #ACCENT; line-height: 1.15; margin: 0 0 2pt; }
.contact { font-size: 9.5pt; color: #GREY; margin: 0 0 14pt; padding-bottom: 4pt;
  border-bottom: 0.75pt solid #ACCENT; }
.contact a { color: #GREY; }
.signoff { break-inside: avoid; margin: 0; }
.signoff p { margin: 0; }
.sig { display: block; width: SIGWmm; height: SIGHmm; margin: 1mm 0 1mm; }
""".replace("ACCENT", ACCENT).replace("GREY", GREY).replace("MARGIN", MARGIN) \
   .replace("SIGW", str(SIG_WIDTH_MM))


def build_html(lines, signed):
    body, sign_off, name, tail = split_sign_off(lines)
    bl = blocks(body)
    out = []
    if bl and len(bl[0]) >= 2:
        head, *rest = bl[0]
        out.append(f'<div class="name">{inline(head)}</div>')
        out.append(f'<p class="contact">{"<br>".join(inline(l) for l in rest)}</p>')
        bl = bl[1:]
    out += [block_html(b) for b in bl]
    if signed:
        data = base64.b64encode(SIGNATURE.read_bytes()).decode()
        sig = f'<img class="sig" src="data:image/png;base64,{data}" alt="Signature of {html.escape(name)}">'
    else:
        sig = '<div class="sig"></div>'
    out.append(f'<div class="signoff"><p>{inline(sign_off)}</p>{sig}<p>{inline(name)}</p></div>')
    out += [block_html(b) for b in blocks(tail)]
    title = html.escape(f"{name} cover letter")
    return (f'<!doctype html><html lang="en-GB"><head><meta charset="utf-8">'
            f"<title>{title}</title><style>{CSS.replace('SIGH', str(sig_height_mm(SIGNATURE)))}</style></head>"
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


def build_pdf(doc, path):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=chromium_path(pw))
        page = browser.new_page()
        page.set_content(doc, wait_until="load")
        page.evaluate("document.fonts.ready")
        page.pdf(path=str(path), format="A4", print_background=True, prefer_css_page_size=True,
                 margin={k: MARGIN for k in ("top", "right", "bottom", "left")})
        browser.close()


def page_count(pdf):
    try:
        info = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        die("pdfinfo not found; install poppler-utils to check the page count")
    return int(re.search(r"^Pages:\s+(\d+)", info, re.M).group(1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("letter", help="cover-letter.md to render")
    ap.add_argument("-o", "--output", help=f"output PDF (default: {OUT_NAME} next to the letter)")
    ap.add_argument("--unsigned", action="store_true", help="leave the signature space blank")
    ap.add_argument("--force", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()

    src = Path(args.letter).expanduser().resolve()
    if not src.is_file():
        die(f"letter not found: {src}", 2)
    out = Path(args.output).expanduser().resolve() if args.output else src.parent / OUT_NAME
    if out.suffix.lower() != ".pdf":
        die(f"output must end in .pdf: {out}", 2)
    lines = clean(src.read_text(encoding="utf-8"))
    text = "\n".join(lines)
    if "{{" in text:
        left = sorted(set(re.findall(r"\{\{(.+?)\}\}", text))) or ["(unclosed {{)"]
        listed = "\n".join(f"  - {{{{{p}}}}}" for p in left)
        if not args.force:
            die(f"{src.name} still has placeholders:\n{listed}\nFill them in before rendering.")
        warn(f"rendering with {len(left)} placeholder(s) left (--force)")
    for n, l in enumerate(lines, 1):
        if EM_DASH in l:
            warn(f"em dash on line {n}: {l.strip()[:60]}")
    signed = not args.unsigned
    if signed and not SIGNATURE.is_file():
        die(f"signature not found: {SIGNATURE} (use --unsigned to leave the space blank)")

    doc = build_html(lines, signed)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(f".{out.stem}.tmp.pdf")
    try:
        build_pdf(doc, tmp)
        pages = page_count(tmp)
        if pages > MAX_PAGES:
            die(f"{out.name}: {pages} pages, over the {MAX_PAGES}-page limit. Shorten the letter.")
        tmp.replace(out)
    finally:
        tmp.unlink(missing_ok=True)
    print(f"{out.name}: {pages} page(s), {'signed' if signed else 'unsigned'} -> {out}")


if __name__ == "__main__":
    main()
