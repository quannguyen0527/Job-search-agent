"""Command line: `jsa --help`."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from . import config, db, pipeline
from . import profile as prof

SNAPSHOT_FILES = ("cv.json", "cv.md", "cv.tex", "cv.pdf", "cover_letter.md", "score.md", "score.json",
                  "quality.json", "ats_score.md", "ats_check.md", "writing.md", "cv.html", "verify_report.md")

app = typer.Typer(help="Job search agents: Finder -> Researcher -> CV builder -> Interview prep -> Applier. "
                       "Nothing is ever submitted or sent for you.", no_args_is_help=True)
project_app = typer.Typer(help="Projects designed by the Project Planner.")
skill_app = typer.Typer(help="Skills you know (the only ones allowed on your CV).")
app.add_typer(project_app, name="project")
app.add_typer(skill_app, name="skill")
console = Console()


@app.command()
def intake() -> None:
    """Interview you and write data/profile.yaml."""
    from . import intake as intake_mod
    existing = None
    if config.profile_path().exists() and typer.confirm("A profile exists. Update it?", default=True):
        existing = prof.load()
    intake_mod.run(existing)


@app.command()
def add(source: str = typer.Argument(..., help="Posting file (.md/.txt) or URL"),
        company: Optional[str] = typer.Option(None), title: Optional[str] = typer.Option(None)) -> None:
    """Add one posting by hand (file, or Greenhouse/Lever/Ashby URL)."""
    from .sources import manual
    path = Path(source)
    posting = manual.from_file(path) if path.exists() else manual.from_url(source, company, title)
    jid, created = db.add_job(posting)
    console.print(f"{'Added' if created else 'Already tracked'}: [bold]{jid}[/bold] ({posting['title']} @ {posting['company']})")


@app.command()
def find(companies: int = typer.Option(5, help="How many companies to search"),
         per_company: int = typer.Option(3, help="Max postings kept per company"),
         only: Optional[str] = typer.Option(None, help="Comma-separated company names or slugs"),
         dry_run: bool = typer.Option(False, help="Show results without saving them")) -> None:
    """Finder: search official ATS boards of sponsor companies for new-grad SWE roles."""
    from .agents import finder
    res = finder.discover(companies, per_company, dry_run, only.split(",") if only else None)
    console.print(f"Searched: {', '.join(res['companies'])}")
    t = Table("Company", "Title", "Location", "Sponsorship")
    for p in res["kept"]:
        t.add_row(p["company"], p["title"], p.get("location") or "", p["sponsorship"])
    console.print(t)
    if res["dropped"]:
        console.print(f"[yellow]Dropped {len(res['dropped'])} posting(s) that say they don't sponsor.[/yellow]")
    for e in res["errors"]:
        console.print(f"[red]Board error:[/red] {e}")
    if not dry_run:
        console.print(f"Saved {len(res['added'])} new job(s). Next: `jsa run`")


@app.command()
def run(job: Optional[str] = typer.Argument(None, help="Job id (or unique prefix). Default: all jobs")) -> None:
    """Run every job forward until it needs you (gate 1 after research, gate 2 before submitting)."""
    prof.load()  # fail early without a profile
    results = pipeline.run_all(job, log=lambda m: console.print(m))
    for jid, status in results.items():
        hint = {db.RESEARCHED: f"review jobs/{jid}/research.md, then `jsa approve {jid}`",
                db.READY: f"review jobs/{jid}/application/, then `jsa approve {jid}`",
                db.NEEDS_ATTENTION: f"see jobs/{jid}/verify_report.md"}.get(status, "")
        console.print(f"[bold]{jid}[/bold]: {status}  {hint}")


@app.command()
def status(all_jobs: bool = typer.Option(False, "--all", help="Include dropped/rejected/closed")) -> None:
    """Show the pipeline."""
    t = Table("Id", "Company", "Title", "Status", "Fit", "Sponsorship", "Follow up")
    for j in db.list_jobs():
        if not all_jobs and j["status"] in {db.DROPPED, db.REJECTED, db.CLOSED}:
            continue
        t.add_row(j["id"], j["company"], j["title"], j["status"],
                  "" if j["fit_score"] is None else str(int(j["fit_score"])), j["sponsorship"] or "",
                  j["follow_up_due"] or "")
    console.print(t)


@app.command()
def show(job: str) -> None:
    """Show one job's history and files."""
    j = db.get_job(job)
    console.print(f"[bold]{j['title']} @ {j['company']}[/bold]  {j['status']}\n{j['url'] or ''}\n{j['notes'] or ''}")
    for e in db.events(j["id"]):
        console.print(f"  {e['ts']}  {e['from_status'] or '-'} -> {e['to_status']}  ({e['actor']}) {e['note'] or ''}")
    d = config.jobs_dir() / j["id"]
    if d.exists():
        console.print("Files: " + ", ".join(sorted(str(p.relative_to(d)) for p in d.rglob("*") if p.is_file())))


