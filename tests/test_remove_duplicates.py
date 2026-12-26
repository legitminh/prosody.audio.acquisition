"""
Step 4 of the pipeline: Olaf's dedup JSON -> delete duplicate wavs.
Uses hand-written Olaf output and empty placeholder wavs, so no tools are needed.
"""
import pytest

from scripts.deduplication.identify_duplicates_from_olaf_out import identify_duplicates_from_olaf_out
from scripts.deduplication.remove_duplicates_from_olaf_out import remove_duplicates_from_olaf_out
from scripts.deduplication.removal import Removal
from tests.helpers import olaf_match, olaf_record, write_olaf_output


@pytest.fixture
def wavs(tmp_path):
    def make(*names):
        paths = []
        for name in names:
            path = tmp_path / name
            path.write_bytes(b"")
            paths.append(path)
        return paths
    return make


def test_removes_reference_and_keeps_query(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0.5, 19.5))]),
    ])

    removed = remove_duplicates_from_olaf_out(out)

    assert removed == [b]
    assert a.exists() and not b.exists()


def test_symmetric_pair_keeps_exactly_one(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0.4, 19.4))]),
        olaf_record(b, 20.0, [olaf_match(a, (0.4, 19.4))]),
    ])

    remove_duplicates_from_olaf_out(out)

    assert [p.exists() for p in (a, b)] == [True, False]


def test_cluster_of_copies_keeps_exactly_one(tmp_path, wavs):
    files = wavs("44.wav", "85.wav", "86.wav", "93.wav")
    records = [
        olaf_record(q, 23.0, [olaf_match(r, (0.3, 22.7)) for r in files if r != q])
        for q in files
    ]
    out = write_olaf_output(tmp_path / "r.json", records)

    removed = remove_duplicates_from_olaf_out(out)

    assert len(removed) == 3
    assert [p.exists() for p in files] == [True, False, False, False]


def test_keeps_files_with_short_overlap(tmp_path, wavs):
    # Shared jingle or common phrase: 0.24 s of a 19 s clip is not a duplicate.
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 19.0, [olaf_match(b, (7.672, 7.912), (14.432, 14.672))]),
    ])

    assert remove_duplicates_from_olaf_out(out) == []
    assert b.exists()


@pytest.mark.parametrize("matched_seconds, deleted", [(9.99, False), (10.0, True)])
def test_threshold_is_half_of_query_duration(tmp_path, wavs, matched_seconds, deleted):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0.0, matched_seconds))]),
    ])

    remove_duplicates_from_olaf_out(out)

    assert b.exists() is not deleted


def test_uses_shorter_of_query_and_reference_span(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0.0, 18.0), (0.0, 4.0))]),
    ])

    assert remove_duplicates_from_olaf_out(out) == []


def test_ignores_self_match_and_missing_files(tmp_path, wavs):
    (a,) = wavs("a.wav")
    gone = tmp_path / "gone.wav"
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(a, (0, 20)), olaf_match(gone, (0, 20))]),
        olaf_record(gone, 20.0, [olaf_match(a, (0, 20))]),
    ])

    assert remove_duplicates_from_olaf_out(out) == []
    assert a.exists()


def test_skips_zero_duration_query(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 0.0, [olaf_match(b, (0, 20))]),
    ])

    assert remove_duplicates_from_olaf_out(out) == []


def test_empty_output_removes_nothing(tmp_path):
    out = tmp_path / "r.json"
    out.write_text("", encoding="utf-8")

    assert remove_duplicates_from_olaf_out(out) == []


def test_never_deletes_files_outside_the_result_folder(tmp_path, wavs):
    (a,) = wavs("a.wav")
    other = tmp_path / "other_query" / "0.wav"
    other.parent.mkdir()
    other.write_bytes(b"")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(other, (0, 20))]),
    ])

    assert remove_duplicates_from_olaf_out(out) == []
    assert other.exists()


def test_identify_pairs_each_duplicate_with_the_kept_file_and_deletes_nothing(tmp_path, wavs):
    a, b, c = wavs("a.wav", "b.wav", "c.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0, 20)), olaf_match(c, (0, 20))]),
        olaf_record(b, 20.0, [olaf_match(a, (0, 20))]),
    ])

    removals = identify_duplicates_from_olaf_out(out)

    assert removals == [Removal(b, a), Removal(c, a)]
    assert all(p.exists() for p in (a, b, c))


def test_identify_points_a_chain_at_the_file_that_survives(tmp_path, wavs):
    # a removes b; later c removes a (c -> a passes the threshold, a -> c did not)
    a, b, c = wavs("a.wav", "b.wav", "c.wav")
    out = write_olaf_output(tmp_path / "r.json", [
        olaf_record(a, 20.0, [olaf_match(b, (0, 20)), olaf_match(c, (0, 8))]),
        olaf_record(c, 10.0, [olaf_match(a, (0, 8))]),
    ])

    removals = identify_duplicates_from_olaf_out(out)

    assert removals == [Removal(b, c), Removal(a, c)]
    assert not {r.kept for r in removals} & {r.removed for r in removals}


def test_fake_remove_deletes_nothing(tmp_path, wavs):
    a, b = wavs("a.wav", "b.wav")
    out = write_olaf_output(tmp_path / "r.json", [olaf_record(a, 20.0, [olaf_match(b, (0, 20))])])

    assert remove_duplicates_from_olaf_out(out, fake_remove=True) == [b]
    assert b.exists()
