"""Read the PDF that LinkedIn's "Save to PDF" makes of a profile, into the cv.yaml shape.

The file has no structure to go by, only where each line sits and how big it is: a narrow column on
the left (contact, languages, certifications) and the name, summary, jobs and education on the right.
What cannot be placed is left out. It reads the English layout only.
"""

import io
import logging
import re

from pypdf import PdfReader, mult

PAGE_LIMIT = 40
PIECE_LIMIT, TEXT_LIMIT = 3000, 100_000  # far more than a profile holds; a hostile file would stall the page
MAIN_X = 200  # points from the left edge; the left column ends before this
# Font sizes, in points.
NAME, HEADING, SIDE_HEADING, LARGE, ROLE, BODY = 26, 15.75, 13, 12, 11.5, 10.5

MONTH = r"(?:(?:January|February|March|April|May|June|July|August|September|October|November|December) )?"
DATES = re.compile(rf"^({MONTH}\d{{4}}) ?[-–] ?({MONTH}\d{{4}}|Present)(?: ?\([^()]*\))?$")
BULLET = re.compile(r"^(?:[•·▪◦‣●]\s*|[-*–—]\s+)")
EMAIL = re.compile(r"^[^@\s,;:()/]+@[^@\s,;:()/]+\.[A-Za-z]{2,}$")
PHONE = re.compile(r"^(\+?[\d ().-]{6,}?) ?(\((?:Mobile|Home|Work)\))?$")
LABELLED = re.compile(r"^(.*?) ?\(([^()]+)\)$")
# A degree line ends with its years: "BSc, Physics · (2010 - 2013)".
YEARS = re.compile(r"(?: ?·)? ?\(([^()]{0,40}\d{4}[^()]{0,40})\)$")


class NotAProfile(Exception):
    pass


class Line:
    def __init__(self, page, x, y, size, grey, text):
        self.page, self.x, self.y, self.size, self.grey, self.text = page, x, y, size, grey, text

    def is_(self, size):
        return abs(self.size - size) < 0.3

    def follows(self, other, gap):
        """Whether this line is close enough under `other` to be the rest of it."""
        return other is not None and self.page == other.page and 0 < other.y - self.y <= gap


def _page_lines(page, number, room):
    """`room` is how many pieces of text and characters the file may still hold; it is counted down."""
    lines, shade, saved = [], [0.0], []

    def colour(operator, operands, cm, tm):
        if operator == b"q":
            saved.append(shade[0])
        elif operator == b"Q" and saved:
            shade[0] = saved.pop()
        elif operator in (b"g", b"rg", b"sc", b"scn"):
            values = [float(v) for v in operands if isinstance(v, (int, float))]
            if values:
                shade[0] = sum(values) / len(values)

    def text(chunk, cm, tm, font, size):
        if not chunk.strip():
            return
        room[0] -= 1
        room[1] -= len(chunk)
        if min(room) < 0:  # stop here: reading the rest of such a page takes seconds
            raise NotAProfile
        matrix = mult(tm, cm)
        x, y = matrix[4], matrix[5]
        size = size * (matrix[2] ** 2 + matrix[3] ** 2) ** 0.5
        last = lines[-1] if lines else None
        if last and abs(last.y - y) < 1 and (last.x < MAIN_X) == (x < MAIN_X):
            last.text += chunk  # one line drawn in pieces, such as dates and how long
        else:
            lines.append(Line(number, x, y, size, 0.5 < shade[0] < 0.85, chunk))

    page.extract_text(visitor_operand_before=colour, visitor_text=text)
    for line in lines:
        line.text = " ".join(line.text.split())
    return [x for x in lines if x.text and x.size >= 10]  # smaller is the page number


def _join(first, rest):
    """Two pieces of one wrapped line. A word broken at its hyphen is put back together."""
    if not first:
        return rest
    return first + rest if re.search(r"\w-$", first[-2:]) else f"{first} {rest}"


def _wrapped(lines, gap):
    """Lines that sit close under each other as one."""
    out, last = [], None
    for line in lines:
        if line.follows(last, gap):
            out[-1] = _join(out[-1], line.text)
        else:
            out.append(line.text)
        last = line
    return out


def _sections(lines, size):
    """The lines under each heading of one column, and those above the first."""
    found, current = {"": []}, ""
    for line in lines:
        if line.is_(size):
            current = line.text
            found.setdefault(current, [])
        else:
            found[current].append(line)
    return found


