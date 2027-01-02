#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["pyyaml"]
# ///
"""Start, send and list job applications. Each one lives in applications/<date>-<company>-<role>/."""

import argparse
import csv
import datetime as dt
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent
CV = HERE / "cv.yaml"
TEMPLATE = HERE / "cover-letter" / "TEMPLATE.md"
APPS = HERE / "applications"
TRACKER = HERE / "tracker" / "applications.csv"
OUT = HERE / "out"
CALLER = Path(os.environ.get("LETTER_CWD") or os.getcwd())
CV_INPUTS = ["cv.yaml", "build.py", "build.sh"]
LETTER_PDF = "Cover-letter.pdf"
CV_MD = "CV.md"
TOP_PROOFS = 4
FIT_MIN_TERMS = 3      # fewer technical terms than this in the ad: no score
FIT_APPLY = 4.0
FIT_CONSIDER = 3.0
GHOST_DAYS = 21
DUPE_DAYS = 60
TERMINAL = {"accepted", "rejected", "withdrawn", "ghosted"}
RESPONDED = ("acknowledged", "screening", "interview", "technical", "offer", "accepted", "rejected")
FAR_ALONG = ("interview", "technical", "offer", "accepted")
STATUS_ORDER = ("draft", "applied", *RESPONDED, "withdrawn", "ghosted")
MONTHS = ("January", "February", "March", "April", "May", "June", "July",
          "August", "September", "October", "November", "December")

DATE = "{{date}}"
ADDRESSEE = '{{hiring manager name, or "Hiring team"}}'
COMPANY = "{{company}}"
TITLE = "{{exact job title}}"
REF = "{{ (reference {{ref}}) }}"
GREETING = '{{name, or "Hiring team"}}'
FILLED = (DATE, ADDRESSEE, COMPANY, TITLE, REF, GREETING)

STOPWORDS = set("""
a about across all also an and any are as at be been but by can do for from has have help
how if in into is it its join looking may more most must new not of on or other our over per
plus should so such than that the their them these they this to us use used using via want
was we well what when where which while who will with within would you your
able strong solid good great ideally including etc years year day days based uk remote hybrid
experience experienced role roles team teams work working company engineer engineers
engineering platform platforms skills knowledge understanding environment environments
own owning software infrastructure systems tools tooling build building run running
""".split())

# Multi-word phrases rewritten to a single term before splitting into words.
PHRASES = {
    "ci/cd": "cicd", "ci / cd": "cicd", "continuous integration": "cicd",
    "continuous delivery": "cicd", "continuous deployment": "cicd",
    "gitlab ci": "gitlab cicd", "github actions": "github cicd",
    "ros 2": "ros", "ros2": "ros", "robot operating system": "ros",
    "infrastructure as code": "iac", "infrastructure-as-code": "iac",
    "virtual desktop": "citrix", "on-call": "oncall", "on call": "oncall", "24/7": "oncall",
    "open source": "opensource", "open-source": "opensource",
    "hardware in the loop": "hil", "hardware-in-the-loop": "hil",
    "developer experience": "devex", "self-hosted": "selfhost", "self-hosting": "selfhost",
}
# Single words mapped to the terms they count as.
ALIASES = {
    "pipeline": ("cicd",), "pipelines": ("cicd",), "ci": ("cicd",),
    "docker": ("docker", "container"), "containerisation": ("container",),
    "containerization": ("container",), "containerised": ("container",),
    "containerized": ("container",), "podman": ("container",),
    "ansible": ("ansible", "iac", "automation"), "terraform": ("terraform", "iac"),
    "packer": ("packer", "iac"), "provisioning": ("provisioning", "iac"),
    "automate": ("automation",), "automated": ("automation",), "automating": ("automation",),
    "secure": ("security",), "hardening": ("hardening", "security"), "hardened": ("hardening", "security"),
    "devsecops": ("security",), "siem": ("siem", "security"), "vulnerability": ("security",),
    "vulnerabilities": ("security",), "compliance": ("compliance", "security"),
    "vdi": ("citrix",), "proxmox": ("proxmox", "virtualisation"),
    "virtualization": ("virtualisation",), "vmware": ("virtualisation",),
    "vsphere": ("vsphere", "virtualisation"), "esxi": ("virtualisation",),
    "hypervisor": ("virtualisation",), "hypervisors": ("virtualisation",),
    "artifact": ("artefact",), "artifacts": ("artefact",), "deb": ("debian",),
    "kubernetes": ("kubernetes",), "k8s": ("kubernetes",), "devops": ("devops",),
    "sre": ("reliability",), "network": ("networking",), "networks": ("networking",),
    "copilot": ("copilot", "ai"), "claude": ("claude", "ai"), "llm": ("ai",), "llms": ("ai",),
    "genai": ("ai",),
}
# Common platform engineering terms. Any in the ad but not in cv.yaml is a gap hint.
GAP_TERMS = [
    ("Kubernetes", r"\bkubernetes\b|\bk8s\b"), ("Helm", r"\bhelm\b"),
    ("Argo CD", r"\bargo\s?cd\b|\bargo\b"), ("Flux", r"\bflux(\s?cd)?\b"),
    ("OpenShift", r"\bopenshift\b"), ("Istio", r"\bistio\b"),
    ("AWS", r"\baws\b|amazon web services"), ("Azure", r"\bazure\b"),
    ("GCP", r"\bgcp\b|google cloud"), ("EKS", r"\beks\b"), ("AKS", r"\baks\b"),
    ("GKE", r"\bgke\b"), ("CloudFormation", r"\bcloudformation\b"), ("Pulumi", r"\bpulumi\b"),
    ("Terraform", r"\bterraform\b"), ("Ansible", r"\bansible\b"),
    ("Prometheus", r"\bprometheus\b"), ("Grafana", r"\bgrafana\b"), ("Datadog", r"\bdatadog\b"),
    ("ELK", r"\belk\b|elasticsearch|kibana|logstash"), ("Splunk", r"\bsplunk\b"),
    ("OpenTelemetry", r"opentelemetry|\botel\b"), ("Jenkins", r"\bjenkins\b"),
    ("GitHub Actions", r"github actions"), ("Vault", r"\bvault\b"), ("Consul", r"\bconsul\b"),
    ("Nomad", r"\bnomad\b"), ("Kafka", r"\bkafka\b"), ("Puppet", r"\bpuppet\b"),
    ("Chef", r"\bchef\b"), ("Serverless", r"serverless|\blambda\b"),
    ("SRE", r"\bsre\b|site reliability"), ("Java", r"\bjava\b(?!script)"),
    ("TypeScript", r"\btypescript\b"), ("Rust", r"\brust\b"), ("C#", r"(?<!\w)c#"),
    ("Go", r"\b[Gg]olang\b|(?<![\w.])Go\b(?![\w'-])", 0),
]


