"""`mm-ml`: offline data and ML commands. Run from the repository root, e.g.

uv run mm-ml manifest verify data/manifests/deam.yaml
uv run --env-file .env mm-ml spike catalogue --total 500
"""

import json
import os
from pathlib import Path
from typing import Annotated, Any

import typer

from moodmusic_ml.manifests import (
    FileStatus,
    load_manifest,
    manifest_digest,
    pin_manifest,
    pin_manifest_file,
    verify_manifest,
)
from moodmusic_ml.runs import run_metadata, write_json

app = typer.Typer(no_args_is_help=True, help="MoodMusic offline data and ML pipelines.")
manifest_app = typer.Typer(no_args_is_help=True, help="Dataset manifests and checksums.")
spike_app = typer.Typer(no_args_is_help=True, help="M0 data feasibility spikes.")
r1_app = typer.Typer(no_args_is_help=True, help="R1 music-emotion baselines on DEAM.")
app.add_typer(manifest_app, name="manifest")
app.add_typer(spike_app, name="spike")
app.add_typer(r1_app, name="r1")

DataRoot = Annotated[Path, typer.Option(help="Folder that manifest paths are relative to.")]
DeamDir = Annotated[
    Path, typer.Option(help="Extracted DEAM folder (annotation and metadata CSVs anywhere below).")
]
Seed = Annotated[int, typer.Option(help="Random seed, recorded with the results.")]

_DEFAULT_SEED = 20261221


def _echo_json(data: Any) -> None:
    typer.echo(json.dumps(data, indent=2, sort_keys=True, default=str))


# ------------------------------------------------------------------ manifests
@manifest_app.command("verify")
def manifest_verify(
    manifest_path: Path,
    data_root: DataRoot = Path("data"),
    allow_unpinned: Annotated[
        bool, typer.Option(help="Do not fail on files without checksums.")
    ] = False,
) -> None:
    """Check every listed file exists and matches its SHA-256."""
    checks = verify_manifest(load_manifest(manifest_path), data_root)
    for check in checks:
        typer.echo(f"{check.status.value:<9} {check.path}")
    failing = {FileStatus.MISSING, FileStatus.MISMATCH}
    if not allow_unpinned:
        failing.add(FileStatus.UNPINNED)
    raise typer.Exit(1 if any(c.status in failing for c in checks) else 0)


@manifest_app.command("hash")
def manifest_hash(
    manifest_path: Path,
    data_root: DataRoot = Path("data"),
    write: Annotated[bool, typer.Option(help="Write the checksums into the manifest.")] = False,
) -> None:
    """Compute checksums for downloaded files that are not pinned yet."""
    if write:
        pinned = pin_manifest_file(manifest_path, data_root)
    else:
        pinned = pin_manifest(load_manifest(manifest_path), data_root)
    for entry in pinned.files:
        typer.echo(f"{entry.sha256 or '(file not present)':<64}  {entry.path}")
    if write:
        typer.echo(f"updated {manifest_path} in place (comments kept)")


# ------------------------------------------------------------------ spikes
@spike_app.command("catalogue")
def spike_catalogue(
    total: Annotated[int, typer.Option(min=1, max=2000)] = 500,
    order: str = "popularity_total",
    out: Path = Path("data/spikes/jamendo"),
) -> None:
    """Spike A: fetch track metadata from Jamendo and assess licence/attribution coverage."""
    import httpx

    from moodmusic_ml.spikes.jamendo import (
        JamendoError,
        assess_track,
        fetch_tracks,
        playback_check_html,
        summarise,
    )

    client_id = os.environ.get("MM_JAMENDO_CLIENT_ID", "").strip()
    if not client_id:
        typer.echo(
            "Set MM_JAMENDO_CLIENT_ID (in .env, then use `uv run --env-file .env`).", err=True
        )
        raise typer.Exit(2)
    try:
        with httpx.Client(timeout=20.0, headers={"User-Agent": "moodmusic-spike/0.1"}) as client:
            tracks, stats = fetch_tracks(client, client_id, total=total, order=order)
    except JamendoError as error:
        typer.echo(f"Jamendo request failed: {error}", err=True)
        raise typer.Exit(1) from None

    out.mkdir(parents=True, exist_ok=True)
    (out / "tracks.json").write_text(json.dumps(tracks, indent=1), encoding="utf-8")
    summary = summarise([assess_track(t) for t in tracks], stats)
    write_json(summary, out / "summary.json")
    (out / "playback_check.html").write_text(playback_check_html(tracks), encoding="utf-8")
    _echo_json(summary)
    typer.echo(f"\nOpen {out / 'playback_check.html'} in a browser to test streaming by hand.")


