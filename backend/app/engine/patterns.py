"""Patterns whose matching time explodes.

Category and flow rules are searched in every row, every night. Python's `re`
backtracks: a repeat around something that can match the same text in two ways
doubles the work with every repetition, so one such rule and one unlucky row
keep the run busy for hours. This says why a pattern cannot be used, or None.

The same check as `patternProblem` in ui/packages/data/src/categorize.ts (which
also refuses what JavaScript and Python read differently); the cases both must
agree on are in ui/fixtures/patterns.json.

It looks at the shape only and errs on the side of refusing. A group may repeat
without limit when each repetition can be read in one way:
- no repeat inside that is itself unlimited or large;
- choices start with different letters or digits;
- nothing optional, unless the group is one sequence that starts with a
  character found nowhere else in it and has one optional part.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Callable, Optional

TOO_COMPLEX = "Too complex"
# A count above this is as good as no limit.
LARGE = 8
# Unlimited repeats of broad atoms one after another: the work grows with the
# length of the text to this power.
MAX_WIDE = 4
# Ways to read a text by its optional parts, choices and repeats; an unlimited
# repeat counts as SPREAD.
MAX_WAYS = 20_000
SPREAD = 6

_COUNT = re.compile(r"\{(\d*)(,?)(\d*)\}")
_HEAD = re.compile(r"\(\?(?:[:=!>|]|<[=!]|P?<\w+>|P=\w+|[a-zA-Z]*(?:-[a-zA-Z]+)?:|\(\w+\))")
_FLAGS = re.compile(r"\(\?(?:[a-zA-Z]+(?:-[a-zA-Z]+)?|#[^)]*)\)")
_ALNUM = re.compile(r"[a-z0-9 ]")

Atom = Callable[[str], bool]  # whether it can match a character


@dataclass
class _Group:
    inner: bool = False       # holds an unlimited or large repeat
    choice: bool = False      # holds a choice
    optional: int = 0         # parts of it whose length varies
    ways: int = 1             # of reading the branch at hand
    done: list = field(default_factory=list)   # of the branches before it
    heads: list = field(default_factory=list)  # what those begin with
    head: Optional[str] = None  # the character this branch begins with ("" when it is not one)
    mark: Optional[str] = None  # the character the group begins with, exactly once
    n: int = 0                # unlimited repeats of broad atoms on this branch
    most: int = 0             # and on the branch that has most
    atoms: list = field(default_factory=list)

    def begin(self, c: str, once: bool) -> None:
        if self.head is None:
            self.head = c
        if self.mark is None:
            self.mark = c if once else ""

    def branch(self) -> None:
        self.done.append(self.ways)
        self.heads.append(self.head or "")
        self.most = max(self.most, self.n)
        self.ways, self.head, self.n = 1, None, 0

    def close(self) -> None:
        self.branch()
        if len(self.done) == 1:
            self.ways = self.done[0]
            return
        self.choice = True
        plain = all(_ALNUM.fullmatch(h.lower()) for h in self.heads)
        apart = plain and len({h.lower() for h in self.heads}) == len(self.heads)
        self.ways = max(self.done) if apart else sum(self.done)

    def delimited(self) -> bool:
        """Every repetition starts with a character that is nowhere else in it."""
        head = self.mark
        return (
            not self.choice and self.optional == 1 and bool(head)
            and not any(a(x) for a in self.atoms[1:] for x in (head.lower(), head.upper()))
        )


def _repeat(p: str, i: int) -> tuple[int, Optional[int], int]:
    """(least, most or None, length) of the repeat at `i`; (1, 1, 0) for none."""
    c = p[i:i + 1]
    least, most, size = 1, 1, 0
    if c == "*":
        least, most, size = 0, None, 1
    elif c == "+":
        least, most, size = 1, None, 1
    elif c == "?":
        least, most, size = 0, 1, 1
    elif c == "{":
        m = _COUNT.match(p, i)
        if m and (m[1] or m[3]):
            least = int(m[1] or 0)
            most = (int(m[3]) if m[3] else None) if m[2] else least
            size = len(m[0])
    # lazy or possessive: the same set of ways
    if size and p[i + size:i + size + 1] in ("?", "+"):
        size += 1
    return least, most, size


def _char(c: str) -> Atom:
    return lambda x: x.lower() == c.lower()


def _escape(e: str) -> Optional[Atom]:
    """What \\e can match; None for what matches no character."""
    if e in "bBAZ":
        return None
    kinds = {
        "d": str.isdigit, "s": str.isspace,
        "w": lambda x: x.isalnum() or x == "_",
        "D": lambda x: not x.isdigit(), "S": lambda x: not x.isspace(),
        "W": lambda x: not (x.isalnum() or x == "_"),
    }
    if e in kinds:
        return kinds[e]
    return (lambda x: True) if e.isalnum() else _char(e)


def _set(body: str) -> Atom:
    """A character class, by its plain members and ranges; anything else counts as everything."""
    if body.startswith("^") or "\\" in body:
        return lambda x: True
    has: list[tuple[str, str]] = []
    i = 0
    while i < len(body):
        if body[i + 1:i + 2] == "-" and i + 2 < len(body):
            has.append((body[i], body[i + 2]))
            i += 3
        else:
            has.append((body[i], body[i]))
            i += 1
    return lambda x: any(a <= y <= b for a, b in has for y in (x.lower(), x.upper()))


def pattern_problem(p: str) -> Optional[str]:
    """Why the matching time of this pattern could explode, or None. Broken
    patterns are the engine's to refuse."""
    stack = [_Group()]
    i = 0
    while i < len(p):
        c, top = p[i], stack[-1]
        wide_atom = False
        if c == "\\":
            e = p[i + 1:i + 2]
            i += 2
            atom = _escape(e) if e else None
            if atom is None:
                continue
            wide_atom = e in "wSD"
            begins = e if not e.isalnum() else ""
        elif c == "[":
            j = i + 1
            if p[j:j + 1] == "^":
                j += 1
            if p[j:j + 1] == "]":
                j += 1
            while j < len(p) and p[j] != "]":
                j += 2 if p[j] == "\\" else 1
            atom, wide_atom, begins = _set(p[i + 1:j]), True, ""
            i = j + 1
        elif c == "(":
            flags = _FLAGS.match(p, i)
            if flags:
                i += len(flags[0])
                continue
            head = _HEAD.match(p, i)
            stack.append(_Group())
            i += len(head[0]) if head else 1
            continue
        elif c == "|":
            top.branch()
            i += 1
            continue
        elif c == ")":
            if len(stack) == 1:
                return None
            g = stack.pop()
            up = stack[-1]
            g.close()
            least, most, size = _repeat(p, i + 1)
            i += 1 + size
            large = most is None or most > LARGE
            if large:
                if g.inner or (g.ways > 1 and not g.delimited()):
                    return TOO_COMPLEX
                up.inner = True
                up.n += g.most + 1
                up.ways *= SPREAD
            else:
                up.inner = up.inner or g.inner
                up.n += g.most * max(1, most)
                ways = sum(g.ways ** k for k in range(least, most + 1))
                up.ways *= ways
                if least != most:
                    up.optional += 1
            up.optional += g.optional
            up.choice = up.choice or g.choice
            up.begin(g.heads[0] if len(g.heads) == 1 and least else "",
                     least == 1 and most == 1 and not g.choice and g.heads[0] == g.mark)
            up.atoms += g.atoms
            if up.n > MAX_WIDE or up.ways > MAX_WAYS:
                return TOO_COMPLEX
            continue
        elif c in "^$?*+":
            i += 1
            continue
        else:
            atom, wide_atom, begins = (lambda x: True) if c == "." else _char(c), c == ".", "" if c == "." else c
            i += 1
        least, most, size = _repeat(p, i)
        i += size
        top.begin(begins if least else "", least == 1 and most == 1)
        top.atoms.append(atom)
        if most is None or most > LARGE:
            top.inner = True
            top.ways *= SPREAD
            if wide_atom:
                top.n += 1
        elif least != most:
            top.optional += 1
            top.ways *= most - least + 1
        if top.n > MAX_WIDE or top.ways > MAX_WAYS:
            return TOO_COMPLEX
    return None
