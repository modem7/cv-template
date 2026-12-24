"""What the web form calls in Pyodide: check the form, then run build.py unchanged.

`data_json` is the form's content as JSON, in the cv.yaml shape. Keys the form does not know
are carried through untouched, so that a saved file keeps them.
"""

import base64
import json
import math
import re
import tempfile
from pathlib import Path

import yaml

import build
import linkedin

# Characters XML (and so DOCX) cannot hold; they arrive with text pasted from other documents.
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]")
ILLEGAL_IN_FILE_NAMES = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
SCHEME = re.compile(r"^[a-z][a-z0-9+.-]*:", re.I)
HOST_AND_PORT = re.compile(r"^(localhost|[^/?#:]+\.[^/?#:]+):\d+([/?#]|$)", re.I)
# A - or * is a bullet mark only with a space after it ("-40% build time" and "*nix" are text).
BULLET_MARK = re.compile(r"^(?:•|[-*](?=\s|$))\s*")
DOCX_PROPERTY_LIMIT = 255  # python-docx refuses a longer document title, author or subject
FILE_LIMIT = 1_000_000  # bytes
PDF_LIMIT = 5_000_000  # bytes
# A file's aliases can repeat one value without end (or contain itself), so what it expands to is limited.
SIZE_LIMIT = 4_000_000
DEPTH_LIMIT = 50
RECOGNISED = ("name", "title", "contact", "summary", "skills", "experience", "education")
TEXT_KEYS = ("name", "title", "tagline", "summary", "clearance", "languages")
TOP_KEYS = (*TEXT_KEYS, "contact", "skills", "experience", "projects", "education", "volunteering",
            "section_titles")


def _trim(node):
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
        # Each value is read once: reading it twice doubles the work at every level of nesting.
        pairs = ((k, _text(v)) for k, v in node.items())
        return "; ".join(f"{k}: {v}" if v else _text(k) for k, v in pairs)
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


def _one_line(text):
    """The form shows one of these on each line, so a line break inside one would make two of it."""
    # One match per run of spaces: looking for a break inside each run takes time squared.
    return re.sub(r"\s+", lambda m: " " if "\n" in m[0] or "\r" in m[0] else m[0], text)


def _line(node):
    return BULLET_MARK.sub("", _one_line(_text(node))).strip()


def _url(node):
    url = _text(node)
    if not url or (SCHEME.match(url) and not HOST_AND_PORT.match(url)):
        return url
    return "https://" + url.lstrip("/")


def _prune(entry, known):
    """Leave out what is blank among the form's own fields."""
    return {k: v for k, v in entry.items() if k not in known or v not in ("", [], {})}


def _bullet(node):
    # "- Cut costs: by 40%" reads as a dict in YAML: without text or tags, the whole of it is the line.
    bullet = dict(node) if isinstance(node, dict) and {"text", "tags"} & set(node) else {"text": node}
    bullet["text"] = _line(bullet.get("text"))
    if "tags" in bullet:
        bullet["tags"] = _lines(bullet["tags"])
    return _prune(bullet, ("text", "tags"))


def _with_url(node, bare, *fields):
    """`bare` is the field a value that is not an entry belongs to."""
    entry = _texts(_entry(node, bare), *fields)
    entry["url"] = _url(entry.get("url"))
    return _prune(entry, (*fields, "url"))


def _group(node):
    group = _texts(_entry(node, "group"), "group")
    group["items"] = [_one_line(x) for x in _lines(group.get("items"))]
    return _prune(group, ("group", "items"))


def _job(node):
    fields = ("role", "company", "location", "start", "end")
    job = _texts(_entry(node, "role"), *fields)
    job["bullets"] = [b for b in map(_bullet, _list(job.get("bullets"))) if "text" in b]
    return _prune(job, (*fields, "bullets"))


def _volunteering(node):
    fields = ("role", "start", "end", "text")
    return _prune(_texts(_entry(node, "role"), *fields), fields)


def _variant(node):
    """One variant with the fields build.py reads cleaned like the form's, so that names still match."""
    if not isinstance(node, dict):
        return node
    variant = dict(node)
    for key in ("title", "tagline", "summary"):
        if variant.get(key) is not None:
            variant[key] = _text(variant[key])
    for key in ("skill_order", "emphasise_tags"):
        if key in variant:
            variant[key] = _lines(variant[key])
    return variant