@app.command()
def approve(job: str) -> None:
    """Gate 1: approve a researched job for CV writing. Gate 2: approve a finished packet."""
    j = db.get_job(job)
    if j["status"] == db.RESEARCHED:
        db.advance(j["id"], db.APPROVED, "user", "approved for CV writing")
        console.print(f"Approved. Run `jsa run {j['id']}` to write the CV and packet.")
    elif j["status"] == db.READY:
        db.advance(j["id"], db.SUBMIT_APPROVED, "user", "packet approved")
        console.print(f"Packet approved. Submit it yourself at:\n  {j['url']}\n"
                      f"using jobs/{j['id']}/application/. Then run `jsa mark {j['id']} applied`.")
    else:
        console.print(f"[red]{j['id']} is '{j['status']}'; nothing to approve.[/red]")
        raise typer.Exit(1)


@app.command()
def reject(job: str, reason: str = typer.Option("", help="Why (kept in history)")) -> None:
    """Reject a job at any point."""
    j = db.get_job(job)
    db.advance(j["id"], db.REJECTED, "user", reason)
    console.print(f"Rejected {j['id']}.")


@app.command()
def redraft(job: str) -> None:
    """Send a job back to the CV builder (after editing your profile or finishing a project)."""
    j = db.get_job(job)
    db.advance(j["id"], db.APPROVED, "user", "redraft requested")
    console.print(f"Queued. Run `jsa run {j['id']}`.")


@app.command()
def mark(job: str, new_status: str = typer.Argument(..., help="applied | interviewing | offer | closed")) -> None:
    """Record what happened after you submitted."""
    j = db.get_job(job)
    db.advance(j["id"], new_status, "user")
    console.print(f"{j['id']} -> {new_status}")
    if new_status == db.INTERVIEWING:   # you heard back: build the interview prep now
        pipeline.run_job(j["id"], log=lambda m: console.print(m))


@app.command()
def reply(job: str,
          file: Optional[Path] = typer.Option(None, help="Saved email text from the company"),
          note: Optional[str] = typer.Option(None, help="Or a short note, e.g. 'recruiter call Friday'"),
          by: str = typer.Option("user", help="user | inbox (the Gmail check)"),
          force: bool = typer.Option(False, help="Treat it as a next step even if it doesn't look like one")) -> None:
    """Record a company's reply. A real next step (interview, OA, recruiter call) starts interview prep."""
    from . import inbox
    if by not in {"user", "inbox"}:
        raise typer.BadParameter("--by must be user or inbox")
    text = file.read_text(encoding="utf-8") if file else (note or "")
    if not text.strip():
        raise typer.BadParameter("give --file or --note")
    j = db.get_job(job)
    kind = inbox.record_reply(j["id"], text, actor=by, force=force or (by == "user" and note is not None))
    console.print(f"{j['company']}: reply classified as [bold]{kind}[/bold]")
    if kind == "next_step":
        pipeline.run_job(j["id"], log=lambda m: console.print(m))
        console.print(f"Interview prep: jobs/{j['id']}/interview_prep.md")
    elif kind == "rejection":
        console.print(f"Looks like a rejection. Close it with `jsa mark {j['id']} closed` if so.")
    else:
        console.print("No next step in it (auto-acknowledgement or unclear); nothing changed. Use --force to override.")


