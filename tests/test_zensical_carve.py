"""Tests for zensical-carve.

The ones that matter here are not "does Carve render" - carve-lang has its own
suite for that. They are the three claims this package makes about ZENSICAL:
the fence signature is the one superfences calls, a generated page's front
matter parses to a dict so Zensical strips it, and the tree walker never
overwrites a page it did not write.
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pytest
import yaml

from zensical_carve import CarveError, config, fence, prerender, render, symbols
from zensical_carve import preprocess
from zensical_carve.preprocess import (
    GENERATED_MARKER,
    SOURCE_KEY,
    clean_tree,
    convert,
    convert_tree,
    main,
)


def test_render_produces_carve_html():
    html = render("A *bold* and /italic/ line.\n")
    assert "<strong>bold</strong>" in html
    assert "<em>italic</em>" in html


def test_render_uses_carve_emphasis_not_markdown():
    """The swap is the whole point: `*` is strong in Carve, emphasis in Markdown."""
    html = render("*strong* and _underline_\n")
    assert "<strong>strong</strong>" in html
    assert "<em>strong</em>" not in html


def test_fence_accepts_the_superfences_signature():
    """superfences calls with five positional arguments plus keywords."""
    html = fence("A *bold* line.\n", "carve", "carve", {}, None)
    assert "<strong>bold</strong>" in html


def test_fence_tolerates_extra_keywords():
    html = fence("x\n", "carve", "carve", {}, None, classes=[], id_value="", attrs={})
    assert "<p>x</p>" in html


def test_render_reports_a_refusal_as_carve_error():
    with pytest.raises(CarveError):
        render("x", extensions=["no-such-extension-exists"])


def test_generated_front_matter_parses_to_a_dict():
    """Zensical only strips front matter that parses to a dict.

    A block holding only a comment parses to None, is left in the body, and
    renders as a thematic break plus a heading. That is why the marker is a key.
    """
    page = convert("# Heading\n\nText.\n")
    assert page.startswith("---\n")
    body = page.split("---\n", 2)[1]
    meta = yaml.safe_load(body)
    assert isinstance(meta, dict)
    assert meta["zensical_carve"] == "generated"


def test_generated_page_lifts_the_carve_front_matter():
    source = textwrap.dedent(
        """\
        ---
        title: Lifted
        tags: [a, b]
        ---

        # Body

        Text.
        """
    )
    page = convert(source)
    meta = yaml.safe_load(page.split("---\n", 2)[1])
    assert meta["title"] == "Lifted"
    assert meta["tags"] == ["a", "b"]
    assert meta["zensical_carve"] == "generated"
    assert "# Body {#Body}" in page
    # The front matter must not also appear in the body.
    assert "title: Lifted" in page.split("---\n", 2)[1]
    assert page.count("title: Lifted") == 1


def test_convert_tree_writes_a_sibling_page(tmp_path):
    docs = tmp_path / "docs"
    (docs / "guide").mkdir(parents=True)
    (docs / "guide" / "page.crv").write_text("# Page\n", encoding="utf-8")

    outcome = convert_tree(docs)

    assert outcome.written == [docs / "guide" / "page.md"]
    assert outcome.failed == []
    assert "# Page {#Page}" in outcome.written[0].read_text(encoding="utf-8")


def test_convert_tree_refuses_to_clobber_a_hand_written_page(tmp_path, capsys):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# From Carve\n", encoding="utf-8")
    (docs / "page.md").write_text("# Hand written\n", encoding="utf-8")

    outcome = convert_tree(docs)

    assert outcome.written == []
    assert outcome.skipped == [docs / "page.md"]
    assert (docs / "page.md").read_text(encoding="utf-8") == "# Hand written\n"
    assert "skipping" in capsys.readouterr().err


def test_convert_tree_force_overwrites(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# From Carve\n", encoding="utf-8")
    (docs / "page.md").write_text("# Hand written\n", encoding="utf-8")

    outcome = convert_tree(docs, force=True)

    assert outcome.written == [docs / "page.md"]
    assert "From Carve" in (docs / "page.md").read_text(encoding="utf-8")


def test_convert_tree_updates_its_own_output(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# One\n", encoding="utf-8")
    convert_tree(docs)
    (docs / "page.crv").write_text("# Two\n", encoding="utf-8")

    outcome = convert_tree(docs)

    assert outcome.written == [docs / "page.md"]
    assert "# Two {#Two}" in (docs / "page.md").read_text(encoding="utf-8")


def test_clean_tree_removes_only_generated_pages(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "generated.crv").write_text("# Generated\n", encoding="utf-8")
    (docs / "kept.crv").write_text("# Kept\n", encoding="utf-8")
    convert_tree(docs)
    (docs / "kept.md").write_text("# Hand written\n", encoding="utf-8")

    removed = clean_tree(docs)

    assert removed == [docs / "generated.md"]
    assert (docs / "kept.md").exists()
    assert GENERATED_MARKER not in (docs / "kept.md").read_text(encoding="utf-8")


# --- theme adaptation ------------------------------------------------------
#
# These pin the four flaws a real build showed, each measured before the
# adapter existed: no table of contents, no permalinks, no code title or copy
# button, and a task list rendered with both a bullet and a checkbox.

from zensical_carve.theme import adapt  # noqa: E402


def test_headings_become_markdown_so_the_toc_can_see_them():
    out = adapt('<section id="Intro">\n  <h1>Intro</h1>\n  <p>x</p>\n</section>\n')
    assert "# Intro {#Intro}" in out
    assert "<h1>" not in out


def test_the_carve_permalink_gives_way_to_the_theme_permalink():
    html = render("# Intro\n\ntext\n", extensions=["heading-permalinks"])
    assert 'class="permalink"' in html
    out = adapt(html)
    assert "# Intro {#Intro}" in out
    assert "permalink" not in out


def test_heading_keeps_its_own_id_and_classes():
    out = adapt('<section id="s"><h3 id="own" class="demo">T</h3></section>')
    assert "### T {#own .demo}" in out


def test_code_becomes_a_fence_with_the_title_the_theme_renders():
    out = adapt('<pre title="render.py"><code class="language-python">x = 1\n</code></pre>')
    assert '```python title="render.py"' in out
    assert "x = 1" in out
    assert "<pre" not in out


def test_code_fence_outgrows_a_backtick_run_in_the_payload():
    out = adapt("<pre><code>a ``` b</code></pre>")
    assert "````" in out


def test_code_entities_are_unescaped_back_to_source():
    out = adapt('<pre><code class="language-python">a &lt; b &amp;&amp; c</code></pre>')
    assert "a < b && c" in out


def test_html_chunks_are_left_aligned():
    """Carve indents by section depth, and a four-space indent is a code block."""
    out = adapt('<section id="a">\n  <h2>H</h2>\n    <p>deep</p>\n</section>\n')
    assert "\n<p>deep</p>" in out or out.startswith("<p>deep</p>")
    assert "\n    <p>deep</p>" not in out


def test_task_items_get_the_classes_the_theme_styles():
    out = adapt('<ul>\n  <li><input type="checkbox" checked disabled> a</li>\n</ul>')
    assert 'class="task-list"' in out
    assert 'class="task-list-item"' in out


def test_task_states_keep_their_attributes_and_theme_classes():
    from carve import to_html

    for marker, state in (("_", "_"), ("/", "/"), ("!", "!")):
        out = adapt(to_html(f"- [{marker}] task"))
        assert 'class="task-list"' in out
        # U-159: the 0.2 item carries class="task", kept after the theme class.
        assert 'class="task-list-item task"' in out
        assert f'data-task-state="{state}"' in out
        assert '<input type="checkbox"' in out


def test_everything_else_survives_untouched():
    source = (
        '<aside class="admonition note"><p class="admonition-title">T</p></aside>\n'
        "<dl><dt>a</dt><dd>b</dd></dl>\n"
        "<table><caption>c</caption></table>\n"
        "<p><u>u</u> <mark>m</mark> <sub>2</sub></p>\n"
    )
    out = adapt(source)
    for fragment in ("admonition note", "<dl>", "<caption>c</caption>", "<u>u</u>", "<mark>m</mark>"):
        assert fragment in out


def test_convert_can_opt_out_of_theme_adaptation():
    page = convert("# H\n\nx\n", theme=False)
    assert "<h1>H</h1>" in page
    assert "# H {#" not in page


def test_a_code_block_holding_injected_markup_stays_html():
    """Code callouts put `<b class="callout">` inside the code block.

    Carve escapes a source `<` to `&lt;`, so a literal tag in the payload can
    only have been injected by an extension. Fencing it would print the tags.
    """
    out = adapt(
        '<pre><code class="language-rust">fn main() { '
        '<b class="callout" data-callout="1">1</b>\n}</code></pre>'
    )
    assert '<b class="callout"' in out
    assert "```rust" not in out


def test_a_diff_fence_is_presented_as_html_with_the_marker_contract():
    out = adapt(
        '<pre class="diff"><code class="language-js">  keep();\n'
        "- old();\n+ fresh();\n</code></pre>"
    )
    assert 'class="diff has-diff"' in out
    assert 'class="line diff remove"><span class="diff-marker">-</span> old();' in out
    assert 'class="line diff add"><span class="diff-marker">+</span> fresh();' in out
    # A context line keeps its space marker and stays a plain line; the marker
    # consumes the first column, so one of the two leading spaces remains.
    assert 'class="line"><span class="diff-marker"> </span> keep();' in out
    assert "```js" not in out


def test_a_titled_diff_fence_keeps_its_title():
    out = adapt(
        '<pre class="diff" title="patch.js"><code class="language-js">'
        "- old();\n</code></pre>"
    )
    assert 'class="diff has-diff" title="patch.js"' in out


def test_a_class_that_only_contains_diff_as_a_substring_still_fences():
    out = adapt('<pre class="diff-example"><code class="language-js">- old();\n</code></pre>')
    assert "has-diff" not in out
    assert "diff-marker" not in out
    assert "```js" in out


def test_a_captioned_diff_fence_takes_the_class_from_its_figure():
    import carve

    source = "{#lst-a .diff}\n```php\n-a\n+b\n```\n^ Listing #: x\n"
    out = adapt(carve.to_html(source))
    assert '<figure id="lst-a" class="diff">' in out
    assert '<pre class="has-diff">' in out
    assert 'class="line diff remove"><span class="diff-marker">-</span>a' in out
    assert 'class="line diff add"><span class="diff-marker">+</span>b' in out
    assert "<figcaption>Listing 1: x</figcaption>" in out
    assert "```php" not in out


@pytest.mark.parametrize(
    "figure",
    [
        '<figure class="diffs">',
        '<figure class="side-diff">',
        '<figure class="diff"><p>x</p>',
    ],
)
def test_a_figure_without_a_whole_diff_class_directly_around_the_pre_still_fences(figure):
    out = adapt(f'{figure}\n  <pre><code class="language-js">- old();\n</code></pre>\n</figure>')
    assert "has-diff" not in out
    assert "```js" in out


def test_a_side_diff_pre_still_fences():
    out = adapt('<pre class="side-diff"><code class="language-js">- old();\n</code></pre>')
    assert "has-diff" not in out
    assert "```js" in out


def test_an_ordinary_code_block_with_escaped_angle_brackets_still_fences():
    """`a &lt; b` is source, not markup, and must keep the theme's highlighting."""
    out = adapt('<pre><code class="language-c">if (a &lt; b) {}</code></pre>')
    assert "```c" in out
    assert "if (a < b) {}" in out


