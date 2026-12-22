import pytest

from scripts import download_data


@pytest.fixture
def raw_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(download_data, "RAW_DIR", tmp_path)
    monkeypatch.setattr(download_data, "fetch", lambda path: b'{"a": 1}')
    return tmp_path


def test_changed_download_is_refused_and_not_saved(raw_dir):
    with pytest.raises(ValueError, match="Hash mismatch"):
        download_data.load_file("x.json", expected="0" * 64)
    assert not (raw_dir / "x.json").exists()


def test_damaged_local_file_is_downloaded_again(raw_dir):
    good = download_data.sha256(b'{"a": 1}')
    (raw_dir / "x.json").write_bytes(b"damaged")
    download_data.load_file("x.json", expected=good)
    assert (raw_dir / "x.json").read_bytes() == b'{"a": 1}'


def test_only_data_and_licence_are_downloaded():
    assert all(path.endswith(".json") or path == "LICENSE" for path in download_data.FILES)
