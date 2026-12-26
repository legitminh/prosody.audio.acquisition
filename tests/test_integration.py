"""
Real sox and real Olaf on synthetic noise clips. No network.
Olaf's index is redirected to a temp HOME by the `olaf_home` fixture.
"""
import json
import shutil
import wave

import pytest

import scripts.deduplication.olaf_find_duplicates as olaf_find_duplicates
from scripts.deduplication.remove_duplicates_from_olaf_out import remove_duplicates_from_olaf_out
from scripts.resample import resample
from tests.helpers import make_noise_wav, requires_olaf, requires_sox

pytestmark = [pytest.mark.integration, requires_sox]


def wav_format(path):
    with wave.open(str(path)) as w:
        return w.getframerate(), w.getnchannels()


def test_resample_to_16k_mono_in_another_folder(tmp_path):
    src = make_noise_wav(tmp_path / "raw" / "0.wav", seconds=2, rate=44100, channels=2)

    resample(src, tmp_path / "16KHz")

    assert wav_format(tmp_path / "16KHz" / "0.wav") == (16000, 1)
    assert wav_format(src) == (44100, 2)


def test_resample_in_place_overwrites(tmp_path):
    src = make_noise_wav(tmp_path / "0.wav", seconds=2, rate=48000, channels=2)

    resample(src, tmp_path)

    assert wav_format(src) == (16000, 1)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["0.wav"]  # temp file cleaned up


def test_resample_to_explicit_file(tmp_path):
    src = make_noise_wav(tmp_path / "0.wav", seconds=1, rate=22050)

    resample(src, tmp_path / "out" / "renamed.wav")

    assert wav_format(tmp_path / "out" / "renamed.wav") == (16000, 1)


def read_olaf_json(path):
    content, decoder, i, records = path.read_text(), json.JSONDecoder(), 0, []
    while i < len(content):
        if content[i].isspace():
            i += 1
            continue
        record, i = decoder.raw_decode(content, i)
        records.append(record)
    return records


@requires_olaf
def test_olaf_finds_copies(tmp_path, olaf_home):
    folder = tmp_path / "clips"
    a = make_noise_wav(folder / "0.wav")
    make_noise_wav(folder / "1.wav", kind="pinknoise")
    shutil.copy(a, folder / "2.wav")

    olaf_find_duplicates.olaf_find_duplicates(folder)

    records = {r["query_path"].rsplit("/", 1)[1]: r for r in read_olaf_json(folder / "dedup_results.json")}
    assert set(records) == {"0.wav", "1.wav", "2.wav"}
    assert [m["path"].rsplit("/", 1)[1] for m in records["0.wav"]["matches"]] == ["2.wav"]
    assert records["1.wav"]["matches"] == []


@requires_olaf
def test_olaf_find_and_remove_keeps_one_of_each_clip(tmp_path, olaf_home):
    a = make_noise_wav(tmp_path / "src" / "a.wav")
    b = make_noise_wav(tmp_path / "src" / "b.wav", kind="pinknoise")
    c = make_noise_wav(tmp_path / "src" / "c.wav", kind="brownnoise")
    out = tmp_path / "clips"
    out.mkdir()
    for name, source in {"0.wav": a, "1.wav": b, "2.wav": a, "3.wav": a, "4.wav": c, "5.wav": b}.items():
        shutil.copy(source, out / name)

    remove_duplicates_from_olaf_out(olaf_find_duplicates.olaf_find_duplicates(out))

    assert sorted(p.name for p in out.glob("*.wav")) == ["0.wav", "1.wav", "4.wav"]


@requires_olaf
def test_olaf_index_is_cleared_between_folders(tmp_path, olaf_home):
    shared = make_noise_wav(tmp_path / "first" / "0.wav")
    (tmp_path / "second").mkdir()
    shutil.copy(shared, tmp_path / "second" / "0.wav")

    olaf_find_duplicates.olaf_find_duplicates(tmp_path / "first")
    result = olaf_find_duplicates.olaf_find_duplicates(tmp_path / "second")

    assert [r["matches"] for r in read_olaf_json(result)] == [[]]