@app.command("applied-companies")
def applied_companies() -> None:
    """Jobs waiting on a company reply, for the Gmail check (company, job id, applied date)."""
    from . import inbox
    for j in inbox.waiting_jobs():
        console.print(f"{j['company']}\t{j['id']}\t{(j['applied_at'] or '')[:10]}\t{j['title']}")


@app.command()
def score(job: str) -> None:
    """Score a drafted CV against its posting (0-100) and list the top fixes."""
    from .agents import scorer
    j = db.get_job(job)
    res = scorer.run(j["id"])
    console.print(f"[bold]{res['score']}/100[/bold]  details: jobs/{j['id']}/score.md")
    for f in res["top_fixes"]:
        console.print(f"  - {f['fix']}" + ("" if f["fixable_now"] else "  [dim](needs new experience)[/dim]"))


@app.command()
def tailor(job: str, target: int = typer.Option(90, help="Stop once the match score reaches this"),
           rounds: int = typer.Option(3, help="Max redraft rounds"),
           fresh: bool = typer.Option(False, help="Learn from the last score but keep only new drafts"),
           ats_target: int = typer.Option(config.ATS_TARGET, help="ATS reviewer revises each draft up to this code-only score")) -> None:
    """Redraft a job's CV in a loop (draft -> score -> fix) and keep the best-scoring version.

    Running this is your approval to (re)write the CV for this job. Every draft still has to
    pass the honesty checker. It stops at gate 2 as usual; nothing is submitted.
    """
    import shutil

    from .agents import cv_builder, scorer
    j = db.get_job(job)
    out = config.jobs_dir() / j["id"]
    best: tuple[int, Path] | None = None
    feedback: list[str] | None = None

    from . import quality

    def feedback_from(res: dict) -> list[str]:
        weak = [f"{q['requirement']} (currently {q['met']})" for q in res["requirements"] if q["met"] != "full"]
        checks = quality.load(j["id"])
        return ([f["fix"] for f in res["top_fixes"] if f["fixable_now"]]
                + ["Requirements the scorer marked unmet; cover them wherever the profile supports it: "
                   + "; ".join(weak)]
                + (quality.feedback(checks) if checks else []))

    if (out / "score.json").exists():  # continue from the last scored draft
        import json
        prev = json.loads((out / "score.json").read_text(encoding="utf-8"))
        feedback = feedback_from(prev)
        keep = out / "round0"
        if keep.exists():
            shutil.rmtree(keep)
        keep.mkdir()
        for name in SNAPSHOT_FILES:
            if (out / name).exists():
                shutil.copy2(out / name, keep / name)
        if not fresh:
            best = (prev["score"], keep)
        console.print(f"Starting from the last draft: {prev['score']}/100" + (" (fresh: new drafts only)" if fresh else ""))
    for i in range(1, rounds + 1):
        if db.get_job(j["id"])["status"] != db.APPROVED:
            db.advance(j["id"], db.APPROVED, "user", f"tailor round {i}")
        status = cv_builder.run(j["id"], feedback=feedback, ats_target=ats_target)
        if status != db.DRAFTED:
            console.print(f"[red]Round {i}: CV failed the honesty check; see verify_report.md[/red]")
            break
        res = scorer.run(j["id"])
        checks = quality.load(j["id"])
        console.print(f"Round {i}: [bold]{res['score']}/100[/bold]" + (f" ({quality.summary(checks)})" if checks else ""))
        snap = out / f"round{i}"
        if snap.exists():
            shutil.rmtree(snap)
        snap.mkdir()
        for name in SNAPSHOT_FILES:
            if (out / name).exists():
                shutil.copy2(out / name, snap / name)
        if best is None or res["score"] > best[0]:
            best = (res["score"], snap)
        if res["score"] >= target:
            break
        feedback = feedback_from(res)
    if best:
        for f in best[1].iterdir():
            shutil.copy2(f, out / f.name)
        db.update_job(j["id"], fit_score=best[0])
        console.print(f"Kept the best draft: [bold]{best[0]}/100[/bold] ({best[1].name})")
        if db.get_job(j["id"])["status"] == db.NEEDS_ATTENTION:
            # A later round failed the honesty check; the kept draft passed it, so it moves on.
            db.advance(j["id"], db.APPROVED, "user", "tailor: keep the best draft")
            db.advance(j["id"], db.DRAFTED, "cv_builder", f"kept {best[1].name}, which passed the honesty check")
        pipeline.run_job(j["id"], log=lambda m: console.print(m))