def _shape(data):
    """Clean the form's fields but keep each entry in place (a blank one becomes {}), so error paths match the form."""
    cv = _texts(dict(_dict(data)), *TEXT_KEYS)

    contact = _texts(_entry(cv.get("contact"), "location"), "email", "phone", "location")
    contact["links"] = [_with_url(x, "url", "label") for x in _list(contact.get("links"))]
    cv["contact"] = contact

    cv["skills"] = [_group(x) for x in _list(cv.get("skills"))]
    cv["experience"] = [_job(x) for x in _list(cv.get("experience"))]
    cv["education"] = [x for x in map(_line, _list(cv.get("education"))) if x]
    cv["projects"] = [_with_url(x, "name", "name", "text") for x in _list(cv.get("projects"))]
    cv["volunteering"] = [_volunteering(x) for x in _list(cv.get("volunteering"))]

    titles = cv.get("section_titles")
    if isinstance(titles, dict):
        cv["section_titles"] = {k: _text(v) if k in build.SECTION_KEYS else v for k, v in titles.items()}

    if isinstance(cv.get("variants"), dict):
        cv["variants"] = {name: _variant(v) for name, v in cv["variants"].items()}
    return cv


def normalise(data):
    """The data as build.py should see it: tidied, with blank entries and empty sections left out."""
    cv = _shape(data)
    cv["contact"]["links"] = [x for x in cv["contact"]["links"] if x]
    cv["contact"] = _prune(cv["contact"], ("email", "phone", "location", "links"))
    for key in ("skills", "experience", "projects", "volunteering"):
        cv[key] = [x for x in cv[key] if x]
    cv["section_titles"] = _prune(_dict(cv.get("section_titles")), build.SECTION_KEYS)
    # variants is left as it is: pruning would remove an empty "default", which build.py needs.
    return _prune(cv, TOP_KEYS)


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


class _TooBig(Exception):
    pass


class _Scalar(str):
    """A number, true/false or date from a file: text as it was written, with its value kept."""

    def __new__(cls, source, value):
        scalar = super().__new__(cls, source)
        scalar.value = value
        return scalar


class _Loader(yaml.SafeLoader):
    """safe_load, but a phone number, "NO" or 2020.10 in a form field is not turned into something else."""


def _keep_source(construct):
    def build_scalar(loader, node):
        value = construct(loader, node)
        return _Scalar(loader.construct_scalar(node), value)

    return build_scalar


for _kind in ("bool", "int", "float", "timestamp"):
    _tag = f"tag:yaml.org,2002:{_kind}"
    _Loader.add_constructor(_tag, _keep_source(yaml.SafeLoader.yaml_constructors[_tag]))


def _values(node):
    """What the form does not treat as text gets its value back; dates stay as written."""
    if isinstance(node, _Scalar):
        value = node.value
        # JavaScript would round a larger whole number, so that one goes through as text.
        if (isinstance(value, int) and abs(value) < 2 ** 53) or (isinstance(value, float) and math.isfinite(value)):
            return value
        return str(node)
    if isinstance(node, dict):
        return {k: _values(v) for k, v in node.items()}
    if isinstance(node, list):
        return [_values(v) for v in node]
    return node


def _plain(node):
    """What a YAML file holds in the shapes JSON has, within the limits on size and depth."""
    room = SIZE_LIMIT

    def walk(node, depth):
        nonlocal room
        room -= 1 + (len(node) if isinstance(node, (str, bytes)) else 0)
        if room < 0 or depth > DEPTH_LIMIT:
            raise _TooBig
        if isinstance(node, dict):
            return {str(walk(k, depth + 1)): walk(v, depth + 1) for k, v in node.items()}
        if isinstance(node, (list, tuple, set)):
            return [walk(v, depth + 1) for v in node]
        return node if node is None or isinstance(node, (str, int, float)) else str(node)

    return walk(node, 0)


def _refuse(message):
    return json.dumps({"error": message})


