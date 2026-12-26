"""
Real Panako on synthetic melody clips. No network.
The `panako_db` fixture points Panako's database and cache at temp folders,
so these tests never touch ~/.panako/dbs.
"""
import shutil
import subprocess
from pathlib import Path

import pytest

import scripts.deduplication.panako_find_duplicates as panako_find_duplicates
import scripts.pipeline.query_to_deduplicated_pipeline as dedup_pipeline
from scripts.artifacts import ClipArtifact, query_slug
from scripts.constants import PANAKO_DEDUPLICATION_RESULT_FILE_NAME
from scripts.deduplication.identify_duplicates_from_panako_out import read_panako_rows
from tests.helpers import change_speed, make_melody_wav, requires_panako, requires_sox

pytestmark = [pytest.mark.integration, requires_panako, requires_sox]


@pytest.fixture
def panako_db(tmp_path, monkeypatch):
    db, cache = tmp_path / "panako_db", tmp_path / "panako_cache"
    db.mkdir()
    cache.mkdir()
    monkeypatch.setitem(panako_find_duplicates.PANAKO_CONFIG, "PANAKO_LMDB_FOLDER", str(db))
    monkeypatch.setitem(panako_find_duplicates.PANAKO_CONFIG, "PANAKO_CACHE_FOLDER", str(cache))
    return db, cache


@pytest.fixture
def melodies(tmp_path):
    src = tmp_path / "src"
    return [make_melody_wav(src / f"{seed}.wav", seed) for seed in (1, 2, 3)]


def match_names(result):
    return {(row[2].rsplit("/", 1)[1], row[5].rsplit("/", 1)[1]) for row in read_panako_rows(result)}


def test_finds_speed_changed_copies(tmp_path, panako_db, melodies):
    a, b, _ = melodies
    folder = tmp_path / "clips"
    folder.mkdir()
    shutil.copy(a, folder / "0.wav")
    change_speed(a, folder / "1.wav", 1.1)
    change_speed(a, folder / "2.wav", 0.9)
    shutil.copy(b, folder / "3.wav")

    result = panako_find_duplicates.panako_find_duplicates(folder)

    matches = match_names(result)
    assert {("0.wav", "1.wav"), ("0.wav", "2.wav"), ("1.wav", "0.wav"), ("2.wav", "0.wav")} <= matches
    assert not any("3.wav" in pair and pair != ("3.wav", "3.wav") for pair in matches)


def test_database_is_empty_afterwards(tmp_path, panako_db, melodies):
    db, cache = panako_db
    folder = tmp_path / "clips"
    folder.mkdir()
    shutil.copy(melodies[0], folder / "0.wav")

    panako_find_duplicates.panako_find_duplicates(folder)

    assert list(db.iterdir()) == []
    assert list(cache.iterdir()) == []


def test_database_is_cleared_between_folders(tmp_path, panako_db, melodies):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    shutil.copy(melodies[0], first / "0.wav")
    change_speed(melodies[0], second / "0.wav", 1.1)

    panako_find_duplicates.panako_find_duplicates(first)
    result = panako_find_duplicates.panako_find_duplicates(second)

    assert match_names(result) <= {("0.wav", "0.wav")}
    assert all(str(first) not in row[5] for row in read_panako_rows(result))


def test_empty_folder_skips_panako(tmp_path, monkeypatch):
    monkeypatch.setattr(panako_find_duplicates, "panako", lambda *a, **k: pytest.fail("panako should not run"))

    result = panako_find_duplicates.panako_find_duplicates(tmp_path)

    assert result.read_text() == ""


def test_failure_points_to_the_log(tmp_path, melodies, monkeypatch):
    shutil.copy(melodies[0], tmp_path / "0.wav")
    popen = subprocess.Popen
    monkeypatch.setattr(panako_find_duplicates.subprocess, "Popen",
                        lambda *a, **k: popen(["sh", "-c", "exit 3"], stdout=subprocess.PIPE, text=True))

    with pytest.raises(RuntimeError, match="panako_stderr.log"):
        panako_find_duplicates.panako_find_duplicates(tmp_path)


@pytest.fixture
def fake_download(monkeypatch):
    """
    Stand in for Filmot + yt-dlp + sox: the "download" step writes whatever
    wavs the test put in `planned` (name -> function that writes the file).
    """
    planned = {}

    def download(query, data_root, num_videos):
        out = data_root / query_slug(query)
        artifacts = []
        for name, write in planned.items():
            artifact = ClipArtifact(out / Path(name).stem)
            artifact.directory.mkdir(parents=True, exist_ok=True)
            write(artifact.audio_path)
            artifact.write_metadata({"status": "transcribed"})
            artifacts.append(artifact)
        return artifacts

    monkeypatch.setattr(dedup_pipeline, "query_to_resampled_wav_pipeline", download)
    return planned


def test_dedup_pipeline_keeps_one_of_each_clip(tmp_path, panako_db, melodies, fake_download):
    a, b, c = melodies
    fake_download.update({
        "0.wav": lambda p: shutil.copy(a, p),
        "1.wav": lambda p: shutil.copy(b, p),
        "2.wav": lambda p: change_speed(a, p, 1.1),   # sped-up re-upload
        "3.wav": lambda p: shutil.copy(a, p),         # exact copy
        "4.wav": lambda p: shutil.copy(c, p),
        "5.wav": lambda p: change_speed(b, p, 0.9),   # slowed-down re-upload
        "6.wav": lambda p: shutil.copy(a, p),         # another exact copy
    })
    root = tmp_path / "16KHz"
    out = root / "q"

    dedup_pipeline.query_to_deduplicated_pipeline("q", 7, root)

    assert sorted(p.parent.name for p in out.glob("*/audio.wav")) == ["0", "1", "4"]
    assert not (out / PANAKO_DEDUPLICATION_RESULT_FILE_NAME).exists()


def test_dedup_pipeline_never_deletes_outside_its_folder(tmp_path, panako_db, melodies, fake_download):
    fake_download.update({"0.wav": lambda p: shutil.copy(melodies[0], p)})
    root = tmp_path / "16KHz"
    first, second = root / "first", root / "second"

    dedup_pipeline.query_to_deduplicated_pipeline("first", 1, root)
    dedup_pipeline.query_to_deduplicated_pipeline("second", 1, root)

    assert (first / "0" / "audio.wav").exists()
    assert (second / "0" / "audio.wav").exists()
