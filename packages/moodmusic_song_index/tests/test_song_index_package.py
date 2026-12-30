import sqlite3
from collections.abc import Iterator
from datetime import date
from pathlib import Path

import pytest

from moodmusic_song_index import IndexFormatError, SongIndex, SourceSong, build
from moodmusic_song_index.text import distance, search_words, sound_keys, split_note

SONGS = [
    SourceSong(30, "kun", "Kun Faya Kun", "A. R. Rahman, Javed Ali"),
    SourceSong(20, "tum", "Tum Hi Ho", "Arijit Singh"),
    SourceSong(10, "tum-remix", "Tum Hi Ho (remix)", "Arijit Singh"),
    SourceSong(5, "yesterday-cover", "Yesterday", "Nobody Much"),
    SourceSong(90, "yesterday", "Yesterday", "The Beatles"),
    SourceSong(6, "yesterday-more", "Yesterday Once More", "Carpenters"),
    SourceSong(7, "someone", "Someone Like You", "Adele"),
    SourceSong(8, "channa", "Channa Mereya", "Arijit Singh"),
    SourceSong(1, "chana-cover", "Chana Mereya", "Cover Band"),
    SourceSong(9, "hindi", "तुम ही हो", "अरिजीत सिंह"),
    SourceSong(11, "same-beef", "Same Beef", "Bohemia feat. Sidhu Moose Wala"),
    SourceSong(12, "jazzy", "Dil Luteya", "Jazzy B"),
]
LISTENS = {
    "kun": 900,
    "tum": 5000,
    "tum-remix": 300,
    "yesterday": 90000,
    "yesterday-more": 8000,
    "someone": 60000,
    "channa": 4000,
    "same-beef": 700,
    "jazzy": 100,
}


@pytest.fixture(scope="module")
def index(tmp_path_factory: pytest.TempPathFactory) -> Iterator[SongIndex]:
    database = tmp_path_factory.mktemp("index") / "new" / "songs.db"
    report = build(iter(SONGS), database, source_date=date(2026, 12, 17), listens=LISTENS.items())
    assert (report.songs, report.with_listens) == (len(SONGS), len(LISTENS))
    assert not database.with_suffix(".partial").exists()
    opened = SongIndex(database)
    yield opened
    opened.close()


def found(index: SongIndex, typed: str) -> list[str]:
    return [hit.mbid for hit in index.search(typed)]


@pytest.mark.parametrize("typed", ["A. R. Rahman", "A.R. Rahman", "AR Rahman", "a r rahman"])
def test_initials_agree_however_they_are_written(typed: str) -> None:
    assert search_words(typed) == ["ar", "rahman"]


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("kesaria", "kesariya"),
        ("chaiya", "chaiyya"),
        ("vaste", "vaaste"),
        ("gabroo", "gabru"),
        ("dillon", "dhillon"),
        ("rapsody", "rhapsody"),
        ("hoo", "ho"),
        ("hee", "hi"),
    ],
)
def test_words_that_sound_alike_share_a_key(one: str, other: str) -> None:
    assert sound_keys(one) & sound_keys(other)


def test_other_scripts_and_numbers_keep_their_spelling() -> None:
    assert all(sound_keys(word) == {word} for word in ("तुम", "295", "50cent"))


@pytest.mark.parametrize(
    ("a", "b", "letters"),
    [("same", "same", 0), ("arjit", "arijit", 1), ("form", "from", 1), ("abc", "xyz", 3)],
)
def test_distance(a: str, b: str, letters: int) -> None:
    assert distance(a, b) == distance(b, a) == letters


def test_notes_are_split_from_titles() -> None:
    assert split_note("Song - Live") == ("Song", " - Live")
    assert split_note("Kesariya (From X)")[0].strip() == "Kesariya"
    assert split_note("(I Can't Get No) Satisfaction") == ("(I Can't Get No) Satisfaction", "")


def test_the_popular_song_comes_first_among_equal_titles(index: SongIndex) -> None:
    assert found(index, "yesterday") == ["yesterday", "yesterday-more", "yesterday-cover"]


def test_the_original_comes_before_its_remix(index: SongIndex) -> None:
    assert found(index, "tum hi ho arijit") == ["tum", "tum-remix"]


@pytest.mark.parametrize(
    ("typed", "first"),
    [
        ("kun faya kun a.r. rahman", "kun"),
        ("tum hi ho arjit singh", "tum"),
        ("chana mereya", "channa"),
        ("some one like you", "someone"),
        ("someone lik", "someone"),
        ("same beef moosewala", "same-beef"),
        ("dil luteya jazzy b", "jazzy"),
        ("tum hi h", "tum"),
        ("yesterday b", "yesterday"),
        ("yesterday o", "yesterday-more"),
        ("तुम ही हो", "hindi"),
    ],
)
def test_finds_songs_as_people_type_them(index: SongIndex, typed: str, first: str) -> None:
    assert found(index, typed)[0] == first


@pytest.mark.parametrize("typed", ["", " ?! ", '"; DROP TABLE songs; --', "qwxkv plmtr", "x" * 120])
def test_nothing_matches_nonsense(index: SongIndex, typed: str) -> None:
    assert found(index, typed) == []


def test_search_syntax_is_only_text(index: SongIndex) -> None:
    for typed in ("yesterday OR", "NOT yesterday", 'near("yesterday")', "text: yesterday*"):
        index.search(typed)  # no syntax error


def test_a_slow_spelling_search_still_returns_exact_matches(
    index: SongIndex, monkeypatch: pytest.MonkeyPatch
) -> None:
    def interrupt(*_: object) -> None:
        index._connection.set_progress_handler(lambda: 1, 1)
        index._connection.execute("SELECT count(*) FROM songs").fetchall()

    monkeypatch.setattr(index, "_respelled", interrupt)
    assert found(index, "tum hi ho arijit") == ["tum", "tum-remix"]
    monkeypatch.undo()
    assert found(index, "tum hi ho arjit")[0] == "tum"  # the limit is lifted afterwards


def test_a_changed_first_letter_costs_more(index: SongIndex) -> None:
    assert index._spellings("yesterdau")["yesterday"] < index._spellings("besterday")["yesterday"]


def test_limit_and_date(index: SongIndex) -> None:
    assert len(index.search("arijit singh", limit=2)) == 2
    assert index.source_date == date(2026, 12, 17)


def test_other_files_are_refused(tmp_path: Path) -> None:
    with pytest.raises(IndexFormatError):
        SongIndex(tmp_path / "missing.db")
    other = tmp_path / "other.db"
    connection = sqlite3.connect(other)
    connection.execute("CREATE TABLE about (name TEXT, value TEXT)")
    connection.close()
    with pytest.raises(IndexFormatError):
        SongIndex(other)
