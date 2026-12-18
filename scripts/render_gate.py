#!/usr/bin/env python3
"""Render the book and refuse to pass on a warning that reaches the reader.

`quarto render` exits 0 with a broken chapter in `_book/`. The failures this
book has actually shipped or nearly shipped all looked like a green build:

* `[WARNING] Citeproc: citation slides not found` -- a scribe note cited the
  lecture deck by a key this repository does not define. Quarto renders the
  citation as a bare `[?]` and exits 0. Chapter 14 was rendered, checked and
  about to be pushed with it; it was caught by reading the log by eye, which
  is not a control.
* A figure referenced as `.pdf`. The PDF build is happy, the HTML build does
  not take it, and the published page shows a broken image.
* An unresolved crossref. Quarto writes `?eq-foo` into the page and carries on.
* Grading detail in the output, which `check_publishable.py` exists for and
  which nothing ran automatically before the push.
* A render of one format at a time, which clears `_book/` first: `--to html`
  followed by `--to pdf` leaves no `index.html` and Pages serves a 404 from a
  green build. So this always renders both in one pass, as `_quarto.yml` says.

Every one of those is a grep. This runs the render, greps it, greps what the
render produced, then runs the publishable check, and exits non-zero if any of
them has something to say. Nothing here needs judgement; what needed judgement
was deciding the citation key, once.

Usage:
    python scripts/render_gate.py                  # render, then gate
    python scripts/render_gate.py --skip-render    # gate the build already in _book/
    python scripts/render_gate.py --log saved.log  # gate a saved render log
    python scripts/render_gate.py --chapter ch16   # publishing ch16 only

With --chapter, a problem in a *different* chapter whose only changes are
uncommitted is reported but does not block: that file is not in the push,
and Actions builds what is committed. On 2026-11-27 lecture 15's publish was
refused for 22 missing citations in ch17 -- lecture 16's chapter, mid-edit in
the same working tree. A problem in a committed chapter still blocks, since
that one is what goes live.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
BOOK = REPO / "_book"
HOME = Path.home()

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\r")
RENDERING = re.compile(r"\[\s*\d+/\d+\]\s+(\S+\.qmd)")
CITEPROC = re.compile(r"Citeproc: citation (\S+) not found")
KINDS = ("eq", "sec", "fig", "tbl", "def", "prp", "thm", "lem",
         "exm", "cor", "rem", "alg", "lst")
UNRESOLVED = re.compile(r"\?(" + "|".join(KINDS) + r")-[A-Za-z0-9_-]+")
IMG = re.compile(r'<img[^>]+src="([^"]+)"')
# A page may carry script that builds an <img> at run time. preview.html --
# the students' in-browser note checker, served from the book as a resource
# -- writes `<img src="${got.url}">` from a FileReader blob, and this check
# read it as a figure missing from the build and refused every push from
# 2026-11-25, when that line was added, until it was first run afterwards.
# Script is not markup: it is cut out before the page is scanned.
SCRIPT = re.compile(r"(?is)<script\b.*?</script\s*>")
# And a src the template language has not filled in is not a path either.
UNFILLED = re.compile(r"\$\{|\{\{|<%")


def render(log_path: Path) -> int:
    """One `quarto render`, both formats, streamed to the log and the screen."""
    env = dict(os.environ)
    env["QUARTO_SHARE_PATH"] = str(HOME / "miniforge3" / "share" / "quarto")
    env["PATH"] = os.pathsep.join([
        str(HOME / ".TinyTeX" / "bin" / "x86_64-linux"),
        str(HOME / "miniforge3" / "bin"), env.get("PATH", "")])
    print("rendering both formats; the PDF pass takes a few minutes")
    with log_path.open("w", encoding="utf-8") as log:
        proc = subprocess.Popen(["quarto", "render"], cwd=REPO, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, bufsize=1)
        for line in proc.stdout:
            log.write(line)
            clean = ANSI.sub("", line).rstrip()
            if RENDERING.search(clean) or "Output created" in clean \
                    or "WARNING" in clean or "ERROR" in clean:
                print(f"  {clean}")
        return proc.wait()


def gate_log(log_path: Path) -> list[str]:
    bad: list[str] = []
    if not log_path.exists():
        return [f"no render log at {log_path}"]
    current = "(before the first chapter)"
    saw_output = False
    # A missing citation is reported once per chapter pass and again in the
    # pandoc pass that builds the PDF, where no chapter is being named any
    # more -- the same key twice is one defect, so key them.
    missing_cites: dict[str, str] = {}
    for raw in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = ANSI.sub("", raw).strip()
        m = RENDERING.search(line)
        if m:
            current = m.group(1)
        if line.startswith("pandoc") or "Rendering PDF" in line:
            current = "(pdf pass)"
        if "Output created" in line:
            saw_output = True
        cp = CITEPROC.search(line)
        if cp:
            missing_cites.setdefault(cp.group(1), current)
        elif "[WARNING]" in line or "[ERROR]" in line:
            bad.append(f"{current}: {line}")
    for key, where in missing_cites.items():
        bad.append(f"{where}: cites `@{key}`, which is not in references.bib. "
                   "The page renders it as [?].")
    if not saw_output:
        bad.append(f"{log_path.name} never says 'Output created', so the "
                   "render did not finish")
    return bad


def gate_build() -> list[str]:
    bad: list[str] = []
    if not (BOOK / "index.html").exists():
        return [f"{BOOK.name}/index.html is missing; Pages would serve a 404"]

    pages = sorted(BOOK.glob("*.html")) + sorted((BOOK / "chapters").glob("*.html"))
    for page in pages:
        html = page.read_text(encoding="utf-8", errors="replace")
        for ref in sorted(set(UNRESOLVED.findall(html))):
            bad.append(f"{page.name}: unresolved crossref `?{ref}-...`")
        for src in sorted(set(IMG.findall(SCRIPT.sub("", html)))):
            if src.startswith(("http://", "https://", "data:")):
                continue
            if UNFILLED.search(src):
                continue
            if not (page.parent / src).exists():
                bad.append(f"{page.name}: <img src=\"{src}\"> is not in the build")

    pdfs = list(BOOK.glob("*.pdf"))
    if not pdfs:
        bad.append("no PDF in the build; _quarto.yml declares one")
    else:
        pdf = pdfs[0]
        mb = pdf.stat().st_size / 1e6
        try:
            try:
                import pymupdf
            except ImportError:
                import fitz as pymupdf
            doc = pymupdf.open(pdf)
            print(f"  PDF {pdf.name}: {doc.page_count} pages, {mb:.1f} MB")
            doc.close()
        except ImportError:
            print(f"  PDF {pdf.name}: {mb:.1f} MB (pymupdf absent, no page count)")
    return bad


def uncommitted() -> set[str]:
    """Chapter stems with changes that are not committed."""
    proc = subprocess.run(["git", "status", "--porcelain", "--", "chapters"],
                          cwd=REPO, capture_output=True, text=True)
    out = set()
    for line in proc.stdout.splitlines():
        name = line[3:].strip()
        if name.endswith(".qmd"):
            out.add(Path(name).stem)
    return out


DUPLICATE = re.compile(r"Duplicate identifier '([^']+)'")

# What promote.py seeds and the Chapter step replaces. A chapter still carrying
# any of it was never finished: lecture 21 reached the publish step on
# 2026-12-18 as promote.py left it -- its DRAFT comment naming the merge
# sources, a Draft callout, and a credit line of GitHub logins -- because the
# Chapter step had stopped early and was recorded as done. The gate looked for
# grading detail and broken links only, and passed it.
UNFINISHED = [
    (re.compile(r"DRAFT seeded by scripts/promote\.py"), "promote.py's DRAFT comment is still in it"),
    (re.compile(r"^:::+\s*\{\.callout-\w+\}\s*\n##\s*Draft\b", re.M), "it still opens with the Draft callout"),
    (re.compile(r"^\*Scribe notes for this lecture:", re.M), "its credit line is promote.py's list of logins"),
]


def gate_unfinished() -> list[str]:
    """Chapters that are still promote.py's draft (chapter_fix.py --apply not run)."""
    bad = []
    for f in sorted((REPO / "chapters").glob("*.qmd")):
        text = f.read_text(encoding="utf-8", errors="replace")
        for pat, why in UNFINISHED:
            if pat.search(text):
                bad.append(f"chapters/{f.name}: not finished -- {why}; run the Chapter step "
                           "(chapter_fix.py --apply with --base and --materials)")
    return bad


