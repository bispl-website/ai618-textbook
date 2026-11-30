# Generative Models and Unsupervised Learning

An open textbook built from the scribe notes of **KAIST AI618**. One Quarto
source, rendered to [HTML](https://bispl-website.github.io/ai618-textbook/) and PDF.

Licensed **CC BY-NC-SA 4.0** — share and adapt for non-commercial purposes, with
attribution, under the same licence. Editions published before 30 November 2026
were released under CC BY 4.0, and copies of them keep that licence.

## Where the chapters come from

Students in AI618 write up one lecture each. Several write up the same
lecture independently, the notes are graded against a published rubric, and the
strongest becomes the base for a chapter here. The notes themselves live in a
separate private repository (`ai618-scribe-2026f`) — private, because students
scribing the same lecture would otherwise read each other's drafts.

Chapters are **merged, not copied.** With only a handful of write-ups per
lecture, the best one still has holes; the grading pass produces an explicit
list of them, and `scripts/promote.py` turns that list into a merge worksheet.

```bash
# after a lecture has been graded in the scribe repository
python scripts/promote.py --lecture 09 --scribe-repo ../ai618-scribe-2026f
```

That writes `drafts/lec09-merge.md` (ranking, gap union, suspected errors — git
-ignored, it contains per-student detail) and seeds `chapters/ch10.qmd` from the
top note with a TODO at every gap. Both are starting points; a human does the
merge.

**Chapter N is not lecture N.** It was, up to lecture 08. On 2026-10-25 the
material lectures 07 and 08 shared was split out into a chapter 8 of its own,
*Why Diffusion Models*, so every lecture from 09 on is one chapter higher than
its number — lecture 09 is chapter 10, as above. [`lecture-chapters.yml`](lecture-chapters.yml)
is the mapping, and `promote.py` reads it rather than doing the arithmetic;
`overlap.py --before` takes a chapter number, so look the number up there too.

A course doubles back on itself, so a new chapter often re-explains what an
earlier one already covered. `scripts/overlap.py` says where to look before
the merge is finished:

```bash
python scripts/overlap.py --chapter chapters/ch07.qmd --show-passages
```

It reports duplicate crossref labels first — two chapters defining `{#eq-foo}`
is a build problem, not a style one — then prose overlap section by section,
then headings in common. It sees repeated *wording*, not a repeated idea in new
words, so a quiet report means nothing mechanical to fix, not nothing to merge.

## Building

```bash
quarto render          # both formats into _book/
quarto preview         # live HTML preview while editing
```

The PDF build needs a LaTeX installation — `quarto install tinytex` if you do
not have one.

**Always build both formats before pushing.** Raw HTML, SVG figures, and
non-ASCII characters render fine in HTML and break the PDF, which is why the
scribe repository rejects all three at submission time. If you write a chapter
by hand, the same three rules apply.

### Before you push: no grades in the output

The book is public and the grades are not. Each chapter's provenance comment
is written during the merge, with the grade records open on the same screen,
and an HTML comment is served verbatim to every reader --- twice a student's
score has reached the open web that way.

```bash
python scripts/check_publishable.py --both     # built output and sources
```

It fails on grading detail attached to a person or a submission: a number out
of a rubric total, a field name from a grade record, a judgement credited to
whoever did the grading, a path into the private grades repository. (Those
words are themselves patterns it looks for, which is why this paragraph is
written around them.) It only *reports*
the shapes that are usually innocent --- an integer out of 100, a fraction
that happens to match a criterion's total, an HTML comment that mentions
grading --- because the book discusses the rubric on purpose, and a check that
cries wolf gets switched off. If something really has to ship, put
`publishable-ok` on the line; those are listed separately rather than hidden.

The same check runs in Actions *before* the Pages upload, so a leak fails the
build and nothing is deployed. Install the hook to find out before the push
instead:

```bash
ln -sf ../../scripts/hooks/pre-push .git/hooks/pre-push
```

## Layout

```
_quarto.yml              book definition, both output formats
index.qmd                preface
chapters/chNN.qmd        one per lecture; stubs until promoted. NN is not the
                         lecture number from lecture 09 on
lecture-chapters.yml     which chapter each lecture belongs to
references.bib           shared bibliography — cite into it, not inline
figures/                 figures used across chapters; PDF or PNG, no SVG
drafts/                  merge worksheets (git-ignored)
scripts/promote.py       grades -> merge worksheet + seeded chapter
scripts/overlap.py       a chapter against the chapters before it
```

## Contributing

Corrections from outside the course are welcome. Open an issue or a pull
request; if you are reporting a mathematical error, quote the statement and say
why it is wrong.
