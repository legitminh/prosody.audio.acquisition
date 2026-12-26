"""
The Removal list shared by both identify steps, and the step that deletes it.
"""
import pytest

from scripts.deduplication.delete_identified_duplicates import delete_identified_duplicates
from scripts.deduplication.removal import Removal, point_to_kept


@pytest.fixture
def files(tmp_path):
    def make(*names):
        paths = []
        for name in names:
            path = tmp_path / name
            path.write_bytes(name.encode())
            paths.append(path)
        return paths
    return make


def test_removal_fields():
    removal = Removal(removed="b.wav", kept="a.wav")

    assert removal == ("b.wav", "a.wav")
    assert (removal.removed, removal.kept) == ("b.wav", "a.wav")


def test_point_to_kept_follows_chains():
    a, b, c, d = "a", "b", "c", "d"

    settled = point_to_kept([Removal(b, a), Removal(a, c), Removal(c, d)])

    assert settled == [Removal(b, d), Removal(a, d), Removal(c, d)]


def test_point_to_kept_rejects_cycles():
    with pytest.raises(ValueError, match="cycle"):
        point_to_kept([Removal("a", "b"), Removal("b", "a")])


def test_deletes_removed_and_keeps_kept(files):
    a, b, c = files("a.wav", "b.wav", "c.wav")

    deleted = delete_identified_duplicates([Removal(c, a), Removal(b, a)])

    assert deleted == [b, c]
    assert a.exists() and not b.exists() and not c.exists()


def test_nothing_to_delete(files):
    assert delete_identified_duplicates([]) == []


def test_refuses_a_file_that_is_both_removed_and_kept(files):
    a, b, c = files("a.wav", "b.wav", "c.wav")

    with pytest.raises(ValueError, match="both removed and kept"):
        delete_identified_duplicates([Removal(b, a), Removal(a, c)])

    assert all(p.exists() for p in (a, b, c))


def test_skips_removal_when_kept_file_is_missing(files, tmp_path, capsys):
    (b,) = files("b.wav")

    assert delete_identified_duplicates([Removal(b, tmp_path / "gone.wav")]) == []
    assert b.exists()
    assert "not deleting b.wav" in capsys.readouterr().err


def test_already_missing_duplicate_is_not_reported(files, tmp_path):
    (a,) = files("a.wav")

    assert delete_identified_duplicates([Removal(tmp_path / "gone.wav", a)]) == []


def test_deleting_artifact_audio_removes_its_whole_item_directory(tmp_path):
    kept_dir = tmp_path / "kept"
    removed_dir = tmp_path / "removed"
    kept_dir.mkdir()
    removed_dir.mkdir()
    kept = kept_dir / "audio.wav"
    removed = removed_dir / "audio.wav"
    kept.write_bytes(b"kept")
    removed.write_bytes(b"duplicate")
    (removed_dir / "transcript.txt").write_text("words", encoding="utf-8")
    (removed_dir / "metadata.json").write_text("{}", encoding="utf-8")

    deleted = delete_identified_duplicates([Removal(removed, kept)])

    assert deleted == [removed]
    assert kept.exists()
    assert not removed_dir.exists()
