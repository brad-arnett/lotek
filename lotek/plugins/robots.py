"""robots.txt and sitemap.xml generation"""

from pathlib import Path


def _entry(url: str, date: str):
    """one <url> element, with <lastmod> only when we have a date"""
    lastmod = f"<lastmod>{date}</lastmod>" if date else ""
    return f"  <url><loc>{url}</loc>{lastmod}</url>"


def sitemap_url(posts: list, output: Path, config=None, pages: list = None):
    """write sitemap.xml covering the landing page, every post and every page"""
    if config:
        sitemap_urls = [f"  <url><loc>{config.site.url}/</loc></url>"]
        for post in posts:
            sitemap_urls.append(
                _entry(
                    f'{config.site.url}/posts/{post.get("slug")}.html',
                    post.get("date", ""),
                )
            )
        for page in pages or []:
            sitemap_urls.append(
                _entry(
                    f'{config.site.url}/{page.get("slug")}.html',
                    page.get("date", ""),
                )
            )
        (output / "sitemap.xml").write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(sitemap_urls)
            + "\n</urlset>\n"
        )


def generate_robots(config, posts: list, output: Path, pages: list = None):
    """write a robots.txt file to the output directory

    also generates the sitemap.xml file since it's halfway related to robots"""


    (output / "robots.txt").write_text(
        f"User-agent: *\nAllow: /\nSitemap: {config.site.url}/sitemap.xml\n"
    )

    sitemap_url(posts, output, config, pages)
