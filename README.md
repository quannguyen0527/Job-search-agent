# job-search-agent

A local multi-agent assistant for a new-grad software engineering job search that needs **visa
sponsorship**. It runs five agents on the [Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk)
(Python), each with one job, handing work to each other through a SQLite database.

**Nothing is ever submitted or sent for you.** No agent has a tool that can submit an application,
send an email or open a browser. Two approval gates are enforced in code (`jsa/db.py`), so only
you can approve a job or an application.

```
                        ┌──────────── data/jsa.db (jobs.status) ────────────┐
 jsa find / jsa add ──► found ─Finder─► screened ─Researcher─► researched
                                                                   │
                                          GATE 1: jsa approve <id> ▼
 ready_for_review ◄─Applier─ prepped ◄─Interview prep─ drafted ◄─CV builder─ approved
        │
        ▼ GATE 2: jsa approve <id>
 submit_approved ──► you submit it yourself ──► jsa mark <id> applied ──► interviewing / offer
```

| Agent | Model | Tools | Writes |
|---|---|---|---|
| **Finder** | `claude-haiku-5-5` | none (fetching is plain Python against official ATS APIs) | `posting.json`, `screen.json` |
| **Researcher** | `claude-sonnet-5-5` | WebSearch, WebFetch (read-only) | `research.md`, `requirements.json` |
| **CV builder** (Project Planner + CV writer) | `claude-opus-5-5` | none | `projects/*.md`, `cv.tex`, `cv.md`, `cover_letter.md`, `learning_plan.md`, `verify_report.md` |
| **Interview prep** | `claude-sonnet-5-5` | none | `interview_prep.md` |
| **Applier** | `claude-haiku-5-5` | none | `application/` packet + follow-up email *draft* |

Everything for a job lands in `jobs/<job-id>/`.

## Setup