@app.command()
def review(job: str, ats_target: int = typer.Option(config.ATS_TARGET, help="Stop once the ATS score reaches this"),
           rounds: int = typer.Option(3, help="Max review rounds")) -> None:
    """ATS reviewer on an existing CV: honest keyword fixes until the code-only ATS score hits the target.

    Running this is your approval to revise this job's CV. Every change must pass the honesty checker.
    """
    from . import quality, render
    from .agents import ats_reviewer, read_json, write_json
    j = db.get_job(job)
    out = db.job_dir(j["id"])
    profile = prof.load()
    req = read_json(out / "requirements.json") if (out / "requirements.json").exists() else {}
    cv, r, log = ats_reviewer.improve(j, read_json(out / "cv.json"), profile, req, target=ats_target, max_rounds=rounds)
    (out / "ats_review.md").write_text(ats_reviewer.to_markdown(log, r, ats_target), encoding="utf-8")
    write_json(out / "cv.json", cv)
    ctx = render.build_context(cv, profile, j)
    tex = out / "cv.tex"
    tex.write_text(render.render_tex(ctx), encoding="utf-8")
    (out / "cv.md").write_text(render.render_md(ctx), encoding="utf-8")
    render.build_pdf(tex, ctx)
    app_dir = out / "application"
    if app_dir.exists():
        for name in ("cv.pdf", "cv.md", "cv.tex"):
            if (out / name).exists():
                shutil.copy2(out / name, app_dir / name)
    checks = quality.run(j["id"], profile)
    for line in log:
        console.print(f"  {line}")
    console.print(f"[bold]ATS {r['score']}/100[/bold] ({quality.summary(checks)}); details: jobs/{j['id']}/ats_review.md")
    if r["score"] < ats_target:
        console.print(f"Below {ats_target}: best honest keyword match is {ats_reviewer.best_possible(r)}%. "
                      f"Not in your profile: {', '.join(r['non_injectable'][:10])}")


@app.command()
def check(job: str = typer.Argument(None, help="Job id (prefix ok); omit to check every CV ready for review"),
          rebuild: bool = typer.Option(False, help="Re-render cv.tex/cv.md/cv.pdf from cv.json first")) -> None:
    """Code-only CV checks (no AI): ATS keyword score, PDF parse check, writing check.

    Writes ats_score.md, ats_check.md and writing.md into the job folder.
    """
    from . import quality, render
    from . import profile as prof
    from .agents import read_json
    profile = prof.load()
    jobs = [db.get_job(job)] if job else db.list_jobs(db.READY)
    table = Table("Job", "AI score", "ATS keywords", "PDF parse", "Writing", "Injectable keywords")
    for j in jobs:
        out = db.job_dir(j["id"])
        if not (out / "cv.json").exists():
            continue
        if rebuild:
            ctx = render.build_context(read_json(out / "cv.json"), profile, j)
            tex = out / "cv.tex"
            tex.write_text(render.render_tex(ctx), encoding="utf-8")
            (out / "cv.md").write_text(render.render_md(ctx), encoding="utf-8")
            render.build_pdf(tex, ctx)
            app_dir = out / "application"
            if app_dir.exists():
                for name in ("cv.pdf", "cv.md", "cv.tex"):
                    if (out / name).exists():
                        shutil.copy2(out / name, app_dir / name)
        r = quality.run(j["id"], profile)
        table.add_row(f"{j['company']}: {j['title'][:38]}", str(int(j["fit_score"] or 0)),
                      str(r["ats_score"]["score"]), str(r["parse"]["score"] if r["parse"] else "n/a"),
                      str(r["writing"]["score"]), ", ".join(r["ats_score"]["injectable"][:5]))
    console.print(table)