@pytest.mark.parametrize("captioned", [False, True])
def test_code_line_options_reach_superfences(captioned):
    from zensical_carve.theme import adapt

    block = '<pre class="line-numbers" data-line-start="42" data-highlight="1,3-5"><code class="language-php">a\nb\n</code></pre>'
    if captioned:
        block = '<figure class="line-numbers" data-line-start="42" data-highlight="1,3-5">\n' + block.replace(' class="line-numbers" data-line-start="42" data-highlight="1,3-5"', '', 1) + '\n<figcaption>Sample</figcaption></figure>'
    out = adapt(block)
    assert 'linenums="42"' in out
    assert 'hl_lines="1 3-5"' in out


def test_invalid_code_line_options_fall_back():
    from zensical_carve.theme import adapt

    out = adapt('<pre class="line-numbers" data-line-start="auto" data-highlight="1,no"><code>x</code></pre>')
    assert 'linenums="1"' in out
    assert 'hl_lines=' not in out


def test_a_deeply_indented_tag_is_left_aligned_even_when_the_chunk_starts_at_zero():
    """A four-space indent is a code block, and a common-prefix dedent misses it.

    The chunk opens at column 0 with a `<p>`, so there is no common prefix to
    strip - but the `<dl>` two sections deep would still render as a code block
    showing its own open tag.
    """
    out = adapt('<section id="a">\n<p>x</p>\n    <dl class="glossary">\n  <dt>t</dt>\n</dl>\n</section>')
    assert "\n<dl class=\"glossary\">" in out
    assert "    <dl" not in out


