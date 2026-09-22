"""Unit tests for warp.py"""
import hashlib
import pytest
from pathlib import Path
import tempfile

from lotek.lib.config.dirs import Dirs
from lotek.lib.content.warp import (
    Warp,
    warp_content,
    commit_warp,
    content_path,
    env_digest,
    env_changed,
    commit_env,
)
from lotek.lib.config.site_config import load_config


def get_test_dirs(tmpdir):
    """Create test Dirs object with proper config."""
    cfg = load_config(Path(tmpdir) / "site-config.toml")
    cfg.site.url = "http://localhost:8000"
    cfg.site.title = "lotek.run"
    cfg.site.description = "test"

    dirs = Dirs(Path(tmpdir))
    return dirs


class TestWarp:
    """Test Warp class can_warp method."""

    def test_file_changed_returns_false(self, tmp_path):
        """Test that can_warp returns False when file is new or changed."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        # Create a test markdown file
        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\nContent here.\n")

        # First call should return False (no hash exists yet)
        result = warp.can_warp(test_file, "posts")
        assert result is False

    def test_file_unchanged_returns_true(self, tmp_path):
        """Test that can_warp returns True when file hash matches."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        # Create a test markdown file
        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\nContent here.\n")

        # a successful render records the hash
        warp.commit(test_file, "posts")

        # now it can be warped past
        result = warp.can_warp(test_file, "posts")
        assert result is True

    def test_can_warp_does_not_record_hash(self, tmp_path):
        """can_warp must be a pure read -- only commit() writes a hash."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\nContent here.\n")

        # checking repeatedly never marks the file clean, because it was
        # never actually rendered
        assert warp.can_warp(test_file, "posts") is False
        assert warp.can_warp(test_file, "posts") is False
        assert not (dirs.LOTEK_WARP_POSTS / "test").exists()

    def test_missing_output_forces_rebuild(self, tmp_path):
        """A matching hash is not enough if the rendered file is gone."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\nContent here.\n")
        warp.commit(test_file, "posts")

        out_path = tmp_path / "test.html"
        assert warp.can_warp(test_file, "posts", out_path) is False

        out_path.write_text("<h1>Test</h1>")
        assert warp.can_warp(test_file, "posts", out_path) is True

    def test_file_changed_after_edit_returns_false(self, tmp_path):
        """Test that can_warp returns False when file is modified."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        # Create a test markdown file
        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\nContent here.\n")

        # First build records the hash
        warp.commit(test_file, "posts")

        # Modify the file
        test_file.write_text("# Test\n\nModified content.\n")

        # Second call should return False (hash changed)
        result = warp.can_warp(test_file, "posts")
        assert result is False

    def test_nonexistent_file_raises_error(self, tmp_path):
        """Test that can_warp raises FileNotFoundError for non-existent files."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        non_existent = tmp_path / "nonexistent.md"
        with pytest.raises(FileNotFoundError, match="No file found"):
            warp.can_warp(non_existent, "posts")

    def test_invalid_path_type_raises_error(self, tmp_path):
        """Test that can_warp raises ValueError for invalid path_type."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\n")

        with pytest.raises(ValueError, match="Invalid path type"):
            warp.can_warp(test_file, "invalid")

    def test_pages_path_type(self, tmp_path):
        """Test can_warp with 'pages' path_type."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        test_file = tmp_path / "test.md"
        test_file.write_text("# Test\n\n")

        result = warp.can_warp(test_file, "pages")
        assert result is False

    def test_warp_dir_created(self, tmp_path):
        """Test that Warp creates LOTEK_WARP_POSTS and LOTEK_WARP_PAGES directories."""
        dirs = get_test_dirs(tmp_path)
        warp = Warp(dirs)

        assert dirs.LOTEK_WARP_PAGES.exists()
        assert dirs.LOTEK_WARP_POSTS.exists()


def build_all(dirs, items, content_type):
    """stand in for a build: warp the clean ones, 'render' the rest."""
    buildable = warp_content(dirs, items, content_type)
    for item in buildable:
        commit_warp(dirs, content_path(item), content_type)
    return buildable


