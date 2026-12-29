"""warp.py

Hash based accelerator for lotek.

This library is designed to enable lotek to selectively build only
values that have changed since the last time 'lotek build' was run.

It does this by keeping a hash value of each markdown file and then
comparing this hash value to the hash value of the file at build-time.

Hashes are only recorded once a file has been rendered successfully --
see commit_warp().  Checking is a pure read so that a build that dies
part way through leaves the cache untouched and retries next run.
"""

import hashlib
from pathlib import Path
from lotek.lib.config.dirs import Dirs
from lotek.lib.util.logger import log


def digest(data: bytes) -> str:
    """hash of some content we have already read"""
    return hashlib.sha256(data).hexdigest()


def _file_hash(path: Path) -> str:
    return digest(path.read_bytes())


class Warp:
    def __init__(self, dirs: Dirs):
        self.dirs = dirs
        self.dirs.LOTEK_WARP_PAGES.mkdir(parents=True, exist_ok=True)
        self.dirs.LOTEK_WARP_POSTS.mkdir(parents=True, exist_ok=True)

    def warp_dir(self, path_type: str) -> Path:
        """the directory holding hashes for this content type"""
        if path_type == "posts":
            return self.dirs.LOTEK_WARP_POSTS
        if path_type == "pages":
            return self.dirs.LOTEK_WARP_PAGES
        raise ValueError(f"Invalid path type: {path_type}")

    def can_warp(self, path: Path, path_type: str, out_path: Path = None):
        """compares a file against its hash to determine if we can warp (skip)
        past it, or if it is dirty and should rebuild

        This only reads.  The hash is recorded by commit(), after the file has
        actually been rendered.

        Args:
            - path: the path to the file
            - path_type: the type of file (post or page)
            - out_path: where the rendered file is expected to land.  If given
              and missing, we rebuild even when the hash matches.

        return False if the file has changed, True otherwise.
        """
        if not (path.exists() and path.is_file()):
            raise FileNotFoundError(f"No file found at {path}")
        warp_dir = self.warp_dir(path_type)
        stem = path.stem
        hash_file = warp_dir / stem
        if not hash_file.exists():
            # no hash, should build file
            log.debug("warp %s? %s (no stored hash)", stem, False)
            return False
        if hash_file.read_text() != _file_hash(path):
            log.debug("warp %s? %s (hash changed)", stem, False)
            return False
        if out_path is not None and not out_path.exists():
            # hash says clean but the artifact is gone -- rebuild it
            log.debug("warp %s? %s (output missing)", stem, False)
            return False
        log.debug("warp %s? %s", stem, True)
        return True

    def commit(self, path: Path, path_type: str, content_hash: str = None):
        """record the hash of a file that rendered successfully

        Pass content_hash -- the digest of the bytes that were actually
        rendered -- so an edit landing mid-build isn't recorded as already
        built.  Re-reading the file here would hash the newer content while
        the older content sits in output, and the edit would never rebuild.
        """
        warp_dir = self.warp_dir(path_type)
        warp_dir.mkdir(parents=True, exist_ok=True)
        (warp_dir / path.stem).write_text(content_hash or _file_hash(path))
        log.debug("warp committed %s", path.stem)


def commit_warp(dirs, path: Path, content_type: str, content_hash: str = None):
    """record a successful render so the next build can skip it

    Safe to call from worker threads: each file gets its own hash file.
    """
    Warp(dirs).commit(path, content_type, content_hash)


def content_path(item):
    """pull the source path out of a post dict or a bare Path"""
    if isinstance(item, Path):
        return item
    return item["path"]


def warp_content(dirs, posts, content_type: str, out_path_for=None):
    """also works for pages

    Args:
        - dirs: a Dirs object
        - posts: list of posts/pages
        - content_type: "posts" or "pages"
        - out_path_for: optional callable mapping an item to its expected
          output file.  When supplied, an item whose output is missing is
          rebuilt even if its hash matches.
    """
    buildable_posts = []
    _warp = Warp(dirs)
    for p in posts:
        p_path = content_path(p)
        out_path = out_path_for(p) if out_path_for else None
        if not _warp.can_warp(p_path, content_type, out_path):
            # can't warp, need to build
            buildable_posts.append(p)
    return buildable_posts


# Content hashes only describe the markdown.  Templates, the packaged
# templates a site falls back to, and site-config.toml all shape every page,
# so a change to any of them has to invalidate the whole cache -- otherwise an
# edited template (or an upgraded lotek) leaves stale HTML in output forever.
ENV_FILE = "_env"


def _env_sources(dirs):
    """every non-content file whose contents affect rendered output"""
    sources = []
    for templates in (dirs.TEMPLATES, dirs.PKG_TEMPLATES):
        if templates.exists():
            sources.extend(sorted(p for p in templates.glob("*") if p.is_file()))
    config = dirs.CWD / "site-config.toml"
    if config.exists():
        sources.append(config)
    return sources


def env_digest(dirs, images=()) -> str:
    """fingerprint the templates and config this build will render through, and
    the names of the images it links to as webp"""
    running = hashlib.sha256()
    for path in _env_sources(dirs):
        # include the name so moving a file between template dirs still counts
        running.update(path.name.encode())
        running.update(path.read_bytes())
    for name in images:
        running.update(name.encode())
    return running.hexdigest()


def env_changed(dirs, current: str) -> bool:
    """True when the templates or config differ from the last good build"""
    stored = dirs.LOTEK_WARP / ENV_FILE
    if not stored.exists():
        return True
    return stored.read_text() != current


def commit_env(dirs, current: str):
    """record the template/config fingerprint of a build that fully succeeded"""
    dirs.LOTEK_WARP.mkdir(parents=True, exist_ok=True)
    (dirs.LOTEK_WARP / ENV_FILE).write_text(current)