def open_yaml(text):
    """A saved file as `{"data": ...}` for the form, or `{"error": ...}`."""
    if len(text.encode("utf-8", "surrogatepass")) > FILE_LIMIT:
        return _refuse("This file is too big to be a saved CV: the limit is 1 MB.")
    try:
        raw = yaml.load(text, Loader=_Loader)  # a SafeLoader: builds plain data only
        if not isinstance(raw, dict) or not set(RECOGNISED) & set(raw):
            return _refuse("This file does not look like a saved CV.")
        plain = _plain(raw)
        # normalise would drop headings it cannot read, and the next save would lose them.
        if plain.get("section_titles") not in (None, "", [], {}) and not isinstance(plain["section_titles"], dict):
            return _refuse("The section headings in this file cannot be read.")
        return json.dumps({"data": _values(normalise(plain))})
    except _TooBig:
        return _refuse("This file holds too much to be a saved CV.")
    except Exception:  # PyYAML raises many kinds of error, not only its own, on a damaged file
        return _refuse("This file could not be read. It may be damaged, or not a saved CV.")


def open_linkedin(data):
    """A LinkedIn profile saved as PDF, as `{"data": ...}` for the form, or `{"error": ...}`."""
    data = bytes(data.to_py() if hasattr(data, "to_py") else data)  # the page passes a JavaScript array
    if len(data) > PDF_LIMIT:
        return _refuse("This file is too big to be a LinkedIn profile: the limit is 5 MB.")
    try:
        profile = linkedin.read(data)
    except linkedin.NotAProfile:
        return _refuse("This PDF does not look like a LinkedIn profile saved with \"Save to PDF\" in English. "
                       "The form is unchanged.")
    except Exception:  # pypdf raises many kinds of error on a damaged file
        return _refuse("This file could not be read as a PDF. The form is unchanged.")
    return json.dumps({"data": normalise(profile)})


def save_yaml(data_json):
    data = json.loads(data_json)
    if _errors(data):
        raise ValueError("The form is not complete yet.")
    return yaml.safe_dump(normalise(data), allow_unicode=True, sort_keys=False)


def _filled(cv):
    """A copy with every field build.py reads present, blank where the form has nothing."""
    def fill(entry, **blank):
        return {**blank, **entry}

    contact = fill(cv.get("contact", {}), email="")
    contact["links"] = [fill(x, label="", url="") for x in contact.get("links", [])]
    out = fill(cv, name="", summary="")
    out["contact"] = contact
    out["skills"] = [fill(x, group="", items=[]) for x in cv.get("skills", [])]
    out["experience"] = [fill(x, role="", company="", start="", end="",
                              bullets=[fill(b, text="") for b in x.get("bullets", [])])
                         for x in cv.get("experience", [])]
    out["projects"] = [fill(x, name="", url="", text="") for x in cv.get("projects", [])]
    out["volunteering"] = [fill(x, role="", start="", end="", text="") for x in cv.get("volunteering", [])]
    return out


def _with_default(cv):
    """The default variant applied, or the form as it is if that cannot be done."""
    try:
        return build.apply_variant(cv, "default")
    except (SystemExit, TypeError, AttributeError, KeyError, ValueError):
        return cv


def notes(data_json):
    cv = _filled(normalise(json.loads(data_json)))
    shown = _with_default(cv)

    def parts(cv):
        return {"job title": cv.get("title"), "tagline": cv.get("tagline"), "summary": cv["summary"],
                "order of skills": [g["group"] for g in cv["skills"]],
                "order of job points": [[b["text"] for b in job["bullets"]] for job in cv["experience"]]}

    after = parts(shown)
    changed = [label for label, value in parts(cv).items() if after[label] != value]
    if not changed:
        return "[]"
    what = " and ".join(filter(None, [", ".join(changed[:-1]), changed[-1]]))
    return json.dumps([f"Your file has its own default settings, so downloads change the {what} "
                       "from what the form shows."])


def preview(data_json):
    """The page as the PDF would lay it out, for a form in any state."""
    cv = _filled(normalise(json.loads(data_json)))
    # Nothing is validated here, so links the form would refuse are dropped.
    safe = lambda url: url.lower().startswith(("http://", "https://", "mailto:")) and not any(map(str.isspace, url))
    cv["contact"]["links"] = [x for x in cv["contact"]["links"] if safe(x["url"])]
    cv["projects"] = [{**x, "url": x["url"] if safe(x["url"]) else ""} for x in cv["projects"]]
    return build.build_html(_with_default(cv))
