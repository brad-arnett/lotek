"""Shrink the images used in posts and pages to webp.

Images in static/media/ are content and get compressed.  Images that belong to
the site itself, like logos, go in static/img/ and are left alone.  Only output/
changes: the originals, and the links in the markdown, stay as they are.
"""

import html
import io
import re
from urllib.parse import quote, unquote, urlsplit

from lotek.lib.content.warp import digest
from lotek.lib.util.logger import log

try:
    from PIL import Image, ImageOps
except ImportError:  # optional: pip install lotek[images]
    Image = None

QUALITY = 90
LINK = re.compile(r'\b(src|href)="([^"]+)"')


def _encode(path):
    """the image as webp, lossless or lossy, whichever is smaller.  None if animated."""
    with Image.open(path) as im:
        if getattr(im, "is_animated", False):
            return None
        icc = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)  # phones store photos sideways with a note
        im = im.convert("RGBA" if im.has_transparency_data else "RGB")
    tries = []
    for options in ({"lossless": True, "quality": 100}, {"quality": QUALITY}):
        buf = io.BytesIO()
        im.save(buf, "WEBP", method=6, icc_profile=icc, **options)
        tries.append(buf.getvalue())
    return min(tries, key=len)


def _cached_webp(cache, path):
    """the cache file for an image.  An empty one means webp is no improvement."""
    data = path.read_bytes()
    cached = cache / f"{digest(data)}-q{QUALITY}.webp"
    if not cached.exists():
        webp = _encode(path)
        if webp is None or len(webp) >= len(data):
            webp = b""
        # rename into place, so a build that dies here can't leave half a file
        tmp = cached.with_suffix(".tmp")
        tmp.write_bytes(webp)
        tmp.replace(cached)
        log.debug("compressed %s: %s -> %s bytes", path.name, len(data), len(webp) or "kept")
    return cached


def compress_images(dirs):
    """compress static/media/ into the cache

    returns {old url path: (new url path, cached webp)} for images that shrank
    """
    if Image is None:
        raise RuntimeError("compress_images needs Pillow: pip install lotek[images]")
    cache = dirs.LOTEK_IMAGES
    cache.mkdir(parents=True, exist_ok=True)
    images, used, taken = {}, set(), set()
    for path in sorted(dirs.MEDIA.rglob("*")):
        if path.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        new = path.with_suffix(".webp")
        if new.exists() or new in taken:
            log.warning("not compressing %s: %s is already taken", path.name, new.name)
            continue
        try:
            cached = _cached_webp(cache, path)
        except (OSError, ValueError) as e:  # unreadable, or over webp's 16383 pixels
            log.warning("not compressing %s: %s", path.name, e)
            continue
        used.add(cached)
        if cached.stat().st_size:
            taken.add(new)
            old_url, new_url = (f"/{p.relative_to(dirs.CWD).as_posix()}" for p in (path, new))
            images[old_url] = (new_url, cached)
    for stale in set(cache.iterdir()) - used:
        stale.unlink()
    return images


def _new_url(url, images, site):
    """where a link should point now, or None to leave it alone

    Takes /static/media/x.png, or the same with the site's own address in front.
    """
    try:
        parts = urlsplit(url)
    except ValueError:  # not a real url
        return None
    base = ""
    if parts.netloc:
        if parts.scheme not in ("", "http", "https") or parts.netloc.lower() != site.netloc.lower():
            return None
        base = site.path.rstrip("/")  # for a site that lives in a subfolder
    if not parts.path.startswith(base + "/"):
        return None
    found = images.get(unquote(parts.path[len(base):]))
    return parts._replace(path=base + quote(found[0])).geturl() if found else None


def install_images(config, images, out):
    """swap the webp files into output/ and point the built pages at them"""
    for old, (new, cached) in images.items():
        (out / new.lstrip("/")).write_bytes(cached.read_bytes())
        (out / old.lstrip("/")).unlink()

    site = urlsplit(config.site.url)

    def swap(m):
        new = _new_url(html.unescape(m[2]), images, site)
        return f'{m[1]}="{html.escape(new)}"' if new else m[0]

    # every page, not just the ones built this time: it does no harm to pages
    # already done, and catches any a failed build left behind
    for page in out.rglob("*.html"):
        old = page.read_text()
        new = LINK.sub(swap, old)
        if new != old:
            page.write_text(new)
