# Application tracker

One row per application in `applications.csv`. It opens in any spreadsheet and is plain
text, so agents can read and update it too.

## Columns

| Column | What goes in it |
| --- | --- |
| `date_applied` | `YYYY-MM-DD`. The draft date until `./letter.sh send` sets the send date |
| `company`, `role` | As written in the ad |
| `url` | Link to the ad (ads disappear, so paste key requirements into `notes`) |
| `source` | LinkedIn, recruiter, referral, company site and so on |
| `variant` | The CV variant sent: `default`, `platform`, `security` or a new one from `cv.yaml` |
| `folder` | The application folder in `applications/` (letter, ad, `CV.md` sent, `meta.yaml`) |
| `status` | One of the values below |
| `contact` | Name and email of the recruiter or hiring manager |
| `next_action`, `next_date` | The single next step and its date |
| `salary` | Advertised range or the figure discussed |
| `notes` | Gaps against the ad, interview questions asked, lessons |
| `furthest` | Optional. The furthest status reached, filled in when a row moves to `rejected`, `withdrawn` or `ghosted` |

## Status values

`draft`, `applied`, `acknowledged`, `screening`, `interview`, `technical`, `offer`, `accepted`,
`rejected`, `withdrawn`, `ghosted`

`draft` means prepared but not yet sent. `./letter.sh send` moves it to `applied`.

Mark `ghosted` after 3 weeks of silence, and keep the row. The pattern across variants shows
which version of the CV is working.

## Habits that make it useful

- `./letter.sh new` adds the row as `draft`, and `./letter.sh send` marks it `applied`. Edit the other columns by hand as things progress.
- When a row moves to `rejected`, `withdrawn` or `ghosted`, put how far it got in `furthest` (for example `interview`), so `stats` still counts it.
- `./letter.sh new` warns if you have a row for the same company and role from the last 60 days.
- `./letter.sh stats` shows reply rate per CV variant and per source, rows silent for 21 days (mark them `ghosted`) and next actions that are due.
- Fill `next_date` every time, and check the file once a week for rows that are due.
- Quote any field that contains a comma.
- Keep your copy private, because the file holds contacts and salary figures.