@spike_app.command("assess")
def spike_assess(raw: Path = Path("data/spikes/jamendo/tracks.json")) -> None:
    """Spike A again, offline: re-assess previously fetched metadata without calling the API."""
    from moodmusic_ml.spikes.jamendo import assess_track, summarise

    tracks = json.loads(raw.read_text(encoding="utf-8"))
    _echo_json(summarise([assess_track(t) for t in tracks]))


@spike_app.command("analyse")
def spike_analyse(
    audio_dir: Path,
    limit: Annotated[int, typer.Option(min=1)] = 50,
    catalogue_size: Annotated[int, typer.Option(help="Seed size for the projection.")] = 5000,
    out: Path = Path("data/spikes/analysis"),
) -> None:
    """Spike B: analyse local, permitted audio files; report tempo, key, LUFS and throughput."""
    from moodmusic_ml.spikes.analysis import analyse_file, as_rows, find_audio, throughput_summary

    files = find_audio(audio_dir, limit=limit)
    if not files:
        typer.echo(f"No audio files under {audio_dir}", err=True)
        raise typer.Exit(2)
    results, failures = [], []
    for path in files:
        try:
            results.append(analyse_file(path))
            typer.echo(f"ok    {path.name}")
        except Exception as error:  # report and continue: one bad file must not stop the spike
            failures.append({"file": path.name, "error": f"{type(error).__name__}: {error}"})
            typer.echo(f"error {path.name}: {type(error).__name__}", err=True)
    summary = throughput_summary(results, catalogue_size=catalogue_size)
    summary["failures"] = failures
    write_json({"summary": summary, "tracks": as_rows(results)}, out / "analysis.json")
    _echo_json(summary)


@spike_app.command("datasets")
def spike_datasets(
    deam_dir: Annotated[Path | None, typer.Option(help="Extracted DEAM folder.")] = None,
    mtg_dir: Annotated[Path | None, typer.Option(help="Folder with MTG-Jamendo TSV files.")] = None,
    jamendo_raw: Annotated[
        Path | None, typer.Option(help="tracks.json from `spike catalogue`, for the ID overlap.")
    ] = None,
    out: Path = Path("data/spikes/datasets"),
) -> None:
    """Spike C: DEAM artist coverage and label stats; MTG-Jamendo tag counts and ID overlap."""
    from moodmusic_ml.spikes.datasets import deam_report, mtg_report

    if deam_dir is None and mtg_dir is None:
        typer.echo("Give --deam-dir and/or --mtg-dir.", err=True)
        raise typer.Exit(2)
    report: dict[str, Any] = {}
    if deam_dir is not None:
        report["deam"] = deam_report(deam_dir)
    if mtg_dir is not None:
        jamendo_ids = None
        if jamendo_raw is not None:
            raw = json.loads(jamendo_raw.read_text(encoding="utf-8"))
            jamendo_ids = {int(t["id"]) for t in raw if str(t.get("id", "")).isdigit()}
        report["mtg_jamendo"] = mtg_report(sorted(mtg_dir.glob("*.tsv")), jamendo_ids=jamendo_ids)
    write_json(report, out / "datasets.json")
    _echo_json(report)


# ------------------------------------------------------------------ R1
def _load_deam(deam_dir: Path) -> Any:
    from moodmusic_ml.mer.deam import (
        ANNOTATION_GLOB,
        METADATA_GLOB,
        attach_groups,
        find_files,
        load_metadata,
        load_static_annotations,
    )

    return attach_groups(
        load_static_annotations(find_files(deam_dir, ANNOTATION_GLOB)),
        load_metadata(find_files(deam_dir, METADATA_GLOB)),
    )


def _digest(manifest_path: Path) -> str | None:
    return manifest_digest(load_manifest(manifest_path)) if manifest_path.is_file() else None


