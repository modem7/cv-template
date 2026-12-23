"""What the web form calls in Pyodide: check the form, then run build.py unchanged.

`data_json` is the form's content as JSON, in the cv.yaml shape.
"""

import base64
import json
import re
import tempfile
from pathlib import Path

import build

# Characters XML (and so DOCX) cannot hold; they arrive with text pasted from other documents.
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
ILLEGAL_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
HOST_AND_PORT = re.compile(r"^(localhost|[^/?#:]+\.[^/?#:]+):\d+([/?#]|$)", re.I)
# A - or * before a digit is part of the text ("-40% build time"), not a bullet mark.
BULLET_MARK = re.compile(r"^(?:•|[-*](?!\d))\s*")
DOCX_PROPERTY_LIMIT = 255  # python-docx refuses a longer document title, author or subject


def _trim(node):
    if isinstance(node, dict):
        return {k: _trim(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_trim(v) for v in node]
    if node is None:
        return ""
    if isinstance(node, bool):
        return "true" if node else "false"
    return CONTROL.sub(" ", str(node)).strip()


def _dict(node):
    return node if isinstance(node, dict) else {}


def _list(node):
    """A single value where a list belongs becomes a list of one."""
    if isinstance(node, list):
        return node
    return [] if node in (None, "", {}) else [node]


def _text(node):
    """Any value as text: a YAML file can give a dict, list or true/false where text belongs."""
    if isinstance(node, dict):
        return "; ".join(f"{k}: {_text(v)}" if _text(v) else _text(k) for k, v in node.items())
    if isinstance(node, list):
        return ", ".join(filter(None, map(_text, node)))
    return _trim(node)


def _entry(node, field):
    """A bare value where an entry belongs is kept as its first field, so validate reports the rest."""
    if isinstance(node, dict):
        return dict(node)
    return {field: _text(node)} if _text(node) else {}


def _texts(entry, *fields):
    for field in fields:
        if field in entry:
            entry[field] = _text(entry[field])
    return entry


def _lines(node):
    return [x for x in map(_text, _list(node)) if x]


def _line(node):
    return BULLET_MARK.sub("", _text(node)).strip()


def _url(node):
    url = _text(node)
    if not url or (SCHEME.match(url) and not HOST_AND_PORT.match(url)):
        return url
    return "https://" + url.lstrip("/")


def _prune(entry):
    return {k: v for k, v in entry.items() if v not in ("", [], {})}


def _bullet(node):
    # "- Cut costs: by 40%" reads as a dict in YAML: without text or tags, the whole of it is the line.
    bullet = dict(node) if isinstance(node, dict) and {"text", "tags"} & set(node) else {"text": node}
    bullet["text"] = _line(bullet.get("text"))
    if "tags" in bullet:
        bullet["tags"] = _lines(bullet["tags"])
    return _prune(bullet)


def _with_url(node, first_field):
    entry = _texts(_entry(node, first_field), "label", "name", "text")
    entry["url"] = _url(entry.get("url"))
    return _prune(entry)


def _group(node):
    group = _texts(_entry(node, "group"), "group")
    group["items"] = _lines(group.get("items"))
    return _prune(group)


def _job(node):
    job = _texts(_entry(node, "role"), "role", "company", "location", "start", "end")
    job["bullets"] = [b for b in map(_bullet, _list(job.get("bullets"))) if "text" in b]
    return _prune(job)


def _shape(data):
    """Clean every value but keep each entry in place (a blank one becomes {}), so error paths match the form."""
    cv = _texts(_trim(_dict(data)), "name", "title", "tagline", "summary", "clearance", "languages")

    contact = _texts(_entry(cv.get("contact"), "location"), "email", "phone", "location")
    contact["links"] = [_with_url(x, "url") for x in _list(contact.get("links"))]
    cv["contact"] = contact

    cv["skills"] = [_group(x) for x in _list(cv.get("skills"))]
    cv["experience"] = [_job(x) for x in _list(cv.get("experience"))]
    cv["education"] = [x for x in map(_line, _list(cv.get("education"))) if x]
    cv["projects"] = [_with_url(x, "name") for x in _list(cv.get("projects"))]
    cv["volunteering"] = [_prune(_texts(_entry(x, "role"), "role", "start", "end", "text"))
                          for x in _list(cv.get("volunteering"))]

    titles = cv.get("section_titles")
    if isinstance(titles, dict):
        cv["section_titles"] = {k: _text(v) for k, v in titles.items()}

    default = _dict(cv.get("variants")).get("default")
    if isinstance(default, dict):
        _texts(default, "title", "tagline", "summary")
        for key in ("skill_order", "emphasise_tags"):
            if key in default:
                default[key] = _lines(default[key])
    return cv


def normalise(data):
    """The data as build.py should see it: tidied, with blank entries and empty sections left out."""
    cv = _shape(data)
    cv["contact"]["links"] = [x for x in cv["contact"]["links"] if x]
    cv["contact"] = _prune(cv["contact"])
    for key in ("skills", "experience", "projects", "volunteering"):
        cv[key] = [x for x in cv[key] if x]
    cv["section_titles"] = _prune(_dict(cv.get("section_titles")))
    # variants is left as it is: pruning would remove an empty "default", which build.py needs.
    return _prune(cv)


def _errors(data):
    cv = _shape(data)
    found = []

    def need(entry, path, fields):
        for field, message in fields:
            if not entry.get(field):
                found.append({"path": f"{path}{field}", "message": message})

    def entries(items, path, fields):
        for i, entry in enumerate(items):
            if entry:
                need(entry, f"{path}.{i}.", fields)

    need(cv, "", [("name", "Enter your name."),
                  ("title", "Enter your job title.")])
    # These two become the Word file's title and subject, built the way build.py builds them.
    if len(f"{cv.get('name', '')} CV") > DOCX_PROPERTY_LIMIT:
        found.append({"path": "name", "message": "Shorten your name: it can be 252 characters at most."})
    if len(build.headline(cv)) > DOCX_PROPERTY_LIMIT:
        found.append({"path": "title", "message": "Shorten your job title or tagline: "
                                                  "together they can be about 250 characters."})
    need(cv["contact"], "contact.", [("email", "Enter your email address.")])
    links = cv["contact"]["links"]
    entries(links, "contact.links", [("label", "Give this link a name."),
                                     ("url", "Enter the web address for this link.")])
    need(cv, "", [("summary", "Write a short summary about yourself.")])

    if not any(cv["skills"]):
        found.append({"path": "skills", "message": "Add at least one group of skills."})
    entries(cv["skills"], "skills", [("group", "Give this group of skills a name."),
                                     ("items", "Add at least one skill to this group.")])
    if not any(cv["experience"]):
        found.append({"path": "experience", "message": "Add at least one job."})
    entries(cv["experience"], "experience", [
        ("role", "Enter your role in this job."),
        ("company", "Enter the company or organisation."),
        ("start", "Enter when you started."),
        ("end", "Enter when you left, or Present."),
        ("bullets", "Add at least one line about what you did.")])
    if not cv["education"]:
        found.append({"path": "education", "message": "Add at least one line of education or a qualification."})
    entries(cv["projects"], "projects", [("name", "Enter the name of this project."),
                                         ("url", "Enter the web address for this project."),
                                         ("text", "Describe this project.")])
    entries(cv["volunteering"], "volunteering", [("role", "Enter your role."),
                                                 ("start", "Enter when you started."),
                                                 ("end", "Enter when you finished, or Present."),
                                                 ("text", "Describe what you did.")])

    if cv.get("section_titles") and not isinstance(cv["section_titles"], dict):
        found.append({"path": "section_titles", "message": "The section headings in this file cannot be read."})

    for path, items in (("contact.links", links), ("projects", cv["projects"])):
        for i, entry in enumerate(items):
            url = entry.get("url")
            if url and (not url.lower().startswith(("http://", "https://", "mailto:")) or any(c.isspace() for c in url)):
                found.append({"path": f"{path}.{i}.url",
                              "message": "Enter a web address or an email link, with no spaces."})
    return found


def validate(data_json):
    return json.dumps(_errors(json.loads(data_json)))


def make(data_json, fmt):
    data = json.loads(data_json)
    if _errors(data):
        raise ValueError("The form is not complete yet.")
    text = {"md": build.build_md, "txt": build.build_txt, "html": build.build_html}
    if fmt != "docx" and fmt not in text:
        raise ValueError(f"Unknown format: {fmt}")
    try:
        cv = build.apply_variant(normalise(data), "default")
    except (SystemExit, TypeError) as err:  # build.py exits on a bad variant; the page needs an error
        raise ValueError("The default variant in this file cannot be used.") from err
    if fmt == "docx":
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "cv.docx"
            build.build_docx(cv, path)
            out = path.read_bytes()
    else:
        out = text[fmt](cv).encode("utf-8")
    return base64.b64encode(out).decode("ascii")


def filename(data_json, ext):
    name = _text(_dict(json.loads(data_json)).get("name"))
    stem = ILLEGAL_IN_FILE_NAMES.sub("", "_".join(name.split())).lstrip(".")
    return f"{stem}_CV.{ext}" if stem else f"CV.{ext}"