class TestWarpContent:
    """Test warp_content function."""

    def test_all_posts_can_warp(self, tmp_path):
        """Test that warp_content returns empty list when all posts have matching hashes."""
        dirs = get_test_dirs(tmp_path)

        # Create test posts
        post1 = tmp_path / "post1.md"
        post1.write_text("# Post 1\n\nContent 1.\n")
        post2 = tmp_path / "post2.md"
        post2.write_text("# Post 2\n\nContent 2.\n")

        # First build renders both and records hashes
        buildable = build_all(dirs, [post1, post2], "posts")
        assert len(buildable) == 2

        # Second call should return empty list (all can warp)
        buildable = warp_content(dirs, [post1, post2], "posts")
        assert len(buildable) == 0

    def test_failed_render_is_retried(self, tmp_path):
        """A post that never renders stays dirty instead of being skipped forever."""
        dirs = get_test_dirs(tmp_path)

        post = tmp_path / "post1.md"
        post.write_text("# Post 1\n\nContent 1.\n")

        # build attempt 1: warp hands it over, but the render blows up so
        # nothing is committed
        assert warp_content(dirs, [post], "posts") == [post]

        # build attempt 2: still dirty
        assert warp_content(dirs, [post], "posts") == [post]

    def test_some_posts_changed(self, tmp_path):
        """Test that warp_content returns changed posts only."""
        dirs = get_test_dirs(tmp_path)

        # Create test posts
        post1 = tmp_path / "post1.md"
        post1.write_text("# Post 1\n\nContent 1.\n")
        post2 = tmp_path / "post2.md"
        post2.write_text("# Post 2\n\nContent 2.\n")

        # First build creates hashes
        build_all(dirs, [post1, post2], "posts")

        # Modify post1
        post1.write_text("# Post 1\n\nModified 1.\n")

        # Should only return post1
        buildable = warp_content(dirs, [post1, post2], "posts")
        assert len(buildable) == 1
        assert buildable[0] == post1

    def test_mixed_path_objects_and_dicts(self, tmp_path):
        """Test warp_content with both Path objects and dicts."""
        dirs = get_test_dirs(tmp_path)

        post1 = tmp_path / "post1.md"
        post1.write_text("# Post 1\n\n")

        post_dict = {"path": tmp_path / "post2.md"}
        post2 = post_dict["path"]
        post2.write_text("# Post 2\n\n")

        # First build
        build_all(dirs, [post1, post_dict], "posts")

        # Modify post1
        post1.write_text("# Post 1\n\nModified\n")

        # Should return only changed post
        buildable = warp_content(dirs, [post1, post_dict], "posts")
        assert len(buildable) == 1
        assert buildable[0] == post1

    def test_pages_content_type(self, tmp_path):
        """Test warp_content with 'pages' content type."""
        dirs = get_test_dirs(tmp_path)

        page = tmp_path / "page.md"
        page.write_text("# Page\n\n")

        buildable = build_all(dirs, [page], "pages")
        assert len(buildable) == 1

        # Second call should be empty
        buildable = warp_content(dirs, [page], "pages")
        assert len(buildable) == 0

    def test_out_path_for_rebuilds_missing_output(self, tmp_path):
        """A deleted output file brings its page back on the next build."""
        dirs = get_test_dirs(tmp_path)

        page = tmp_path / "page.md"
        page.write_text("# Page\n\n")
        out = tmp_path / "out"
        out.mkdir()

        def out_path_for(p):
            return out / f"{p.stem}.html"

        build_all(dirs, [page], "pages")
        (out / "page.html").write_text("<h1>Page</h1>")

        # clean: hash matches and the artifact is there
        assert warp_content(dirs, [page], "pages", out_path_for) == []

        # someone wipes the output directory
        (out / "page.html").unlink()
        assert warp_content(dirs, [page], "pages", out_path_for) == [page]

    def test_empty_posts_list(self, tmp_path):
        """Test warp_content with empty posts list."""
        dirs = get_test_dirs(tmp_path)

        buildable = warp_content(dirs, [], "posts")
        assert buildable == []


class TestEnvFingerprint:
    """Template and config changes must invalidate the whole cache."""

    def test_missing_fingerprint_is_a_change(self, tmp_path):
        dirs = get_test_dirs(tmp_path)
        assert env_changed(dirs, env_digest(dirs)) is True

    def test_committed_fingerprint_is_stable(self, tmp_path):
        dirs = get_test_dirs(tmp_path)
        env = env_digest(dirs)
        commit_env(dirs, env)
        assert env_changed(dirs, env_digest(dirs)) is False

    def test_edited_template_changes_fingerprint(self, tmp_path):
        dirs = get_test_dirs(tmp_path)
        dirs.TEMPLATES.mkdir(parents=True, exist_ok=True)
        (dirs.TEMPLATES / "post.html").write_text("<article>[[CONTENT]]</article>")
        commit_env(dirs, env_digest(dirs))

        (dirs.TEMPLATES / "post.html").write_text("<div>[[CONTENT]]</div>")
        assert env_changed(dirs, env_digest(dirs)) is True

    def test_new_template_changes_fingerprint(self, tmp_path):
        dirs = get_test_dirs(tmp_path)
        dirs.TEMPLATES.mkdir(parents=True, exist_ok=True)
        commit_env(dirs, env_digest(dirs))

        (dirs.TEMPLATES / "page.html").write_text("<article>[[CONTENT]]</article>")
        assert env_changed(dirs, env_digest(dirs)) is True

    def test_edited_config_changes_fingerprint(self, tmp_path):
        dirs = get_test_dirs(tmp_path)
        config = dirs.CWD / "site-config.toml"
        commit_env(dirs, env_digest(dirs))

        config.write_text(config.read_text() + '\n# nav tweak\n')
        assert env_changed(dirs, env_digest(dirs)) is True

    def test_content_edit_does_not_change_fingerprint(self, tmp_path):
        """content is tracked per-file; it must not invalidate everything"""
        dirs = get_test_dirs(tmp_path)
        dirs.CONTENT_POSTS.mkdir(parents=True, exist_ok=True)
        commit_env(dirs, env_digest(dirs))

        (dirs.CONTENT_POSTS / "hello.md").write_text("# Hello\n")
        assert env_changed(dirs, env_digest(dirs)) is False
