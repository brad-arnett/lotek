#!/usr/bin/env python3
"""lotek.run -- static site builder

Requires: pandoc in PATH or markdown module
"""

from lotek.lib.content.site_time import now_string
from lotek.lib.content.highlight import init_formatter
from lotek.lib.content.pages import generate_pages_parallel
from lotek.lib.content.posts import generate_posts_parallel, load_posts
from lotek.lib.util.measure import measure
from lotek.lib.content.index import generate_index_landing
from lotek.lib.content.static import wipe_and_copy_to_output_dir
from lotek.lib.util.logger import log
from lotek.lib.content.warp import warp_content, env_digest, env_changed, commit_env
from lotek.plugins.images import compress_images, install_images
from lotek.plugins.rss import generate_rss
from lotek.plugins.robots import generate_robots

def build(dirs, config):
    """main entry point"""
    out = dirs.OUTPUT
    log.info("building lotek at %s", out)
    out.mkdir(exist_ok=True)
    dirs.OUTPUT_POSTS.mkdir(exist_ok=True)
    dirs.OUTPUT_STATIC.mkdir(exist_ok=True)
    dirs.LOTEK.mkdir(exist_ok=True)
    init_formatter(dirs, config)

    images = {}
    if config.features.compress_images:
        images = measure(compress_images, dirs, stage_name="compress images")

    # warp hashes describe content files only.  If the templates, config or set
    # of compressed images changed, every page's output is stale no matter how clean its markdown
    # looks, so stand warp down for this run.
    env = env_digest(dirs, images)
    if config.lotek.warp and env_changed(dirs, env):
        log.info("templates, config or images changed, rebuilding everything")
        config.lotek.warp = False

    posts = load_posts(dirs, config)
    buildable = []
    # hash needs to happen after posts load so we don't accidentally hash an
    # embargoed post without building it, leaving it unbuildable in the future
    if config.lotek.warp:
        log.info("warp speed engaged, building dirty pages only")
        buildable = warp_content(
            dirs,
            posts,
            "posts",
            out_path_for=lambda p: dirs.OUTPUT_POSTS / f"{p['slug']}.html",
        )
    else:
        buildable = posts

    post_report = measure(
        generate_posts_parallel, dirs, config, buildable, out, stage_name="posts"
    )
    page_report = measure(generate_pages_parallel, dirs, config, out, stage_name="pages")
    failures = post_report.failures + page_report.failures

    # only advertise content that actually made it to disk -- a post or page
    # that failed to render must not appear in the feed, index or sitemap as a
    # link that 404s
    live_posts = [p for p in posts if (dirs.OUTPUT_POSTS / f"{p['slug']}.html").exists()]
    live_pages = [p for p in page_report.items if (out / f"{p['slug']}.html").exists()]

    if config.features.robotstxt:
        log.info("generating robots.txt...")
        measure(
            generate_robots, config, live_posts, out, live_pages, stage_name="robots.txt"
        )
    if config.features.rss:
        log.info("generating RSS feed...")
        measure(generate_rss, dirs, config, live_posts, out, stage_name="rss")
    measure(generate_index_landing, dirs, config, live_posts, out, stage_name="index")
    measure(wipe_and_copy_to_output_dir, dirs, out, stage_name="static")
    if images:
        measure(install_images, config, images, out, stage_name="images")
    log.info("built %s posts", len(live_posts))

    last_file = out / "_last"
    last_file.write_text(now_string(config))

    if failures:
        log.error("%s item(s) failed to render; build is incomplete", failures)
        # leave the old fingerprint in place so the next build retries in full
        return 1

    commit_env(dirs, env)
    return 0