def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


def load_yaml(path):
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def rel(path):
    return path.relative_to(HERE).as_posix()


def inside(path, root=HERE):
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def slug(text):
    s = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def uk_date(d):
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def bare(url):
    return re.sub(r"^(https?://)?(www\.)?", "", url).rstrip("/")


def placeholders(text):
    return [p for p in re.findall(r"\{\{(.+?)\}\}", text) if p != "placeholder"]


def cv_stem(cv, variant):
    return "_".join(cv["name"].split()) + "_CV" + ("" if variant == "default" else f"_{variant}")


def build_cmd(variant):
    return ["./build.sh"] + ([] if variant == "default" else ["--variant", variant])


def run_build(args):
    """Run build.py as build.sh does; Windows cannot start the .sh file itself."""
    return subprocess.run(["uv", "run", "--script", "build.py", *args], cwd=HERE, capture_output=True, text=True)


def snapshot_cv(cv, variant, folder):
    """Build the variant's Markdown without a PDF and copy it to folder/CV.md. Returns an error or None."""
    started = time.time() - 1
    r = run_build(build_cmd(variant)[1:] + ["--no-pdf"])
    src = OUT / f"{cv_stem(cv, variant)}.md"
    if r.returncode:
        last = ((r.stderr or r.stdout).strip().splitlines() or [""])[-1]
        return f"build failed (exit {r.returncode}) {last}".rstrip()
    if not src.is_file() or src.stat().st_mtime < started:
        return f"build did not produce a fresh {rel(src)}"
    shutil.copy2(src, folder / CV_MD)
    return None


def letter_pdf_cmd(letter, unsigned=False, force=False):
    cmd = ["uv", "run", "--script", "letter_pdf.py", str(letter), "-o", str(letter.parent / LETTER_PDF)]
    return cmd + (["--unsigned"] if unsigned else []) + (["--force"] if force else [])


def render_letter(letter, unsigned=False, force=False):
    """Render the letter PDF; exit 1 with its output if that fails."""
    r = subprocess.run(letter_pdf_cmd(letter, unsigned, force), cwd=HERE, capture_output=True, text=True)
    if r.returncode:
        sys.stderr.write(r.stdout + r.stderr)
        return None
    sys.stdout.write("".join(l + "\n" for l in r.stdout.splitlines() if l.startswith("warning:")))
    m = re.search(r"\d+ page\(s\)", r.stdout)
    return m.group(0) if m else "page count not reported"


def check_variant(cv, name):
    variants = cv.get("variants") or {"default": {}}
    if name not in variants:
        die(f"unknown variant '{name}'. Valid: {', '.join(variants)}")


# ---------- tracker ----------