def defined_in(label: str) -> list[str]:
    """Chapter stems whose source defines `label` ({#label} or a cell's label:)."""
    pat = re.compile(r"\{#" + re.escape(label) + r"[\s}]|^\s*#\|\s*label:\s*" + re.escape(label) + r"\s*$",
                     re.M)
    return sorted(f.stem for f in (REPO / "chapters").glob("*.qmd")
                  if pat.search(f.read_text(encoding="utf-8", errors="replace")))


def not_this_push(items: list[str], chapter: str | None) -> tuple[list[str], list[str]]:
    """Split blocking items into this push's and other unpushed chapters'.

    A duplicate identifier names no chapter (pandoc reports a line of the whole
    book), so it is traced to the chapters that define the label: when only an
    uncommitted other chapter makes it a duplicate, the push does not carry it.
    On 2026-12-12 lecture 18's publish was refused for `sec-recall` and
    `sec-toy`, which lecture 19's draft (ch20, uncommitted) took from ch07 and
    ch12."""
    if not chapter:
        return items, []
    others = uncommitted() - {chapter}
    keep, aside, seen = [], [], set()
    for b in items:
        d = DUPLICATE.search(b)
        if d:
            label = d.group(1)
            if label in seen:                 # the HTML pass and the PDF pass report it twice
                continue
            seen.add(label)
            where = defined_in(label)
            pushed = [w for w in where if w not in others]
            if len(where) > 1 and len(pushed) < 2:
                late = [w for w in where if w in others]
                aside.append(f"chapters/{late[0]}.qmd: defines `#{label}`, which "
                             f"{', '.join(w + '.qmd' for w in where if w != late[0])} also define(s); "
                             "rename it in this chapter (chapter_fix.py --prefix)")
            else:
                keep.append(f"{b} (defined in {', '.join(w + '.qmd' for w in where) or 'no chapter source'})")
            continue
        m = re.match(r"(?:chapters/)?(ch\d+)\.(?:qmd|html)\b", b)
        (aside if m and m.group(1) in others else keep).append(b)
    return keep, aside


