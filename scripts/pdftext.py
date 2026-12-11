"""Characters the PDF build cannot set, rewritten as ones it can.

A chapter merged by hand or by a model picks up typographic characters the
scribe notes never had (the notes are checked for them on submission): an em
dash, curly quotes, a Greek letter or an arrow typed straight into the prose.
The lualatex build fails on them (2026-12-12, ch19: one em dash held the
chapter). Each has a spelling the build takes, so they are rewritten rather
than reported:

* punctuation becomes its ASCII form, which pandoc turns back into the same
  typographic character in both formats (`---` is an em dash, `--` an en dash,
  straight quotes are curled);
* a Greek letter or a mathematical symbol becomes its LaTeX command, inside
  `$...$` in the prose and bare inside maths (`\u03b1-divergence` ->
  `$\\alpha$-divergence`, `$x \u2264 y$` -> `$x \\leq y$`).

Code -- fenced blocks and inline `code` -- is never changed: what is in it is
what the reader copies. In the front matter only punctuation is: a title is
YAML, where a backslash in double quotes is an escape. A character with no spelling here, or one in code, is
left for the caller's check to name.

`keep(ch)` says which non-ASCII characters the caller's build prints as they
are (the textbook: none; InkTogether: accented Latin letters and typographic
punctuation), and those are left alone.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Callable

# punctuation and spaces: the same in prose and maths, except the dashes
PUNCT = {
    "\u2014": "---", "\u2013": "--", "\u2012": "--", "\u2015": "---",
    "\u2010": "-", "\u2011": "-", "\u2212": "-",
    "\u2018": "'", "\u2019": "'", "\u201a": ",", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u2026": "...",
    "\u00a0": " ", "\u2002": " ", "\u2003": " ", "\u2009": " ", "\u200a": " ", "\u202f": " ",
    "\u200b": "", "\u200c": "", "\u200d": "", "\u2060": "", "\ufeff": "", "\u00ad": "",
}
MATH_PUNCT = {"\u2014": "-", "\u2013": "-", "\u2012": "-", "\u2015": "-"}

GREEK = {
    "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma", "\u03b4": "delta", "\u03b5": "varepsilon", "\u03f5": "epsilon",
    "\u03b6": "zeta", "\u03b7": "eta", "\u03b8": "theta", "\u03d1": "vartheta", "\u03b9": "iota", "\u03ba": "kappa",
    "\u03bb": "lambda", "\u03bc": "mu", "\u03bd": "nu", "\u03be": "xi", "\u03c0": "pi", "\u03d6": "varpi", "\u03c1": "rho",
    "\u03f1": "varrho", "\u03c3": "sigma", "\u03c2": "varsigma", "\u03c4": "tau", "\u03c5": "upsilon", "\u03c6": "varphi",
    "\u03d5": "phi", "\u03c7": "chi", "\u03c8": "psi", "\u03c9": "omega",
    "\u0393": "Gamma", "\u0394": "Delta", "\u0398": "Theta", "\u039b": "Lambda", "\u039e": "Xi", "\u03a0": "Pi",
    "\u03a3": "Sigma", "\u03a5": "Upsilon", "\u03a6": "Phi", "\u03a8": "Psi", "\u03a9": "Omega",
}
SYMBOL = {ch: "\\" + name for ch, name in GREEK.items()}
SYMBOL.update({
    "\u00d7": r"\times", "\u00b7": r"\cdot", "\u00f7": r"\div", "\u00b1": r"\pm", "\u2213": r"\mp", "\u2212": "-",
    "\u2264": r"\leq", "\u2265": r"\geq", "\u2260": r"\neq", "\u2248": r"\approx", "\u2261": r"\equiv",
    "\u223c": r"\sim", "\u2243": r"\simeq", "\u2245": r"\cong", "\u221d": r"\propto", "\u226a": r"\ll", "\u226b": r"\gg",
    "\u225c": r"\triangleq", "\u2254": ":=",
    "\u2192": r"\to", "\u2190": r"\leftarrow", "\u2194": r"\leftrightarrow", "\u21a6": r"\mapsto",
    "\u21d2": r"\Rightarrow", "\u21d0": r"\Leftarrow", "\u21d4": r"\Leftrightarrow",
    "\u27f6": r"\longrightarrow", "\u27f9": r"\Longrightarrow", "\u2191": r"\uparrow", "\u2193": r"\downarrow",
    "\u221e": r"\infty", "\u2208": r"\in", "\u2209": r"\notin", "\u220b": r"\ni", "\u2282": r"\subset", "\u2286": r"\subseteq",
    "\u2283": r"\supset", "\u2287": r"\supseteq", "\u222a": r"\cup", "\u2229": r"\cap", "\u2205": r"\emptyset",
    "\u2200": r"\forall", "\u2203": r"\exists", "\u00ac": r"\neg", "\u2227": r"\wedge", "\u2228": r"\vee",
    "\u2202": r"\partial", "\u2207": r"\nabla", "\u2211": r"\sum", "\u220f": r"\prod", "\u222b": r"\int",
    "\u2218": r"\circ", "\u2297": r"\otimes", "\u2295": r"\oplus", "\u2299": r"\odot", "\u2020": r"\dagger",
    "\u22a4": r"\top", "\u22a5": r"\perp", "\u2016": r"\|", "\u27e8": r"\langle", "\u27e9": r"\rangle",
    "\u2113": r"\ell", "\u211d": r"\mathbb{R}", "\u2115": r"\mathbb{N}", "\u2124": r"\mathbb{Z}",
    "\u211a": r"\mathbb{Q}", "\u2102": r"\mathbb{C}", "\u00b0": r"^\circ", "\u00b2": "^2", "\u00b3": "^3",
    "\u2032": "'", "\u2033": "''", "\u2217": "*", "\u22c5": r"\cdot", "\u2026": r"\ldots", "\u22ef": r"\cdots",
})

# what the rewriting leaves alone or reads as maths, in the order they are tried
_REGION = re.compile(
    r"(?P<code>^(?P<fence>`{3,}|~{3,})[^\n]*\n.*?^(?P=fence)[`~]*[ \t]*$"
    r"|(?P<tick>`+)(?:(?!(?P=tick)).)+?(?P=tick))"
    r"|(?P<math>\$\$.+?\$\$"
    r"|\\begin\{(?P<env>equation|align|gather|multline|eqnarray|split)\*?\}.*?\\end\{(?P=env)\*?\}"
    r"|(?<![\\$])\$(?=\S)(?:\\.|[^$\\\n])+?(?<![\s\\])\$(?!\d))",
    re.S | re.M)


def _join(pieces: list[str]) -> str:
    out = ""
    for p in pieces:
        if out and out[-1].isalpha() and re.search(r"\\[A-Za-z]+$", out) and p[:1].isalpha():
            out += " "
        out += p
    return out


def _math(s: str, keep: Callable[[str], bool], n: Counter) -> str:
    out = []
    for i, ch in enumerate(s):
        if ord(ch) < 128 or keep(ch):
            out.append(ch)
            continue
        rep = MATH_PUNCT.get(ch, SYMBOL.get(ch, PUNCT.get(ch)))
        if rep is None:
            out.append(ch)
            continue
        n[ch] += 1
        nxt = s[i + 1:i + 2]
        if re.search(r"\\[A-Za-z]+$", rep) and nxt.isalpha() and nxt.isascii():
            rep += " "
        out.append(rep)
    return "".join(out)


def _prose(s: str, keep: Callable[[str], bool], n: Counter, prev: str = "", nxt: str = "") -> str:
    """`prev` and `nxt`: the characters either side of `s` in the text (a `$` of maths next to it)."""
    out, i = [], 0
    while i < len(s):
        ch = s[i]
        if ord(ch) < 128 or keep(ch):
            out.append(ch)
            i += 1
            continue
        if ch in PUNCT:
            out.append(PUNCT[ch])
            n[ch] += 1
            i += 1
            continue
        if ch not in SYMBOL:
            out.append(ch)
            i += 1
            continue
        conv = lambda c: c in SYMBOL and not (ord(c) < 128 or keep(c))  # noqa: E731
        j = i
        while j < len(s) and (conv(s[j]) or (s[j] == " " and conv(s[j + 1:j + 2]))):
            j += 1                        # `λ ≤` is one `$\lambda \leq$`
        before, after = (s[i - 1:i] if i else prev), (s[j:j + 1] or nxt)
        if before in ("$", "\\") or after == "$" or after.isdigit():
            out.append(s[i:j])            # `$\alpha$$x$` or `$\alpha$1` would not read as maths
        else:
            run = s[i:j]
            body = _join([SYMBOL.get(c, c) for c in run])
            out.append(body if body == "-" else f"${body}$")
            n.update(run.replace(" ", ""))
        i = j
    return "".join(out)


def to_pdf(text: str, keep: Callable[[str], bool] = lambda ch: False) -> tuple[str, Counter]:
    """`text` with every character the build cannot set, and that has a
    spelling here, rewritten; and how many of each were."""
    n: Counter = Counter()
    if all(ord(ch) < 128 or keep(ch) for ch in text):
        return text, n
    out, at = [], 0
    # the front matter is YAML: in a double-quoted title `\\alpha` is an escape,
    # so only punctuation is rewritten there and a symbol is left for the check
    fm = re.match(r"---[ \t]*\n.*?\n(?:---|\.\.\.)[ \t]*(?:\n|\Z)", text, re.S)
    if fm:
        for ch in fm.group(0):
            if ord(ch) > 127 and not keep(ch) and ch in PUNCT:
                n[ch] += 1
        out.append("".join(PUNCT.get(ch, ch) if ord(ch) > 127 and not keep(ch) else ch
                           for ch in fm.group(0)))
        at = fm.end()
    for m in _REGION.finditer(text, at):
        out.append(_prose(text[at:m.start()], keep, n, text[at - 1:at] if at else "", text[m.start()]))
        out.append(m.group(0) if m.group("code") else _math(m.group(0), keep, n))
        at = m.end()
    out.append(_prose(text[at:], keep, n, text[at - 1:at] if at else ""))
    return "".join(out), n


def said(n: Counter) -> str:
    """`n` as a line for a report: what was rewritten, and how often."""
    parts = [f"{ch!r} (U+{ord(ch):04X}) x{k}" for ch, k in n.most_common()]
    return (f"rewrote {sum(n.values())} character(s) the PDF build cannot set as ones it can: "
            + ", ".join(parts[:8]) + (" ..." if len(parts) > 8 else ""))
