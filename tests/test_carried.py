"""Carried icons are files named by the bare domain. www uses that same file."""

import carried
from names import is_valid_dns_name


def test_directory_is_the_image_path():
    assert carried.DIRECTORY == "/usr/local/share/icon-cache/carried"


def test_www_reads_the_bare_domain_file(tmp_path, monkeypatch):
    monkeypatch.setattr(carried, "DIRECTORY", str(tmp_path))
    (tmp_path / "linkedin.com.png").write_bytes(b"png-bytes")
    assert carried.carried_png("linkedin.com") == b"png-bytes"
    assert carried.carried_png("www.linkedin.com") == b"png-bytes"
    assert carried.carried_png("WWW.linkedin.com") == b"png-bytes"


def test_other_names_are_not_carried(tmp_path, monkeypatch):
    monkeypatch.setattr(carried, "DIRECTORY", str(tmp_path))
    (tmp_path / "linkedin.com.png").write_bytes(b"png-bytes")
    assert carried.carried_png("example.com") is None
    assert carried.carried_png("news.linkedin.com") is None
    assert carried.carried_png("www.www.linkedin.com") is None
    assert carried.carried_png("notlinkedin.com") is None
    assert carried.carried_png("../linkedin.com") is None
    assert carried.carried_png("linkedin.com/../../etc/passwd") is None
    assert carried.carried_png("") is None
    assert carried.carried_png(None) is None


def test_missing_or_empty_file_is_not_an_icon(tmp_path, monkeypatch):
    monkeypatch.setattr(carried, "DIRECTORY", str(tmp_path))
    assert carried.carried_png("linkedin.com") is None
    (tmp_path / "example.com.png").write_bytes(b"")
    assert carried.carried_png("example.com") is None
    assert is_valid_dns_name("example.com")