def read_tracker():
    data = TRACKER.read_bytes()
    eol = "\r\n" if b"\r\n" in data else "\n"
    with TRACKER.open(encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    if not rows:
        die(f"{rel(TRACKER)} has no header row")
    header, body = rows[0], rows[1:]
    need = {"date_applied", "company", "role", "url", "source", "variant", "folder", "status"}
    missing = need - set(header)
    if missing:
        die(f"{rel(TRACKER)} header lacks: {', '.join(sorted(missing))}")
    return header, [dict(zip(header, r + [""] * (len(header) - len(r)))) for r in body], eol


def write_tracker(header, rows, eol):
    tmp = TRACKER.with_suffix(".csv.tmp")
    with tmp.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator=eol)
        w.writerow(header)
        w.writerows([[r.get(k, "") for k in header] for r in rows])
    tmp.replace(TRACKER)


# ---------- ad, proof bank, gaps ----------

def read_ad(value):
    if re.match(r"^[a-z][a-z0-9+.-]*://", value, re.I):
        die("--ad takes a local file, not a URL (no network access). Save the ad as .txt or .md first.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = CALLER / path
    if not path.is_file():
        die(f"ad file not found: {path}")
    if path.suffix.lower() == ".pdf":
        if not shutil.which("pdftotext"):
            die("reading a PDF ad needs pdftotext (poppler-utils). Save the ad as .txt instead.")
        r = subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True)
        if r.returncode:
            die(f"pdftotext could not read {path}: {r.stderr.strip()}")
        return path, r.stdout
    try:
        return path, path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        die(f"{path} is not UTF-8 text. Save the ad as .txt or .md.")


def terms(text):
    text = text.lower()
    for phrase in sorted(PHRASES, key=len, reverse=True):
        text = re.sub(rf"(?<![\w/]){re.escape(phrase)}(?![\w/])", f" {PHRASES[phrase]} ", text)
    found = set()
    for w in re.findall(r"[a-z0-9][a-z0-9+#]*", text):
        if w.isdigit() or len(w) < 2 or w in STOPWORDS:
            continue
        if w in ALIASES:
            found.update(ALIASES[w])
            continue
        if len(w) > 4 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 4 and w.endswith("s") and not w.endswith(("ss", "us", "is")):
            w = w[:-1]
        if w not in STOPWORDS:
            found.add(w)
    return found


def parse_proofs(lines):
    try:
        start = next(i for i, l in enumerate(lines) if re.match(r"^\|\s*Theme\s*\|", l))
    except StopIteration:
        die(f"no proof bank table (| Theme | ...) in {rel(TEMPLATE)}")
    end = start + 2
    rows = []
    while end < len(lines) and lines[end].startswith("|"):
        cells = [c.strip() for c in lines[end].strip().strip("|").split("|")]
        if len(cells) < 3:
            die(f"proof bank row has fewer than 3 columns: {lines[end]}")
        rows.append({"theme": cells[0], "fact": cells[1], "when": cells[2], "line": lines[end]})
        end += 1
    return start + 2, end, rows


def pick_by_themes(rows, wanted):
    by = {r["theme"].lower(): r for r in rows}
    names = [w.strip() for w in wanted.split(",") if w.strip()]
    bad = [n for n in names if n.lower() not in by]
    if bad or not names:
        die(f"unknown theme(s): {', '.join(bad) or '(none given)'}. "
            f"Valid: {', '.join(r['theme'] for r in rows)}")
    return [by[n.lower()] for n in names]


def score_rows(rows, ad_text):
    ad = terms(ad_text)
    scored = []
    for i, r in enumerate(rows):
        hit = sorted(ad & terms(f"{r['theme']} {r['fact']} {r['when']}"))
        scored.append((len(hit), i, r, hit))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return scored


def gaps(ad_text):
    cv_text = CV.read_text(encoding="utf-8")
    out = []
    for item in GAP_TERMS:
        label, pat, flags = (*item, re.I) if len(item) == 2 else item
        rx = re.compile(pat, flags)
        if rx.search(ad_text) and not rx.search(cv_text):
            out.append(label)
    return out


def gap_rx(item):
    label, pat, flags = (*item, re.I) if len(item) == 2 else item
    return label, re.compile(pat, flags)


# Terms the alias and phrase tables know about, used to find the ad's technical terms.
VOCAB = {t for v in ALIASES.values() for t in v} | {w for v in PHRASES.values() for w in v.split()}


def support_text(rows):
    """Everything the CV can truthfully claim: cv.yaml plus the proof bank rows."""
    return CV.read_text(encoding="utf-8") + "\n" + "\n".join(r["line"] for r in rows)


def fit(ad_text, support):
    """Keyword fit of the ad against the CV: (score 1 to 5, covered, total, missing), or None."""
    keys = {}
    for item in GAP_TERMS:
        label, rx = gap_rx(item)
        if rx.search(ad_text):
            keys[label] = bool(rx.search(support))
    seen = {k.lower() for k in keys}
    have = terms(support)
    for t in sorted(terms(ad_text) & VOCAB):
        if t not in seen:
            keys[t] = t in have
    if len(keys) < FIT_MIN_TERMS:
        return None
    covered = sum(keys.values())
    return (round(1 + 4 * covered / len(keys), 1), covered, len(keys),
            sorted(k for k, v in keys.items() if not v))


