# CLAUDE.md: working on job-search-agent

## Start here
1. If `HANDOFF.md` exists (local only, git-ignored), read it first: it holds the live pipeline state,
   the user's decisions and what is waiting on them. Don't re-ask anything it answers.
2. `jsa status` shows the pipeline; `jsa check` shows the code-only CV scores.
3. Before you stop or run out of context: update `HANDOFF.md`, run `pytest`, commit and push code.

## Hard rules
- Never submit an application, send an email/message or enter credentials without the user's
  explicit approval for that one action. Flow: fill the form, show it, wait for "submit".
  Work-authorization, visa, legal name and demographic answers are always the user's to give.
- Never invent experience. `jsa/verify.py` is the gate; don't weaken it to raise a score.
  Skills the user says they know go in `data/profile.yaml` (`skills.known`), never straight on a CV.
- Don't scrape against robots.txt (Google, Netflix and Snap disallow it). Prefer official ATS APIs.
- Never commit or push personal data: `data/profile.yaml`, `data/jsa.db`, `jobs/`, `HANDOFF.md`
  are git-ignored. Keep it that way.
- Check eligibility before filling a form: internships usually require current enrollment
  ("currently pursuing a degree"), and some companies cap applications (Waymo: 5 per 60 days).

## How to work efficiently here
- Python: `.venv/Scripts/python.exe`, CLI: `.venv/Scripts/jsa.exe`. Tests: `pytest` (offline, fake LLM).
- Long agent runs (`jsa tailor`, `jsa batch`, `jsa run`) take minutes and spend Claude usage:
  run them in the background, try one job first, measure, then the rest.
- Measure with code, not by eye: `jsa check [job] [--rebuild]` writes `ats_score.md` (keyword score,
  injectable keywords), `ats_check.md` (how pdfminer reads cv.pdf) and `writing.md` per job.
  The AI score (`jsa score`) is in `score.md`. Compare before/after numbers when changing anything.
- Editing files: use the Edit tool. Don't write Python source through a bash heredoc that contains
  `\b`, `\x..` or other escapes inside a normal (non-raw) string: they turn into control characters.
  Files use CRLF on Windows; Edit handles that, naive `str.replace` on "\n" may not.
- A PDF open in Acrobat is locked: close the viewer (`CloseMainWindow`) before rebuilding `cv.pdf`.
- PDFs are printed by headless Edge from `render.render_html`. Keep one right-aligned item per entry
  line, or ATS extractors read dates under the wrong section (`jsa check` catches it).
- `gh` is not logged in; `git push` works through Git Credential Manager.

## Map
- `jsa/agents/`: finder, researcher, cv_builder (planner + writer), applier, interview_prep, scorer.
- `jsa/prompts/*.md`: one system prompt per agent. `jsa/schemas.py`: their JSON outputs.
- `jsa/db.py`: SQLite + allowed status transitions (the approval gates).
- `jsa/verify.py`: honesty rules. `jsa/writing.py`, `jsa/ats_score.py`, `jsa/ats_check.py`,
  `jsa/quality.py`: code-only checks (adapted from Resume-Matcher, Apache-2.0).
- `jsa/render.py` + `jsa/templates/jake.tex.j2`: Jake's template (LaTeX, Markdown, HTML/PDF).
- `jsa/sources/`: ATS APIs, career sites (robots.txt-gated), sponsorship rules, H-1B data.

## The user
- Talk to them in Vietnamese. Keep replies short and concrete; they act on numbers and lists.
- They want the highest honest match per job and interviews. They're open to internships.