def test_whitespace_inside_pre_survives_the_dedent():
    """Indentation is insignificant between tags and significant inside <pre>."""
    out = adapt('<section id="a">\n  <pre><code>def f():\n    return 1\n</code></pre>\n</section>')
    assert "    return 1" in out


def test_whitespace_inside_textarea_survives_the_dedent():
    """A raw-text element keeps its whitespace, and a raw HTML block can hold one."""
    out = adapt('<section id="a">\n  <textarea>\n    value\n  </textarea>\n</section>')
    assert "\n    value" in out


# --- configuration ---------------------------------------------------------
#
# The table is read from the site's own configuration file. Zensical ignores a
# table it does not know - measured on 0.0.56, which builds a site whose
# zensical.toml carries [tool.zensical-carve] without a warning - so the
# settings can live next to the rest of the site's configuration.


def _write(path, text):
    path.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")
    return path


def test_config_is_read_from_zensical_toml(tmp_path):
    _write(
        tmp_path / "zensical.toml",
        """
        [project]
        site_name = "Site"

        [tool.zensical-carve]
        extensions = ["details", "tabs"]
        emoji = "unicode"
        docs-dir = "pages"
        """,
    )

    settings = config.load(start=tmp_path)

    assert settings.extensions == ("details", "tabs")
    assert settings.emoji == "unicode"
    assert settings.docs_dir == Path("pages")
    assert settings.source == tmp_path / "zensical.toml"


