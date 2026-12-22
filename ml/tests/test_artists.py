"""Credit shapes seen in the real DEAM metadata; the names here are invented."""

import pytest

from moodmusic_ml.mer.artists import contributors, group_artists


def _together(*credits: str) -> bool:
    groups = group_artists(credits)
    return len({groups[credit] for credit in credits}) == 1


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Ada Quill", "  ada   QUILL "),
        ("Ada Quill", "Ada Quill & Bo Tern"),
        ("Bo Tern", "Ada Quill feat. Bo Tern"),
        ("The Reed & The Rush", "The Reed and The Rush"),
        ("Ada Quill &amp; Bo Tern", "Ada Quill & Bo Tern"),
        ("Bo Tern & Ada Quill", "Ada Quill & Bo Tern"),
        ("Ada K Quill & The Finches", "Ada K. Quill & The Wrens"),
        ("Zoë Marsh", "Zoe Marsh"),
        ("Ada Quill", "Ada Quill-Night Song (1901 version)"),
        ("Ada Quill", "Ada Quill's Quiet Project"),
        ("Marsh Lights w/ Bo Tern", "The Marsh Lights - Slow Water with Cy Vale"),
        ("Reedling", "Reedling+ Tekk"),
        ("Reedling", "Wrens vs. Reedling"),
    ],
)
def test_same_act_is_one_group(left: str, right: str) -> None:
    assert _together(left, right)


@pytest.mark.parametrize(
    ("left", "right"),
    [
        ("Ada Quill", "Ada Marsh"),
        ("No", "No Harbour"),  # too short to count as a prefix
        ("Reedling", "Reedlings"),  # not at a word boundary
        ("Quill-Marsh", "Quill"),  # short first half of a hyphenated name
        ("Bandwidth", "Band"),  # separators match whole words only
    ],
)
def test_different_acts_stay_apart(left: str, right: str) -> None:
    assert not _together(left, right)


def test_links_are_transitive_and_order_independent() -> None:
    credits = ["Cy Vale", "Ada Quill & Bo Tern", "Bo Tern & Cy Vale", "Ada Quill", "Dee Holt"]
    groups = group_artists(credits)
    assert len({groups[c] for c in credits[:4]}) == 1
    assert groups["Dee Holt"] != groups["Cy Vale"]
    assert group_artists(reversed(credits)) == groups


def test_symbol_only_credits_do_not_collapse_together() -> None:
    assert contributors("???") == set()
    assert not _together("???", "!!!")
