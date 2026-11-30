"""Checks from the "finalization" step before typesetting: spaces around markers, notes and quotation marks.

They read the raw files (markers are needed) of the checked books. A Paratext user menu changes these places with
regular expressions; here each place is a warning that says what to change, the text is never changed.

- quote-spaces: two quotation marks of different levels next to each other (”’ or «„) with another space between
  them than the project nearly always uses there (usually a narrow no-break space U+202F).
- digit-hyphens: a hyphen-minus between two digits (10-12) when the project nearly always writes another sign there
  (a non-breaking hyphen ‑ or a dash –). Verse numbers, \\fr, \\xo and link attributes are not counted.
- marker-spaces: a space before the end of a character marker ('the \\nd Lord \\nd*'): the space belongs after it.
- footnote-spaces: a space at the end of a footnote (before \\f*); a space before a footnote when the project nearly
  always writes the note right after the word; a letter right after \\f* (a missing space).
- outline-references: a reference in a book outline line (\\io) without \\ior … \\ior*.
- chapter-end-headings: a heading (\\s, \\ms) as the last line of a chapter: it belongs after the next \\c.
- m-after-heading: \\m (a paragraph that goes on from the text before) right after a heading: the heading
  starts something new, so the paragraph is \\p.
- duplicate-footnotes: a footnote with the same text as a footnote shortly before it (within DUP_DISTANCE
  characters, about a page) without \\cat dup\\cat*. In typesetting, when both are on one page, the second note is
  removed and its caller is the caller of the first one; \\cat dup\\cat* marks the notes for that.
- footnote-references: a note without \\fr (\\xo in a cross reference) when the project nearly always writes it;
  \\fr with only the chapter (\\fr 8 -> \\fr 8:0); a note with no text.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from collections.abc import Iterator

from checker.model import WARNING, CheckContext, Finding
from checker.structure import PERIPHERAL_BOOKS, note_has_text
from checker.usfm import remove_attributes
from checker.verses import RawRefs

MIN_USUAL = 20  # the usual form is used at least this often
MIN_SHARE = 0.9  # and in at least this part of the places
NNBSP = chr(0x202F)
CHARACTER_MARKERS_RE = r"(?:\\\+?[a-z]+\d*\*?[ ]?)*"  # markers between two quotation marks do not count


class _Source:
    """One checked book: the file without attributes, and chapter:verse of an offset."""

    def __init__(self, book: str, content: str) -> None:
        self.book = book
        self.text = remove_attributes(content)
        self._refs: RawRefs | None = None

    def ref(self, offset: int) -> str:
        if self._refs is None:
            self._refs = RawRefs(self.text)
        chapter, verse = self._refs.at(offset)
        return f"{chapter}:{verse}"

    def context(self, start: int, end: int) -> str:
        return " ".join(self.text[max(start - 40, 0):end + 40].split())

    def finding(self, start: int, end: int, check: str, item: str, message: str) -> Finding:
        return Finding(self.book, self.ref(start), WARNING, check, item, message, self.context(start, end))


def _sources(sources: list[tuple[str, str]]) -> list[_Source]:
    return [_Source(book, content) for book, content in sources]


def _usual(counts: Counter) -> str | None:
    """The form used in >=90% of >=20 places, or None."""
    if not counts:
        return None
    usual, count = counts.most_common(1)[0]
    return usual if count >= MIN_USUAL and count >= sum(counts.values()) * MIN_SHARE else None


def _space_name(space: str) -> str:
    if not space:
        return "nothing"
    if space == " ":
        return "a space"
    return " + ".join(f"{unicodedata.name(ch, 'SPACE').lower()} (U+{ord(ch):04X})" for ch in space)


# --- quote-spaces ---

def check_quote_spaces(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    openers = {opener for opener, _ in ctx.settings.quote_levels if opener}
    closers = {closer for _, closer in ctx.settings.quote_levels if closer}
    marks = "".join(sorted(ch for mark in openers | closers for ch in mark))
    if not marks:
        return
    pair_re = re.compile(rf"([{re.escape(marks)}]){CHARACTER_MARKERS_RE}(\s*){CHARACTER_MARKERS_RE}"
                         rf"([{re.escape(marks)}])")
    places = []
    for source in _sources(sources):
        for match in pair_re.finditer(source.text):
            first, second = match.group(1), match.group(3)
            if first == second or "\n" in match.group(2):
                continue
            # Two marks of different levels, both opening (“‘) or both closing (’”).
            if (first in openers and second in openers) or (first in closers and second in closers):
                places.append((source, match))
    usual = _usual(Counter(match.group(2) for _, match in places))
    if usual is None:
        return
    for source, match in places:
        space = match.group(2)
        if space == usual:
            continue
        marks_text = f"{match.group(1)}{space}{match.group(3)}"
        better = f"{match.group(1)}{usual}{match.group(3)}"
        yield source.finding(match.start(), match.end(), "quote-spaces", marks_text,
                             f"change '{marks_text}' to '{better}': between two quotation marks the project nearly "
                             f"always has {_space_name(usual)}, here it has {_space_name(space)}")


# --- digit-hyphens ---

DIGIT_DASH_RE = re.compile(r"(?<=\d)([-\u2010\u2011\u2012\u2013\u2014])(?=\d)")
# Numbers of markers, not text: verse and chapter numbers, \vp, the reference of a note.
NOT_TEXT_BEFORE_RE = re.compile(r"\\(?:v|c|vp|fr|xo)\s[^\\\s]*$")


def check_digit_hyphens(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    places = []
    for source in _sources(sources):
        if source.book in PERIPHERAL_BOOKS:
            continue
        for match in DIGIT_DASH_RE.finditer(source.text):
            if not NOT_TEXT_BEFORE_RE.search(source.text, max(match.start() - 20, 0), match.start()):
                places.append((source, match))
    counts = Counter(match.group(1) for _, match in places)
    others = Counter({sign: count for sign, count in counts.items() if sign != "-"})
    # The project's sign: the most used one; a project that writes "-" itself is left alone.
    if not others or counts["-"] > sum(counts.values()) * (1 - MIN_SHARE) or sum(others.values()) < MIN_USUAL:
        return
    usual = others.most_common(1)[0][0]
    name = unicodedata.name(usual).lower()
    for source, match in places:
        if match.group(1) != "-":
            continue
        number = re.search(r"\d+-\d+", source.text[max(match.start() - 10, 0):match.end() + 10]).group()
        better = number.replace("-", usual)
        yield source.finding(match.start(), match.end(), "digit-hyphens", number,
                             f"change '{number}' to '{better}' ({name} U+{ord(usual):04X}): "
                             f"{sum(others.values())} of {len(places)} such numbers use it")


# --- marker-spaces ---

# A space before the end of a character marker; not \f* \x* \fe* (notes) and not \fv* (special-spaces wants U+202F).
SPACE_BEFORE_END_RE = re.compile(r"(?<=\S)([ \t]+)(\\\+?(?!(?:f|x|fe|ef|ex|fv)\*)[a-z]+\d*\*)")


def check_marker_spaces(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    for source in _sources(sources):
        for match in SPACE_BEFORE_END_RE.finditer(source.text):
            marker = match.group(2)
            word = re.search(r"\S+$", source.text[:match.start()]).group()
            yield source.finding(match.start(), match.end(), "marker-spaces", marker,
                                 f"a space before '{marker}': change '{word} {marker}' to '{word}{marker} ' "
                                 "(the space goes after the end of the marker)")


# --- note-markers, notes-in-spans ---

NOTE_START_MARKERS = frozenset({"f", "fe", "ef", "x", "ex"})
# Markers inside notes that close by themselves at the next marker or at the end of the note (no \fq* needed).
# Not \xt (it is also used in the text and often closed), \fv (always closed: \fv 13\fv*), \fdc \xdc \fm (paired).
SELF_CLOSING_NOTE_MARKERS = frozenset({"fr", "ft", "fq", "fqa", "fk", "fl", "fw", "fp",
                                       "xo", "xk", "xq", "xta", "xop", "xot", "xnt"})
NOT_TEXT_SPANS = frozenset({"fig", "cat", "ca", "va", "vp", "fv", "rb"})  # not a style the note would stand in
MARKER_TOKEN_RE = re.compile(r"\\(\+?)([a-z]+\d*)(\*?)")
CALLER_ONLY_RE = re.compile(r"\s*[^\s\\]+\s*")  # the caller of a note ("+", "-", "a") with its spaces
NOTE_REFERENCE_RE = re.compile(r"\\(?:fr|xo)\s[^\\]*")


def check_note_markers(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    """A self-closing marker of a note written again while it is still open (\\fq four \\fq hundred), or closed by
    hand (\\fqa …\\fqa*). Only a marker without + closes the one before it: after \\+xt …\\+xt* or \\+fv 13\\+fv*
    the outer marker is still open; after \\fv 13\\fv* the quote goes on with a new \\fqa (that is right)."""
    for source in _sources(sources):
        text = source.text
        in_note, last = False, None
        note_start, note_end, references = 0, 0, 0
        for match in MARKER_TOKEN_RE.finditer(text):
            plus, name, closing = match.groups()
            if name in NOTE_START_MARKERS:
                in_note, last = not closing, None
                note_start, note_end, references = match.start(), match.end(), 0
                continue
            if not in_note or plus:
                continue
            marker = f"\\{name}"
            if name == "cat" and not closing and not CALLER_ONLY_RE.fullmatch(text, note_end, match.start()):
                # \f + \fr 8:0 \cat dup\cat*\ft …: \cat belongs right after the caller, the same in every note.
                category = re.match(r"\\cat\s[^\\]*\\cat\*", text[match.start():])
                shown = category.group() if category else "\\cat"
                start = " ".join(text[note_start:note_end].split()) + " " + \
                    (CALLER_ONLY_RE.match(text, note_end).group().strip())
                yield source.finding(match.start(), match.end(), "note-markers", shown,
                                     f"'{shown}' is not right after the caller: move it to the start of the note "
                                     f"('{start} {shown}\\fr …')")
            if name in ("fr", "xo") and not closing:
                references += 1
                if references > 1 and name != last:
                    reference = " ".join(NOTE_REFERENCE_RE.match(text, match.start()).group().split())
                    yield source.finding(match.start(), match.end(), "note-markers", reference,
                                         f"a second '{marker}' in one note: remove '{reference}'")
            if closing:
                if name in SELF_CLOSING_NOTE_MARKERS:
                    yield source.finding(match.start(), match.end(), "note-markers", f"{marker}*",
                                         f"'{marker}*': {marker} closes by itself at the next marker or at the end "
                                         f"of the note: remove '{marker}*' (if text follows, change it to '\\ft ')")
                continue
            if name == last and name in SELF_CLOSING_NOTE_MARKERS:
                between = " ".join(text[previous_end:match.start()].split())
                fix = "remove the second one" if name == "ft" else \
                    "remove the second one, or should the words between them be '\\ft'?"
                yield source.finding(match.start(), match.end(), "note-markers", f"{marker} {between} {marker}",
                                     f"'{marker}' comes again, but the first '{marker}' is still open: {fix}")
            last, previous_end = name, match.end()


def check_notes_in_spans(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    """A note inside a character style of the text (\\wj … \\f + …\\f* … \\wj*): the style must be closed before the
    note and opened again after it, or the note is printed in that style."""
    for source in _sources(sources):
        text = source.text
        paired = {m.group(2) for m in MARKER_TOKEN_RE.finditer(text) if m.group(3)}
        spans: list[str] = []
        in_note = False
        for match in MARKER_TOKEN_RE.finditer(text):
            plus, name, closing = match.groups()
            if name in NOTE_START_MARKERS:
                if not closing and spans:
                    kind = "cross reference" if name in ("x", "ex") else "footnote"
                    outer = " … ".join(f"\\{span}" for span in spans)
                    yield source.finding(match.start(), match.end(), "notes-in-spans", f"\\{spans[-1]}",
                                         f"a {kind} inside '{outer} … \\{spans[-1]}*': close '\\{spans[-1]}' before "
                                         f"'\\{name}' and open it again after '\\{name}*'")
                in_note = not closing
                continue
            if in_note or name in NOT_TEXT_SPANS:
                continue
            if name in paired:
                if closing:
                    if name in spans:
                        del spans[len(spans) - 1 - spans[::-1].index(name):]
                elif plus:
                    spans.append(name)
                else:
                    spans = [name]
            elif name not in ("v", "c") and not closing:
                spans = []  # a paragraph marker ends the open styles (a style left open is a usfm finding)


# --- footnote-spaces ---

SPACE_AT_NOTE_END_RE = re.compile(r"(\s+(?:\\ft\s*)?)\\(fe?)\*")
NOTE_START_RE = re.compile(r"(?<=\S)( *)\\(fe?)\s")
NOTE_END_RE = re.compile(r"\\(fe?)\*(\w)")


def check_footnote_spaces(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    texts = _sources(sources)
    for source in texts:
        for match in SPACE_AT_NOTE_END_RE.finditer(source.text):
            yield source.finding(match.start(), match.end(), "footnote-spaces", f"\\{match.group(2)}*",
                                 f"a space at the end of the note: remove it before '\\{match.group(2)}*'")
    # A note after a word: with or without a space, as the project nearly always writes it.
    starts = [(source, match) for source in texts for match in NOTE_START_RE.finditer(source.text)
              if not re.search(r"\\(?:[a-z]+\d*\*?|v \S+|c \S+)$", source.text[max(match.start() - 12, 0):match.start()])]
    if _usual(Counter(bool(match.group(1)) for _, match in starts)) is False:
        for source, match in starts:
            if match.group(1):
                word = re.search(r"\S+$", source.text[:match.start()]).group()
                yield source.finding(match.start(), match.end(), "footnote-spaces", f"\\{match.group(2)}",
                                     f"a space before the note: change '{word} \\{match.group(2)}' to "
                                     f"'{word}\\{match.group(2)}' (the other notes stand right after the word)")
    # A letter right after the end of a note: a space is missing (unless the project glues them: no spaces).
    ends = Counter()
    for source in texts:
        for match in re.finditer(r"\\fe?\*(.)", source.text):
            ends[match.group(1).isalnum()] += 1
    if ends[True] and ends[True] <= sum(ends.values()) * (1 - MIN_SHARE):
        for source in texts:
            for match in NOTE_END_RE.finditer(source.text):
                word = re.match(r"\w+", source.text[match.start(2):]).group()
                yield source.finding(match.start(), match.end(), "footnote-spaces", f"\\{match.group(1)}*",
                                     f"no space after the note: change '\\{match.group(1)}*{word}' to "
                                     f"'\\{match.group(1)}* {word}'")


# --- outline-references ---

OUTLINE_LINE_RE = re.compile(r"\\io\d*\s([^\n]*)")


def check_outline_references(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    separator = re.escape(ctx.settings.chapter_verse_separator or ":")
    reference_re = re.compile(rf"(?<![\d\w])\d+{separator}\d+(?:[\u2010-\u2014-]\d+(?:{separator}\d+)?)?")
    for source in _sources(sources):
        for line in OUTLINE_LINE_RE.finditer(source.text):
            body = line.group(1)
            outside = re.sub(r"\\ior\s.*?\\ior\*", lambda m: " " * len(m.group()), body)
            for match in reference_re.finditer(outside):
                start = line.start(1) + match.start()
                reference = match.group()
                yield source.finding(start, start + len(reference), "outline-references", reference,
                                     f"mark the reference of the outline line: change '{reference}' to "
                                     f"'\\ior {reference}\\ior*'")


# --- chapter-end-headings ---

PARAGRAPH_RE = re.compile(r"\\([a-z]+\d*)(?=\s)")
HEADING_RE = re.compile(r"(?:s\d*|ms\d*)$")
UNDER_HEADING = frozenset({"r", "mr", "sr", "sp"})  # lines that belong to the heading above them
PARAGRAPH_MARKERS = re.compile(r"(?:c|p|m|pi\d*|mi|nb|pm[ocr]?|po|pr|pc|cls|q\d*|qm\d*|qc|qr|qa|qd|b|s\d*|ms\d*|mr|"
                               r"r|sr|sp|d|li\d*|lim\d*|lf|lh|tr|cl|cd|v)$")


def check_chapter_end_headings(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    for source in _sources(sources):
        if source.book in PERIPHERAL_BOOKS:
            continue
        markers = [(m.group(1), m.start()) for m in PARAGRAPH_RE.finditer(source.text)
                   if PARAGRAPH_MARKERS.match(m.group(1))]
        for index, (name, start) in enumerate(markers):
            if not HEADING_RE.match(name):
                continue
            rest = index + 1
            while rest < len(markers) and markers[rest][0] in UNDER_HEADING:
                rest += 1
            if rest < len(markers) and markers[rest][0] != "c":
                continue
            title = source.text[start:].split("\n", 1)[0][len(name) + 2:].strip()
            where = "the end of the book" if rest == len(markers) else "the end of the chapter"
            yield source.finding(start, start + len(name) + 1, "chapter-end-headings", title,
                                 f"the heading \\{name} '{title}' stands at {where}: move it after the next \\c")


# --- m-after-heading ---

HEADINGS_BEFORE_M = re.compile(r"(?:s\d*|ms\d*|mr|r|d)$")


def check_m_after_heading(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    for source in _sources(sources):
        markers = [(m.group(1), m.start()) for m in PARAGRAPH_RE.finditer(source.text)
                   if PARAGRAPH_MARKERS.match(m.group(1))]
        for (before, _), (name, start) in zip(markers, markers[1:]):
            if name == "m" and HEADINGS_BEFORE_M.match(before):
                yield source.finding(start, start + 2, "m-after-heading", "\\m",
                                     f"change '\\m' to '\\p': a paragraph right after a heading (\\{before}) is a new "
                                     "paragraph, not one that goes on")


# --- list-markers ---

LIST_ITEM_RE = re.compile(r"(?:li|lim)\d*$")
EMBEDDED_RE = re.compile(r"pm[rc]?$")  # \pm, \pmr, \pmc: lines of embedded text (a letter)
OWN_LIST_RE = re.compile(r"\\z[a-z]*li[a-z]*\d*\b")  # a list item made with an own marker inside a line (\zli1)
PASS_OVER = frozenset({"b", "c", "r", "mr", "sr", "sp"})  # lines between \lh and its list (and headings, below)


def _paragraphs(source: _Source) -> list[tuple[str, int, str]]:
    """(marker, start, text up to the next paragraph marker) of each paragraph; \\v and \\c are not paragraphs."""
    found = [(m.group(1), m.start()) for m in PARAGRAPH_RE.finditer(source.text)
             if PARAGRAPH_MARKERS.match(m.group(1)) and m.group(1) not in ("v", "c")]
    ends = [start for _, start in found[1:]] + [len(source.text)]
    return [(name, start, source.text[start:end]) for (name, start), end in zip(found, ends)]


CHAPTER_RE = re.compile(r"\\c\s")


def _chapter_between(paragraphs: list, first: int) -> bool:
    """A \\c between paragraph `first` and the next one (the text of a paragraph runs up to the next one)."""
    return CHAPTER_RE.search(paragraphs[first][2]) is not None


def _next(paragraphs: list, index: int, step: int, skip) -> int | None:
    """Index of the nearest paragraph in direction `step` that `skip` does not pass over; None at the edge of the
    chapter: an \\lf at the start of a chapter does not close a list of the chapter before."""
    while True:
        index += step
        if not 0 <= index < len(paragraphs) or _chapter_between(paragraphs, min(index, index - step)):
            return None
        if not skip(paragraphs[index][0]):
            return index


POETRY_LINE_RE = re.compile(r"(?:q|qm)(\d*)$")
PLAIN_PARAGRAPH_RE = re.compile(r"(?:p|m|mi|nb|pi\d*)$")


def _level(marker: str) -> str:
    return re.sub(r"\D", "", marker) or "1"


def _run_after(paragraphs: list, last: int, kind: re.Pattern) -> bool:
    """The lines up to `last` (of one kind) come right after a line of `kind` in the same chapter: the place was
    reported at the first line of the run (\\li1 \\q1 \\q2 \\li2 = poetry lines in a list, said once)."""
    run = paragraphs[last][0]
    same = LIST_ITEM_RE if LIST_ITEM_RE.match(run) else POETRY_LINE_RE
    index = last
    while index > 0 and same.match(paragraphs[index][0]) and not _chapter_between(paragraphs, index - 1):
        index -= 1
        if kind.match(paragraphs[index][0]):
            return True
    return False


def _mixed_list(paragraphs: list, index: int) -> str:
    """A poetry line right next to a list line (\\li1 … \\q2 …), or a plain paragraph between two list lines: one
    marker of the list is wrong. "" = nothing to report."""
    if index == 0:
        return ""
    if _chapter_between(paragraphs, index - 1):
        return ""
    marker, before = paragraphs[index][0], paragraphs[index - 1][0]
    after = (paragraphs[index + 1][0] if index + 1 < len(paragraphs) and not _chapter_between(paragraphs, index)
             else "")
    if POETRY_LINE_RE.match(marker) and LIST_ITEM_RE.match(before) and not _run_after(paragraphs, index - 1,
                                                                                       POETRY_LINE_RE):
        return (f"a poetry line \\{marker} right after a list line \\{before}: change '\\{marker}' to "
                f"'\\li{_level(marker)}'?")
    if LIST_ITEM_RE.match(marker) and POETRY_LINE_RE.match(before) and not _run_after(paragraphs, index - 1,
                                                                                      LIST_ITEM_RE):
        return (f"a list line \\{marker} right after a poetry line \\{before}: change '\\{marker}' to "
                f"'\\q{_level(marker)}'? (or put \\b between them)")
    if PLAIN_PARAGRAPH_RE.match(marker) and LIST_ITEM_RE.match(before) and LIST_ITEM_RE.match(after):
        return f"a paragraph \\{marker} between two list lines: change '\\{marker}' to '\\li{_level(marker)}'?"
    return ""


def check_list_markers(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    """\\lh (the line before a list) and \\lf (the line after it), \\pmo and \\pmc put the wrong way round."""
    for source in _sources(sources):
        paragraphs = _paragraphs(source)

        def name(index):
            return paragraphs[index][0] if index is not None else ""

        def is_list(index):
            # A poetry line inside a list (\li1 \q2) is a list line with a wrong marker: reported once, at itself.
            return index is not None and (LIST_ITEM_RE.match(paragraphs[index][0]) is not None
                                          or OWN_LIST_RE.search(paragraphs[index][2]) is not None
                                          or (POETRY_LINE_RE.match(paragraphs[index][0]) is not None
                                              and _mixed_list(paragraphs, index) != ""))

        for index, (marker, start, text) in enumerate(paragraphs):
            mixed = _mixed_list(paragraphs, index)
            if mixed:
                yield source.finding(start, start + len(marker) + 1, "list-markers", f"\\{marker}", mixed)
                continue
            if marker not in ("lh", "lf", "pmo", "pmc") or OWN_LIST_RE.search(text):
                continue
            same_or_blank = lambda other: other in ("b", marker)  # noqa: E731
            message = ""
            if marker == "lh":
                after = _next(paragraphs, index, 1,
                              lambda other: other in PASS_OVER or other == "lh" or HEADING_RE.match(other))
                if is_list(after):
                    continue
                if is_list(_next(paragraphs, index, -1, same_or_blank)):
                    message = "change '\\lh' to '\\lf'? \\lh is the line before a list, but the list is before it"
                elif name(after) == "lf":
                    message = "no list between \\lh and \\lf: did the list lines lose their markers (\\li1)?"
                elif after is None and index + 1 < len(paragraphs):
                    message = ("\\lh at the end of a chapter: \\lh is the line before a list, and the list must be "
                               "in the same chapter")
                else:
                    message = "no list after \\lh: \\lh is the line before a list"
            elif marker == "lf":
                if is_list(_next(paragraphs, index, -1, same_or_blank)):
                    continue
                if name(_next(paragraphs, index, -1, same_or_blank)) == "lh":
                    continue  # reported at the \lh: no list between them
                if is_list(_next(paragraphs, index, 1, same_or_blank)):
                    message = "change '\\lf' to '\\lh'? \\lf is the line after a list, but the list comes after it"
                elif _next(paragraphs, index, -1, same_or_blank) is None and index > 0:
                    message = ("\\lf at the start of a chapter: \\lf is the line after a list, and the list must be "
                               "in the same chapter")
                else:
                    message = "no list before \\lf: \\lf is the line after a list"
            elif marker == "pmo":
                after = _next(paragraphs, index, 1, same_or_blank)
                if EMBEDDED_RE.match(name(after)):
                    continue
                if EMBEDDED_RE.match(name(_next(paragraphs, index, -1, same_or_blank))):
                    message = "change '\\pmo' to '\\pmc'? \\pmo opens a letter, but the letter is before it"
            else:
                before = _next(paragraphs, index, -1, same_or_blank)
                if EMBEDDED_RE.match(name(before)) or name(before) == "pmo":
                    continue
                if EMBEDDED_RE.match(name(_next(paragraphs, index, 1, same_or_blank))):
                    message = "change '\\pmc' to '\\pmo'? \\pmc closes a letter, but the letter comes after it"
            if message:
                yield source.finding(start, start + len(marker) + 1, "list-markers", f"\\{marker}", message)


# --- duplicate-footnotes ---

DUP_DISTANCE = 7000  # characters of the file from one note to the next: about one printed page
FOOTNOTE_RE = re.compile(r"\\f\s+\S+(.*?)\\f\*", re.S)
CATEGORY_RE = re.compile(r"\\cat\s([^\\]*)\\cat\*")


def check_duplicate_footnotes(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    for source in _sources(sources):
        last: dict[str, tuple[int, int]] = {}  # note text -> (start, end) of the last note with it
        for match in FOOTNOTE_RE.finditer(source.text):
            # \cat may stand after \fr too (note-markers asks to move it); it is not part of the text.
            categories = " ".join(CATEGORY_RE.findall(match.group(1)))
            body = " ".join(NOTE_REFERENCE_RE.sub(" ", CATEGORY_RE.sub(" ", match.group(1))).split())
            if not body:
                continue
            earlier = last.get(body)
            last[body] = (match.start(), match.end())
            if earlier is None or match.start() - earlier[1] > DUP_DISTANCE:
                continue
            if re.search(r"\bdup\b", categories):
                continue
            shown = re.sub(r"\\\+?[a-z]+\d*\*?\s?", "", body)
            yield source.finding(match.start(), match.end(), "duplicate-footnotes", shown[:60],
                                 f"the same note is at {source.book} {source.ref(earlier[0])}, shortly before: add '\\cat dup\\cat*' "
                                 "after the caller (\\f + \\cat dup\\cat*\\fr …). When both notes are on one page, "
                                 "typesetting removes this one and gives it the caller of the first")


# --- footnote-references ---

ANY_NOTE_RE = re.compile(r"\\(f|fe|ef|x|ex)\s(.*?)\\\1\*", re.S)
NOTE_INSIDE_RE = re.compile(r"\\(?:f|fe|ef|x|ex)\s")
NOTE_REFERENCE = {"f": "fr", "fe": "fr", "ef": "fr", "x": "xo", "ex": "xo"}


def check_footnote_references(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    """A note without its reference (\\f + \\ft …: no \\fr; \\x - \\xt …: no \\xo) when the project nearly always
    writes one in such notes; a note with no text at all. Introductions and front/back matter are not counted."""
    separator = ctx.settings.reference_format.chapter_verse
    without: dict[str, list[tuple[_Source, re.Match]]] = {}
    counts: Counter = Counter()
    for source in _sources(sources):
        if source.book in PERIPHERAL_BOOKS:
            continue
        for match in ANY_NOTE_RE.finditer(source.text):
            name, inner = match.groups()
            if NOTE_INSIDE_RE.search(inner):
                continue  # a note started inside a note: usfm reports it
            note = match.group()
            if not note_has_text(note):
                yield source.finding(match.start(), match.end(), "footnote-references", " ".join(note.split()),
                                     f"a note with no text: write the note or remove '{' '.join(note.split())}'")
                continue
            chapter = source.ref(match.start()).split(":")[0]
            if chapter == "0":
                continue  # an introduction: its notes often have no reference
            reference = NOTE_REFERENCE[name]
            counts[name] += 1
            written = re.search(rf"\\{reference}\s+([^\\]*)", inner)
            if not written:
                without.setdefault(name, []).append((source, match))
            elif re.fullmatch(r"\d+", written.group(1).strip()):
                # '\fr 8 ' names only the chapter: a note before verse 1 is '\fr 8:0 ' (user rule 2026-11-19).
                shown = " ".join(written.group().split())
                verse = source.ref(match.start()).split(":")[1]
                better = f"\\{reference} {written.group(1).strip()}{separator}{verse}"
                yield source.finding(match.start(), match.end(), "footnote-references", shown,
                                     f"'{shown}' names only the chapter: change it to '{better}'")
    for name, places in without.items():
        total = counts[name]
        if total < MIN_USUAL or total - len(places) < total * MIN_SHARE:
            continue  # the project does not write the reference in nearly all notes
        reference = NOTE_REFERENCE[name]
        for source, match in places:
            chapter, verse = source.ref(match.start()).split(":")
            place = f"{chapter}{separator}{verse}"
            start = " ".join(match.group()[:len(name) + 1 + len(CALLER_ONLY_RE.match(match.group(2)).group())].split())
            yield source.finding(match.start(), match.end(), "footnote-references", start,
                                 f"no '\\{reference}' in this note: add '\\{reference} {place} ' after the caller "
                                 f"('{start} \\{reference} {place} …'); {total - len(places)} of {total} such notes "
                                 "have it")


# --- intro-markers ---

FIRST_CHAPTER_RE = re.compile(r"\\c\s+(\S*)")
# Paragraph markers allowed before the first chapter: identification, titles and the introduction.
BOOK_HEAD_MARKERS = re.compile(r"(?:id|ide|h\d*|toc\d*|toca\d*|rem|sts|usfm|restore|mt\d*|mte\d*|cl|cp|"
                               r"imt\d*|imte\d*|is\d*|ip|ipi|im|imi|ipq|imq|ipr|iq\d*|ib|ili\d*|iot|io\d*|iex|ie)$")
# Markers that make an introduction (not \ie alone: one project puts only \ie in every book).
INTRO_TEXT_MARKERS = re.compile(r"(?:imt\d*|imte\d*|is\d*|ip|ipi|im|imi|ipq|imq|ipr|iq\d*|ib|ili\d*|iot|io\d*|iex)$")


def _intro_marker_for(name: str) -> str:
    """The introduction marker for a text marker: \\p -> \\ip, \\q1 -> \\iq1, \\s1 -> \\is1; "" if there is none."""
    candidate = "i" + name
    return candidate if BOOK_HEAD_MARKERS.match(candidate) else ""


def check_intro_markers(sources: list[tuple[str, str]], ctx: CheckContext) -> Iterator[Finding]:
    """Before the first chapter only identification, title and introduction markers; an introduction ends with
    \\ie, once (user request 2026-11-30; measured on the repo projects: 0-2 per project)."""
    for source in _sources(sources):
        if source.book in PERIPHERAL_BOOKS:
            continue
        text = source.text
        chapter = FIRST_CHAPTER_RE.search(text)
        if not chapter:
            continue
        before = f"before '\\c {chapter.group(1)}'"
        paired = {m.group(2) for m in MARKER_TOKEN_RE.finditer(text) if m.group(3)}
        markers: list[tuple[str, int]] = []
        in_note = False
        for match in MARKER_TOKEN_RE.finditer(text, 0, chapter.start()):
            plus, name, closing = match.groups()
            if name in NOTE_START_MARKERS:
                in_note = not closing
            elif not (in_note or plus or closing or name in paired):
                markers.append((name, match.start()))
        for name, start in markers:
            if not BOOK_HEAD_MARKERS.match(name):
                better = _intro_marker_for(name)
                change = f"change it to '\\{better}'" if better else "use an introduction marker (\\ip, \\is1, \\iq1 …)"
                yield source.finding(start, start + len(name) + 1, "intro-markers", f"\\{name}",
                                     f"'\\{name}' is a marker of the Scripture text, but it stands in the "
                                     f"introduction ({before}): {change}")
        ends = [start for name, start in markers if name == "ie"]
        for start in ends[1:]:
            yield source.finding(start, start + 3, "intro-markers", "\\ie",
                                 "'\\ie' twice: remove this one (one '\\ie' ends the introduction)")
        if not any(INTRO_TEXT_MARKERS.match(name) for name, _ in markers):
            continue
        last_name, last_start = markers[-1]
        if last_name != "ie":
            what = "'\\ie' stands before other introduction lines: move it" if ends else "add '\\ie'"
            yield source.finding(last_start, last_start + len(last_name) + 1, "intro-markers", "\\ie",
                                 f"the introduction does not end with '\\ie': {what} {before}")
