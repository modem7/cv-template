# CV as code

**Keep your CV in one YAML file. Get a polished Word, PDF, Markdown and plain text CV from it, tailor it per job, and track every application, all from your own repository.**

[![build](https://github.com/modem7/cv-template/actions/workflows/build.yml/badge.svg)](https://github.com/modem7/cv-template/actions/workflows/build.yml)
[![licence: MIT](https://img.shields.io/badge/licence-MIT-blue.svg)](LICENSE)
[![use this template](https://img.shields.io/badge/-use%20this%20template-2ea44f)](https://github.com/modem7/cv-template/generate)
[![Built with Claude](https://img.shields.io/badge/built%20with-Claude-D97757?logo=claude&logoColor=white)](https://claude.com/claude-code)

<p align="center">
  <img src="docs/images/cv-linux-sysadmin-page1.png" width="32%" alt="Page one of the example Linux administrator CV">
  <img src="docs/images/cv-office-admin-page1.png" width="32%" alt="Page one of the example office administrator CV">
  <img src="docs/images/cover-letter.png" width="32%" alt="The example signed cover letter">
</p>

Every name, employer and number in this repository is fictional.

## Make a CV in your browser

**[cv.modem7.com](https://cv.modem7.com)**: fill in a form and download your CV. Nothing to install, no Git and no YAML.

| Feature | Detail |
| --- | --- |
| Downloads | PDF, Word, plain text and Markdown, built by the same `build.py` as this repository |
| Preview | Shows your CV as you type, split into pages. Anything past page two is tinted red, with about how many lines to cut. Page breaks are an estimate |
| Example | "Try an example" fills the form with a made-up CV |
| LinkedIn | "Use a LinkedIn PDF" fills the form from your profile's "Save to PDF" file (LinkedIn set to English). Check what it filled. Only your "Top Skills" are in that file, so add the others |
| Saved files | "Save my details" gives you a file such as `Jane_Doe_CV.yaml`. Open it later to carry on, or rename it to `cv.yaml` for the template below |
| Private | Your details stay in your browser and are not uploaded. The page saves a draft on your computer, and "Clear everything" removes it |
| PDF | Choose "Save as PDF" in the print window and turn off "Headers and footers" |
| Best on | A desktop or laptop. Phones are not fully supported |

![The form with the example filled in, and the preview beside it](docs/images/web-form.png)

The form covers a single CV. For tailored variants, cover letters and application tracking, use the template below.

### Start in the browser, carry on in your own repository

The form is also the quickest way to write your `cv.yaml` for this template.

1. Fill in the form, or start it from your LinkedIn PDF, and click **Save my details**.
2. Click [Use this template](https://github.com/modem7/cv-template/generate) and choose **Private**.
3. Rename the saved file to `cv.yaml` and upload it to your new repository, replacing the example (**Add file**, then **Upload files**).
4. Open the run under the **Actions** tab and download `cv`. The build fails if your CV runs over two pages or leaves a line or heading stranded at a page break, and the run log says which.

From then on, edit `cv.yaml` in your repository. The form can still open it with "Open a saved file".

## Why

Editing a CV in a word processor means fighting the layout, losing track of which version you sent, and rewriting the same paragraphs for each job. Here your content is data. The layout is generated, checked and repeatable, and Git remembers every version.

It suits anyone comfortable editing a text file, technical or not. The examples cover a [Linux systems administrator](cv.yaml) and an [office administrator](examples/office-administrator/cv.yaml).

## What it can do

| Capability | Detail |
| --- | --- |
| One source of truth | Edit `cv.yaml`. Never touch the layout |
| Four formats | DOCX, PDF, Markdown and plain text from one build |
| Applicant tracking system friendly | One column, standard headings, no tables, images or text boxes |
| Tailored variants | Change title and summary, reorder skills and float the most relevant bullets, per job |
| Layout checks | The build fails over two A4 pages, or when the PDF leaves a widow or orphan |
| Content checks | Warns about em dashes, inconsistent full stops and untagged bullets |
| Rename sections | `section_titles` turns "Open Source & Homelab" into whatever suits you |
| Cover letters | Generated from a template, with proof points ranked against the job ad |
| Gap hints | Points out common technology terms in the ad that your CV never mentions |
| Signed PDF letters | One page, with your signature image or space for a pen |
| Application tracker | A CSV that any spreadsheet opens, plus an archive of exactly what you sent |
| CI and releases | GitHub Actions builds every variant, and a `v*` tag publishes the files |
| AI assistant ready | `AGENTS.md` and `CLAUDE.md` tell coding agents the rules, starting with "never invent experience" |

## How it works

![cv.yaml is built into Word, PDF, Markdown and text, then checked](docs/images/diagram-build-pipeline.png)

## Quick start

**1. Make your own copy, and make it private.** Click [Use this template](https://github.com/modem7/cv-template/generate) and choose **Private**. Your CV, signature, contacts and salary notes will live in it.

![Use the template, edit in your private repository, and let GitHub Actions build and release](docs/images/diagram-template-flow.png)

**2. Install the tools.** You need [uv](https://docs.astral.sh/uv/), which fetches Python and the libraries for you, and `poppler-utils` for the page checks. On Ubuntu:

```bash
sudo apt-get install -y poppler-utils fonts-crosextra-carlito
```

```bash
uvx playwright@1.66.1 install --with-deps chromium
```

On macOS use `brew install poppler`. On Windows use WSL.

**3. Build the example.**

```bash
./build.sh
```

The files appear in `out/`.

**4. Make it yours.** Replace the contents of `cv.yaml` and run the build again.

Nothing to install? Edit `cv.yaml` on GitHub, then download the built files from the run under the **Actions** tab.

## Writing your CV

```yaml
experience:
  - company: Northwind Hosting
    location: Exampleton / Hybrid
    role: Linux Systems Administrator
    start: "2022"
    end: Present
    bullets:
      - text: Replaced a manual build checklist with Ansible roles, cutting a new server build from about three hours to 20 minutes.
        tags: [iac, linux]
```

| To change | Edit in `cv.yaml` |
| --- | --- |
| New job | Add an entry at the top of `experience` |
| New achievement | Add a bullet with `tags`. Say what you did and what it achieved |
| Skill or certificate | `skills` group `items`, or `education` |
| Section heading | `section_titles` (keys: `summary`, `skills`, `experience`, `projects`, `education`, `volunteering`, `languages`) |
| Optional sections | Leave out `projects`, `volunteering` or `languages` to hide them |

## Tailoring to a job

Add a block under `variants`:

```yaml
variants:
  platform:
    title: Platform Engineer
    skill_order: ["Automation & IaC", "CI/CD & Containers"]
    emphasise_tags: [iac, cicd]
```

```bash
./build.sh --variant platform
```

```bash
./build.sh --all
```

## Cover letters and applications

![A job ad becomes a draft, you edit it, then send and track it](docs/images/diagram-application-workflow.png)

Save the ad as a text file, then:

```bash
./letter.sh new --company "Brightwater Analytics" --role "Platform Engineer" --ad ad.md --variant platform
```

This creates a folder in `applications/`, picks the best rows from the proof bank in [`cover-letter/TEMPLATE.md`](cover-letter/TEMPLATE.md), prints a keyword fit score out of 5 (a count of the ad's technical terms that your CV has, not a judgement), lists possible gaps and adds a `draft` row to the [tracker](tracker/README.md). It also saves `CV.md`, a draft copy of the chosen variant, so you can see which CV the application uses. Fill in the placeholders and preview:

```bash
./letter.sh pdf <folder> --unsigned
```

Check the letter only claims what you can back up. It lists figures that `cv.yaml` and the proof bank do not have, and tools your CV does not mention:

```bash
./letter.sh check <folder>
```

When you are happy, render the signed letter, archive the CV you sent as `CV.md` (rebuilt fresh, so a one-off edit to `cv.yaml` is captured) and mark it applied:

```bash
./letter.sh send <folder>
```

```bash
./letter.sh list    # one line per application
./letter.sh stats   # status counts, reply rate per CV variant and source, silent and due rows
```

There is a worked example in [`applications/`](applications/). Before sending anything signed, replace the sample [`cover-letter/signature.png`](cover-letter/signature.png) with your own: a dark signature on white, cropped fairly tight.

## The examples

| Example | Where | Try it |
| --- | --- | --- |
| Linux systems administrator | `cv.yaml` (variants `platform`, `security`) | `./build.sh --all` |
| Office administrator | `examples/office-administrator/` (variant `service-desk`) | `./build.sh --file examples/office-administrator/cv.yaml --all` |

To start from the office administrator, copy its `cv.yaml` over the root one and its `TEMPLATE.md` over `cover-letter/TEMPLATE.md`. Then delete the example application and its tracker row.

## Releases

Push a tag and GitHub Actions builds the CV and attaches the files to a release:

```bash
git tag v1.0.0
```

```bash
git push origin v1.0.0
```

## Repository layout

| Path | Purpose |
| --- | --- |
| `cv.yaml` | Your content, skills and variants |
| `build.py`, `build.sh` | Generator and checks |
| `new_letter.py`, `letter.sh` | Applications: `new`, `pdf`, `check`, `send`, `list`, `stats` |
| `letter_pdf.py` | Renders a cover letter to a one-page PDF |
| `cover-letter/` | Letter template, proof bank and signature |
| `applications/`, `tracker/` | What you sent, and where each application stands |
| `examples/` | Further example people |
| `web/` | The browser form and its tests |
| `.github/workflows/pages.yml` | Deploys the form from this repository. It is skipped in copies |
| `.github/workflows/build.yml` | CI build and release |
| `scripts/screenshots.sh` | Regenerates the CV and cover letter images in this README |
| `docs/` | README images, and the HTML sources of the diagrams |

## Keeping your details safe

- Keep your copy **private**. Git history keeps everything you ever commit.
- Put a town on your CV, not a street address. Leave off your date of birth and photo.
- The signature image is only embedded in letters you render signed.

## Contributing

This repository is generated from a private working copy, so changes made here directly are overwritten at the next sync. Please [open an issue](https://github.com/modem7/cv-template/issues) with your suggestion or patch.

## Licence

[MIT](LICENSE). Your CV content is yours.
