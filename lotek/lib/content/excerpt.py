"""the opening lines of a post or page, for link previews and search results"""

import html
import re


def excerpt(content, limit=280):
    """Plain text from the first paragraphs of some rendered HTML.

    Returned ready to drop into an HTML attribute.  Empty when there are no
    paragraphs, e.g. a page that is all code or images.
    """
    paragraphs = re.findall(r"<p\b[^>]*>(.*?)</p>", content, re.S)
    text = " ".join(html.unescape(re.sub(r"<[^>]+>", "", p)) for p in paragraphs)
    text = " ".join(text.split())
    if len(text) > limit:
        # end on a whole word
        text = text[:limit].rsplit(" ", 1)[0] + "\u2026"
    return html.escape(text)
