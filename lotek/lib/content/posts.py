"""post handling library"""

from datetime import datetime
from zoneinfo import ZoneInfo
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from lotek.lib.content.render import md_to_html, render, render_wrap
from lotek.lib.content.excerpt import excerpt
from lotek.lib.content.frontmatter import parse_frontmatter
from lotek.lib.content.report import RenderReport
from lotek.lib.content.warp import commit_warp, digest
from lotek.lib.util.logger import log

# Default batch size for parallel processing
DEFAULT_BATCH_SIZE = 10

def _render_single_post(args):
    """Render a single post. Wrapper for ThreadPoolExecutor."""
    dirs, post, posts_dir, config = args
    start = time.perf_counter()
    html = md_to_html(dirs, post["body"], config)
    content = render(
        dirs,
        "post.html",
        {
            "TITLE": post["title"],
            "DATE": post["date"],
            "CONTENT": html,
        },
        config,
    )
    post_url = f"{config.site.url}/posts/{post['slug']}.html"
    page = render_wrap(
        dirs,
        config,
        content,
        f"{post['title']} -- {config.site.title}",
        desc=post["desc"] or excerpt(html),
        url=post_url,
        page_type="article",
    )
    (posts_dir / f"{post['slug']}.html").write_text(page)
    # only now is the post genuinely built -- record it so the next build skips
    # it. commit the hash of the body we rendered, not whatever is on disk now.
    commit_warp(dirs, post["path"], "posts", post.get("hash"))
    elapsed = time.perf_counter() - start
    short_title = post["title"] if len(post["title"]) < 20 else post["title"][0:17] + "..."
    log.debug("%s done in %.2fs", short_title, elapsed)

def _render_batch(args, batch, posts_dir):
    """Render a batch of posts concurrently.

    Returns how many posts failed, so the build can refuse to report success.
    """
    dirs, config = args
    batch_posts = list(batch)
    failures = 0
    with ThreadPoolExecutor(max_workers=len(batch_posts)) as executor:
        futures = [
            executor.submit(
                _render_single_post,
                (dirs, post, posts_dir, config),
            )
            for post in batch_posts
        ]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception as e:
                failures += 1
                log.error("Failed to render post: %s", e)
    return failures


def generate_posts_parallel(dirs, config, posts, out):
    """Render posts in parallel using concurrent execution.

    Returns a RenderReport carrying the posts handed to it and how many of
    them failed to render.
    """

    posts_dir = out / "posts"
    posts_dir.mkdir(exist_ok=True)

    if not posts:
        return RenderReport([], 0)

    # Split posts into batches
    batch_size = DEFAULT_BATCH_SIZE
    batches = []
    for i in range(0, len(posts), batch_size):
        batches.append(posts[i : i + batch_size])

    args = (dirs, config)

    failures = 0
    with ThreadPoolExecutor(max_workers=len(batches)) as executor:
        futures = [
            executor.submit(_render_batch, args, batch, posts_dir) for batch in batches
        ]
        for future in as_completed(futures):
            try:
                failures += future.result()
            except Exception as e:
                # the batch itself died, so none of its posts rendered
                failures += 1
                log.error("Failed to render batch: %s", e)
                log.exc(e)
    return RenderReport(posts, failures)


def load_posts(dirs, config, posts_dir=None):
    if posts_dir is None:
        posts_dir = dirs.CONTENT_POSTS
    posts = []
    if not posts_dir.exists():
        return posts
    if config.features.skip_future:
        today = datetime.now(ZoneInfo(config.rss.timezone)).date()
        for path in sorted(posts_dir.glob("*.md"), reverse=True):
            # read once and keep the digest: it describes the body we carry,
            # which is what actually gets rendered
            raw = path.read_bytes()
            meta, body = parse_frontmatter(raw.decode())
            post_date_str = meta.get("date", "")
            post_date = None
            try:
                post_date = datetime.strptime(post_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass
            # skip if publish is explicitly false
            if meta.get("publish", "").lower() == "false":
                log.info("skipping post %s as it is not published", path.stem)
                continue
            # skip if undated or future
            if post_date is None or post_date > today:
                log.info(
                    "info: skipping post %s as it is not published or future", path.stem
                )
                continue
            posts.append(
                {
                    "path": path,
                    "slug": path.stem,
                    "title": meta.get("title", path.stem),
                    "date": post_date_str,
                    "desc": meta.get("desc", ""),
                    "body": body,
                    "hash": digest(raw),
                }
            )
        return posts

    # When skip_future is disabled, include all posts (no date filtering)
    for path in sorted(posts_dir.glob("*.md"), reverse=True):
        raw = path.read_bytes()
        meta, body = parse_frontmatter(raw.decode())
        # skip if publish is explicitly false (or not set in stub)
        if meta.get("publish", "").lower() == "false":
            continue
        posts.append(
            {
                "path": path,
                "slug": path.stem,
                "title": meta.get("title", path.stem),
                "date": meta.get("date", ""),
                "desc": meta.get("desc", ""),
                "body": body,
                "hash": digest(raw),
            }
        )
    return posts
