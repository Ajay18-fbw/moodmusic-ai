"""Artist groups for leakage-free splits (ML_STRATEGY.md section 5.6).

DEAM's artist field is a free-text credit, so one act appears under several spellings:
collaborations ("Assif Tsahar & Tatsuya Nakatani"), "&" versus "and", HTML entities, damaged
accents, and credits with a title glued on ("Kevin MacLeod-Night On The Docks"). Grouping by the
raw text would put the same musicians on both sides of the train/test split.

Credits are linked when they share a contributor, and linked credits form one group. The rule
prefers merging too much over too little: a needless merge only makes a group larger, while a
missed one leaks an artist into the test set.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections import defaultdict
from collections.abc import Iterable

MIN_PREFIX_LENGTH = 6
"""Shortest contributor name (letters and digits) that may match the start of a longer credit.
Shorter names ("No", "Fit") start too many unrelated credits."""

_SEPARATORS = re.compile(
    r"\s*(?:[&+,;/]|\bw/|\b(?:and|with|feat|ft|featuring|vs|versus|presents)\b\.?)\s*"
)


def artist_key(artist: str) -> str:
    """A credit in comparable form: entities decoded, case and whitespace normalised."""
    return re.sub(r"\s+", " ", html.unescape(artist)).strip().casefold()


def _tokens(name: str) -> tuple[str, ...]:
    """Accent- and punctuation-free words, without a leading "the"."""
    decomposed = unicodedata.normalize("NFKD", name)
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    tokens = tuple(re.findall(r"[^\W_]+", plain))
    return tokens[1:] if len(tokens) > 1 and tokens[0] == "the" else tokens


def contributors(credit: str) -> set[tuple[str, ...]]:
    """The separate names in a credit, plus the whole credit itself."""
    key = artist_key(credit)
    names = {_tokens(part) for part in _SEPARATORS.split(key)} | {_tokens(key)}
    return {name for name in names if name}


def group_artists(credits: Iterable[str]) -> dict[str, str]:
    """Map each credit to a group name; credits that share a contributor share a group.

    Links are transitive: "A & B" joins "A" and "B". A credit also joins a contributor whose name
    it starts with at a word boundary, which catches titles glued onto the artist.
    """
    ordered = sorted(set(credits))
    parent = {credit: credit for credit in ordered}

    def find(credit: str) -> str:
        while parent[credit] != credit:
            parent[credit] = parent[parent[credit]]
            credit = parent[credit]
        return credit

    def union(left: str, right: str) -> None:
        low, high = sorted((find(left), find(right)))
        parent[high] = low

    by_name: dict[tuple[str, ...], list[str]] = defaultdict(list)
    for credit in ordered:
        for name in contributors(credit):
            by_name[name].append(credit)
    for linked in by_name.values():
        for other in linked[1:]:
            union(linked[0], other)

    for credit in ordered:
        for name in contributors(credit):
            for length in range(1, len(name)):
                prefix = name[:length]
                if len("".join(prefix)) >= MIN_PREFIX_LENGTH and prefix in by_name:
                    union(credit, by_name[prefix][0])

    members: dict[str, list[str]] = defaultdict(list)
    for credit in ordered:
        members[find(credit)].append(credit)
    # The shortest credit is the most readable label; ties break alphabetically.
    labels = {
        root: min((artist_key(c) for c in linked), key=lambda key: (len(key), key))
        for root, linked in members.items()
    }
    return {credit: labels[find(credit)] for credit in ordered}