@r1_app.command("split")
def r1_split(
    deam_dir: DeamDir,
    out: Path = Path("data/splits/deam"),
    seed: Seed = _DEFAULT_SEED,
    test_fraction: float = 0.15,
    manifest: Path = Path("data/manifests/deam.yaml"),
    force: Annotated[
        bool, typer.Option(help="Overwrite a frozen split (new dataset version only).")
    ] = False,
) -> None:
    """Freeze the artist-grouped, quadrant-stratified hold-out test set."""
    from moodmusic_ml.mer.splits import grouped_holdout, write_split

    data = _load_deam(deam_dir)
    split = grouped_holdout(
        data["song_id"].tolist(),
        data["group"].tolist(),
        data["quadrant"].tolist(),
        test_fraction=test_fraction,
        seed=seed,
    )
    extra = {
        "grouping": "linked-contributors",
        "manifest_digest": _digest(manifest),
        "fallback_singleton_groups": int(data["group_is_fallback"].sum()),
    }
    try:
        write_split(split, out, extra=extra, force=force)
    except FileExistsError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from None
    _echo_json({"seed": seed, "n_splits": split.n_splits, **split.info, **extra})


@r1_app.command("baseline-mean")
def r1_baseline_mean(
    deam_dir: DeamDir,
    split_dir: Path = Path("data/splits/deam"),
    out: Path = Path("data/experiments/EXP-B1/mean_baseline.json"),
    seed: Seed = _DEFAULT_SEED,
    folds: Annotated[int, typer.Option(min=2)] = 5,
    repeats: Annotated[int, typer.Option(min=1)] = 3,
    manifest: Path = Path("data/manifests/deam.yaml"),
) -> None:
    """EXP-B1 reference point: the training-mean predictor, repeated grouped K-fold on dev."""
    from moodmusic_ml.mer.baselines import evaluate_mean_baseline
    from moodmusic_ml.mer.splits import DEV_IDS_FILE, read_ids

    data = _load_deam(deam_dir)
    results = evaluate_mean_baseline(
        data, read_ids(split_dir / DEV_IDS_FILE), n_splits=folds, seed=seed, repeats=repeats
    )
    record = {
        "experiment": "EXP-B1",
        "model": "mean-baseline",
        **run_metadata(
            seed=seed,
            config={"folds": folds, "repeats": repeats, "split_dir": split_dir.as_posix()},
            manifest_digest=_digest(manifest),
        ),
        "results": results,
    }
    write_json(record, out)
    _echo_json(record["results"]["aggregate"])


@r1_app.command("explore")
def r1_explore(
    deam_dir: DeamDir,
    split_dir: Path = Path("data/splits/deam"),
    out: Path = Path("data/experiments/EXP-B1/exploration.json"),
    figure: Path = Path("docs/experiments/figures/deam-labels.png"),
    seed: Seed = _DEFAULT_SEED,
    folds: Annotated[int, typer.Option(min=2)] = 5,
    repeats: Annotated[int, typer.Option(min=1)] = 3,
    manifest: Path = Path("data/manifests/deam.yaml"),
) -> None:
    """DEAM exploratory analysis on the dev set: labels, noise ceiling and artist leakage."""
    from moodmusic_ml.mer.deam import find_files
    from moodmusic_ml.mer.explore import explore, plot_labels
    from moodmusic_ml.mer.reliability import RATINGS_GLOB, load_ratings
    from moodmusic_ml.mer.splits import DEV_IDS_FILE, read_ids

    data = _load_deam(deam_dir)
    dev_ids = read_ids(split_dir / DEV_IDS_FILE)
    results = explore(
        data,
        load_ratings(find_files(deam_dir, RATINGS_GLOB)),
        dev_ids,
        n_splits=folds,
        repeats=repeats,
        seed=seed,
    )
    plot_labels(data, dev_ids, figure)
    metadata = run_metadata(
        seed=seed,
        config={"folds": folds, "repeats": repeats, "split_dir": split_dir.as_posix()},
        manifest_digest=_digest(manifest),
    )
    write_json({"experiment": "EXP-B1", "step": "exploration", **metadata, "results": results}, out)
    _echo_json(results)


if __name__ == "__main__":
    app()