Requires Python 3.10+.

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows (macOS/Linux: source .venv/bin/activate)
pip install -e ".[dev]"
```

The Agent SDK ships with its own Claude Code CLI. Sign it in once with `jsa login`, or set
`ANTHROPIC_API_KEY` instead (see `.env.example`). Until one of those is done, every agent stops
with "Claude isn't signed in".

Optional: install [tectonic](https://tectonic-typesetting.github.io/) to get `cv.pdf` automatically.
Without it you get `cv.tex`; paste that into Overleaf.

## Run it end to end on the sample posting

```bash
jsa intake                              # interview: builds data/profile.yaml from your real info
jsa add samples/sample_posting.md       # a fictional posting, for trying it out
jsa run                                 # Finder + Researcher, then stops at gate 1
jsa status
jsa approve <job-id>                    # gate 1: yes, tailor for this job
jsa run <job-id>                        # Project Planner, CV, interview prep, packet; stops at gate 2
# review jobs/<job-id>/  (cv.tex, cover_letter.md, interview_prep.md, application/README.md)
jsa approve <job-id>                    # gate 2: packet approved; prints the apply link
# ...you submit it yourself...
jsa mark <job-id> applied               # starts the follow-up clock (10 days)
```

To try it without your own profile first, point it at the test profile:

```bash
set JSA_HOME=%TEMP%\jsa-demo
set JSA_PROFILE=tests\fixtures\test_profile.yaml
```

## Finding real jobs that sponsor

```bash
jsa find --companies 10 --per-company 3 --dry-run   # look first
jsa find --companies 10                             # save them, then `jsa run`
jsa find --only stripe,ramp
jsa add https://job-boards.greenhouse.io/<company>/jobs/<id>   # one posting by URL
```

How it works:
1. **Companies**: `data/company_boards.yaml` lists 82 tech employers with their official
   Greenhouse / Lever / Ashby job-board slugs (each checked against the live API). Add your own.
2. **H-1B data (recommended)**: download the free CSV from the
   [USCIS H-1B Employer Data Hub](https://www.uscis.gov/tools/reports-and-studies/h-1b-employer-data-hub)
   and run `jsa import-h1b <file.csv>`. The Finder then searches the biggest sponsors first and skips
   companies with no approvals.
3. **Postings**: fetched only through the public ATS JSON APIs (no HTML scraping, about 1 request
   per second), filtered to entry-level / new-grad US software roles.
4. **Sponsorship check**: rules (`jsa/sources/sponsorship.py`) drop any posting that says "no
   sponsorship", "must be a U.S. citizen", "security clearance" and so on. The Finder's model labels the
   rest `sponsors` or `unclear` and scores fit. `unclear` jobs are kept and flagged, so check them.

## One targeted CV per job

`data/profile.yaml` is your **full pool**: every skill, role, project and story you have. Each CV is
a **targeted subset** for one job description. It keeps only the matching skills (at most 6 per
category, using the posting's wording), the most relevant bullets and the 1-2 best projects, so the
CV isn't a keyword dump. List everything you know in `jsa intake`, and each CV picks from it.

## Companies' own career sites

Big employers that don't use Greenhouse/Lever/Ashby are read from their own career sites, listed
under `career_sites:` in `data/company_boards.yaml`: Amazon (amazon.jobs) and Workday sites
(Salesforce, Capital One, and others). These have no official API. The Finder reads only the JSON
their own pages load, checks `robots.txt` on every run, waits between requests, and backs off on
"429 Too Many Requests". A site whose rules forbid it, or can't be read, is skipped. Google and
Netflix forbid it, so add their jobs with `jsa add <url>`.

## The honesty rules (how "99% match" works)

You asked for one CV per job, built around 1-2 big projects that match it as closely as possible,
including projects you haven't built yet. The system does that without lying on your resume:

- **Project Planner** designs 1-2 projects per job that cover its requirements, with stack, MVP scope,
  weekly milestones and ready-made resume bullets (using `[X%]` placeholders for numbers you'll measure).
  They're saved as `jobs/<id>/projects/<project-id>.md`: build specs for you.
- Until you build one, it can appear on the CV only as **"(In Progress)"** with "Building…" bullets
  and no results claimed. When it's done: `jsa project done <project-id> --repo <url>`, add the
  real bullets to `data/profile.yaml`, then `jsa redraft <job-id>` and `jsa run <job-id>`.
- Skills the job wants that you don't have go into `learning_plan.md`, not on the Skills line. Learned
  one? `jsa skill add "Docker" --category tools`.
- `jsa/verify.py` checks every CV before it's saved. Each bullet must cite a profile entry, numbers
  must come from your profile, unbuilt projects can't claim results, and skills must be ones you know.
  If the CV builder breaks a rule twice, the job goes to `needs_attention` with `verify_report.md`.

## Code-only CV checks (no AI)

`jsa check [job] [--rebuild]` runs three checks on each CV, and the CV builder and `jsa tailor`
run them after every draft and feed the fixes back:

- **ATS keyword score** (`ats_score.md`): posting keywords on the CV (40%), skills you know that the
  posting wants (20%), the job title in the headline (15%), contact and sections (15%), one date format (10%). Missing keywords are split
  into *injectable* (in your profile, safe to add) and *not in profile* (learning plan only).
- **PDF parse check** (`ats_check.md`): reads `cv.pdf` back with pdfminer, as an ATS would, and checks
  for readable text, unreadable glyphs, columns, contact details, headings, reading order and how much
  of the CV comes back out.
- **Writing check** (`writing.md`): weak openers, em dashes, AI-sounding words, first person, long
  bullets and repeated openers.

**ATS reviewer** (`jsa/agents/ats_reviewer.py`, Sonnet): runs after the CV writer, and on its own with
`jsa review <job>`. It first fixes the headline and Skills line in code, then revises bullets to use the
posting's exact words where your profile backs them, until the ATS score reaches 85 (`--ats-target`).
Every revision must pass `verify.py` and raise the score, or it is dropped. It never adds a keyword
that isn't in your profile; when those cap the score, `ats_review.md` lists them as a learning plan.

`verify.py` also blocks any bullet that names a tool or acronym that its cited sources and your
known skills don't contain.

These checks are adapted from [Resume-Matcher](https://github.com/srbhr/Resume-Matcher)
(Apache License 2.0).

## Commands

| Command | What it does |
|---|---|
| `jsa intake` | Interview → `data/profile.yaml` (Jake's-template sections + behavioral stories) |
| `jsa find` | Finder: search sponsor companies' boards |
| `jsa add <file\|url>` | Add one posting |
| `jsa run [job]` | Move jobs forward until they need you |
| `jsa status [--all]` / `jsa show <job>` | Pipeline table / one job's history and files |
| `jsa approve <job>` | Gate 1 (after research) or gate 2 (packet) |
| `jsa reject <job>` / `jsa redraft <job>` | Drop a job / send it back to the CV builder |
| `jsa mark <job> applied\|interviewing\|offer\|closed` | Track what happened |
| `jsa project list\|start\|done` | Planned portfolio projects |
| `jsa check [job] [--rebuild]` | Code-only checks: ATS keyword score, PDF parse check, writing check |
| `jsa review <job> [--ats-target 85]` | ATS reviewer: honest keyword revisions until the ATS score reaches the target |
| `jsa skill add <name>` | Add a skill you've learned |
| `jsa import-h1b <csv>` | Load USCIS H-1B employer data |

Job ids can be shortened to any unique prefix.

## Project layout

```
jsa/
  cli.py          commands
  pipeline.py     orchestrator: status -> agent, stops at gates
  db.py           SQLite store + allowed transitions (the approval gates)
  llm.py          Claude Agent SDK wrapper: per-agent model, tools, JSON schema
  schemas.py      structured output schema for each agent
  verify.py       CV honesty checker
  render.py       Jake's template (templates/jake.tex.j2) + Markdown rendering
  intake.py       profile interview
  agents/         finder, researcher, cv_builder, interview_prep, applier
  prompts/        one system prompt per agent
  sources/        ats.py (Greenhouse/Lever/Ashby), sponsorship.py, h1b.py, manual.py
data/company_boards.yaml   companies + ATS slugs
samples/sample_posting.md  fictional posting for the demo
tests/                     offline tests (JSA_BACKEND=fake); fixtures/test_profile.yaml is fictional
```

## Tests

```bash
pytest
```

The tests run offline with canned agent responses. They cover the gate enforcement, the sponsorship rules,
the honesty checker, the ATS parsers, the code-only CV checks and the full pipeline on the sample posting.

## Privacy

`data/profile.yaml`, `data/jsa.db` and `jobs/` are git-ignored, so your personal data stays on your
machine. The agents send your profile and the postings to Claude to do their work.

## Credits

The resume layout is based on [Jake Gutierrez's resume template](https://github.com/jakegut/resume)
(MIT License).