def fit_advice(score):
    if score >= FIT_APPLY:
        return "worth the evening"
    if score >= FIT_CONSIDER:
        return "check the gaps before you spend the evening"
    return "weak fit: skip unless you have a reason the keywords miss"


NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?(?:\s?[MmKk]\b)?")


def norm_number(raw):
    n = re.sub(r"\s", "", raw).replace(",", "").lower()
    return str(int(n)) if n.isdigit() else n


def numbers(text):
    """Map each normalised figure in text to the form written. Years are ignored."""
    found = {}
    for m in NUMBER.finditer(text):
        n = norm_number(m.group(0))
        if re.fullmatch(r"(19|20)\d\d", n):
            continue
        found.setdefault(n, m.group(0).strip().rstrip(","))
    return found


def letter_body(text):
    """The prose of a letter: from the greeting to the sign-off, before the proof bank."""
    lines = text.splitlines()
    for i, l in enumerate(lines):
        if l.strip() == "---":
            lines = lines[:i]
            break
    start = next((i for i, l in enumerate(lines) if l.startswith("Dear ")), 0)
    return "\n".join(l for l in lines[start:] if not l.lstrip().startswith(">"))


def fact_check(letter_text, support):
    """Figures and tools the letter claims that cv.yaml and the proof bank do not back.

    Figures block a send. Tools only prompt a second look: a plainly stated gap names one on purpose.
    """
    body = letter_body(letter_text)
    known = numbers(support)
    bad_numbers = [raw for n, raw in numbers(body).items() if n not in known]
    bad_tools = []
    for item in GAP_TERMS:
        label, rx = gap_rx(item)
        if rx.search(body) and not rx.search(support):
            bad_tools.append(label)
    return bad_numbers, bad_tools


# ---------- letter ----------

def header_lines(cv):
    c = cv["contact"]
    lines = [cv["name"], " | ".join(x for x in (c.get("email"), c.get("phone"), c.get("location")) if x)]
    links = " | ".join(bare(l["url"]) for l in c.get("links") or [])
    return lines + ([links] if links else [])


def render(cv, args, proof_lines, today):
    text = TEMPLATE.read_text(encoding="utf-8")
    missing = [p for p in FILLED if p not in text]
    if missing:
        die(f"{rel(TEMPLATE)} no longer has: {', '.join(missing)}. Update new_letter.py to match.")
    lines = text.splitlines()
    try:
        d = lines.index(DATE)
    except ValueError:
        die(f"{rel(TEMPLATE)}: '{DATE}' must sit on its own line")
    end = d - 1
    while end >= 0 and not lines[end].strip():
        end -= 1
    start = end
    while start > 0 and lines[start - 1].strip():
        start -= 1
    if end < 0:
        die(f"{rel(TEMPLATE)}: no header block above '{DATE}'")
    intro = lines[:start] if args.keep_guidance else []
    lines = intro + header_lines(cv) + lines[end + 1:]
    p0, p1, _ = parse_proofs(lines)
    lines[p0:p1] = proof_lines
    for i, l in enumerate(lines[:-1]):
        if l.strip() == "Yours sincerely,":
            lines[i + 1] = cv["name"]
    if not args.keep_guidance:
        lines = [l for l in lines if not l.lstrip().startswith(">")]
    text = "\n".join(lines).strip("\n") + "\n"
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = text.replace(f"Yours sincerely,\n{cv['name']}", f"Yours sincerely,\n\n\n\n\n{cv['name']}")
    who =args.contact or "Hiring team"
    text = text.replace(REF, f" (reference {args.ref})" if args.ref else "")
    for k, v in ((DATE, uk_date(today)), (ADDRESSEE, who), (COMPANY, args.company),
                 (TITLE, args.role), (GREETING, who)):
        text = text.replace(k, v)
    return text


# ---------- commands ----------

