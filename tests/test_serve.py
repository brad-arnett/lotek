"""Unit tests for the file watching in serve.py"""
import os

import pytest

from lotek.cmd import serve


@pytest.fixture
def site(tmp_path, monkeypatch):
    for folder in ("content/posts", "static", "templates"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "content/posts/hello.md").write_text("hello")
    (tmp_path / "static/style.css").write_text("body {}")
    (tmp_path / "templates/base.html").write_text("[[CONTENT]]")
    (tmp_path / "site-config.toml").write_text("[site]")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_no_edits_is_no_change(site):
    assert not serve.check_for_changes(serve.get_watched_files(), serve.get_watched_files())


@pytest.mark.parametrize(
    "name",
    ["content/posts/hello.md", "static/style.css", "templates/base.html", "site-config.toml"],
)
def test_edit_is_noticed(site, name):
    before = serve.get_watched_files()
    os.utime(site / name, (1, 1))
    assert serve.check_for_changes(serve.get_watched_files(), before)


def test_new_template_is_noticed(site):
    before = serve.get_watched_files()
    (site / "templates/page.html").write_text("[[CONTENT]]")
    assert serve.check_for_changes(serve.get_watched_files(), before)


def test_output_is_not_watched(site):
    """a build writes here, so watching it would rebuild forever"""
    before = serve.get_watched_files()
    (site / "output").mkdir()
    (site / "output/index.html").write_text("built")
    assert not serve.check_for_changes(serve.get_watched_files(), before)
