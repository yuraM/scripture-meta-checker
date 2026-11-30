"""phrase-variants (Unit 6, review list): a rare form of a word next to a word it nearly always stands with.

Two words next to each other with only spaces between them make a pair. A word that stands next to the same word in
many of its places makes a fixed pair ("іншим богам" 31×, "богам" stands after "іншим" in 45% of its places). A pair
that has the other word in a form one letter away ("іншими богам" 1×) and is rare next to the fixed pair is listed:
a wrong word form that every spelling check accepts, because each word alone is right. Endings count here (unlike
variants), because a wrong ending is the usual mistake: "з їхнім родинами" for 45× "їхніми родинами".

Measured on one project (2026-11-30): 81 places, 3 real mistakes and 2 doubtful; the rest are right forms
(vocative "Господи Воїнств", "після його" next to "після того"). So it is a review list, opt-in.
On all repo projects a pair written more than 3 times was always right ("aos teus" 33× next to "aos seus",
"उत्तर दिशा" 40× next to "उत्तर दिया"); the real mistakes were written 1-2 times, so such pairs are left out
(user decision 2026-11-30).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from collections.abc import Iterator, Sequence

from checker.model import WARNING, Analysis, CheckContext, Finding
from checker.tokens import Run, single_edit
from checker.usfm import Segment

MAX_RARE_SHARE = 0.10  # the rare pair is at most this share of the rare + fixed pair
MAX_RARE = 3  # ... and occurs at most this many times: a pair written more often is another word on purpose
MIN_BOND = 0.15  # the shared word stands in the fixed pair in at least this share of its places
MIN_FIXED_PAIR = 10  # the fixed pair occurs at least this many times
MIN_WORD_LENGTH = 4  # the changed word has at least this many letters (shorter words have too many neighbours)
MIN_SHARED_LENGTH = 3  # the shared word has at least this many letters

Pair = tuple[str, str]


def _pairs(paragraphs: Sequence[tuple[Segment, Sequence[Run]]]) -> Iterator[tuple[Pair, Segment, Run, Run]]:
    """Neighbouring words with only spaces between them (no punctuation, no digits)."""
    for segment, words in paragraphs:
        for first, second in zip(words, words[1:]):
            if segment.text[first.end:second.start].strip():
                continue
            if any(ch.isdigit() for ch in first.text + second.text):
                continue
            yield (first.text.lower(), second.text.lower()), segment, first, second


def check_phrase_variants(paragraphs: Sequence[tuple[Segment, Sequence[Run]]],
                          ctx: CheckContext) -> Iterator[Finding]:
    pairs: Counter[Pair] = Counter()
    words: Counter[str] = Counter()
    for _, runs in paragraphs:
        words.update(run.text.lower() for run in runs)
    for pair, _, _, _ in _pairs(paragraphs):
        pairs[pair] += 1
    # side 0: the first word changes, the second is shared; side 1 the other way.
    partners: dict[tuple[int, str], dict[str, int]] = defaultdict(dict)
    for (first, second), count in pairs.items():
        partners[(0, second)][first] = count
        partners[(1, first)][second] = count
    best: dict[Pair, tuple[Pair, int]] = {}  # rare pair -> the most frequent fixed pair it is near
    for (side, shared), others in partners.items():
        if len(shared) < MIN_SHARED_LENGTH:
            continue
        for fixed_word, fixed_count in others.items():
            if (fixed_count < MIN_FIXED_PAIR or fixed_count < MIN_BOND * words[shared]
                    or len(fixed_word) < MIN_WORD_LENGTH):
                continue
            fixed = (fixed_word, shared) if side == 0 else (shared, fixed_word)
            for word, count in others.items():
                if (word == fixed_word or len(word) < MIN_WORD_LENGTH or count > MAX_RARE
                        or count > MAX_RARE_SHARE * (count + fixed_count) or not single_edit(word, fixed_word)):
                    continue
                rare = (word, shared) if side == 0 else (shared, word)
                if rare not in best or best[rare][1] < fixed_count:
                    best[rare] = (fixed, fixed_count)
    # In the order of the text.
    for pair, segment, first, second in _pairs(paragraphs):
        if pair not in best:
            continue
        fixed, fixed_count = best[pair]
        yield Analysis(segment, [], []).finding(
            first.start, second.end - first.start, WARNING, "phrase-variants", segment.text[first.start:second.end],
            f"'{' '.join(pair)}' ({pairs[pair]}×) is rare; usually '{' '.join(fixed)}' ({fixed_count}×). "
            "Is the form of a word wrong?")