def cmd_new(args):
    for k in ("company", "role"):
        setattr(args, k, " ".join(getattr(args, k).split()))
        if not getattr(args, k):
            die(f"--{k} is empty")
    cv = load_yaml(CV)
    check_variant(cv, args.variant)
    today = dt.date.today()
    cs, rs = slug(args.company), slug(args.role)
    if not cs or not rs:
        die("company and role must contain at least one ASCII letter or digit for the folder name")
    folder = APPS / f"{today.isoformat()}-{cs}-{rs}"
    if not inside(folder):
        die(f"refusing to write outside the repo: {folder}")
    if folder.exists() and not args.force:
        die(f"{rel(folder)} already exists. Use --force to overwrite it.")

    ad_path, ad_text = read_ad(args.ad) if args.ad else (None, None)
    _, _, rows = parse_proofs(TEMPLATE.read_text(encoding="utf-8").splitlines())
    scored = None
    if args.themes:
        kept, how = pick_by_themes(rows, args.themes), "chosen with --themes"
    elif ad_text is not None:
        scored = score_rows(rows, ad_text)
        kept = [s[2] for s in scored if s[0] > 0][:TOP_PROOFS]
        how = "ranked against the ad"
        if not kept:
            kept, how = rows, "full table kept, no row matched the ad"
    else:
        kept, how = rows, "full table, no --ad or --themes"
    gap_list = gaps(ad_text) if ad_text is not None else None
    fit_result = fit(ad_text, support_text(rows)) if ad_text is not None else None

    track = not args.no_track
    if track:
        header, trows, eol = read_tracker()
        frel = rel(folder)
        key = (args.company.casefold(), args.role.casefold(), (args.url or "").strip())
        dupes = [r for r in trows if (r["company"].casefold(), r["role"].casefold(), r["url"].strip()) == key]
        if dupes and not args.force:
            die(f"tracker already has {args.company} / {args.role}"
                f"{' / ' + args.url if args.url else ''} ({dupes[0]['folder'] or 'no folder'}). Use --force to add it anyway.")
        for r in trows:
            if r in dupes or r["folder"] == frel or (r["company"].casefold(), r["role"].casefold()) != key[:2]:
                continue
            d = parse_day(r["date_applied"], f"{r['company']} date_applied")
            if d and (today - d).days <= DUPE_DAYS:
                verb = "drafted" if r["status"] == "draft" else "applied to"
                warn(f"you already {verb} {r['company']} / {r['role']} on {r['date_applied']} "
                     f"({r['folder'] or 'no folder'}). Check it is not the same job.")

    letter = render(cv, args, [r["line"] for r in kept], today)
    left = placeholders(letter)
    files = ["cover-letter.md"]
    if ad_path:
        files.append("job-ad.md")
        if ad_path.suffix.lower() != ".md":
            files.append(f"job-ad{ad_path.suffix.lower() or '.txt'}")
    files.append("meta.yaml")
    meta = {
        "company": args.company, "role": args.role, "url": args.url or "", "ref": args.ref or "",
        "source": args.source or "", "contact": args.contact or "", "variant": args.variant,
        "status": "draft", "fit": fit_result[0] if fit_result else None,
        "created": today.isoformat(), "sent": None,
        "cv_commit": None, "cv_dirty": None, "notes": "",
    }

    if not args.dry_run:
        existed = folder.exists()
        folder.mkdir(parents=True, exist_ok=True)
        if ad_path:
            for old in folder.glob("job-ad.*"):
                old.unlink()
        (folder / "cover-letter.md").write_text(letter, encoding="utf-8")
        if ad_path:
            (folder / "job-ad.md").write_text(ad_text.rstrip("\n") + "\n", encoding="utf-8")
            if ad_path.suffix.lower() != ".md":
                shutil.copy2(ad_path, folder / files[2])
        with (folder / "meta.yaml").open("w", encoding="utf-8") as f:
            yaml.safe_dump(meta, f, sort_keys=False, allow_unicode=True)
        if track:
            row = {k: "" for k in header}
            row.update(date_applied=today.isoformat(), company=args.company, role=args.role,
                       url=args.url or "", source=args.source or "", variant=args.variant,
                       folder=frel, status="draft")
            same = [i for i, r in enumerate(trows) if r["folder"] == frel]
            if same:
                trows[same[0]] = row
            else:
                trows.append(row)
            write_tracker(header, trows, eol)
        (folder / CV_MD).unlink(missing_ok=True)
        snap_err = snapshot_cv(cv, args.variant, folder)
        if not snap_err:
            files.append(f"{CV_MD} (draft snapshot)")
        else:
            warn(f"{CV_MD} not written: {snap_err}. The application was still created; "
                 f"send will build and archive {CV_MD}.")

    dry = args.dry_run
    if dry:
        files.append(f"{CV_MD} (draft snapshot, if the build succeeds)")
        print("Dry run, nothing written.")
    state = "would create" if dry else ("overwritten" if existed else "created")
    print(f"Folder:       {rel(folder)}/ ({state})")
    print(f"Files:        {', '.join(files)}")
    print(f"Proof bank:   {len(kept)} of {len(rows)} rows, {how}")
    if scored is not None:
        for n, _, r, hit in scored:
            if n:
                mark = "*" if r in kept else " "
                print(f"  {mark}{n:>2}  {r['theme']:<20} {', '.join(hit)}")
        if any(s[0] for s in scored):
            print("  (* kept; score = distinct ad terms matched)")
    if ad_text is not None:
        if fit_result:
            score, got, total, missing = fit_result
            print(f"Fit:          {score} / 5, {got} of {total} technical terms in the ad are on your CV: "
                  f"{fit_advice(score)}")
            if missing:
                print(f"              not on your CV: {', '.join(missing)}")
            print("              a keyword count, not a judgement: read the ad yourself too")
        else:
            print("Fit:          not scored (the ad names too few technical terms)")
    if gap_list is not None:
        print(f"Gaps:         {', '.join(gap_list) if gap_list else 'none from the built-in list'}")
        if gap_list:
            print("              in the ad but not in cv.yaml; state honestly or leave out")
    print(f"Placeholders: {len(left)} left in cover-letter.md")
    for p in left:
        print(f"  - {{{{{p}}}}}")
    if dry:
        print(f"CV snapshot:  would run {' '.join(build_cmd(args.variant) + ['--no-pdf'])} and copy {CV_MD}")
    else:
        print(f"CV snapshot:  {'not written, see warning' if snap_err else CV_MD + ' (draft, variant ' + args.variant + ')'}")
    print(f"Build CV:     {' '.join(build_cmd(args.variant))}")
    if not track:
        print("Tracker:      skipped (--no-track)")
    else:
        print(f"Tracker:      {'would add' if dry else 'added'} row, status draft")
    print(f"Next:         ./letter.sh send {folder.name}")


