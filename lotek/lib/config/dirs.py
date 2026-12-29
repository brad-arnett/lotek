"""lotek directory structure"""

from pathlib import Path


class Dirs:
    """lotek directory structure"""

    def __init__(self, path=Path.cwd(), layout="default"):
        # pylint: disable=invalid-name
        self.CWD = path
        self.LOTEK = self.CWD / ".lotek"
        self.LOTEK_WARP = self.LOTEK / "warp"
        self.LOTEK_WARP_PAGES = self.LOTEK_WARP / "pages"
        self.LOTEK_WARP_POSTS = self.LOTEK_WARP / "posts"
        self.LOTEK_IMAGES = self.LOTEK / "images"

        self.CONTENT = self.CWD / "content"
        self.CONTENT_POSTS = self.CONTENT / "posts"
        self.CONTENT_PAGES = self.CONTENT / "pages"

        self.STATIC = self.CWD / "static"
        self.IMAGES = self.CWD / "static" / "img"
        self.MEDIA = self.CWD / "static" / "media"
        self.TEMPLATES = self.CWD / "templates"

        self.OUTPUT = self.CWD / "output"
        self.OUTPUT_POSTS = self.CWD / "output" / "posts"
        self.OUTPUT_STATIC = self.CWD / "output" / "static"

        # expected to be buried somewhere in site-packages, since dirs is at
        # lotek/lib/config/dirs.py we need to get three file parents relative to
        # our path
        self.PKG = _pkg_path = Path(__file__).parent.parent.parent
        self.PKG_TEMPLATES = self.PKG / "layouts" / layout / "templates"
        self.PKG_STATIC = self.PKG / "layouts" / layout / "static"