def test_config_falls_back_to_pyproject(tmp_path):
    _write(tmp_path / "zensical.toml", '[project]\nsite_name = "Site"\n')
    _write(
        tmp_path / "pyproject.toml",
        """
        [tool.zensical-carve]
        extensions = ["details"]
        """,
    )

    settings = config.load(start=tmp_path)

    assert settings.extensions == ("details",)
    assert settings.source == tmp_path / "pyproject.toml"


def test_config_absent_is_the_default_not_an_error(tmp_path):
    settings = config.load(start=tmp_path)

    assert settings == config.Settings()
    assert settings.source is None


def test_config_rejects_an_unknown_key(tmp_path):
    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve]
        extenshuns = ["details"]
        """,
    )

    with pytest.raises(config.ConfigError) as error:
        config.load(start=tmp_path)

    assert "extenshuns" in str(error.value)
    assert "extensions" in str(error.value)


def test_config_rejects_a_wrong_type(tmp_path):
    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve]
        extensions = "details"
        """,
    )

    with pytest.raises(config.ConfigError):
        config.load(start=tmp_path)


def test_config_symbols_inline_and_from_a_file(tmp_path):
    (tmp_path / "symbols.json").write_text('{"crab": "\\ud83e\\udd80"}', encoding="utf-8")
    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve]
        symbols = "symbols.json"
        """,
    )
    assert config.load(start=tmp_path).symbols == {"crab": "🦀"}

    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve.symbols]
        crab = "🦀"
        """,
    )
    assert config.load(start=tmp_path).symbols == {"crab": "🦀"}


def test_merge_keeps_a_setting_a_flag_did_not_touch():
    """An unpassed store_true flag arrives as False and must not turn a key off."""
    settings = config.Settings(raw_html=True, extensions=("details",))

    merged = config.merge(settings, raw_html=False, extensions=None, emoji=None)

    assert merged.raw_html is True
    assert merged.extensions == ("details",)


def test_merge_lets_a_flag_win():
    settings = config.Settings(extensions=("details",))

    assert config.merge(settings, extensions=("tabs",)).extensions == ("tabs",)


# --- symbols ---------------------------------------------------------------


def test_symbol_map_renders_a_shortcode():
    symbol_map = symbols.emoji_map("unicode")
    if not symbol_map:  # pragma: no cover - zensical is an optional dependency
        pytest.skip("zensical is not installed, so there is no emoji index")

    assert symbol_map["smile"] == "😄"
    assert render("Hi :smile:\n", symbols=symbol_map).count("😄") == 1


@pytest.mark.parametrize("mode", ["unicode", "twemoji"])
def test_an_emoji_alias_renders_like_its_name(mode):
    symbol_map = symbols.emoji_map(mode)
    if not symbol_map:  # pragma: no cover
        pytest.skip("zensical is not installed, so there is no emoji index")

    assert symbol_map["satisfied"].replace("satisfied", "laughing") == symbol_map["laughing"]
    assert "📧" in render("Hi :email:\n", symbols=symbol_map)


def test_twemoji_mode_emits_the_element_zensical_emits():
    symbol_map = symbols.emoji_map("twemoji")
    if not symbol_map:  # pragma: no cover
        pytest.skip("zensical is not installed, so there is no emoji index")

    element = symbol_map["smile"]
    assert element.startswith('<img alt="😄" class="twemoji"')
    assert element.endswith('title=":smile:" />')
    # The engine substitutes a symbol RAW, which is what carries the element
    # through to the page instead of escaping it into visible text.
    assert element in render("Hi :smile:\n", symbols=symbol_map)


def test_symbol_map_is_empty_when_asked_for_nothing():
    assert symbols.emoji_map("none") == {}
    assert symbols.build("none") is None


def test_project_symbols_win_over_the_emoji_set():
    built = symbols.build("unicode", {"smile": "SMILE"})

    assert built is not None
    assert built["smile"] == "SMILE"


# --- diagnostics -----------------------------------------------------------


def test_a_failing_page_names_itself_and_the_others_are_still_written(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "good.crv").write_text("# Good\n", encoding="utf-8")
    (docs / "bad.crv").write_bytes(b"\xff\xfe not utf-8")

    outcome = convert_tree(docs)

    assert outcome.written == [docs / "good.md"]
    assert [path for path, _ in outcome.failed] == [docs / "bad.crv"]