def find_app(value):
    for base in (CALLER, HERE):
        p = Path(value).expanduser()
        p = p if p.is_absolute() else base / p
        if p.is_dir() and inside(p, APPS) and p.resolve() != APPS.resolve():
            return p.resolve()
    if not APPS.is_dir():
        die("no applications/ folder yet. Run ./letter.sh new first.")
    name = Path(value.rstrip("/")).name
    dirs = sorted(d for d in APPS.iterdir() if d.is_dir())
    exact = [d for d in dirs if d.name == name]
    if exact:
        return exact[0]
    s = slug(name)
    hits = [d for d in dirs if s and (d.name.endswith("-" + s) or s in d.name)]
    if len(hits) == 1:
        return hits[0]
    if hits:
        die(f"'{value}' matches several applications: {', '.join(d.name for d in hits)}")
    die(f"no application matches '{value}'. Try ./letter.sh list")


def git_info():
    if not (HERE / ".git").exists() or not shutil.which("git"):
        return "unknown", "unknown"
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=HERE, capture_output=True, text=True)
    st = subprocess.run(["git", "status", "--porcelain", "--", *CV_INPUTS], cwd=HERE,
                        capture_output=True, text=True)
    commit = head.stdout.strip() if head.returncode == 0 and head.stdout.strip() else "unknown"
    dirty = bool(st.stdout.strip()) if st.returncode == 0 else "unknown"
    return commit, dirty


def cmd_send(args):
    folder = find_app(args.app)
    meta_path, letter = folder / "meta.yaml", folder / "cover-letter.md"
    if not meta_path.is_file() or not letter.is_file():
        die(f"{rel(folder)} needs meta.yaml and cover-letter.md")
    meta = load_yaml(meta_path)
    if (meta.get("sent") or meta.get("status") != "draft") and not args.force:
        die(f"{rel(folder)} was already sent ({meta.get('sent') or 'status ' + str(meta.get('status'))}). "
            "Use --force to send again.")
    left = placeholders(letter.read_text(encoding="utf-8"))
    if "{{" in letter.read_text(encoding="utf-8") and not args.force:
        listed = "\n".join(f"  - {{{{{p}}}}}" for p in left) or "  - (unclosed {{)"
        die(f"cover-letter.md still has placeholders:\n{listed}\nFill them in, or use --force.")
    cv = load_yaml(CV)
    variant = meta.get("variant") or "default"
    check_variant(cv, variant)
    if not args.skip_fact_check:
        bad_numbers, bad_tools = run_fact_check(folder)
        if bad_numbers and not args.dry_run:
            die("fact check failed: fix the letter, or use --skip-fact-check. Nothing was sent or recorded.", 1)
    header, trows, eol = read_tracker()
    frel = rel(folder)
    match = [r for r in trows if r["folder"] == frel]
    cmd = build_cmd(variant)
    stem = cv_stem(cv, variant)
    today = dt.date.today().isoformat()

    if args.dry_run:
        print("Dry run, nothing built or written.")
        print(f"Folder:       {frel}/")
        print(f"Letter PDF:   would render {LETTER_PDF} (signed), {len(left)} placeholder(s) left")
        print(f"Build CV:     would run {' '.join(cmd)}")
        print(f"Copy:         out/{stem}.md -> {CV_MD}")
        print(f"meta.yaml:    would set sent={today}, status=applied, cv_commit, cv_dirty")
        print(f"Tracker:      {'would set date_applied and status=applied' if match else 'no row for this folder'}")
        return

    print(f"Rendering:    {LETTER_PDF}", flush=True)
    lpages = render_letter(letter, force=args.force)
    if lpages is None:
        die(f"{LETTER_PDF} render failed. Nothing was sent or recorded.", 1)
    print(f"Building:     {' '.join(cmd)}", flush=True)
    started = time.time() - 1
    r = run_build(cmd[1:])
    if r.returncode:
        sys.stderr.write(r.stdout + r.stderr)
        why = "the CV is over two pages" if "page limit" in r.stderr else f"exit {r.returncode}"
        die(f"build failed ({why}). Nothing was sent or recorded.", 1)
    pages = re.search(r"^\S+\.pdf: \d+ page\(s\)$", r.stdout, re.M)
    copied = []
    for ext in ("pdf", "md"):  # the PDF must be fresh too: its page checks passed
        src = OUT / f"{stem}.{ext}"
        if not src.is_file() or src.stat().st_mtime < started:
            die(f"build did not produce a fresh {rel(src)}. Nothing was recorded.", 1)
    shutil.copy2(OUT / f"{stem}.md", folder / CV_MD)
    copied.append(CV_MD)
    commit, dirty = git_info()
    meta.update(status="applied", sent=today, cv_commit=commit, cv_dirty=dirty)
    with meta_path.open("w", encoding="utf-8") as f:
        yaml.safe_dump(meta, f, sort_keys=False, allow_unicode=True)
    if match:
        match[0].update(date_applied=today, status="applied")
        write_tracker(header, trows, eol)
    else:
        warn(f"no tracker row has folder {frel}; tracker not updated")
    print(f"Folder:       {frel}/")
    print(f"CV:           {', '.join(copied)} ({pages.group(0) if pages else 'page count not reported'})")
    print(f"Letter:       cover-letter.md, {LETTER_PDF} ({lpages})")
    print(f"Recorded:     sent {today}, status applied, cv_commit {commit[:12]}, cv_dirty {dirty}")
    if left:
        print(f"warning: sent with {len(left)} placeholder(s) left (--force)")
    print(f"Tracker:      {'row updated' if match else 'not updated'}")


