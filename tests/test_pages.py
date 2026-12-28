"""Test page generation."""

import hashlib
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lotek.lib.config.dirs import Dirs
from lotek.lib.config.site_config import load_config
from lotek.lib.content.pages import generate_pages_parallel
from lotek.lib.init import init


def get_temp_dir():
    return Path(tempfile.mkdtemp())


class TestGeneratePages(unittest.TestCase):
    def setUp(self):
        self.temp_dir = get_temp_dir()
        init(self.temp_dir)
        self.dirs = Dirs(self.temp_dir)
        self.config = load_config(self.temp_dir / "site-config.toml")
        self.out = self.dirs.OUTPUT
        self.out.mkdir(exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir)

    def write_page(self, slug, text):
        path = self.dirs.CONTENT_PAGES / f"{slug}.md"
        path.write_text(text)
        return path

    def test_page_renders_body(self):
        generate_pages_parallel(self.dirs, self.config, self.out)
        html = (self.out / "about.html").read_text()
        self.assertIn("small static blog generator", html)

    def test_page_has_no_dateline(self):
        """pages use page.html, which carries no post-style date"""
        generate_pages_parallel(self.dirs, self.config, self.out)
        html = (self.out / "about.html").read_text()
        self.assertNotIn('<div class="meta">2026-06-15</div>', html)

    def test_page_desc_used_for_meta(self):
        self.write_page(
            "colophon",
            "---\ntitle: Colophon\ndesc: How this is made\n---\n\nPandoc.\n",
        )
        generate_pages_parallel(self.dirs, self.config, self.out)
        html = (self.out / "colophon.html").read_text()
        self.assertIn('<meta name="description" content="How this is made">', html)

    def test_page_falls_back_to_opening_text(self):
        self.write_page("plain", "---\ntitle: Plain\n---\n\nNo *desc* here.\n")
        generate_pages_parallel(self.dirs, self.config, self.out)
        html = (self.out / "plain.html").read_text()
        self.assertIn('<meta name="description" content="No desc here.">', html)

    def test_page_without_text_falls_back_to_site_desc(self):
        self.write_page("plain", "---\ntitle: Plain\n---\n\n# Only a heading\n")
        generate_pages_parallel(self.dirs, self.config, self.out)
        html = (self.out / "plain.html").read_text()
        self.assertIn(
            f'<meta name="description" content="{self.config.site.description}">', html
        )

    def test_returns_all_published_pages(self):
        self.write_page("colophon", "---\ntitle: Colophon\n---\n\nPandoc.\n")
        self.write_page("draft", "---\ntitle: Draft\npublish: false\n---\n\nnope\n")
        report = generate_pages_parallel(self.dirs, self.config, self.out)
        slugs = sorted(p["slug"] for p in report.items)
        self.assertEqual(slugs, ["about", "colophon"])
        self.assertEqual(report.failures, 0)

    def test_returns_warped_pages_too(self):
        """a page skipped by warp must still be reported, for the sitemap"""
        generate_pages_parallel(self.dirs, self.config, self.out)
        report = generate_pages_parallel(self.dirs, self.config, self.out)
        self.assertEqual([p["slug"] for p in report.items], ["about"])

    def test_deleted_output_is_regenerated(self):
        generate_pages_parallel(self.dirs, self.config, self.out)
        (self.out / "about.html").unlink()
        generate_pages_parallel(self.dirs, self.config, self.out)
        self.assertTrue((self.out / "about.html").exists())

    def test_failed_render_is_not_marked_clean(self):
        """a page that blew up must be retried, not skipped forever"""
        with patch(
            "lotek.lib.content.pages.md_to_html", side_effect=RuntimeError("pandoc died")
        ):
            report = generate_pages_parallel(self.dirs, self.config, self.out)
        self.assertEqual(report.failures, 1)
        self.assertFalse((self.out / "about.html").exists())
        self.assertFalse((self.dirs.LOTEK_WARP_PAGES / "about").exists())

        # next build, with rendering working again, produces the page
        report = generate_pages_parallel(self.dirs, self.config, self.out)
        self.assertEqual(report.failures, 0)
        self.assertTrue((self.out / "about.html").exists())

    def test_edit_during_render_is_not_marked_clean(self):
        """an edit landing mid-render must still rebuild next time"""
        path = self.dirs.CONTENT_PAGES / "about.md"
        original = path.read_bytes()

        def edit_then_render(dirs, body, config):
            # the file changes after _render_single_page read it
            path.write_bytes(original + b"\nlate edit\n")
            return "<p>rendered from the older text</p>"

        with patch(
            "lotek.lib.content.pages.md_to_html", side_effect=edit_then_render
        ):
            generate_pages_parallel(self.dirs, self.config, self.out)

        # the committed hash describes what we rendered, not what is on disk,
        # so the newer text is still pending
        self.assertEqual(
            (self.dirs.LOTEK_WARP_PAGES / "about").read_text(),
            hashlib.sha256(original).hexdigest(),
        )
        report = generate_pages_parallel(self.dirs, self.config, self.out)
        self.assertEqual([p["slug"] for p in report.items], ["about"])
        self.assertIn("late edit", (self.out / "about.html").read_text())


if __name__ == "__main__":
    unittest.main()
