"""Unit tests for excerpt.py"""
from html import unescape

from lotek.lib.content.excerpt import excerpt


def test_joins_paragraphs_and_drops_tags():
    assert excerpt("<h1>T</h1><p>one <em>two</em></p>\n<p>three\nfour</p>") == "one two three four"


def test_no_paragraphs_is_empty():
    assert excerpt("<pre>code</pre>") == ""
    assert excerpt('<p><img src="x.png" alt="a picture" /></p>') == ""


def test_pre_is_not_a_paragraph():
    assert excerpt("<pre>code</pre><p>words</p>") == "words"


def test_long_text_ends_on_a_whole_word():
    out = excerpt("<p>" + "word " * 100 + "</p>")
    assert out.endswith("word\u2026")
    assert len(out) <= 281


def test_safe_inside_an_attribute():
    out = excerpt('<p>say "hi" &amp; &lt;wave&gt;</p>')
    assert '"' not in out and "<" not in out
    assert unescape(out) == 'say "hi" & <wave>'