def run_fact_check(folder):
    """Print what the letter claims beyond the CV. Returns (figures, tools)."""
    letter = folder / "cover-letter.md"
    if not letter.is_file():
        die(f"{rel(folder)} has no cover-letter.md")
    _, _, rows = parse_proofs(TEMPLATE.read_text(encoding="utf-8").splitlines())
    bad_numbers, bad_tools = fact_check(letter.read_text(encoding="utf-8"), support_text(rows))
    if bad_numbers:
        print(f"Fact check:   figures in the letter that cv.yaml and the proof bank do not have: "
              f"{', '.join(bad_numbers)}")
        print("              back each one up or remove it (a number from the ad is not yours)")
    if bad_tools:
        print(f"Fact check:   tools in the letter that are not on your CV: {', '.join(bad_tools)}")
        print("              fine if the letter says plainly you have not used them, otherwise remove")
    if not bad_numbers and not bad_tools:
        print("Fact check:   every figure and tool in the letter is on your CV or in the proof bank")
    return bad_numbers, bad_tools


def cmd_check(args):
    bad_numbers, _ = run_fact_check(find_app(args.app))
    if bad_numbers:
        sys.exit(1)


def cmd_pdf(args):
    folder = find_app(args.app)
    letter = folder / "cover-letter.md"
    if not letter.is_file():
        die(f"{rel(folder)} has no cover-letter.md")
    lpages = render_letter(letter, unsigned=args.unsigned)
    if lpages is None:
        die(f"{LETTER_PDF} render failed.", 1)
    print(f"Letter PDF:   {rel(folder)}/{LETTER_PDF} ({lpages}, {'unsigned' if args.unsigned else 'signed'})")


def cmd_list(_args):
    _, rows, _ = read_tracker()
    if not rows:
        print("No applications yet.")
        return
    cols = ["date_applied", "company", "role", "status", "next_date"]
    rows = sorted(rows, key=lambda r: (r["date_applied"], r["company"].casefold()))
    table = [["date", "company", "role", "status", "next"]]
    table += [[(r[c] if len(r[c]) <= 32 else r[c][:29] + "...") for c in cols] for r in rows]
    widths = [max(len(t[i]) for t in table) for i in range(len(cols))]
    for t in table:
        print("  ".join(v.ljust(w) for v, w in zip(t, widths)).rstrip())


def parse_day(value, what):
    try:
        return dt.date.fromisoformat(value)
    except ValueError:
        warn(f"{what}: '{value}' is not a YYYY-MM-DD date, skipped")
        return None


def reached(row):
    """Statuses this application has been at: the current one, and `furthest` if filled in."""
    far = (row.get("furthest") or "").strip().lower()
    if far and far not in STATUS_ORDER:
        warn(f"{row['company']} furthest: '{far}' is not a status, ignored")
    return {row["status"], far}


def reply_table(label, groups):
    table = [[label, "sent", "replied", "interview+", "reply rate"]]
    for name, stages in sorted(groups.values(), key=lambda g: g[0].casefold()):
        n = len(stages)
        replied = sum(not s.isdisjoint(RESPONDED) for s in stages)
        far = sum(not s.isdisjoint(FAR_ALONG) for s in stages)
        table.append([name, str(n), str(replied), str(far), f"{round(100 * replied / n)}%"])
    widths = [max(len(t[i]) for t in table) for i in range(5)]
    for t in table:
        print("  " + "  ".join(v.ljust(w) for v, w in zip(t, widths)).rstrip())


