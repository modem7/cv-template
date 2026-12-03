# Cover letter template

Run `./letter.sh new --company ... --role ...` to create `applications/<date>-<company>-<role>/cover-letter.md` from this file, fill in every
`{{placeholder}}`, then delete the guidance lines (the ones starting with `>`).
Aim for one page, 250 to 350 words.

Jack Turner
jack.turner@example.com | 07700 900123 | Exampleton, UK
linkedin.com/in/jack-turner-example | github.com/jack-turner-example

{{date}}

{{hiring manager name, or "Hiring team"}}
{{company}}

**Application for {{exact job title}}{{ (reference {{ref}}) }}**

Dear {{name, or "Hiring team"}},

> Paragraph 1 (2 to 3 sentences). Why this role at this company. Name something specific
> from their product, mission or engineering blog that a different company could not use.
> State the role and your current position in one line.

{{Specific reason this company, then: "I am a Linux systems administrator at Northwind Hosting, and ..."}}

> Paragraph 2 (3 to 4 sentences). The two or three strongest matches to the ad. Mirror its
> own words, but only for work you have really done. Each claim carries a result or a fact
> that can be checked. Pick from the proof bank below.

{{Match 1 with outcome. Match 2 with outcome. Match 3 if space allows.}}

> Paragraph 3 (2 to 3 sentences). One gap the ad asks for that you do not fully cover, said
> plainly, plus how you would close it. Delete this paragraph if there is no real gap.

{{Honest gap and plan.}}

> Paragraph 4 (1 to 2 sentences). Practical close: availability, location or remote
> preference, and a direct invitation to talk.

{{"I am based in Exampleton, can start after one month's notice and would welcome a conversation about ..."}}

> The generator leaves four blank lines between the sign-off and the name for a wet-ink signature.

Yours sincerely,
Jack Turner

---

## Proof bank

Facts you can reuse. `./letter.sh new --ad ad.md` ranks these rows against the job ad.
Every item must be true and backed up by the CV.

| Theme | Fact | Use when the ad wants |
| --- | --- | --- |
| Automation | Replaced a manual build checklist with Ansible roles, cutting a server build from about three hours to 20 minutes | Ansible, automation, IaC, provisioning |
| Patching | Raised hosts patched within 14 days from 60% to 97% with a staged, automated schedule | Security, compliance, patch management |
| Monitoring | Introduced Prometheus and Grafana dashboards with alerts tied to runbooks | Observability, monitoring, on-call, reliability |
| CI/CD | Built GitLab CI pipelines that lint and test Ansible changes before production | Pipelines, GitLab, testing, DevOps |
| Containers | Containerised three internal web applications with Docker Compose, with repeatable upgrades and rollback | Docker, containers, deployment |
| Support | Resolved first and second line tickets for 120 staff and cut new laptop setup to under two hours | Support, service desk, onboarding |
| Teamwork | Mentor a junior administrator and volunteer at a weekly code club | Mentoring, culture fit |

## Checklist before sending

- [ ] Names the company and role correctly, and the contact name is spelled right
- [ ] Opening could not be sent to any other employer
- [ ] Every claim is true and can be backed up in an interview
- [ ] The CV variant matches the ad (`./build.sh --variant <name>`)
- [ ] Gap addressed or deliberately left out
- [ ] Under one page, read aloud once
- [ ] Sent with `./letter.sh send <folder>`, which archives the CV as `CV.md` and marks the tracker row `applied`
