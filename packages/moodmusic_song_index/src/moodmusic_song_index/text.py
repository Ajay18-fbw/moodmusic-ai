"""How song titles, artist names and typed searches become comparable words."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterator

_APOSTROPHES_AND_DOTS = re.compile(r"['\u2018\u2019.]")
_NOT_A_WORD = re.compile(r"[^\w\s]|_")
_NOTE = re.compile(r"\s[-\u2013]\s|[(\[]")

# Spellings that sound alike when Hindi and Punjabi are written in Latin letters, and common
# English slips. The order matters: digraphs come before the letters they contain.
_SOUNDS_ALIKE = (
    ("ph", "f"),
    ("ck", "k"),
    ("ee", "i"),
    ("oo", "u"),
    ("w", "v"),
    ("z", "j"),
    ("q", "k"),
    ("y", "i"),
)
_H_AFTER_CONSONANT = re.compile(r"(?<=[bcdfgjklmnprstv])h")
_REPEATED = re.compile(r"(.)\1+")


def words(text: str) -> list[str]:
    """Lower-case words without accents or punctuation; other scripts are kept."""
    plain = text.casefold()
    if not plain.isascii():
        plain = "".join(
            c for c in unicodedata.normalize("NFKD", plain) if not unicodedata.combining(c)
        )
    return _NOT_A_WORD.sub(" ", _APOSTROPHES_AND_DOTS.sub("", plain)).split()


def search_words(text: str) -> list[str]:
    """Normalised words, with initials joined: "A. R. Rahman", "A.R. Rahman" and "AR Rahman" agree."""
    merged: list[str] = []
    initials = ""
    for word in words(text):
        if len(word) == 1 and word.isalpha():
            initials += word
            continue
        if initials:
            merged.append(initials)
            initials = ""
        merged.append(word)
    return [*merged, initials] if initials else merged


def split_note(title: str) -> tuple[str, str]:
    """The title itself, and what follows in brackets or after a dash ("remix", "from ...")."""
    found = _NOTE.search(title)
    if found is None or not title[: found.start()].strip():
        return title, ""
    return title[: found.start()], title[found.start() :]


def sound_keys(word: str) -> set[str]:
    """Rough spellings that similar words share: by sound ("Kesaria" and "Kesariya") and without
    doubled letters ("hoo" and "ho", which do not sound alike by the first rule)."""
    if not word.isascii() or not word.isalpha():
        return {word}
    key = word
    for written, sound in _SOUNDS_ALIKE:
        key = key.replace(written, sound)
    key = _REPEATED.sub(r"\1", _H_AFTER_CONSONANT.sub("", key))
    return {key, _REPEATED.sub(r"\1", word)}


def near_keys(key: str) -> Iterator[str]:
    """The key, and the key with each letter left out. Two keys that share one of these differ
    by one missing, extra, wrong or swapped letter, or by a little more (`distance` decides)."""
    yield key
    if len(key) >= MIN_FUZZY_LENGTH:
        yield from {key[:i] + key[i + 1 :] for i in range(len(key))}


MIN_FUZZY_LENGTH = 4
"""Shorter words must sound the same: one letter more or less is usually another word."""


def distance(a: str, b: str) -> int:
    """Letters to insert, delete, change or swap to get from one word to the other."""
    before: list[int] = []
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, start=1):
        before, last, row = row, before, [i]
        for j, y in enumerate(b, start=1):
            cost = min(before[j] + 1, row[j - 1] + 1, before[j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                cost = min(cost, last[j - 2] + 1)
            row.append(cost)
    return row[-1]
