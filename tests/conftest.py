import pytest


@pytest.fixture
def olaf_home(tmp_path, monkeypatch):
    """
    Point Olaf at a throwaway index so tests never touch ~/.olaf.
    """
    home = tmp_path / "olaf_home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return home