def cmd_stats(args):
    _, rows, _ = read_tracker()
    if not rows:
        print("No applications yet.")
        return
    today = dt.date.fromisoformat(args.today) if args.today else dt.date.today()
    by_status = {}
    for r in rows:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    order = [s for s in STATUS_ORDER if s in by_status] + sorted(set(by_status) - set(STATUS_ORDER))
    print("Status:       " + ", ".join(f"{s} {by_status[s]}" for s in order))

    sent = [r for r in rows if r["status"] != "draft"]
    variants, sources = {}, {}
    for r in sent:
        stages = reached(r)
        variant = r["variant"] or "default"
        source = r["source"].strip() or "(none)"
        variants.setdefault(variant, (variant, []))[1].append(stages)
        sources.setdefault(source.casefold(), (source, []))[1].append(stages)
    if sent:
        print("By CV variant:")
        reply_table("variant", variants)
        print("By source:")
        reply_table("source", sources)
    else:
        print("Nothing sent yet, so no reply rates.")

    stale = []
    for r in rows:
        if r["status"] == "applied":
            d = parse_day(r["date_applied"], f"{r['company']} date_applied")
            if d and (today - d).days >= GHOST_DAYS:
                stale.append(f"{r['company']} / {r['role']} ({(today - d).days} days)")
    if stale:
        print(f"Silent {GHOST_DAYS}+ days (mark ghosted, keep the row):")
        print("".join(f"  - {s}\n" for s in stale), end="")
    due = []
    for r in rows:
        if r["status"] not in TERMINAL and r.get("next_date"):
            d = parse_day(r["next_date"], f"{r['company']} next_date")
            if d and d <= today:
                due.append(f"{r['company']} / {r['role']}: {r.get('next_action') or 'no action noted'} (due {d})")
    if due:
        print("Next action due:")
        print("".join(f"  - {s}\n" for s in due), end="")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new", help="start an application (default when no subcommand is given)")
    n.add_argument("--company", required=True)
    n.add_argument("--role", required=True, help="exact job title from the ad")
    n.add_argument("--contact", help="hiring manager name (default: Hiring team)")
    n.add_argument("--ref", help="job reference")
    n.add_argument("--url", help="link to the ad")
    n.add_argument("--source", help="LinkedIn, recruiter, referral and so on")
    n.add_argument("--variant", default="default", help="CV variant from cv.yaml")
    n.add_argument("--ad", help="local .md, .txt or .pdf copy of the job ad")
    n.add_argument("--themes", help="comma separated proof bank themes to keep")
    n.add_argument("--keep-guidance", action="store_true", help="keep the template's guidance text")
    n.add_argument("--no-track", action="store_true", help="do not add a tracker row")
    n.add_argument("--track", action="store_true", help=argparse.SUPPRESS)
    n.add_argument("--force", action="store_true", help="overwrite the folder or allow a duplicate row")
    n.add_argument("--dry-run", action="store_true", help="show what would happen, write nothing")
    s = sub.add_parser("send", help=f"render the signed letter PDF, build and check the CV, archive it as {CV_MD} and mark the application applied")
    s.add_argument("app", help="folder path or slug, e.g. acme-robotics-platform-engineer")
    s.add_argument("--force", action="store_true", help="send with placeholders left, or send again")
    s.add_argument("--skip-fact-check", action="store_true", help="send even if the letter has figures the CV lacks")
    s.add_argument("--dry-run", action="store_true", help="show what would happen, build and write nothing")
    p = sub.add_parser("pdf", help=f"render cover-letter.md to {LETTER_PDF} in the application folder")
    p.add_argument("app", help="folder path or slug, e.g. acme-robotics-platform-engineer")
    p.add_argument("--unsigned", action="store_true", help="leave the signature space blank (drafts, wet ink)")
    c = sub.add_parser("check", help="check the letter's figures and tools against cv.yaml and the proof bank")
    c.add_argument("app", help="folder path or slug, e.g. acme-robotics-platform-engineer")
    sub.add_parser("list", help="list applications from the tracker")
    st = sub.add_parser("stats", help="status counts, reply rate per CV variant, silent and due applications")
    st.add_argument("--today", help=argparse.SUPPRESS)
    argv = sys.argv[1:]
    if not argv or argv[0] not in ("new", "send", "pdf", "check", "list", "stats", "-h", "--help"):
        argv = ["new", *argv]
    args = ap.parse_args(argv)
    {"new": cmd_new, "send": cmd_send, "pdf": cmd_pdf, "check": cmd_check,
     "list": cmd_list, "stats": cmd_stats}[args.cmd](args)


if __name__ == "__main__":
    main()
