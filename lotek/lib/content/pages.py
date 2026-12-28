"""builds content/pages/*.md to output/*.html"""

import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from lotek.lib.content.render import render, render_wrap, md_to_html
from lotek.lib.content.excerpt import excerpt
from lotek.lib.content.frontmatter import parse_frontmatter
from lotek.lib.content.report import RenderReport
from lotek.lib.content.warp import warp_content, commit_warp, digest
from lotek.lib.util.logger import log

# Default batch size for parallel processing
DEFAULT_BATCH_SIZE = 10


def _render_single_page(args):
    """Render a single page. Wrapper for ThreadPoolExecutor."""
    dirs, path, out_dir, config = args
    # read once: the hash we commit must describe the bytes we render
    raw = path.read_bytes()
    meta, body = parse_frontmatter(raw.decode())
    if meta.get("publish", "").lower() == "false":
        log.info("skipping page %s as it is not published", path.stem)
        return None

    start = time.perf_counter()
    slug = path.stem
    title = meta.get("title", slug)
    date = meta.get("date", "")
    html = md_to_html(dirs, body, config)
    content = render(
        dirs,
        "page.html",
        {
            "TITLE": title,
            "DATE": date,
            "CONTENT": html,
        },
        config,
    )
    page = render_wrap(
        dirs,
        config,
        content,
        f"{title} -- {config.site.title}",
        desc=meta.get("desc", "") or excerpt(html),
        url=f"{config.site.url}/{slug}.html",
    )
    (out_dir / f"{slug}.html").write_text(page)
    # only now is the page genuinely built -- record it so the next build skips it
    commit_warp(dirs, path, "pages", digest(raw))
    elapsed = time.perf_counter() - start
    log.debug("processed page: '%s' in %.2fs", title, elapsed)
    return {"slug": slug, "title": title, "date": date, "elapsed": elapsed}


def _render_batch(args, batch_pages):
    """Render a batch of pages concurrently.

    Returns (results, failures).  A failure is logged and counted rather than
    raised, so one bad page doesn't abandon the rest of the build -- but the
    count has to reach the caller or the build would claim success.
    """
    dirs, out_dir, config = args
    results = []
    failures = 0
    with ThreadPoolExecutor(max_workers=len(batch_pages)) as executor:
        futures = [
            executor.submit(
                _render_single_page,
                (dirs, path, out_dir, config),
            )
            for path in batch_pages
        ]
        for future in as_completed(futures):
            try:
                result = future.result()
                if result:
                    results.append(result)
            except Exception as e:
                failures += 1
                log.error("Failed to render page: %s", e)
    return results, failures


def _known_pages(paths):
    """Metadata for every published page, whether or not warp rebuilt it.

    The sitemap needs the full set, not just this run's dirty pages.
    """
    known = []
    for path in paths:
        meta, _ = parse_frontmatter(path.read_text())
        if meta.get("publish", "").lower() == "false":
            continue
        known.append(
            {
                "slug": path.stem,
                "title": meta.get("title", path.stem),
                "date": meta.get("date", ""),
            }
        )
    return known


def _warn_about_custom_post_template(dirs):
    """A site that customized post.html gets the stock page.html for pages.

    Pages used to render through post.html, so any customization there quietly
    stops applying to them.  Say so rather than letting the site change shape
    without explanation.
    """
    if (dirs.TEMPLATES / "page.html").exists():
        return
    site_post = dirs.TEMPLATES / "post.html"
    pkg_post = dirs.PKG_TEMPLATES / "post.html"
    if not site_post.exists() or not pkg_post.exists():
        return
    if site_post.read_text() != pkg_post.read_text():
        log.info(
            "pages now render through page.html; your customized "
            "templates/post.html no longer applies to them. copy it to "
            "templates/page.html to keep those changes."
        )


def generate_pages_parallel(dirs, config, out):
    """Render pages in parallel using concurrent execution.

    Returns a RenderReport whose items cover every published page
    (slug/title/date), including ones warp skipped, so callers such as the
    sitemap can see the whole site.
    """
    pages_dir = dirs.CONTENT_PAGES
    if not pages_dir.exists():
        return RenderReport([], 0)

    pages = sorted(pages_dir.glob("*.md"))
    if not pages:
        return RenderReport([], 0)

    _warn_about_custom_post_template(dirs)
    known = _known_pages(pages)
    if config.lotek.warp:
        pages = warp_content(
            dirs, pages, "pages", out_path_for=lambda p: out / f"{p.stem}.html"
        )

    # Split pages into batches
    batch_size = DEFAULT_BATCH_SIZE
    batches = []
    for i in range(0, len(pages), batch_size):
        batches.append(pages[i : i + batch_size])

    args = (dirs, out, config)

    failures = 0
    if len(batches) > 0:
        with ThreadPoolExecutor(max_workers=len(batches)) as executor:
            futures = [executor.submit(_render_batch, args, batch) for batch in batches]
            for future in as_completed(futures):
                try:
                    _results, batch_failures = future.result()
                    failures += batch_failures
                except Exception as e:
                    # the batch itself died, so none of its pages rendered
                    failures += 1
                    log.error("Failed to render batch: %s", e)
                    log.exc(e)
    else:
        log.debug("every page is up to date, nothing to render")

    return RenderReport(known, failures)
