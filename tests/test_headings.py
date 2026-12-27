"""Headings and sections after the Zensical host has rendered the generated page."""

from __future__ import annotations

import html
import re

import pytest

from zensical_carve import render
from zensical_carve.preprocess import convert

markdown = pytest.importorskip("markdown")
zensical_config = pytest.importorskip("zensical.config")

_HEADING = re.compile(r"<h([1-6])\b[^>]*>(.*?)</h\1>", re.DOTALL)
_HEADERLINK = re.compile(r'<a class="headerlink".*?</a>')


@pytest.fixture
def host(tmp_path):
    """The page through Zensical's default Markdown extensions."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "zensical.toml").write_text('[project]\nsite_name = "t"\n', encoding="utf-8")
    config = zensical_config.parse_config(str(tmp_path / "zensical.toml"))

    def run(source: str, **options) -> str:
        return markdown.markdown(
            convert(source, **options).split("---\n", 2)[2],
            extensions=config["markdown_extensions"],
            extension_configs=config["mdx_configs"],
        )

    return run


def _headings(rendered: str) -> list[tuple[str, str]]:
    return [
        (level, html.unescape(body))
        for level, body in _HEADING.findall(_HEADERLINK.sub("", rendered))
    ]


@pytest.mark.parametrize(
    "heading",
    [
        "C#",
        r"\*word\*",
        r"__init__.py and \_x\_ and snake_case",
        "See `foo **bar**` and ``a ` b``",
        ":smile:",
        "A {.c}",
        "1st (c) 1/2 (tm) c/o",
        "C++ and D++ == a == ^b^ ~~c~~",
        "https://e.com/a_b www.e.com me@e.com",
        r"\\(x\\) back\\slash \[a](b) \[^1]",
        "[l](https://e.com/a_b?q=`x`) *b* /i/ {=h=}",
    ],
)
def test_heading_text_and_id_reach_the_reader_unchanged(host, heading):
    source = f"# {heading}\n"
    expected = render(source)
    ident = re.search(r'<section id="([^"]*)"', expected).group(1)

    out = host(source)

    assert _headings(out) == _headings(expected)
    assert f'id="{ident}"' in out
    assert "headerlink" in out


def test_an_ordinary_heading_stays_readable_in_the_generated_page():
    assert "## What’s new: a-b, 1.2 & more?" in html.unescape(convert("## What's new: a-b, 1.2 & more?\n"))
    assert "&#" not in convert("## What's new: snake_case, 1.2 + more?\n")


@pytest.mark.parametrize(
    "source", ["- # In *an* item\n", "::: note\n# Inside\n\ntext\n:::\n", "> # Q\n>\n> ## R\n"]
)
def test_a_heading_inside_a_container_is_a_heading(host, source):
    out = host(source + "\n# After\n")

    assert _headings(out) == _headings(render(source)) + [("1", "After")]
    assert "{#" not in out
    assert out.count("headerlink") == 1


def test_a_heading_inside_a_raw_html_wrapper_is_a_heading(host):
    source = "```=html\n<div>\n```\n\n# In\n\n```=html\n</div>\n```\n\n# After\n"

    assert _headings(host(source, allow_raw_html=True)) == [("1", "In"), ("1", "After")]


def test_heading_attributes_stay(host):
    out = host('{#test .red lang=de title="a_b *c* {x}"}\n# Title\n')

    tag = re.search(r"<h1[^>]*>", out).group(0)
    assert 'id="test"' in tag
    assert 'class="red"' in tag
    assert 'lang="de"' in tag
    assert 'title="a_b *c* {x}"' in html.unescape(tag)


def test_an_id_markdown_would_change_keeps_its_html_heading(host):
    out = host("{#_private_}\n# Title\n\n[t](#_private_)\n")

    assert '<h1 id="_private_">Title</h1>' in out


def test_the_footnote_section_keeps_its_role_and_label(host):
    out = host("# T\n\nHello[^1]\n\n[^1]: note\n")

    assert '<section role="doc-endnotes" aria-label="Footnotes">' in out
    assert out.count("<section") == out.count("</section>") == 1


def test_a_heading_shifted_past_level_six_keeps_its_anchor(host):
    out = host("{#deep}\n###### Deep\n\n[see](#deep)\n\n# Next\n", heading_shift=1)

    assert '<section id="deep">' in out
    assert 'href="#deep"' in out
    assert _headings(out) == [("2", "Next")]


@pytest.mark.parametrize("ident", ["_start", "end_", "__x", "a_b"])
def test_an_id_with_one_edge_underscore_stays_in_the_contents(host, ident):
    out = host(f"{{#{ident}}}\n# Title\n")

    assert f'<h1 id="{ident}">Title' in out
    assert "headerlink" in out


def test_a_character_reference_in_a_heading_is_not_escaped_again(host):
    out = host("## Hello :star:, &#9733; literal\n", symbols={"star": "&#9733;"})

    assert _headings(out) == [("2", "Hello ★, &#9733; literal")]


def test_a_section_in_a_comment_does_not_swallow_the_headings(host):
    out = host("```=html\n<!-- <section> <h2>x</h2> -->\n```\n\n# After\n", allow_raw_html=True)

    assert "headerlink" in out
    assert "<!-- <section> <h2>x</h2> -->" in out


@pytest.mark.parametrize(
    "raw",
    [
        "<style-switcher></style-switcher>\n\n<style>a {}</style>",
        """<SCRIPT>const tag = "<a href='";</SCRIPT>\n\n<code>it's</code>""",
        '<p data-template="<!-- x">a</p>\n\n<p data-end="-->">b</p>',
    ],
)
def test_markup_in_a_raw_block_does_not_hide_a_later_heading(host, raw):
    first, last = raw.split("\n\n")
    source = f"```=html\n{first}\n```\n\n# Between\n\n```=html\n{last}\n```\n"

    assert "headerlink" in host(source, allow_raw_html=True)


def test_a_container_with_a_comment_in_an_attribute_is_a_container(host):
    raw = '```=html\n<div data-t="<!-- x -->"><h2>Inside</h2></div>\n```\n'

    assert _headings(host(raw, allow_raw_html=True)) == [("2", "Inside")]


def test_two_closing_underscores_leave_the_heading_in_the_contents(host):
    out = host("{#foo_ data-key_=x}\n# Title\n")

    assert '<h1 data-key_="x" id="foo_">Title' in out or '<h1 id="foo_" data-key_="x">Title' in out
    assert "headerlink" in out


def test_an_underscore_in_an_attribute_name_does_not_pair_with_the_id(host):
    assert '<h1 id="_foo" data-key_="x">Title</h1>' in host("{#_foo data-key_=x}\n# Title\n")
