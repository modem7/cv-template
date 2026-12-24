"""A made-up PDF laid out like LinkedIn's "Save to PDF" export. Standard library only; all data is fictional."""

BLACK, GREY, WHITE, PALE = "0.1 g", "0.69 g", "1 g", "0.88 0.91 0.93 rg"
SIDE, MAIN = 22, 224


def _side(y, text, size=10.5, colour=WHITE, x=SIDE):
    return (x, y, size, colour, text)


def _main(y, text, size=10.5, colour=BLACK, x=MAIN):
    return (x, y, size, colour, text)


def _footer(number):
    return [(384, 14, 9, "0 g", f"Page {number} of 2")]


PROFILE = [
    [
        _side(738, "Contact", 13, PALE),
        _side(718, "01632 960123"), _side(718, " (Mobile)", x=86),
        _side(706, "zoe@example.com"),
        _side(681, "www.linkedin.com/in/zoe-", 11), _side(668, "example", 11), _side(668, " (LinkedIn)", 11, x=70),
        _side(653, "example.com/zoe (Portfolio)", 11),
        _side(605, "Top Skills", 13, PALE),
        _side(586, "Bookkeeping"), _side(568, "Filing"),
        _side(516, "Languages", 13, PALE),
        _side(497, "English (Native or Bilingual)"), _side(479, "French (Elementary)"),
        _side(409, "Certifications", 13, PALE),
        _side(390, "First Aid at Work"),
        _side(372, "Certified Keeper of the Office"), _side(359, "Diary and Post"),
        _main(726, "Zoe Example", 26),
        _main(705, "Office Administrator | Orders and", 12),
        _main(690, "invoices", 12),
        _main(661, "Exampleton, England, United Kingdom", 12, GREY),
        _main(623, "Summary", 15.75),
        _main(598, "I keep a small office running and the", 12),
        _main(580, "books in order.", 12),
        _main(544, "I like tidy records.", 12),
        _main(502, "Experience", 15.75),
        _main(472, "Example Bakery", 12),
        _main(456, "4 years 2 months"),
        _main(435, "Office Administrator", 11.5),
        _main(420, "March 2022 - Present "), _main(420, "(2 years 9 months)", x=341),
        _main(405, "Exampleton", colour=GREY),
        _main(384, "- Ran the office diary for a team of"),
        _main(366, "twelve."),
        _main(348, "- Cut late invoices by half."),
        _main(305, "Clerk", 11.5),
        _main(290, "October 2020 - March 2022 (1 year 6 months)"),
        _main(269, "Filed the post and answered the"),
        _main(251, "telephone."),
        _main(215, "Booked couriers."),
        _main(175, "Sample Ltd", 12),
        _main(159, "Junior Clerk", 11.5),
        _main(144, "2018 - 2020 (2 years)"),
        _main(105, "• Kept a record of every order, from the first"),
        _footer(1)[0],
    ],
    [
        _main(737, "enquiry to the final invoice."),
        _main(700, "Education", 15.75),
        _main(675, "Example College", 12),
        _main(657, "Level 3, Business Administration · (2016 - 2018)"),
        _main(624, "Example School", 12),
        _main(606, "GCSEs"),
        _main(573, "Evening Institute", 12),
        *_footer(2),
    ],
]

# What the form should hold afterwards, in the cv.yaml shape.
EXPECTED = {
    "name": "Zoe Example",
    "title": "Office Administrator | Orders and invoices",
    "contact": {
        "email": "zoe@example.com",
        "phone": "01632 960123",
        "location": "Exampleton, England, United Kingdom",
        "links": [{"label": "LinkedIn", "url": "https://www.linkedin.com/in/zoe-example"},
                  {"label": "Portfolio", "url": "https://example.com/zoe"}],
    },
    "summary": "I keep a small office running and the books in order. I like tidy records.",
    "skills": [{"group": "Top skills", "items": ["Bookkeeping", "Filing"]}],
    "experience": [
        {"role": "Office Administrator", "company": "Example Bakery", "location": "Exampleton",
         "start": "March 2022", "end": "Present",
         "bullets": [{"text": "Ran the office diary for a team of twelve."}, {"text": "Cut late invoices by half."}]},
        {"role": "Clerk", "company": "Example Bakery", "start": "October 2020", "end": "March 2022",
         "bullets": [{"text": "Filed the post and answered the telephone."}, {"text": "Booked couriers."}]},
        {"role": "Junior Clerk", "company": "Sample Ltd", "start": "2018", "end": "2020",
         "bullets": [{"text": "Kept a record of every order, from the first enquiry to the final invoice."}]},
    ],
    "education": ["Level 3, Business Administration, Example College (2016 - 2018)", "GCSEs, Example School",
                  "Evening Institute", "First Aid at Work", "Certified Keeper of the Office Diary and Post"],
    "languages": "English (Native or Bilingual), French (Elementary)",
}


def _string(text):
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)") + ")"


def make(pages=PROFILE):
    """The bytes of a PDF with one page per list of (x, y, size, colour, text)."""
    font = "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "", font]
    kids = []
    for lines in pages:
        stream = "\n".join(f"{colour} BT /F1 {size} Tf 1 0 0 1 {x} {y} Tm {_string(text)} Tj ET"
                           for x, y, size, colour, text in lines).encode("cp1252")
        kids.append(len(objects) + 1)
        objects.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                       f"/Resources << /Font << /F1 3 0 R >> >> /Contents {len(objects) + 2} 0 R >>")
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    objects[1] = f"<< /Type /Pages /Count {len(kids)} /Kids [{' '.join(f'{k} 0 R' for k in kids)}] >>"

    out, offsets = bytearray(b"%PDF-1.4\n"), []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body if isinstance(body, bytes) else body.encode("ascii"))
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, start)
    return bytes(out)
