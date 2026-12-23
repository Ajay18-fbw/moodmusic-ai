import json
from datetime import date
from pathlib import Path

from typer.testing import CliRunner

from moodmusic_ml.cli import app
from moodmusic_ml.spikes.coverage import Song
from moodmusic_ml.spikes.song_index import position, read_canonical, read_listeners
from moodmusic_song_index import SongIndex, build

CSV = """id,artist_credit_id,artist_mbids,artist_credit_name,release_mbid,release_name,recording_mbid,recording_name,combined_lookup,score
1,1,a,"A. R. Rahman, Javed Ali",r1,Rockstar,m1,Kun Faya Kun,x,30
2,2,a,Arijit Singh,r2,Aashiqui 2,m2,Tum Hi Ho,x,20
3,2,a,Someone Else,r3,Covers,m3,Tum Hi Ho,x,10
"""
LISTENERS = "recording_mbid,listeners\nm2,5000\nunknown,7\n"


def test_position(tmp_path: Path) -> None:
    source, listeners = tmp_path / "canonical.csv", tmp_path / "listeners.csv"
    source.write_text(CSV, encoding="utf-8")
    listeners.write_text(LISTENERS, encoding="utf-8")
    report = build(
        read_canonical(source),
        tmp_path / "songs.db",
        source_date=date(2026, 12, 17),
        listeners=read_listeners(listeners),
    )
    assert (report.songs, report.with_listeners) == (3, 1)
    index = SongIndex(tmp_path / "songs.db")
    wanted = Song("Hindi", "Kun Faya Kun", "A.R. Rahman", 2011)
    assert position(wanted, index.search("kun faya")) == 1
    assert position(wanted, index.search("tum hi ho")) is None
    assert position(Song("", "Tum Hi Ho", "Someone Else", 0), index.search("tum hi ho")) == 2
    index.close()


def test_commands(tmp_path: Path) -> None:
    source, database = tmp_path / "canonical.csv", tmp_path / "songs.db"
    listeners = tmp_path / "listeners.csv"
    source.write_text(CSV, encoding="utf-8")
    listeners.write_text(LISTENERS, encoding="utf-8")
    songs, typos = tmp_path / "songs.csv", tmp_path / "typos.csv"
    songs.write_text(
        "language,title,artist,year\nHindi,Tum Hi Ho,Arijit Singh,2013\nPunjabi,295,Nobody,2021\n",
        encoding="utf-8",
    )
    typos.write_text("typed,title,artist\ntum hi ho arjit,Tum Hi Ho,Arijit Singh\n", "utf-8")
    runner = CliRunner()
    options = ["--source-date", "2026-12-17", "--listeners", str(listeners)]
    built = runner.invoke(app, ["spike", "song-index", str(source), str(database), *options])
    assert built.exit_code == 0, built.output
    assert built.output.startswith("3 songs (1 with listeners)")
    arguments = ["--songs", str(songs), "--typos", str(typos), "--out", str(tmp_path)]
    result = runner.invoke(app, ["spike", "song-search", str(database), *arguments])
    assert result.exit_code == 0, result.output
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["title and artist"]["first"] == 1
    assert report["title and artist"]["not_first"] == {"295 Nobody": None}
    assert report["title only"]["first"] == 1
    assert report["misspelled"]["first"] == 1