def main() -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-render", action="store_true",
                    help="gate the build already in _book/")
    ap.add_argument("--log", help="gate this render log instead of rendering")
    ap.add_argument("--chapter", help="the chapter being published, e.g. ch16; "
                    "problems in other chapters' uncommitted edits do not block")
    ap.add_argument("--log-out", default="render.log",
                    help="where to write the render log (default: render.log)")
    args = ap.parse_args()

    log_path = Path(args.log) if args.log else (REPO / args.log_out)
    if not args.skip_render and not args.log:
        rc = render(log_path)
        if rc != 0:
            print(f"\nquarto render exited {rc}; see {log_path}")
            return 1

    failures: list[str] = []
    print("\n--- render log ---")
    log_bad, aside = not_this_push(gate_log(log_path), args.chapter)
    for b in log_bad:
        print(f"  BLOCKING {b}")
    if not log_bad:
        print("  clean.")
    failures += log_bad

    print("--- built output ---")
    build_bad = [] if args.log and not BOOK.exists() else gate_build()
    build_bad, aside2 = not_this_push(build_bad, args.chapter)
    aside += aside2
    for b in build_bad:
        print(f"  BLOCKING {b}")
    if not build_bad:
        print("  clean.")
    failures += build_bad

    print("--- unfinished chapters ---")
    draft_bad, aside3 = not_this_push(gate_unfinished(), args.chapter)
    aside += aside3
    for b in draft_bad:
        print(f"  BLOCKING {b}")
    if not draft_bad:
        print("  none.")
    failures += draft_bad

    print("--- publishable check ---")
    check = REPO / "scripts" / "check_publishable.py"
    proc = subprocess.run([sys.executable, str(check), "--both"],
                          cwd=REPO, capture_output=True, text=True)
    tail = [l for l in proc.stdout.splitlines() if l.strip()][-6:]
    for line in tail:
        print(f"  {line}")
    if proc.returncode != 0:
        failures.append("check_publishable.py refused the output")

    if aside:
        print(f"--- not in this push: uncommitted edits to other chapters ---")
        for b in aside:
            print(f"  (later) {b}")
        print(f"  {len(aside)} item(s). They do not ship with {args.chapter}; "
              "they block that chapter's own publish.")

    print()
    if failures:
        print(f"{len(failures)} blocking issue(s). Do not push.")
        return 1
    print("gate passed: the build is clean and carries no grading detail.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
