#!/usr/bin/env bash
set -euo pipefail
set +x
# Regenerates the README screenshots in docs/images/ from the example data.
# Run from the root of the repo: ./scripts/screenshots.sh
# Needs uv, Playwright's Chromium, pdftoppm and pdfinfo (poppler-utils).

if [ ! -f build.py ] || [ ! -f letter_pdf.py ] || [ ! -f cv.yaml ]; then
  echo "error: run this from the repo root (build.py, letter_pdf.py and cv.yaml not found here)" >&2
  exit 1
fi
for tool in pdftoppm pdfinfo uv; do
  command -v "${tool}" >/dev/null || { echo "error: ${tool} not found (pdftoppm and pdfinfo come with poppler-utils)" >&2; exit 1; }
done

OFFICE="examples/office-administrator/cv.yaml"
DPI=110
IMAGES="docs/images"
TMP="$(mktemp -d)"
trap 'rm -rf "${TMP}"' EXIT

# build DATAFILE: build its default variant and print the PDF path.
build() {
  local log="${TMP}/build.log" pdf
  if ! uv run --script build.py --file "$1" >"${log}" 2>&1; then
    cat "${log}" >&2
    echo "error: build failed for $1" >&2
    exit 1
  fi
  # build.py reports "<stem>.pdf: N page(s)" once the PDF passes its checks.
  pdf="$(sed -n 's/^\([^ ]*\.pdf\): [0-9]* page(s)$/\1/p' "${log}" | tail -n 1)"
  if [ -z "${pdf}" ] || [ ! -f "out/${pdf}" ]; then
    cat "${log}" >&2
    echo "error: no PDF reported for $1" >&2
    exit 1
  fi
  echo "out/${pdf}"
}

pages() {
  pdfinfo "$1" | sed -n 's/^Pages: *//p'
}

# shot PDF PAGE NAME: one page to docs/images/NAME.png.
shot() {
  pdftoppm -png -r "${DPI}" -f "$2" -l "$2" -singlefile "$1" "${IMAGES}/$3"
  echo "wrote ${IMAGES}/$3.png"
}

[ -f "${OFFICE}" ] || { echo "error: ${OFFICE} not found" >&2; exit 1; }
letters=(applications/*/cover-letter.md)
if [ ! -f "${letters[0]}" ]; then
  echo "error: no applications/*/cover-letter.md to render" >&2
  exit 1
fi
mkdir -p "${IMAGES}"

cv_pdf="$(build cv.yaml)"
[ "$(pages "${cv_pdf}")" -ge 2 ] || { echo "error: ${cv_pdf} has fewer than 2 pages" >&2; exit 1; }
shot "${cv_pdf}" 1 cv-linux-sysadmin-page1
shot "${cv_pdf}" 2 cv-linux-sysadmin-page2

office_pdf="$(build "${OFFICE}")"
shot "${office_pdf}" 1 cv-office-admin-page1

# The letter goes to a temp file, never into the application folder.
uv run --script letter_pdf.py "${letters[0]}" -o "${TMP}/cover-letter.pdf" >/dev/null
shot "${TMP}/cover-letter.pdf" 1 cover-letter
