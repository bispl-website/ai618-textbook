#!/usr/bin/env python3
"""The mechanical half of a chapter merge, done by machine.

`promote.py` seeds a chapter from the strongest scribe note and stops. What
follows is a merge by hand -- which material to fold in, what to prove, what
to cut -- and then a fixed list of chores that have nothing to do with
judgement and every time cost an editor a dozen turns:

* figures referenced as `.pdf`, which the HTML build does not take, so the
  published page shows a broken image while the PDF build is green;
* figures pulled in from another scribe's note, which `promote.py` never
  copied because it only copies the base note's;
* the `::: {#refs}` div every submission carries, which in a book with one
  bibliography puts a second reference list in the middle of the chapter;
* a byline the note wrote for itself above its first heading --
  `**Scribe:** jungwook (GitHub: ...)` -- which the chapter printed under its
  title as if it were an author line. The book credits people once, at the
  end, from the roster;
* `promote.py`'s own Draft callout and its placeholder credit line of GitHub
  logins, which is not what the book credits people by;
* crossref labels that collide with a chapter already in the book. This is
  the one that does not announce itself: Quarto resolves a duplicate `@eq-dsm`
  to one of the two definitions, silently, and the chapter that loses is
  usually the earlier one. Chapter 14 arrived with thirteen such labels.
  This chapter's are renamed with its own name (`sec-ch19-reverse`); one
  defined twice inside the chapter -- two merged notes each had it -- keeps
  its name at the first definition and the later ones become `-2`, `-3`.
* citation keys the notes defined for themselves (`@cm`, `@slides`), which
  this book does not -- Quarto renders each as `[?]` and exits 0. They are
  pointed at the book's own key for the same work, or added to
  references.bib from the note's entry (scripts/cites.py).
* non-ASCII characters, which the lualatex build fails on. Every chapter in
  the book is pure ASCII today and this keeps it that way: dashes, curly
  quotes, Greek letters and mathematical symbols are rewritten as the ASCII
  or LaTeX the build takes (scripts/pdftext.py); anything else, and anything
  in code, still blocks.

None of that needs an editor and none of it needs a model. Default is a dry
run; `--apply` writes. Anything the script cannot do without a decision --
which notes actually fed the merge -- it refuses rather than guesses, and
says what to pass.

Usage:
    python scripts/chapter_fix.py --lecture 14
    python scripts/chapter_fix.py --lecture 14 --prefix reflow --apply
    python scripts/chapter_fix.py --lecture 14 --base yeonwoo378 \\
           --materials tejava317,finallyupper --apply
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from promote import chapter_for  # noqa: E402  (same directory, by design)
from cites import reconcile  # noqa: E402
from pdftext import said as rewrote, to_pdf  # noqa: E402

REPO = Path(__file__).resolve().parent.parent

# The crossref kinds Quarto resolves in this book. A fixed list, so that a
# citation key (`@lipman2024guide`) is never mistaken for a crossref.
KINDS = ("eq", "sec", "fig", "tbl", "def", "prp", "thm", "lem",
         "exm", "cor", "rem", "alg", "lst")
LABEL_DEF = re.compile(r"\{#(" + "|".join(KINDS) + r")-([A-Za-z0-9_-]+)")
LINK = re.compile(r"\]\(([^)\s]+)\)")
DRAFT_CALLOUT = re.compile(
    r"\n*::: *\{\.callout-important\}\s*\n#+ *Draft\n.*?\n::: *\n", re.S)
# `template.qmd` writes the div over two lines and every submission copies it,
# so the closing `:::` is on its own line; the one-line form also occurs.
REFS_DIV = re.compile(r"\n*(?:#+ *References *\n+)?::: *\{#refs\}\s*:::[ \t]*\n", re.I)
# A note's own byline: a line that names a scribe or an author, or gives a
# GitHub handle. Only above the first `## ` heading, where a byline sits;
# further down, "GitHub" may be part of the text.
BYLINE = re.compile(
    r"(?im)^[ \t]*(?:\*\*|__)?(?:scribes?|scribed by|authors?|written by|"
    r"note by)(?:\*\*|__)?\s*:?(?:\*\*|__)?\s*.*$\n?"
    r"|^[^\n]*\(GitHub:[^\n]*\)[^\n]*$\n?")
PLACEHOLDER_CREDIT = re.compile(
    r"\n*---\s*\n+\*Scribe notes for this lecture:[^\n]*\*\s*\n*\Z")
CREDIT = re.compile(r"\*Based on the scribe note of (.+?)\. Edited by [^*]+\*", re.S)
SEEDED_COMMENT = "DRAFT seeded by scripts/promote.py"


def roster_editor(scribe_repo: Path) -> str:
    """Who the credit line says edited the chapter.

    From roster.yml, which is the course's own file. It was a string in
    this function below until 2026-11-26, when the dashboard started
    proposing the whole line before this script writes it: a person's
    name in two programs drifts the way a title in two files does.
    """
    import yaml
    path = scribe_repo / "roster.yml"
    data = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            if path.exists() else {})
    return (data.get("editor") or "").strip() or "Jong Chul Ye"


def roster_credits(scribe_repo: Path) -> dict[str, str]:
    """GitHub login, lower-cased -> the spelling the book credits that person by.

    GitHub logins ignore case, and the roster does not always use the case the
    note does: lec21's roster had HEMMO0208 and the note hemmo0208, and the
    chapter step stopped on "not in the roster" (2026-12-18)."""
    import yaml
    path = scribe_repo / "roster.yml"
    if not path.exists():
        raise SystemExit(
            f"no roster at {path}. It is the only record of how a scribe's "
            "name is spelled in print; a credit line guessed from a GitHub "
            "login is a misspelled name on a public page. Pass --scribe-repo.")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    out = {}
    for s in data.get("students") or []:
        if isinstance(s, dict) and s.get("github"):
            out[str(s["github"]).strip().lower()] = (s.get("credit") or s.get("name") or "").strip()
    return out


def credit_line(base: str, materials: list[str], who: dict[str, str],
                editor: str = "Jong Chul Ye") -> str:
    def name(login: str) -> str:
        n = who.get(login.strip().lower())
        if not n:
            raise SystemExit(
                f"{login} is not in the roster, so there is no spelling to "
                "credit them by. Check the login, or add them to roster.yml.")
        return n
    names = [name(m) for m in materials]
    if not names:
        tail = ""
    elif len(names) == 1:
        tail = f", with the materials from {names[0]}"
    else:
        tail = (", with the materials from "
                + ", ".join(names[:-1]) + f" and {names[-1]}")
    return (f"*Based on the scribe note of {name(base)}{tail}. "
            f"Edited by {editor}.*")


def other_labels(target: Path) -> dict[str, str]:
    """Every crossref label defined by a chapter other than this one, as
    committed: another lecture's draft in the working tree is not in the book
    yet, and when it is published its own pass renames what it shares with
    this one (2026-12-12: lecture 19's draft took sec-recall from ch07)."""
    import subprocess
    out: dict[str, str] = {}
    for qmd in sorted((REPO / "chapters").glob("*.qmd")) + [REPO / "index.qmd"]:
        if not qmd.exists() or qmd.resolve() == target.resolve():
            continue
        rel = qmd.relative_to(REPO).as_posix()
        got = subprocess.run(["git", "show", f"HEAD:{rel}"], cwd=REPO,
                             capture_output=True, text=True)
        if got.returncode != 0:
            continue                      # not committed: not in the book yet
        for kind, rest in LABEL_DEF.findall(got.stdout):
            out.setdefault(f"{kind}-{rest}", qmd.name)
    return out


def rename_labels(text: str, labels: list[str], prefix: str) -> tuple[str, int]:
    n = 0
    for label in labels:
        kind, rest = label.split("-", 1)
        new = f"{kind}-{prefix}-{rest}"
        pat = re.compile(r"(\{#|@)" + re.escape(label) + r"(?![\w-])")
        text, k = pat.subn(lambda m: m.group(1) + new, text)
        n += k
    return text, n


LABEL_AT = re.compile(r"\{#((?:" + "|".join(KINDS) + r")-[A-Za-z0-9_-]+)")


def dedupe_labels(text: str) -> tuple[str, list[str]]:
    """A label defined twice in one chapter -- two merged notes each had their
    own `{#eq-elbo}` -- keeps its name at the first definition; the later ones
    become `eq-elbo-2`, `eq-elbo-3`, and every `@eq-elbo` points to the
    definition above it (one before any points to the first). Quarto would
    otherwise resolve them all to one, silently. Returns the text and a line
    per label for the report."""
    defs: dict[str, list[int]] = {}
    for m in LABEL_AT.finditer(text):
        defs.setdefault(m.group(1), []).append(m.start())
    taken = set(defs)
    edits: list[tuple[int, int, str]] = []
    said: list[str] = []
    for label, at in defs.items():
        if len(at) < 2:
            continue
        names = [label]
        k = 2
        for _ in at[1:]:
            while f"{label}-{k}" in taken:
                k += 1
            names.append(f"{label}-{k}")
            taken.add(names[-1])
        for p, name in zip(at[1:], names[1:]):
            edits.append((p + 2, p + 2 + len(label), name))
        refs = 0
        for m in re.finditer(r"@" + re.escape(label) + r"(?![\w-])", text):
            i = max([j for j, p in enumerate(at) if p < m.start()], default=0)
            if i:
                edits.append((m.start() + 1, m.end(), names[i]))
            refs += 1
        said.append(f"`#{label}` was defined {len(at)} times in this chapter: the later "
                    f"one(s) are now {', '.join('#' + n for n in names[1:])}, and each of its "
                    f"{refs} reference(s) points to the definition above it -- read them")
    for a, b, name in sorted(edits, reverse=True):
        text = text[:a] + name + text[b:]
    return text, said


def main() -> int:  # noqa: C901  (a checklist; splitting it hides the order)
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lecture", required=True, help="lecture number, e.g. 14")
    ap.add_argument("--scribe-repo", default="../ai618-scribe-2026f",
                    help="checkout holding roster.yml and the notes' figures")
    ap.add_argument("--prefix", help="rename clashing labels with this prefix, "
                                     "e.g. --prefix reflow gives eq-reflow-dsm "
                                     "(default: the chapter's name, e.g. ch19)")
    ap.add_argument("--base", help="GitHub login of the note the chapter is built on")
    ap.add_argument("--materials", default="",
                    help="comma-separated logins whose material was folded in")
    ap.add_argument("--apply", action="store_true", help="write the changes")
    args = ap.parse_args()

    lec = args.lecture if args.lecture.startswith("lec") else f"lec{int(args.lecture):02d}"
    chapter, _also, _note = chapter_for(lec)
    scribe_repo = (REPO / args.scribe_repo).resolve()
    text = original = chapter.read_text(encoding="utf-8")
    rel = chapter.relative_to(REPO)
    print(f"{rel}  ({lec})\n")

    fixed: list[str] = []
    blocking: list[str] = []

    # 1. promote.py's scaffolding ------------------------------------------
    text, k = DRAFT_CALLOUT.subn("\n", text)
    if k:
        fixed.append("removed the Draft callout")
    if SEEDED_COMMENT in text:
        blocking.append(
            "the comment promote.py seeded is still in the file. It names the "
            "merge sources and tells the editor what to do, and it ships in "
            "the page source -- replace it with the chapter's provenance "
            "comment before publishing.")

    # a note's own byline, above the first heading --------------------------
    head_at = re.search(r"(?m)^##\s", text)
    cut = head_at.start() if head_at else 0
    if cut:
        top, k = BYLINE.subn("", text[:cut])
        if k:
            text = top + text[cut:]
            fixed.append(f"removed the note's own byline ({k} line(s)); the "
                         "chapter credits people once, at the end")

    # 2. the submission's own reference list --------------------------------
    text, k = REFS_DIV.subn("\n", text)
    if k:
        fixed.append("removed the `::: {#refs}` div (the book has one bibliography)")

    # 3. figures -------------------------------------------------------------
    figdir = REPO / "chapters" / "figures" / lec
    srcdir = scribe_repo / "lectures" / lec / "figures"
    refs = [p for p in LINK.findall(text) if p.startswith("figures/")]
    pdf_refs = [p for p in refs if p.lower().endswith(".pdf")]
    for p in pdf_refs:
        text = text.replace(p, p[:-4] + ".png")
    if pdf_refs:
        fixed.append(f"repointed {len(pdf_refs)} figure(s) from .pdf to .png "
                     "(the HTML build takes PNG only)")
    for p in refs:
        if p.lower().endswith(".svg"):
            blocking.append(f"{p} is an SVG; the PDF build does not take it")

    refs = [p for p in LINK.findall(text) if p.startswith("figures/")]
    for p in sorted(set(refs)):
        dest = REPO / "chapters" / p
        if dest.exists():
            continue
        name = Path(p).name
        cand = srcdir / name
        pdf = cand.with_suffix(".pdf")
        if cand.exists():
            if args.apply:
                figdir.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cand, dest)
            fixed.append(f"copied {name} from the scribe repo")
        elif name.lower().endswith(".png") and pdf.exists():
            try:
                import fitz  # pymupdf
            except ImportError:
                blocking.append(f"{name} exists only as a PDF and pymupdf is "
                                "not importable, so it cannot be rasterised")
                continue
            if args.apply:
                figdir.mkdir(parents=True, exist_ok=True)
                doc = fitz.open(pdf)
                doc[0].get_pixmap(dpi=300).save(dest)
                doc.close()
            fixed.append(f"rasterised {pdf.name} to {name} at 300 dpi")
        else:
            blocking.append(f"{p} is referenced and is in neither this "
                            f"repository nor {srcdir.name}/; the published "
                            "page would show a broken image")

    # 4. the credit line -----------------------------------------------------
    who = roster_credits(scribe_repo)
    text, k = PLACEHOLDER_CREDIT.subn("\n", text)
    if k:
        fixed.append("removed promote.py's placeholder credit line of logins")
    if args.base:
        mats = [m.strip() for m in args.materials.split(",") if m.strip()]
        line = credit_line(args.base, mats, who, roster_editor(scribe_repo))
        text = CREDIT.sub("", text).rstrip()
        text = re.sub(r"\n+---\s*\Z", "", text).rstrip() + f"\n\n---\n\n{line}\n"
        fixed.append("wrote the credit line from the roster's spellings")
    else:
        m = CREDIT.search(text)
        if not m:
            blocking.append(
                "no credit line. Every chapter ends with one, after a `---`; "
                "pass --base LOGIN (and --materials) to have it written from "
                "the roster.")
        else:
            spelled = set(who.values())
            said = re.split(r",| and |with the materials from ",
                            m.group(1).replace("\n", " "))
            for part in (s.strip() for s in said):
                if part and part not in spelled:
                    blocking.append(
                        f"the credit line says {part!r}, which is not a "
                        "spelling in the roster -- check it before this goes "
                        "on a public page")
            if not text.rstrip().endswith(m.group(0).strip()):
                blocking.append("the credit line is not the last thing in the "
                                "chapter; at the top it reads as a byline")

    # 5. label clashes -------------------------------------------------------
    # inside the chapter first: two merged notes that each defined {#eq-elbo}
    text, twice = dedupe_labels(text)
    fixed += twice
    # then with the book: this chapter's label is renamed, the published one
    # keeps its name. Without --prefix the chapter's own name is the prefix
    # (ch19 gives sec-ch19-reverse), as the board passes it.
    prefix = args.prefix or chapter.stem
    mine = {f"{k_}-{r}" for k_, r in LABEL_DEF.findall(text)}
    theirs = other_labels(chapter)
    clashes = sorted(mine & set(theirs))
    if clashes:
        text, n = rename_labels(text, clashes, prefix)
        where = ", ".join(f"{c} ({theirs[c]})" for c in clashes[:6])
        fixed.append(f"renamed {len(clashes)} label(s) another chapter also defines, with "
                     f"'{prefix}' ({n} occurrences): {where}{' ...' if len(clashes) > 6 else ''}")

    # 6. citation keys ------------------------------------------------------
    bib_at = REPO / "references.bib"
    bib = bib_at.read_text(encoding="utf-8") if bib_at.exists() else ""
    text, bib_add, cfixed, cblock = reconcile(text, lec, scribe_repo, bib)
    fixed += cfixed
    blocking += cblock

    # 7. non-ASCII -----------------------------------------------------------
    # a dash, a curly quote or a Greek letter the merge typed is rewritten in a
    # spelling the build takes (scripts/pdftext.py); what has none still blocks
    text, n = to_pdf(text)
    if n:
        fixed.append(rewrote(n))
    for i, line in enumerate(text.splitlines(), 1):
        for j, ch in enumerate(line, 1):
            if ord(ch) > 127:
                blocking.append(
                    f"non-ASCII {ch!r} (U+{ord(ch):04X}) at {rel}:{i}:{j}; "
                    "the lualatex build fails on it")
                break

    verb = "fixed   " if args.apply else "would fix"
    for f in fixed:
        print(f"  {verb} {f}")
    for b in blocking:
        print(f"  BLOCKING {b}")
    if not fixed and not blocking:
        print("  nothing to do.")

    if bib_add and args.apply:
        bib_at.write_text(bib.rstrip() + "\n" + bib_add, encoding="utf-8")
        print(f"appended {bib_add.count(chr(10) + '@')} entr(ies) to references.bib")
    if text != original:
        if args.apply:
            chapter.write_text(text, encoding="utf-8")
            print(f"\nwrote {rel}")
        else:
            print(f"\n{len(fixed)} change(s) not written. Re-run with --apply.")
    return 1 if blocking else 0


if __name__ == "__main__":
    sys.exit(main())