@app.command()
def batch(top: int = typer.Option(8, help="How many of the best-fitting jobs to tailor"),
          target: int = typer.Option(90, help="Tailor-loop target score"),
          rounds: int = typer.Option(2, help="Tailor rounds per job"),
          per_company: int = typer.Option(3, help="Max postings saved per company"),
          min_fit: int = typer.Option(50, help="Skip jobs the Finder scores below this")) -> None:
    """Unattended prep: find -> screen all -> research the top N -> tailor each to gate 2.

    Running this is your approval to research and tailor CVs for the top N jobs. It never
    submits anything: every job stops at ready_for_review for you.
    """
    from .agents import finder, researcher
    log = lambda m: console.print(m)  # noqa: E731
    res = finder.discover(None, per_company, False)
    console.print(f"Finder saved {len(res['added'])} new job(s); dropped {len(res['dropped'])} (no sponsorship)")
    for j in db.list_jobs(db.FOUND):
        try:
            finder.screen(j["id"])
        except Exception as e:  # keep going on one bad posting
            console.print(f"[red]screen failed for {j['id']}: {e}[/red]")
    pool = [j for j in db.list_jobs(db.SCREENED) if (j["fit_score"] or 0) >= min_fit]
    pool.sort(key=lambda j: j["fit_score"] or 0, reverse=True)
    picked = pool[:top]
    console.print("Top picks: " + ", ".join(f"{j['company']} ({int(j['fit_score'])})" for j in picked))
    for j in picked:
        try:
            researcher.run(j["id"])
            db.advance(j["id"], db.APPROVED, "user", "batch: approved for tailoring")
            tailor(j["id"], target=target, rounds=rounds)
        except Exception as e:
            console.print(f"[red]{j['company']} {j['title']}: {e}[/red]")
    console.print("\nReady for your review (nothing submitted):")
    for j in db.list_jobs(db.READY):
        console.print(f"  {int(j['fit_score'] or 0):>3}/100  {j['company']}: {j['title']}  -> jobs/{j['id']}/application/")


@app.command()
def login() -> None:
    """Sign in to Claude with the CLI bundled in the Agent SDK (only needed without ANTHROPIC_API_KEY)."""
    import subprocess
    import sys

    import claude_agent_sdk
    exe = Path(claude_agent_sdk.__file__).parent / "_bundled" / ("claude.exe" if sys.platform == "win32" else "claude")
    if not exe.exists():
        console.print("[red]Bundled Claude CLI not found; set ANTHROPIC_API_KEY instead.[/red]")
        raise typer.Exit(1)
    console.print("Opening Claude sign-in. Type /login if it doesn't start, then /exit when done.")
    subprocess.run([str(exe), "/login"])


@app.command("import-h1b")
def import_h1b(csv_path: Path) -> None:
    """Import the USCIS H-1B Employer Data Hub CSV so the Finder ranks companies by approvals."""
    from .sources import h1b
    n = h1b.import_csv(csv_path)
    console.print(f"Imported {n} employers.")


@project_app.command("list")
def project_list() -> None:
    t = Table("Id", "Name", "Status", "For job", "Repo")
    for p in db.list_projects():
        t.add_row(p["id"], p["name"], p["status"], p["job_id"] or "", p["repo_url"] or "")
    console.print(t)


@project_app.command("done")
def project_done(project_id: str, repo: str = typer.Option(..., help="Repo URL of the built project")) -> None:
    """Mark a planned project as built so the CV can show it as finished."""
    db.set_project_status(project_id, "built", repo)
    console.print(f"{project_id} is built. Add real bullets/metrics in data/profile.yaml "
                  "(projects: section), then `jsa redraft <job>`.")


@project_app.command("start")
def project_start(project_id: str) -> None:
    db.set_project_status(project_id, "in_progress")
    console.print(f"{project_id} -> in_progress")


@skill_app.command("add")
def skill_add(name: str, category: str = typer.Option("tools", help="languages | frameworks | tools")) -> None:
    """Add a skill you've actually learned."""
    p = prof.load()
    lst = p["skills"]["known"].setdefault(category, [])
    if name not in lst:
        lst.append(name)
    if name in p["skills"]["learning"]:
        p["skills"]["learning"].remove(name)
    prof.save(p)
    console.print(f"Added {name} to {category}.")


if __name__ == "__main__":
    app()
