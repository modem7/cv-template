# AGENTS.md

A CV as code. `cv.yaml` is the single source of truth; everything in `out/` is generated.

A `cv.yaml` saved by the web form at cv.modem7.com ("Save my details") can replace the one here as it is.

## Commands

```bash
./build.sh                       # default CV: DOCX, PDF, MD, TXT into out/
./build.sh --variant platform    # one tailored variant
./build.sh --all                 # every variant
./build.sh --file examples/office-administrator/cv.yaml
./build.sh --no-pdf              # skip the PDF render
./build.sh --check               # validate only
./letter.sh new --company X --role Y [--ad ad.md]   # draft letter, draft CV.md + tracker row
./letter.sh pdf <folder> [--unsigned]  # render Cover-letter.pdf (signed by default)
./letter.sh send <folder>        # render signed letter PDF, archive CV.md, mark applied
./letter.sh check <folder>  # letter's figures and tools vs cv.yaml and the proof bank
./letter.sh stats             # status counts, reply rate per variant and source, silent and due rows
./letter.sh list                 # tracker summary
```

`build.sh` runs `build.py` through `uv run --script`, so there is no virtualenv to set up. The PDF needs Playwright's headless Chromium and `poppler-utils`.

## Rules for editing the CV

- **Truth first.** Never invent a role, tool, metric or qualification. Reword and reorder what is true. If a number is missing, leave it out and ask the owner.
- **Edit `cv.yaml` only.** Do not hand-edit anything in `out/`.
- **Two pages maximum.** The build fails over two pages, and on a widow or orphan in the PDF. Run `./build.sh --all` after any content change, because a bullet that fits one variant can overflow another.
- **Bullets** say what the person did and what it achieved. Start with a verb, end with a full stop, and give each a `tags` list so variants can reorder them.
- **No em dashes.** The check warns on them.
- **ATS-safe layout.** One column, no tables, images or text boxes, plain headings.
- **Personal data.** Town only, no street address, no date of birth, no photo.
- **Cover letters** follow `cover-letter/TEMPLATE.md`: specific to the company, claims taken from the proof bank only, gaps stated honestly. `letter.sh pdf` drops `>` guidance and everything after `---`, refuses placeholders and fails over one page.
- **Fact check:** run `./letter.sh check <folder>` on every letter. Every figure must be in `cv.yaml` or the proof bank, and a tool the CV lacks may appear only as a stated gap. `send` stops on an unbacked figure. Do not use `--skip-fact-check` without asking.
- **Signature:** replace the sample `cover-letter/signature.png` with your own, and only in a private repo.
- **Tracker and archive:** `letter.sh new` saves a draft `CV.md` of the chosen variant; `letter.sh send` replaces it with the CV actually sent (Markdown, built fresh) and records `cv_commit` in `meta.yaml`. Never mark a draft as sent. The files hold contacts and salary figures, so the repo must be private. `new` warns about a row for the same company and role from the last 60 days, and the optional `furthest` column records how far a closed application got (see `tracker/README.md`).

## Workflow

- Open a pull request for every change.
- CI (`.github/workflows/build.yml`) builds every variant and repeats the page checks.
- A pushed `v*` tag makes CI attach the built files to a GitHub release.
