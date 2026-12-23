import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.spikes.coverage import Song
from moodmusic_ml.spikes.song_index import (
    build,
    open_index,
    position,
    read_rows,
    search,
    search_words,
)

CSV = """id,artist_credit_id,artist_mbids,artist_credit_name,release_mbid,release_name,recording_mbid,recording_name,combined_lookup,score
1,1,a,"A. R. Rahman, Javed Ali",r1,Rockstar,m1,Kun Faya Kun,x,30
2,2,a,Arijit Singh,r2,Aashiqui 2,m2,Tum Hi Ho,x,20
3,2,a,Arijit Singh,r3,Remixes,m3,Tum Hi Ho (remix),x,10
4,3,a,"Beyoncé",r4,Lemonade,m4,Sorry,x,5
5,4,a,अरिजीत सिंह,r5,Hindi,m5,तुम ही हो,x,6
"""


@pytest.mark.parametrize("typed", ["A. R. Rahman", "A.R. Rahman", "AR Rahman", "a r rahman"])
def test_initials_agree_however_they_are_written(typed: str) -> None:
    assert search_words(typed) == ["ar", "rahman"]


def test_other_words_are_kept() -> None:
    assert search_words("Jazzy B") == ["jazzy", "b"]
    assert search_words("5 Taara") == ["5", "taara"]


def test_build_and_search(tmp_path: Path) -> None:
    source, database = tmp_path / "canonical.csv", tmp_path / "index" / "songs.db"
    source.write_text(CSV, encoding="utf-8")
    assert build(read_rows(source), database) == 5
    assert not database.with_suffix(".partial").exists()
    index = open_index(database)

    titles = [hit.title for hit in search(index, "tum hi ho arijit")]
    assert titles == ["Tum Hi Ho", "Tum Hi Ho (remix)"]  # the remix has the better score
    assert [hit.mbid for hit in search(index, "kun faya kun a.r. rahman")] == ["m1"]
    assert [hit.mbid for hit in search(index, "beyonce sor")] == ["m4"]
    assert [hit.mbid for hit in search(index, "तुम ही हो")] == ["m5"]
    assert search(index, '"; DROP TABLE songs; --') == []
    assert search(index, " ?! ") == []
    assert search(index, "tum hi hoo") == []  # misspellings are not handled yet

    song = Song("Hindi", "Kun Faya Kun", "A.R. Rahman", 2011)
    assert position(song, search(index, "kun faya")) == 1
    assert position(song, search(index, "tum hi ho")) is None
    index.close()


def test_commands(tmp_path: Path) -> None:
    source, database = tmp_path / "canonical.csv", tmp_path / "songs.db"
    source.write_text(CSV, encoding="utf-8")
    songs, typos = tmp_path / "songs.csv", tmp_path / "typos.csv"
    songs.write_text(
        "language,title,artist,year\nHindi,Tum Hi Ho,Arijit Singh,2013\nPunjabi,295,Nobody,2021\n",
        encoding="utf-8",
    )
    typos.write_text("typed,title,artist\ntum hi hoo,Tum Hi Ho,Arijit Singh\n", encoding="utf-8")
    runner = CliRunner()
    built = runner.invoke(app, ["spike", "song-index", str(source), str(database)])
    assert built.exit_code == 0, built.output
    assert built.output.startswith("5 songs")
    arguments = ["--songs", str(songs), "--typos", str(typos), "--out", str(tmp_path)]
    result = runner.invoke(app, ["spike", "song-search", str(database), *arguments])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["title and artist"]["first"] == 1
    assert report["title and artist"]["not_found"] == ["295 Nobody"]
    assert report["misspelled"]["in_first_ten"] == 0