def _contact(lines):
    contact, links = {}, []
    part = ""  # the start of an address that was too long for one line
    after_email = False
    for line in lines:
        text = line.text
        ending, after_email = after_email and text.startswith("."), False
        if ending and EMAIL.match(contact["email"] + text):
            contact["email"] += text
            continue
        if text.startswith(("www.", "http")):
            part = ""  # an address of its own, not the rest of the one before
        phone = PHONE.match(text)
        if phone and (phone[2] or not part):
            contact.setdefault("phone", phone[1].strip())
            part = ""
            continue
        if ("@" in text or "@" in part) and "/" not in text:
            whole = text if "/" in part or part.startswith("www.") else part + text
            if EMAIL.match(whole):
                after_email = "email" not in contact
                contact.setdefault("email", whole)
                part = ""
            else:
                part = "" if " " in whole else whole  # the rest of it may be on the next line
            continue
        # A web address ends with what it is in brackets.
        labelled = LABELLED.match(text)
        if labelled:
            url = part + labelled[1]
            if " " not in url and re.search(r"[^./]\.[^./]", url) and "@" not in url.split("/")[0]:
                links.append({"label": labelled[2], "url": url})
            part = ""
        else:
            # An address has no spaces, and a part of one has more than letters: a town alone is left out.
            part = part + text if " " not in text and re.search(r"[@/._-]", text) else ""
    if links:
        contact["links"] = links
    return contact


def _jobs(lines):
    jobs, company, job, last = [], "", None, None
    for line in lines:
        if line.is_(LARGE):
            wraps = last is not None and last.is_(LARGE)  # a role always comes between two companies
            company = _join(company, line.text) if wraps else line.text
            job = None
        elif line.is_(ROLE):
            # A role without dates can sit under another, so on one page they must also be close.
            if job and last.is_(ROLE) and (line.page != last.page or line.follows(last, 21)):
                job["role"] = _join(job["role"], line.text)
            else:
                job = {"role": line.text, "company": company, "bullets": []}
                jobs.append(job)
        elif job and line.is_(BODY):
            dates = DATES.match(line.text)
            if dates and "start" not in job and not job["bullets"]:
                job["start"], job["end"] = dates[1], dates[2]
            elif line.grey and not job["bullets"]:
                job["location"] = _join(job.get("location", ""), line.text)
            else:
                _bullet(job["bullets"], line, last)
        # Anything else, such as how long was spent at a company in all, is left out.
        last = line
    return jobs


def _bullet(bullets, line, last):
    """A new point for a new paragraph or a bullet mark; otherwise the line carries on the one before."""
    mark = BULLET.match(line.text)
    text = line.text[mark.end():] if mark else line.text
    if not bullets or mark:
        new = True
    elif line.page == last.page:
        new = not line.follows(last, 25)
    else:  # the gap cannot be seen over a page break
        new = bullets[-1]["text"].endswith((".", "!", "?"))
    if new:
        bullets.append({"text": text})
    else:
        bullets[-1]["text"] = _join(bullets[-1]["text"], text)


def _education(lines):
    entries, last = [], None
    for line in lines:
        if line.is_(LARGE):
            if last is not None and last.is_(LARGE) and line.follows(last, 22):
                entries[-1][0] = _join(entries[-1][0], line.text)
            else:
                entries.append([line.text, ""])
        elif entries and line.is_(BODY):
            entries[-1][1] = _join(entries[-1][1], line.text)
        last = line

    out = []
    for school, detail in entries:
        years = YEARS.search(detail)
        if years:
            detail = detail[:years.start()].rstrip(" ·,")
        out.append((f"{detail}, {school}" if detail else school) + (f" ({years[1]})" if years else ""))
    return out


def parse(lines):
    """The lines of a profile, in the order drawn, as the cv.yaml shape."""
    side = _sections([x for x in lines if x.x < MAIN_X], SIDE_HEADING)
    main = _sections([x for x in lines if x.x >= MAIN_X], HEADING)
    name = " ".join(x.text for x in main[""] if x.is_(NAME))
    if not name or "Contact" not in side or not {"Summary", "Experience", "Education"} & set(main):
        raise NotAProfile

    header = [x for x in main[""] if x.is_(LARGE)]
    contact = _contact(side["Contact"])
    location = " ".join(x.text for x in header if x.grey)
    if location:
        contact["location"] = location
    summary = ""
    for line in main.get("Summary", []):
        summary = _join(summary, line.text)

    skills = _wrapped(side.get("Top Skills", []), 15)
    return {
        "name": name,
        "title": " ".join(x.text for x in header if not x.grey),
        "contact": contact,
        "summary": summary,
        **({"skills": [{"group": "Top skills", "items": skills}]} if skills else {}),
        "experience": _jobs(main.get("Experience", [])),
        "education": _education(main.get("Education", [])) + _wrapped(side.get("Certifications", []), 15),
        "languages": ", ".join(_wrapped(side.get("Languages", []), 15)),
    }


def read(data):
    """`data` is the PDF's bytes. Raises NotAProfile for any other PDF, and pypdf's errors for a damaged one."""
    logging.getLogger("pypdf").setLevel(logging.CRITICAL)  # its warnings would show as faults in the page
    reader = PdfReader(io.BytesIO(data))
    if len(reader.pages) > PAGE_LIMIT:
        raise NotAProfile
    lines, room = [], [PIECE_LIMIT, TEXT_LIMIT]
    for number, page in enumerate(reader.pages):
        lines += _page_lines(page, number, room)
    return parse(lines)
