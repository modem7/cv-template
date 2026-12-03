@AGENTS.md

## Tailoring the CV to a job ad

For "tailor my CV to this job ad" requests, put the result in `cv.yaml` as a new block under `variants` (title, tagline, summary, `skill_order`, `emphasise_tags`), then run `./build.sh --variant <name>`.

- Never invent experience. Ask about work the CV does not mention.
- Report gaps against the ad honestly instead of padding the CV to cover them.
- Optional: the [`resume-tailoring` skill](https://github.com/varunr89/resume-tailoring-skill) guides this process. Do not let it write a standalone DOCX or PDF.
