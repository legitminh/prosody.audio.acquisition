"""
Panako's query output -> delete duplicate wavs.
Uses hand-written Panako output and short placeholder wavs, so no tools are needed.
"""
import pytest

from scripts.deduplication.identify_duplicates_from_panako_out import identify_duplicates_from_panako_out, read_panako_rows
from scripts.deduplication.remove_duplicates_from_panako_out import remove_duplicates_from_panako_out
from scripts.deduplication.removal import Removal
from tests.helpers import panako_row, write_panako_output, write_silence_wav


@pytest.fixture
def wavs(tmp_path):
    def make(*names, seconds=20.0):
        return [write_silence_wav(tmp_path / name, seconds) for name in names]
    return make


def test_reads_only_match_rows(tmp_path):
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(tmp_path / "a.wav", (0.9, 18.2), tmp_path / "b.wav", index=1),
        panako_row(tmp_path / "c.wav", (0, 0), None, index=2),
    ])

    rows = read_panako_rows(out)

    assert len(rows) == 1
    assert rows[0][2] == str(tmp_path / "a.wav")
    assert rows[0][5] == str(tmp_path / "b.wav")


def test_removes_reference_and_keeps_query(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_panako_output(tmp_path / "r.csv", [panako_row(a, (0.9, 18.2), b)])

    assert remove_duplicates_from_panako_out(out) == [b]
    assert a.exists() and not b.exists()


def test_speed_changed_match_is_removed(tmp_path, wavs):
    # a 10% faster copy: its matched span is 10% shorter than the original's
    (a,) = wavs("a.wav")
    (fast,) = wavs("fast.wav", seconds=18.2)
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(a, (0.9, 17.8), fast, (0.9, 16.2), time_factor=0.917),
    ])

    assert remove_duplicates_from_panako_out(out) == [fast]


def test_symmetric_pair_keeps_exactly_one(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(a, (1, 18), b, index=1),
        panako_row(a, (1, 18), a, index=1),
        panako_row(b, (1, 18), a, index=2),
        panako_row(b, (1, 18), b, index=2),
    ])

    remove_duplicates_from_panako_out(out)

    assert [p.exists() for p in (a, b)] == [True, False]


def test_byte_identical_copies_keep_exactly_one(tmp_path, wavs):
    # Panako stores identical files once, so its output only shows self matches
    (a,) = wavs("a.wav")
    copies = [tmp_path / name for name in ("b.wav", "c.wav")]
    for copy in copies:
        copy.write_bytes(a.read_bytes())
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(path, (1, 18), a, index=i) for i, path in enumerate([a, *copies], 1)
    ])

    removed = remove_duplicates_from_panako_out(out)

    assert removed == copies
    assert a.exists()


@pytest.mark.parametrize("matched_seconds, deleted", [(9.99, False), (10.0, True)])
def test_threshold_is_half_of_query_duration(tmp_path, wavs, matched_seconds, deleted):
    a, b = wavs("a.wav", "b.wav")
    out = write_panako_output(tmp_path / "r.csv", [panako_row(a, (0.0, matched_seconds), b)])

    remove_duplicates_from_panako_out(out)

    assert b.exists() is not deleted


def test_uses_shorter_of_query_and_match_span(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_panako_output(tmp_path / "r.csv", [panako_row(a, (0, 18), b, (0, 4))])

    assert remove_duplicates_from_panako_out(out) == []


def test_ignores_missing_files(tmp_path, wavs):
    (a,) = wavs("a.wav")
    gone = tmp_path / "gone.wav"
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(a, (0, 20), gone),
        panako_row(gone, (0, 20), a, index=2),
    ])

    assert remove_duplicates_from_panako_out(out) == []
    assert a.exists()


def test_never_deletes_files_outside_the_result_folder(tmp_path, wavs):
    (a,) = wavs("a.wav")
    other = tmp_path / "other_query" / "0.wav"
    other.parent.mkdir()
    write_silence_wav(other, 20)
    out = write_panako_output(tmp_path / "r.csv", [panako_row(a, (0, 20), other)])

    assert remove_duplicates_from_panako_out(out) == []
    assert other.exists()


def test_unreadable_query_is_skipped_with_warning(tmp_path, wavs, capsys):
    (b,) = wavs("b.wav")
    broken = tmp_path / "broken.wav"
    broken.write_bytes(b"not a wav")
    out = write_panako_output(tmp_path / "r.csv", [panako_row(broken, (0, 20), b)])

    assert remove_duplicates_from_panako_out(out) == []
    assert "could not read the duration of broken.wav" in capsys.readouterr().err


def test_empty_output_removes_nothing(tmp_path, wavs):
    wavs("a.wav", "b.wav")
    out = tmp_path / "r.csv"
    out.write_text("", encoding="utf-8")

    assert remove_duplicates_from_panako_out(out) == []


def test_first_clip_by_query_index_survives(tmp_path, wavs):
    # rows arrive in thread completion order, not query order
    a, b = wavs("0.wav", "1.wav")
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(b, (1, 18), a, index=2),
        panako_row(a, (1, 18), b, index=1),
    ])

    assert remove_duplicates_from_panako_out(out) == [b]


def test_match_on_removed_exact_copy_counts_for_its_twin(tmp_path, wavs):
    # Panako stored the content of 0.wav under 1.wav's path; 1.wav is an exact copy
    a, fast = wavs("0.wav", "2.wav")
    copy = tmp_path / "1.wav"
    copy.write_bytes(a.read_bytes())
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(fast, (1, 16), copy, (1, 17.6), index=3),
    ])

    assert remove_duplicates_from_panako_out(out) == [a, copy]
    assert fast.exists()


def test_identify_pairs_each_duplicate_with_the_kept_file_and_deletes_nothing(tmp_path, wavs):
    a, fast = wavs("0.wav", "2.wav")
    copy = tmp_path / "1.wav"
    copy.write_bytes(a.read_bytes())
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(a, (1, 18), fast, (1, 16.4), index=1),
    ])

    removals = identify_duplicates_from_panako_out(out)

    assert removals == [Removal(copy, a), Removal(fast, a)]
    assert all(p.exists() for p in (a, copy, fast))


def test_identify_points_a_chain_at_the_file_that_survives(tmp_path, wavs):
    # 0 removes 1; later 2 (short) removes 0, so 1's kept file is 2
    a, b = wavs("0.wav", "1.wav")
    (short,) = wavs("2.wav", seconds=10.0)
    out = write_panako_output(tmp_path / "r.csv", [
        panako_row(a, (0, 20), b, index=1),
        panako_row(a, (0, 8), short, index=1),
        panako_row(short, (0, 8), a, index=3),
    ])

    removals = identify_duplicates_from_panako_out(out)

    assert removals == [Removal(b, short), Removal(a, short)]
    assert remove_duplicates_from_panako_out(out) == [a, b]
    assert short.exists()


def test_fake_remove_deletes_nothing(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_panako_output(tmp_path / "r.csv", [panako_row(a, (0.9, 18.2), b)])

    assert remove_duplicates_from_panako_out(out, fake_remove=True) == [b]
    assert b.exists()
