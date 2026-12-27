"""Code blocks after the Zensical host has rendered the generated page."""

from __future__ import annotations

import copy
import html
import re
import time

import pytest

from zensical_carve import fence
from zensical_carve.preprocess import convert

markdown = pytest.importorskip("markdown")
zensical_config = pytest.importorskip("zensical.config")


def _host(page: str, tmp_path, fences=({"name": "carve", "class": "carve", "format": fence},)) -> str:
    """The page through Zensical's default Markdown extensions, plus the carve fence."""
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "zensical.toml").write_text('[project]\nsite_name = "t"\n', encoding="utf-8")
    config = zensical_config.parse_config(str(tmp_path / "zensical.toml"))
    options = copy.deepcopy(config["mdx_configs"])
    if fences is not None:
        options["pymdownx.superfences"]["custom_fences"] = list(fences)
    page = page.split("---\n", 2)[2]
    return markdown.markdown(
        page, extensions=config["markdown_extensions"], extension_configs=options
    )


def _code(rendered: str) -> str:
    return html.unescape(re.sub(r"<[^>]*>", "", rendered.split("<code", 1)[1].split(">", 1)[1]))


@pytest.mark.parametrize(
    "language, source",
    [
        ("html", '<ul><li><input type="checkbox"></li></ul>\n'),
        ("python", "\na\n\n\nb\n\n"),
        ("python", "a\n    \nb\n"),
        ("tsv", "a\tb\nc\td\n"),
        ("make", "all:\n\techo hi\n"),
        ("markdown", "\t- a\n\n~~~\nx\n~~~\n"),
        ("", "\tx\n"),
        ("c/x", "a\n"),
        ("py", ""),
    ],
)
def test_the_payload_reaches_the_reader_unchanged(tmp_path, language, source):
    page = convert(f"````{language}\n{source}````\n")

    assert _code(_host(page, tmp_path)) == (source or "\n")


def test_a_diff_keeps_its_tabs_and_blank_lines(tmp_path):
    page = convert("{.diff}\n```go\n-a\n\n\n+\tb\n```\n")

    assert _code(_host(page, tmp_path)).rstrip("\n") == "-a\n\n\n+\tb"


@pytest.mark.parametrize("language", ["mermaid", "graphviz", "my-diagram"])
@pytest.mark.parametrize("head", ["", '{#fig .wide title="a \\"b\\"" lang=de}\n'])
def test_a_diagram_with_tabs_still_reaches_its_custom_fence(tmp_path, language, head):
    page = convert(f"{head}```{language}\n\n\ta --> b\n```\n")

    assert f"```{language}" in page
    if language == "mermaid":
        rendered = _host(page, tmp_path, fences=None)
        assert re.search(r'<pre[^>]* class="mermaid', rendered)


def test_a_diagram_keeps_its_title_line_id_and_label(tmp_path):
    out = _host(convert('{#1 title="Hello"}\n```mermaid\na --> b\n```\n'), tmp_path, fences=None)
    assert re.search(r'<pre id="1" class="mermaid"', out)

    out = _host(convert('{title="A &copy;"}\n```mermaid\na --> b\n```\n'), tmp_path, fences=None)
    assert '<pre class="mermaid" title="A &amp;copy;"' in out

    out = _host(convert('{title="A &copy;"}\n```graphviz\na\n```\n'), tmp_path)
    assert '>A &amp;copy;<' in out

    source = '{aria-label="A & B" role=img}\n```mermaid\na --> b\n```\n'
    out = _host(convert(source), tmp_path, fences=None)
    assert 'aria-label="A &amp; B"' in out and 'role="img"' in out


@pytest.mark.parametrize("language", ["py", "graphviz"])
def test_a_numeric_id_does_not_clash_with_the_line_anchors(tmp_path, language):
    page = convert(f"{{#1 .line-numbers}}\n```{language}\na\n```\n\n{{.line-numbers}}\n```py\nb\n```\n")
    ids = re.findall(r' id="([^"]*)"', _host(page, tmp_path))

    assert ("1" in ids) is (language == "py")
    assert len(ids) == len(set(ids))


def test_a_tab_in_a_title_or_an_attribute_stays(tmp_path):
    out = _host(convert('{data-delimiter="\t" title="a\tb"}\n```py\na\n```\n'), tmp_path)

    assert "a\tb" in html.unescape(out)
    assert 'data-delimiter="\t"' in html.unescape(out)


def test_a_carve_example_is_not_rendered_by_the_registered_fence(tmp_path):
    out = _host(convert("```carve\n# Hello\n```\n"), tmp_path)

    assert _code(out) == "# Hello\n"
    assert "<h1" not in out
    assert 'class="gh"' in out


@pytest.mark.parametrize("body", ["foo\n", "\tfoo\n"])
def test_authored_attributes_stay_on_the_highlighted_block(tmp_path, body):
    page = convert(f'{{#code .sample data-x="a & b"}}\n```py "T & <x>"\n{body}```\n\n[code](#code)\n')
    out = _host(page, tmp_path)

    tag = re.search(r'<div [^>]*id="code"[^>]*>', out).group(0)
    assert 'class="language-py sample highlight"' in tag
    assert 'data-x="a &amp; b"' in tag
    assert '<span class="filename">T &amp; &lt;x&gt;</span>' in out
    assert 'href="#code"' in out


def test_what_a_fence_line_cannot_carry_stays_too(tmp_path):
    out = _host(convert('{#code lang=de}\n```py "say \\"hi\\""\nfoo\n```\n'), tmp_path)

    assert '<div id="code" lang="de" class="language-py highlight">' in out
    assert '<span class="filename">say &quot;hi&quot;</span>' in out


def test_line_options_work_beside_attributes_and_tabs(tmp_path):
    page = convert("{#code .line-numbers data-line-start=7 data-highlight=2}\n```go\nx\n\ty\n```\n")
    out = _host(page, tmp_path)

    assert '<span class="normal">7</span>' in out
    assert re.search(r'class="hll">.*?&#9;', out)


def test_a_diff_keeps_its_id():
    assert '<pre class="diff has-diff" id="diff">' in convert("{#diff .diff}\n```js\n-a\n```\n")


def test_many_code_blocks_take_linear_time():
    from zensical_carve.theme import adapt

    def seconds(count: int) -> float:
        page = '<pre><code class="language-py">print(12)\n</code></pre>\n' * count
        started = time.perf_counter()
        adapt(page)
        return time.perf_counter() - started

    small = min(seconds(2000) for _ in range(3))
    assert min(seconds(16000) for _ in range(3)) < small * 24