def test_generated_page_records_its_source(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# Page\n", encoding="utf-8")

    convert_tree(docs)
    front_matter = yaml.safe_load(
        (docs / "page.md").read_text(encoding="utf-8").split("---")[1]
    )

    assert front_matter[SOURCE_KEY] == (docs / "page.crv").as_posix()


def test_cli_reports_a_failure_with_the_file_and_exits_one(tmp_path, capsys, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# Page\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    code = main(["prepare", "--extension", "no-such-extension-exists"])

    assert code == 1
    assert "page.crv" in capsys.readouterr().err


def test_prepare_warns_when_custom_markdown_extensions_omit_attr_list(tmp_path, capsys, monkeypatch):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "page.crv").write_text("# Hello\n")
    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\ntoc = {}\n')
    monkeypatch.chdir(tmp_path)
    assert main(["prepare"]) == 0
    assert "markdown_extensions omits attr_list" in capsys.readouterr().err

    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\ntoc = {}\nattr_list = {}\n')
    assert main(["prepare"]) == 0
    assert "markdown_extensions omits attr_list" not in capsys.readouterr().err

    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\nextra = {}\n')
    assert main(["prepare"]) == 0
    assert "markdown_extensions omits attr_list" not in capsys.readouterr().err

    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\ntoc = {}\n')
    assert main(["build", "--", "--strict"]) == 1
    assert "aborted with 1 lint warnings" in capsys.readouterr().err
    (tmp_path / "zensical.toml").write_text('[project]\nstrict = true\n[project.markdown_extensions]\ntoc = {}\n')
    assert main(["build"]) == 1
    assert "aborted with 1 lint warnings" in capsys.readouterr().err
    assert main(["prepare", "--raw-html"]) == 0
    assert "markdown_extensions omits attr_list" not in capsys.readouterr().err


def test_build_checks_forwarded_site_config(tmp_path, monkeypatch):
    from argparse import Namespace

    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\nattr_list = {}\n')
    (tmp_path / "other.toml").write_text('[project.markdown_extensions]\ntoc = {}\n')
    monkeypatch.chdir(tmp_path)
    assert preprocess._missing_attr_list(Namespace(rest=["--", "-f", "other.toml"]))
    assert preprocess._missing_attr_list(Namespace(rest=["--", "-fother.toml"]))
    assert not preprocess._missing_attr_list(Namespace(rest=["--", "-f", "zensical.toml"]))
    (tmp_path / "other.yml").write_text("project:\n  markdown_extensions:\n    - toc\n")
    assert not preprocess._missing_attr_list(Namespace(rest=["--", "-f", "other.yml"]))


def test_build_without_carve_pages_does_not_warn_about_attr_list(tmp_path, capsys, monkeypatch):
    (tmp_path / "docs").mkdir()
    (tmp_path / "zensical.toml").write_text('[project.markdown_extensions]\ntoc = {}\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(preprocess.subprocess, "call", lambda *args, **kwargs: 0)
    assert main(["build", "--", "--strict"]) == 0
    assert "markdown_extensions omits attr_list" not in capsys.readouterr().err


def test_configured_strict_applies_to_raw_html_lint(tmp_path, capsys, monkeypatch):
    (tmp_path / "docs").mkdir()
    (tmp_path / "zensical.toml").write_text('[project]\nstrict = true\n')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(preprocess, "convert_tree", lambda *args, **kwargs: preprocess.Outcome(findings=["lint warning"]))
    assert main(["build", "--raw-html"]) == 1
    assert "aborted with 1 lint warnings" in capsys.readouterr().err


def test_cli_reads_the_config_file(tmp_path, capsys, monkeypatch):
    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve]
        docs-dir = "pages"
        emoji = "unicode"
        """,
    )
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "page.crv").write_text("Hi :smile:\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert main(["prepare"]) == 0

    body = (pages / "page.md").read_text(encoding="utf-8")
    assert "😄" in body or "zensical" not in sys.modules
    assert "settings from" in capsys.readouterr().out


def test_clean_reports_a_directory_that_is_not_there(tmp_path, capsys, monkeypatch):
    """Deleting nothing and reporting success is how a typo hides."""
    monkeypatch.chdir(tmp_path)

    assert main(["clean", "--docs-dir", "no-such-dir"]) == 2
    assert "not a directory" in capsys.readouterr().err


def test_source_path_is_quoted_so_a_colon_cannot_break_the_front_matter(tmp_path):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page: draft.crv").write_text("# Page\n", encoding="utf-8")

    convert_tree(docs)
    body = (docs / "page: draft.md").read_text(encoding="utf-8")
    front_matter = yaml.safe_load(body.split("---")[1])

    assert front_matter[SOURCE_KEY].endswith("page: draft.crv")


def test_config_is_taken_from_the_environment_when_no_path_is_given(tmp_path, monkeypatch):
    """`build --config FILE` reaches the fence, which runs in another process."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    _write(
        elsewhere / "carve.toml",
        """
        [tool.zensical-carve]
        extensions = ["details"]
        """,
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(config.CONFIG_ENV, str(elsewhere / "carve.toml"))

    assert config.load().extensions == ("details",)


def test_resolved_settings_round_trip_through_the_environment(monkeypatch, tmp_path):
    """`build` renders pages itself and hands the answer to the child process."""
    settings = config.Settings(
        extensions=("details",), emoji="unicode", symbols={"crab": "🦀"}
    )
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv(config.SETTINGS_ENV, config.encode(settings))

    loaded = config.load()

    assert loaded.extensions == ("details",)
    assert loaded.emoji == "unicode"
    assert loaded.symbols == {"crab": "🦀"}


# --- Zensical's cache ------------------------------------------------------
#
# A Carve setting is not one of Zensical's cache inputs. Measured on 0.0.56:
# switching `emoji` from twemoji to unicode and rebuilding served the twemoji
# page again, because index.md had not changed.


def test_a_first_build_in_a_clean_tree_does_not_ask_for_a_clean(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    assert preprocess._settings_changed('{"emoji": "none"}') is False


def test_a_changed_setting_asks_for_a_clean(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    preprocess._record_settings('{"emoji": "twemoji"}')

    assert preprocess._settings_changed('{"emoji": "twemoji"}') is False
    assert preprocess._settings_changed('{"emoji": "unicode"}') is True


def test_an_existing_cache_without_a_stamp_asks_for_a_clean(tmp_path, monkeypatch):
    """A cache built before this package knew to record anything."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".cache").mkdir()

    assert preprocess._settings_changed('{"emoji": "none"}') is True


# --- prerendering diagrams -------------------------------------------------
#
# No test here reaches the network. The command backend is the one that can be
# driven from a test, and the Kroki path is exercised through its failure -
# which is the behavior that matters, because a diagram that will not render
# must leave the page working.

SVG = '<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg">\n\n<rect/>\n</svg>'

ECHO_SVG = (
    f"{sys.executable} -c "
    f"\"import sys; sys.stdout.write({SVG!r})\""
)


def _diagram_html(language="mermaid"):
    return f'<pre class="{language}">flowchart LR\n  A --&gt; B</pre>'


def test_a_listed_language_becomes_a_picture(tmp_path):
    out = prerender.apply(
        _diagram_html(),
        languages=("mermaid",),
        commands={"mermaid": ECHO_SVG},
        cache=tmp_path,
    )

    assert '<div class="carve-diagram carve-diagram-mermaid">' in out
    assert "<svg" in out
    assert "<pre" not in out


def test_an_unlisted_language_is_left_alone(tmp_path):
    html = _diagram_html("d2")

    assert prerender.apply(html, languages=("mermaid",), cache=tmp_path) == html


def test_the_prolog_and_blank_lines_are_stripped(tmp_path):
    """A blank line ends a raw HTML block, so half the picture would be text."""
    out = prerender.apply(
        _diagram_html(),
        languages=("mermaid",),
        commands={"mermaid": ECHO_SVG},
        cache=tmp_path,
    )

    assert "<?xml" not in out
    assert "\n\n" not in out


def test_the_payload_reaches_the_command_unescaped(tmp_path):
    """Carve escapes `>` into `&gt;`; a diagram language wants the character."""
    show_input = (
        f"{sys.executable} -c "
        '"import sys;print(\'<svg>\'+open(sys.argv[1]).read()+\'</svg>\')" {input}'
    )
    out = prerender.apply(
        _diagram_html(),
        languages=("mermaid",),
        commands={"mermaid": show_input},
        cache=tmp_path,
    )

    assert "A --> B" in out
    assert "&gt;" not in out


def test_a_failing_command_leaves_the_block_for_the_browser(tmp_path):
    warnings = []
    html = _diagram_html()

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": f"{sys.executable} -c \"raise SystemExit(3)\""},
        cache=tmp_path,
        warn=warnings.append,
    )

    assert out == html
    assert warnings and "exited 3" in warnings[0]


def test_a_language_kroki_does_not_serve_is_reported_not_dropped(tmp_path):
    warnings = []
    html = _diagram_html("abc")

    out = prerender.apply(html, languages=("abc",), cache=tmp_path, warn=warnings.append)

    assert out == html
    assert warnings and "no Kroki service" in warnings[0]


def test_a_rendered_diagram_is_cached_between_runs(tmp_path):
    once = (
        f"{sys.executable} -c "
        f"\"import pathlib,sys; p=pathlib.Path({str(tmp_path / 'ran')!r});"
        f" p.exists() and sys.exit(1); p.write_text('x');"
        f" sys.stdout.write({SVG!r})\""
    )
    first = prerender.apply(
        _diagram_html(), languages=("mermaid",), commands={"mermaid": once}, cache=tmp_path
    )
    second = prerender.apply(
        _diagram_html(), languages=("mermaid",), commands={"mermaid": once}, cache=tmp_path
    )

    assert "<svg" in first
    assert second == first  # the command would have failed on a second run


def test_options_are_nothing_until_a_language_is_listed():
    assert prerender.Options.from_settings(config.Settings()) is None

    options = prerender.Options.from_settings(
        config.Settings(prerender=("mermaid",), prerender_url="http://kroki.internal")
    )
    assert options is not None
    assert options.languages == ("mermaid",)
    assert options.url == "http://kroki.internal"


def test_cli_refuses_a_language_nothing_can_render(tmp_path, capsys, monkeypatch):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("# Page\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    assert main(["prepare", "--prerender", "abc"]) == 2
    assert "nothing renders abc" in capsys.readouterr().err


def test_a_backend_that_succeeds_without_an_svg_is_a_failure(tmp_path):
    """A proxy answering 200 with an HTML page, or a binary printing usage."""
    warnings = []
    html = _diagram_html()

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": f"{sys.executable} -c \"print('<html>nope</html>')\""},
        cache=tmp_path,
        warn=warnings.append,
    )

    assert out == html
    assert warnings and "no whole SVG" in warnings[0]


def test_a_command_line_that_will_not_parse_is_a_render_failure(tmp_path):
    """An unbalanced quote in the configuration must not end the build."""
    warnings = []
    html = _diagram_html()

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": 'mmdc -i "{input}'},
        cache=tmp_path,
        warn=warnings.append,
    )

    assert out == html
    assert warnings and "will not parse" in warnings[0]


def test_a_damaged_cache_entry_is_a_miss_not_a_failure(tmp_path):
    """A build interrupted mid-write must not poison every later build."""
    html = _diagram_html()
    prerender.apply(
        html, languages=("mermaid",), commands={"mermaid": ECHO_SVG}, cache=tmp_path
    )
    entry = next(tmp_path.glob("*.svg"))
    entry.write_text("<svg>truncated", encoding="utf-8")

    out = prerender.apply(
        html, languages=("mermaid",), commands={"mermaid": ECHO_SVG}, cache=tmp_path
    )

    assert "<rect/>" in out
    assert entry.read_text(encoding="utf-8").endswith("</svg>")


def test_the_fence_warns_about_a_language_nothing_renders(tmp_path, capsys, monkeypatch):
    """It runs inside `zensical build`; raising would take the site down."""
    _write(
        tmp_path / "zensical.toml",
        """
        [tool.zensical-carve]
        prerender = ["abc"]
        """,
    )
    monkeypatch.chdir(tmp_path)
    import zensical_carve

    zensical_carve._runtime.cache_clear()

    assert "<p>x</p>" in fence("x\n", "carve", "carve", {}, None)
    assert "nothing renders abc" in capsys.readouterr().err
    zensical_carve._runtime.cache_clear()


def test_output_that_does_not_end_the_svg_is_a_failure(tmp_path):
    """A truncated response, or one with something appended after the picture."""
    warnings = []
    html = _diagram_html()
    truncated = f"{sys.executable} -c \"print('<svg><rect/>')\""

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": truncated},
        cache=tmp_path,
        warn=warnings.append,
    )

    assert out == html
    assert warnings and "no whole SVG" in warnings[0]


# --- the block the ENGINE writes -------------------------------------------
#
# Every test above hands `apply` a `<pre>` this file wrote, which is why
# carve-lang 0.1.2 adding `role` and `aria-label` to that tag passed a green
# suite for a month: the matcher stopped finding anything, and the fixture it
# was measured against could not change. These two assert on output from the
# INSTALLED bindings, so the next attribute - or the next tag - is measured
# here rather than on a reader's page. See issue #20.


def _engine_diagram_html(language: str = "graphviz", source: str = "digraph{a->b}") -> str:
    import carve

    name = f"carve.fencedRender.{language}"
    extensions = list(carve.extensions())
    assert name in extensions, (
        f"the installed carve-lang has no {name} extension, "
        f"so this test measured nothing: {extensions}"
    )
    return render(f"``` {language}\n{source}\n```\n", extensions=[name])


def test_a_diagram_from_the_installed_engine_becomes_a_picture(tmp_path):
    """The load-bearing one: the producer is the engine, not this file."""
    html = _engine_diagram_html()

    out = prerender.apply(
        html,
        languages=("graphviz",),
        commands={"graphviz": ECHO_SVG},
        cache=tmp_path,
    )

    assert '<div class="carve-diagram carve-diagram-graphviz" role="img"' in out, (
        f"nothing was prerendered in the engine's own output: {html!r}"
    )
    assert "<pre" not in out


def test_the_installed_engine_still_writes_a_diagram_on_a_pre():
    """Separates the two failure modes: a new attribute, or a new tag."""
    html = _engine_diagram_html()

    assert html.startswith("<pre "), html
    assert 'class="graphviz"' in html, html


def test_extra_attributes_on_the_block_do_not_hide_it(tmp_path):
    """Any attribute, in any order, around the class that names the language."""
    html = (
        '<pre role="img" data-x="&gt;" class="theme mermaid" aria-label="mermaid">'
        "flowchart LR\n  A --&gt; B</pre>"
    )

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": ECHO_SVG},
        cache=tmp_path,
    )

    assert '<div class="carve-diagram carve-diagram-mermaid theme" role="img" data-x="&gt;"' in out
    assert "<pre" not in out


def test_a_diagram_on_an_unexpected_tag_is_reported_not_silent(tmp_path):
    """The next shape change of this kind must say something."""
    warnings = []
    html = '<figure class="mermaid" role="img">flowchart LR</figure>'

    out = prerender.apply(
        html,
        languages=("mermaid",),
        commands={"mermaid": ECHO_SVG},
        cache=tmp_path,
        warn=warnings.append,
    )

    assert out == html
    assert warnings and "<figure" in warnings[0] and "<pre> was expected" in warnings[0]


@pytest.mark.parametrize("language", ["vega-lite", "chart"])
def test_a_diagram_the_engine_writes_as_json_becomes_a_picture(tmp_path, language):
    source = '{"mark": "</script>",\n\n "x": "a & b"}'
    html = _engine_diagram_html(language, source)
    seen = tmp_path / "seen"
    command = (
        f"{sys.executable} -c \"import sys,shutil; shutil.copy(sys.argv[1], sys.argv[2]);"
        f" sys.stdout.write({SVG!r})\" {{input}} {seen}"
    )

    out = prerender.apply(html, languages=(language,), commands={language: command})

    assert seen.read_text(encoding="utf-8") == source
    assert out.startswith(f'<div class="carve-diagram carve-diagram-{language}" role="img"')
    assert out.rstrip().endswith("</svg></div>")
    assert "<script" not in out


def test_the_picture_keeps_the_attributes_of_its_block():
    source = '{#fig .wide aria-label="A \\"b\\" & c"}\n```graphviz\ndigraph{a->b}\n```\n'
    html = render(source, extensions=["carve.fencedRender.graphviz"])

    out = prerender.apply(html, languages=("graphviz",), commands={"graphviz": ECHO_SVG})

    assert out.startswith(
        '<div class="carve-diagram carve-diagram-graphviz wide" id="fig"'
        ' aria-label="A &quot;b&quot; &amp; c" role="img"><svg'
    )


@pytest.mark.parametrize("end", ["</script>", "</SCRIPT >"])
def test_a_json_diagram_ends_at_its_own_script(end):
    block = f'<div class="vega-lite"><script type="application/json">{{"title":"</scripture>"}}{end}'
    markup = f"{block}<p>caption</p></div>\n<p>text</p>\n{block}</div>\n"
    seen = []

    out = prerender.apply(
        markup, languages=("vega-lite",), commands={"vega-lite": ECHO_SVG}, warn=seen.append
    )

    assert out.startswith(f"{block}<p>caption</p></div>\n<p>text</p>\n<div class=\"carve-diagram")
    assert len(seen) == 1


def test_a_json_script_under_another_language_is_an_unknown_shape():
    markup = '<div class="graphviz"><script type="application/json">{}</script></div>'
    seen = []

    assert prerender.apply(markup, languages=("graphviz",), commands={}, warn=seen.append) == markup
    assert len(seen) == 1


@pytest.mark.parametrize("language,other", [("vega-lite", "chart"), ("chart", "vega-lite")])
def test_an_added_class_does_not_change_the_language_of_a_json_diagram(language, other):
    source = f"{{.{other}}}\n```{language}\n{{}}\n```\n"
    markup = render(source, extensions=[f"fenced-render-{language}"])
    commands = {other: "false", language: ECHO_SVG}

    assert prerender.apply(markup, languages=(other,), commands=commands) == markup
    assert f"carve-diagram-{language}" in prerender.apply(
        markup, languages=(other, language), commands=commands
    )


@pytest.mark.parametrize("command", ["", "  "])
def test_an_empty_command_never_falls_back_to_the_public_service(tmp_path, monkeypatch, command):
    path = _write(
        tmp_path / "zensical.toml",
        f"""
        [tool.zensical-carve]
        prerender = ["graphviz"]
        prerender-command.graphviz = "{command}"
        """,
    )
    with pytest.raises(config.ConfigError, match="prerender-command.graphviz is empty"):
        config.load(path)

    monkeypatch.setattr(prerender, "_kroki", lambda *args: pytest.fail("the source left the machine"))
    warnings = []
    html = _diagram_html("graphviz")
    out = prerender.apply(
        html, languages=("graphviz",), commands={"graphviz": command}, warn=warnings.append
    )
    assert out == html
    assert warnings == ["graphviz: the command is empty"]


@pytest.mark.parametrize("url", ["localhost", "http://[x", "http://localhost:port"])
def test_a_malformed_url_leaves_the_block_and_names_the_url(tmp_path, monkeypatch, capsys, url):
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text("```mermaid\na\n```\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("no_proxy", "*")  # a proxy would be asked for the malformed host

    assert main(["prepare", "--extension", "fenced-render", "--prerender", "mermaid", "--prerender-url", url]) == 0

    assert '<pre class="mermaid"' in (docs / "page.md").read_text(encoding="utf-8")
    assert f"docs/page.crv: could not prerender mermaid: {url}: " in capsys.readouterr().err
