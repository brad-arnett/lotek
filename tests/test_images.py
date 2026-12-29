"""Tests for plugins/images.py"""
import random
from urllib.parse import urlsplit

import pytest

from lotek.cmd.build import cmd_build
from lotek.cmd.clean import cmd_clean
from lotek.lib.build import build
from lotek.lib.config.dirs import Dirs
from lotek.lib.config.site_config import load_config
from lotek.lib.init import init
from lotek.plugins import images as images_module
from lotek.plugins.images import _new_url, compress_images

Image = pytest.importorskip("PIL.Image")

P = "/static/media/a.png"
MOVED = {P: ("/static/media/a.webp", None), "/static/media/a b.png": ("/static/media/a b.webp", None)}


@pytest.mark.parametrize("site", ["https://lotek.run", "https://example.org/blog/"])
def test_own_links_move(site):
    own = site.rstrip("/")
    host = own.split("//")[1]
    for url in (P, own + P, f"http://{host}{P}", f"//{host}{P}", f"{own}{P}?v=1&b=2#top",
                own + "/static/media/a%20b.png"):
        assert _new_url(url, MOVED, urlsplit(site)) == url.replace(".png", ".webp")


@pytest.mark.parametrize("url", [
    "https://example.com" + P,
    "//example.com" + P,
    "https://lotek.run.example.com" + P,
    "https://www.lotek.run" + P,
    "https://lotek.run:8080" + P,
    "https://example.com/?u=https://lotek.run" + P,
    "https://lotek.run/static/img/a.png",
    "/static/media/missing.png",
    "mailto:me@lotek.run",
    "#top",
    "http://[bad",
])
def test_other_links_stay(url):
    assert _new_url(url, MOVED, urlsplit("https://lotek.run")) is None


def flat(path):
    """an image webp shrinks"""
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (200, 100), "navy").save(path, compress_level=0)


def noise(path):
    """a tiny low-quality jpeg, which webp only makes bigger"""
    path.parent.mkdir(parents=True, exist_ok=True)
    data = random.Random(0).randbytes(64 * 64 * 3)
    Image.frombytes("RGB", (64, 64), data).save(path, quality=5)


@pytest.fixture
def site(tmp_path):
    init(tmp_path)
    dirs = Dirs(tmp_path)
    config = tmp_path / "site-config.toml"
    config.write_text(config.read_text().replace("compress_images = false", "compress_images = true"))
    flat(dirs.MEDIA / "a.png")
    flat(dirs.IMAGES / "logo.png")
    (dirs.CONTENT_POSTS / "2026-01-01-pic.md").write_text(
        "---\ntitle: Pic\ndate: 2026-01-01\n---\n\n"
        f"![a]({P})\n\n![logo](/static/img/logo.png)\n\n![x](https://example.com{P})\n"
    )
    return dirs


def run(dirs):
    """a build the way the command line does it, with a fresh config"""
    assert build(dirs, load_config(dirs.CWD / "site-config.toml")) == 0
    return (dirs.OUTPUT_POSTS / "2026-01-01-pic.html").read_text()


def test_build(site):
    page = run(site)
    assert 'src="/static/media/a.webp"' in page
    assert 'src="/static/img/logo.png"' in page
    assert f'src="https://example.com{P}"' in page
    media = site.OUTPUT_STATIC / "media"
    assert [p.name for p in media.iterdir()] == ["a.webp"]
    assert (media / "a.webp").stat().st_size < (site.MEDIA / "a.png").stat().st_size
    assert (site.OUTPUT_STATIC / "img" / "logo.png").exists()


def test_off_by_default(site):
    config = site.CWD / "site-config.toml"
    config.write_text(config.read_text().replace("compress_images = true", ""))
    assert f'src="{P}"' in run(site)
    assert (site.OUTPUT_STATIC / "media" / "a.png").exists()


def test_second_build_uses_cache(site, monkeypatch):
    first = run(site)

    def encode(_path):
        raise AssertionError("encoded again")

    monkeypatch.setattr(images_module, "_encode", encode)
    assert run(site) == first
    assert (site.OUTPUT_STATIC / "media" / "a.webp").exists()


def test_unchanged_page_follows_image_that_stops_shrinking(site):
    """warp skips the page, but its webp link must not be left dangling"""
    pic = site.CONTENT_POSTS / "2026-01-01-pic.md"
    pic.write_text(pic.read_text().replace("a.png", "a.jpg"))
    (site.MEDIA / "a.png").rename(site.MEDIA / "a.jpg")
    assert 'src="/static/media/a.webp"' in run(site)
    noise(site.MEDIA / "a.jpg")
    assert 'src="/static/media/a.jpg"' in run(site)
    assert (site.OUTPUT_STATIC / "media" / "a.jpg").exists()


def test_replaced_image_is_reencoded(site):
    run(site)
    before = (site.OUTPUT_STATIC / "media" / "a.webp").read_bytes()
    Image.new("RGB", (300, 300), "red").save(site.MEDIA / "a.png", compress_level=0)
    run(site)
    assert (site.OUTPUT_STATIC / "media" / "a.webp").read_bytes() != before
    assert len(list(site.LOTEK_IMAGES.iterdir())) == 1  # the old one is pruned


def test_unusable_images_are_kept(site):
    (site.MEDIA / "broken.png").write_bytes(b"not a png")
    flat(site.MEDIA / "a.jpg.png")
    flat(site.MEDIA / "b.png")
    (site.MEDIA / "b.webp").write_bytes(b"mine")
    frames = [Image.new("RGB", (50, 50), c) for c in ("red", "blue")]
    frames[0].save(site.MEDIA / "moving.png", save_all=True, append_images=frames[1:])
    run(site)
    names = {p.name for p in (site.OUTPUT_STATIC / "media").iterdir()}
    assert names == {"a.webp", "a.jpg.webp", "broken.png", "b.png", "b.webp", "moving.png"}


def test_no_media_folder(site):
    (site.MEDIA / "a.png").unlink()
    site.MEDIA.rmdir()
    assert compress_images(site) == {}


def test_missing_pillow_fails_the_build(site, monkeypatch, capsys):
    monkeypatch.setattr(images_module, "Image", None)
    assert cmd_build(site, load_config(site.CWD / "site-config.toml")) == 1
    assert "pip install lotek[images]" in capsys.readouterr().err


def test_clean_removes_cache(site):
    run(site)
    cmd_clean(site, None)
    assert not site.LOTEK_IMAGES.exists()
