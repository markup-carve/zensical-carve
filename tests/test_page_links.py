"""Links from one Carve page to another lead to the page Zensical builds."""

from __future__ import annotations

import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

import pytest

from zensical_carve import parse, preprocess, render
from zensical_carve.links import PageLinks


def _prepare(tmp_path: Path, files: dict[str, str], **options) -> preprocess.Outcome:
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    outcome = preprocess.convert_tree(tmp_path / "docs", **options)
    assert outcome.failed == []
    return outcome


def _hrefs(tmp_path: Path, page: str = "index.md") -> list[str]:
    return re.findall(r'<a href="([^"]*)"', (tmp_path / "docs" / page).read_text(encoding="utf-8"))


OTHERS = {
    "docs/guide.crv": "# Guide\n\n## Part\n",
    "docs/a b.crv": "x\n",
    "docs/a#b&c.crv": "x\n",
    "docs/ü.crv": "x\n",
    "docs/sub/page.crv": "x\n",
}


@pytest.mark.parametrize(
    "url,expected",
    [
        ("guide.crv", "guide.md"),
        ("./guide.crv", "guide.md"),
        ("sub/../guide.crv", "guide.md"),
        ("sub/page.crv", "sub/page.md"),
        ("guide.crv#Part", "guide.md#Part"),
        ("guide.crv?a=1&b=2#Part", "guide.md?a=1&amp;b=2#Part"),
        ("guide.crv#x.crv", "guide.md#x.crv"),
        ("a%20b.crv", "a%20b.md"),
        ("a%23b%26c.crv", "a%23b%26c.md"),
        ("ü.crv", "%C3%BC.md"),
        ("%C3%BC.crv", "%C3%BC.md"),
        ("guide%2Ecrv", "guide.md"),
        ("../docs/guide.crv", "guide.md"),
        ("index.crv", "index.md"),
    ],
)
def test_a_link_to_a_carve_page_names_the_generated_page(tmp_path, url, expected):
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": f"[x]({url})\n"})
    assert _hrefs(tmp_path) == [expected]
    assert outcome.findings == []


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/guide.crv",
        "//example.com/guide.crv",
        "mailto:a@example.com?subject=guide.crv",
        "/guide.crv",
        "#guide.crv",
        "?x=guide.crv",
        "guide.md",
        "sub/",
        "sub",
        "guide.crv/",
        "http://[x",
    ],
)
def test_any_other_link_stays(tmp_path, url):
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": f"[x]({url})\n"})
    assert _hrefs(tmp_path) == [url]
    assert outcome.findings == []


def test_every_kind_of_link_is_rewritten(tmp_path):
    source = (
        "# A [heading](guide.crv)\n\n[ref][r] and [r][][^1]\n\n"
        "[![n](logo.png)](guide.crv?q=1)\n\n| [cell](guide.crv) |\n\n"
        "> - [deep](guide.crv){.c}\n\n"
        "[r]: guide.crv\n[^1]: [note](guide.crv)\n"
    )
    _prepare(tmp_path, {**OTHERS, "docs/index.crv": source})
    text = (tmp_path / "docs" / "index.md").read_text(encoding="utf-8")
    assert ".crv" not in text.partition("\n---\n")[2]
    assert text.count('href="guide.md"') == 6
    assert '<a href="guide.md?q=1"><img src="logo.png" alt="n"></a>' in text


def test_what_only_looks_like_a_link_stays(tmp_path):
    source = (
        "[x](guide.crv) `[x](guide.crv)` {{ guide.crv }} guide.crv "
        "[y](gone.md){data-x=guide.crv}\n\n"
        '```html\n<a href="guide.crv">\n```\n\n```=html\n<a href="guide.crv">raw</a>\n```\n\n:s:\n'
    )
    options = {"allow_raw_html": True, "symbols": {"s": '<a href="guide.crv">symbol</a>'}}
    _prepare(tmp_path, {**OTHERS, "docs/index.crv": source}, **options)
    text = (tmp_path / "docs" / "index.md").read_text(encoding="utf-8")
    assert text.count("guide.md") == 1
    assert "<code>[x](guide.crv)</code> {{ guide.crv }} guide.crv" in text
    assert '```html\n<a href="guide.crv">\n```' in text
    assert '<a href="guide.crv">raw</a>' in text
    assert '<a href="guide.crv">symbol</a>' in text
    assert 'data-x="guide.crv"' in text


def test_a_page_in_a_folder_keeps_its_own_base(tmp_path):
    _prepare(tmp_path, {**OTHERS, "docs/sub/index.crv": "[a](page.crv) [b](../guide.crv)\n"})
    assert _hrefs(tmp_path, "sub/index.md") == ["page.md", "../guide.md"]


def test_an_included_link_starts_at_the_included_file(tmp_path):
    files = {
        **OTHERS,
        "docs/index.crv": "[m](guide.crv)\n\n{{ sub/part.crv }}\n\n{{ ../parts/out.crv }}\n\n[r]: sub/page.crv\n",
        "docs/sub/part.crv": "[a](page.crv) [b](../guide.crv) [c][r] [d][own] [e](gone.crv)\n\n[own]: page.crv\n",
        "parts/out.crv": "[o](../docs/guide.crv)\n",
    }
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path))
    assert _hrefs(tmp_path) == [
        "guide.md", "sub/page.md", "guide.md", "sub/page.md", "sub/page.md", "gone.crv", "guide.md",
    ]
    origin = "docs/sub/part.crv:1:49: broken-link: 'gone.crv' is no Carve page of the docs folder"
    assert outcome.findings[0] == f"{tmp_path / 'docs' / 'index.crv'}: {origin}"


@pytest.mark.parametrize("url", ["gone.crv", "gone.crv#a", "../out.crv", "sub.crv", "a%00b.crv"])
def test_a_link_to_no_page_is_reported_where_it_stands(tmp_path, url):
    (tmp_path / "out.crv").write_text("x\n", encoding="utf-8")
    outcome = _prepare(tmp_path, {"docs/index.crv": f"Ein\n\nähm [x]({url})\n"})
    assert _hrefs(tmp_path) == [url]
    path = tmp_path / "docs" / "index.crv"
    assert outcome.findings == [
        f"{path}:3:5: broken-link: '{url}' is no Carve page of the docs folder"
    ]


def test_a_broken_definition_is_reported_once_and_only_when_used(tmp_path):
    source = "[a][r] [b][r]\n\n[r]: gone.crv\n[unused]: gone2.crv\n"
    outcome = _prepare(tmp_path, {"docs/index.crv": source})
    assert [finding.partition(": ")[0] for finding in outcome.findings] == [
        f"{tmp_path / 'docs' / 'index.crv'}:3:1"
    ]


@pytest.mark.parametrize("extensions", [None, ["wikilinks", "toc", "external-links", "heading-permalinks"]])
def test_the_html_and_the_tree_give_the_same_page(tmp_path, extensions):
    source = (
        ":: toc\n\n# A [h](guide.crv)\n\n[a](guide.crv?a=1&b=2){title='<a href=\"guide.crv\">' .c}"
        " [b][r] :wiki[guide.crv] [c](https://e.com/guide.crv) `<a href=\"guide.crv\">`[^1]\n\n"
        "[r]: guide.crv \"t\"\n[^1]: [n](a%20b.crv)\n"
    )
    (tmp_path / "docs").mkdir()
    for name in ("guide.crv", "a b.crv"):
        (tmp_path / "docs" / name).write_text("x\n", encoding="utf-8")
    links = PageLinks(tmp_path / "docs" / "index.crv", tmp_path / "docs")
    markup = render(source, extensions=extensions)
    from_html = links.rewrite_html(markup)
    assert from_html == links.rewrite_parsed(markup, parse(source, extensions=extensions))
    assert from_html == render(source, extensions=extensions, transform=links.rewrite)
    assert from_html.count('href="guide.md') == 3
    assert links.broken == []


def test_an_included_warning_is_printed_once(tmp_path, capsys):
    source = "[x](guide.crv)\n\n{{ gone.crv }}\n"
    _prepare(tmp_path, {**OTHERS, "docs/index.crv": source}, include_root=str(tmp_path / "docs"))
    assert capsys.readouterr().err.count("include-not-found") == 1


def test_a_page_the_engine_cannot_rewrite_keeps_its_links(tmp_path, capsys, monkeypatch):
    def fail(self, tree):
        raise ValueError("no")

    monkeypatch.setattr("zensical_carve.links.PageLinks.rewrite", fail)
    source = "[x](guide.crv) [y](gone.crv) `<b>`{=html}\n"
    _prepare(tmp_path, {**OTHERS, "docs/index.crv": source}, allow_raw_html=True)
    assert _hrefs(tmp_path) == ["guide.crv", "gone.crv"]
    assert "index.crv: links to .crv pages stay as written" in capsys.readouterr().err


def _site(tmp_path: Path, config: str, files: dict[str, str]) -> None:
    (tmp_path / "zensical.toml").write_text(f'[project]\nsite_name = "T"\n{config}', encoding="utf-8")
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _build(tmp_path: Path, *rest: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "zensical_carve.preprocess", "build", "--", *rest],
        cwd=tmp_path, capture_output=True, text=True,
    )


@pytest.mark.parametrize("config", ["", "use_directory_urls = false\n"])
def test_every_link_in_a_built_site_leads_to_a_file(tmp_path, config):
    links = (
        "# Home [h](guide.crv)\n\n[a](guide.crv#Part) [b](a%20b.crv) [c](a%23b%26c.crv)"
        " [d](%C3%BC.crv) [e](sub/page.crv?x=1) [f][r]\n\n| [g](guide.crv) |\n\n"
        "[![i](logo.png)](sub/page.crv)\n\n[r]: sub/README.crv\n"
    )
    files = {**OTHERS, "docs/logo.png": "x", "docs/index.crv": links}
    files["docs/sub/README.crv"] = "[up](../index.crv) [side](page.crv)\n"
    files["docs/guide.crv"] = "# Guide\n\n## Part\n\n[deep](sub/page.crv)\n"
    _site(tmp_path, config, files)
    result = _build(tmp_path, "--strict")
    assert result.returncode == 0, result.stdout + result.stderr
    followed = 0
    site = tmp_path / "site"
    for page in site.rglob("*.html"):
        if page.name == "404.html":
            continue
        folder = page.parent.relative_to(site).as_posix()
        article = page.read_text(encoding="utf-8").partition("<article")[2].partition("</article>")[0]
        for href in re.findall(r'<a href="([^"#?]*)[^"]*"', article):
            target = site / posixpath.normpath(posixpath.join(folder, unquote(href)))
            if not href:
                target = page
            assert ".crv" not in href
            assert (target / "index.html" if target.is_dir() else target).is_file(), (page, href)
            followed += 1
    assert followed >= 11


def test_a_broken_link_stops_a_strict_build(tmp_path):
    _site(tmp_path, "", {"docs/index.crv": "[x](gone.crv)\n"})
    loose = _build(tmp_path)
    assert loose.returncode == 0
    assert "WARNING: docs/index.crv:1:1: broken-link: 'gone.crv'" in loose.stderr
    assert _build(tmp_path, "--strict").returncode == 1


@pytest.mark.parametrize(
    "setting",
    [
        "validation = false\n",
        "[project.validation]\ninvalid_links = false\n",
        '[project.validation]\nnot_found = "ignore"\n',
        '[project.validation.links]\nnot_found = "ignore"\n',
    ],
)
def test_the_validation_setting_of_the_site_applies(tmp_path, setting):
    _site(tmp_path, setting, {"docs/index.crv": "[x](gone.crv)\n"})
    result = _build(tmp_path, "--strict")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "broken-link" not in result.stderr


def test_one_destination_in_two_files_leads_to_two_pages(tmp_path):
    files = {
        "docs/index.crv": "[a](page.crv)\n\n{{ sub/part.crv }}\n",
        "docs/sub/part.crv": "[a](page.crv) [b](gone.crv)\n",
        "docs/page.crv": "x\n",
        "docs/sub/page.crv": "x\n",
    }
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path / "docs"))
    assert _hrefs(tmp_path) == ["page.md", "sub/page.md", "gone.crv"]
    assert len([f for f in outcome.findings if "index.crv: " in f]) == 1


def test_a_linked_docs_folder_keeps_the_base_of_an_included_file(tmp_path):
    (tmp_path / "real").mkdir()
    (tmp_path / "docs").symlink_to(tmp_path / "real")
    files = {
        "docs/index.crv": "{{ sub/part.crv }}\n",
        "docs/sub/part.crv": "[a](page.crv)\n",
        "docs/sub/page.crv": "x\n",
    }
    assert _prepare(tmp_path, files, include_root=str(tmp_path / "docs")).findings == []
    assert _hrefs(tmp_path) == ["sub/page.md"]


def test_a_reference_counts_by_its_own_definition(tmp_path):
    files = {
        "docs/index.crv": "[x][r] [y][again]\n\n{{ sub/part.crv }}\n\n[r]: guide.crv\n\n[again]: guide.crv\n\n[again]: gone.crv\n",
        "docs/sub/part.crv": "[z][r]\n\n[unused]: guide.crv\n",
        "docs/guide.crv": "x\n",
    }
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path / "docs"))
    assert _hrefs(tmp_path) == ["guide.md"] * 3
    assert outcome.findings == []


def test_two_files_may_define_one_key(tmp_path):
    files = {
        "docs/index.crv": "{{ sub/part.crv }}\n\n[a][r] [b][own]\n\n[r]: page.crv\n",
        "docs/sub/part.crv": "{{ deep.crv }}\n\n[c][r]\n\n[r]: page.crv\n\n[own]: page.crv\n",
        "docs/sub/deep.crv": "[d][r]\n",
        "docs/page.crv": "x\n",
        "docs/sub/page.crv": "x\n",
    }
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path / "docs"))
    assert outcome.findings == []
    assert _hrefs(tmp_path) == ["sub/page.md", "sub/page.md", "page.md"]


def test_broken_links_are_reported_in_source_order(tmp_path):
    source = "[a][r]\n\n[b](gone2.crv)\n\n[r]: gone.crv\n\n[c](gone3.crv)\n"
    outcome = _prepare(tmp_path, {"docs/index.crv": source})
    assert [finding.split(":")[1] for finding in outcome.findings] == ["3", "5", "7"]


def test_only_a_page_that_is_built_can_be_linked(tmp_path):
    (tmp_path / "elsewhere").mkdir()
    (tmp_path / "elsewhere" / "target.crv").write_text("x\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "pages").symlink_to(tmp_path / "elsewhere")
    (tmp_path / "docs" / "one.crv").symlink_to(tmp_path / "elsewhere" / "target.crv")
    outcome = _prepare(tmp_path, {"docs/index.crv": "[x](pages/target.crv) [y](one.crv)\n"})
    assert not (tmp_path / "elsewhere" / "target.md").exists()
    assert _hrefs(tmp_path) == ["pages/target.crv", "one.md"]
    assert [f.partition(": ")[2] for f in outcome.findings] == [
        "broken-link: 'pages/target.crv' is no Carve page of the docs folder"
    ]


def _yaml_site(tmp_path: Path, name: str, config: str) -> None:
    (tmp_path / "docs").mkdir(exist_ok=True)
    (tmp_path / "docs" / "index.crv").write_text("[x](gone.crv)\n", encoding="utf-8")
    (tmp_path / name).parent.mkdir(exist_ok=True)
    (tmp_path / name).write_text(f"site_name: T\n{config}", encoding="utf-8")


@pytest.mark.parametrize(
    "name,rest",
    [
        ("mkdocs.yml", []),
        ("mkdocs.yaml", []),
        ("site.yml", ["-f", "site.yml"]),
        ("site.cfg", ["--config-file=site.cfg"]),
    ],
)
def test_the_validation_setting_of_a_yaml_site_applies(tmp_path, name, rest):
    _yaml_site(tmp_path, name, "validation:\n  links:\n    not_found: warn\n")
    assert _build(tmp_path, "--strict", *rest).returncode == 1
    _yaml_site(tmp_path, name, "validation:\n  links:\n    not_found: ignore\n")
    result = _build(tmp_path, "--strict", *rest)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "broken-link" not in result.stderr


def test_a_yaml_site_is_read_as_zensical_reads_it(tmp_path, monkeypatch):
    config = (
        "INHERIT: base.yml\nvalidation:\n  not_found: !ENV [CARVE_TEST_LINKS, ignore]\n"
        "markdown_extensions:\n  - attr_list\n  - pymdownx.emoji:\n"
        "      emoji_index: !!python/name:zensical.extensions.emoji.twemoji\n"
    )
    _yaml_site(tmp_path, "base.yml", "strict: true\nvalidation:\n  anchors: ignore\n  not_found: warn\n")
    _yaml_site(tmp_path, "mkdocs.yml", config)
    monkeypatch.delenv("CARVE_TEST_LINKS", raising=False)
    result = _build(tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    monkeypatch.setenv("CARVE_TEST_LINKS", "warn")
    result = _build(tmp_path)
    assert result.returncode == 1
    assert "gone.crv" in result.stderr


def test_zensical_toml_wins_over_a_yaml_site(tmp_path):
    _yaml_site(tmp_path, "mkdocs.yml", "validation: false\n")
    _site(tmp_path, "", {})
    assert _build(tmp_path, "--strict").returncode == 1


def test_a_broken_yaml_site_is_named(tmp_path):
    _yaml_site(tmp_path, "mkdocs.yml", "a: [\n")
    result = _build(tmp_path)
    assert result.returncode == 2
    assert "zensical-carve: site config: " in result.stderr


TABS = ':::: tabs\n::: tab "A"\n[a](gone.crv)\n:::\n::: tab "B"\n[b](guide.crv)\n:::\n::::\n'


@pytest.mark.parametrize(
    "source,reported",
    [
        ("x\n\n[^a]: [x](gone.crv)\n", []),
        ("x\n\n[^a]: y[^b]\n\n[^b]: [x](gone.crv)\n", []),
        ("x[^a]\n\n[^a]: y[^b]\n\n[^b]: [x](gone.crv)\n", ["5:7"]),
        ("x[^a]\n\n[^a]: y\n\n[^a]: [x](gone.crv)\n", []),
        ("x[^a]\n\n[^a]: [x][r]\n\n[r]: gone.crv\n", ["5:1"]),
        ("x^[y [x](gone.crv)]\n", ["1:6"]),
        ("[x [y](gone.crv)](guide.crv)\n", []),
        ("%%%\n[x](gone.crv)\n%%%\n\nx\n", []),
        (TABS, ["3:1"]),
    ],
)
def test_only_a_rendered_link_counts(tmp_path, source, reported):
    files = {**OTHERS, "docs/index.crv": f"{source}\n[a](guide.crv)\n\n{{{{ part.txt }}}}\n", "docs/part.txt": "x\n"}
    options = {"include_root": str(tmp_path / "docs"), "extensions": ["tabs"]}
    outcome = _prepare(tmp_path, files, **options)
    assert [finding.partition("index.crv:")[2].partition(": ")[0] for finding in outcome.findings] == reported
    assert _hrefs(tmp_path).count("gone.crv") == len(reported)


def test_a_link_in_an_unused_snippet_does_not_count(tmp_path):
    if "{{" in render("{$v}: x\n\n{{ $v }}\n"):
        pytest.skip("this engine has no snippets")
    source = "{$v}: [x](gone.crv)\n{$w}: [x](gone2.crv)\n\n[a](guide.crv) {{ $w }} {{ part.txt }}\n"
    files = {**OTHERS, "docs/index.crv": source, "docs/part.txt": "x\n"}
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path / "docs"))
    assert ["gone2.crv" in finding for finding in outcome.findings] == [True]


RAW = " `<b>`{=html}"


@pytest.mark.parametrize("raw", ["", RAW])
def test_an_image_keeps_the_destination_it_shares_with_a_link(tmp_path, raw):
    source = (
        f"[link][r] ![img][r] [own][r]{{.b title=o}} [r][]{raw}\n\n"
        '{.a data-k=1}\n[r]: guide.crv "t"\n'
    )
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": source}, allow_raw_html=True)
    text = (tmp_path / "docs" / "index.md").read_text(encoding="utf-8")
    assert '<a href="guide.md" title="t" class="a" data-k="1">link</a>' in text
    assert '<img src="guide.crv" alt="img" title="t" class="a" data-k="1">' in text
    assert '<a href="guide.md" title="t" class="a b" data-k="1">own</a>' in text
    assert '<a href="guide.md" title="t" class="a" data-k="1">r</a>' in text
    assert outcome.findings == []


@pytest.mark.parametrize("raw", ["", RAW])
def test_a_link_in_a_snippet_does_not_depend_on_raw_html(tmp_path, raw):
    if "{{" in render("{$v}: x\n\n{{ $v }}\n"):
        pytest.skip("this engine has no snippets")
    files = {
        "docs/index.crv": f"{{{{ sub/part.crv }}}}\n\n[a](page.crv) {{{{ $v }}}}{raw}\n",
        "docs/sub/part.crv": "{$v}: [b](page.crv) [c][r] [d](gone.crv)\n\n[r]: page.crv\n",
        "docs/page.crv": "x\n",
        "docs/sub/page.crv": "x\n",
    }
    outcome = _prepare(tmp_path, files, include_root=str(tmp_path / "docs"), allow_raw_html=True)
    assert _hrefs(tmp_path) == ["page.md", "sub/page.md", "sub/page.md", "gone.crv"]
    assert len([f for f in outcome.findings if "index.crv: " in f]) == 1


@pytest.mark.parametrize("url", ["guide.%63rv", "guide.c%72v", "guide%2e%63%72%76", "guid%65.cr%76"])
@pytest.mark.parametrize("other", ["", " [y](guide.crv)"])
def test_an_encoded_extension_does_not_depend_on_another_link(tmp_path, url, other):
    gone = url.replace("gui", "gone")
    source = f"[x]({url}#Part) [z]({gone}){other}\n"
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": source})
    assert _hrefs(tmp_path)[:2] == ["guide.md#Part", gone]
    assert len(outcome.findings) == 1


@pytest.mark.parametrize("raw", ["", RAW])
def test_a_reference_in_an_extension_does_not_depend_on_raw_html(tmp_path, raw):
    source = (
        ':::: tabs\n::: tab "A"\n[x][r] [y][]\n:::\n::::\n\n'
        f"[r]: guide.crv\n\n[y]: gone.crv\n\nx{raw}\n"
    )
    options = {"allow_raw_html": True, "extensions": ["tabs"]}
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": source}, **options)
    assert _hrefs(tmp_path) == ["guide.md", "gone.crv"]
    assert len(outcome.findings) == 1


@pytest.mark.parametrize("raw", ["", RAW])
@pytest.mark.parametrize("force", [False, True])
def test_a_page_that_is_skipped_cannot_be_linked(tmp_path, raw, force):
    files = {
        "docs/index.crv": f"[x](guide.crv) [y](old.crv){raw}\n",
        "docs/guide.crv": "# Carve\n",
        "docs/guide.md": "# By hand\n",
        "docs/old.crv": "# Old\n",
    }
    _prepare(tmp_path, {"docs/old.crv": "# Old\n"})
    outcome = _prepare(tmp_path, files, force=force, allow_raw_html=True)
    assert _hrefs(tmp_path) == ["guide.md" if force else "guide.crv", "old.md"]
    assert [finding.partition("index.crv:")[2] for finding in outcome.findings] == (
        [] if force else ["1:1: broken-link: 'guide.crv' is no Carve page of the docs folder"]
    )


@pytest.mark.parametrize("raw", ["", RAW])
@pytest.mark.parametrize(
    "source,reported",
    [
        ("[y [inner](gone.crv)][missing]\n", ["1:4"]),
        ("[y [inner](gone.crv)][]\n", ["1:4"]),
        ("[x [y [inner](gone.crv)][missing]](guide.crv)\n", []),
        ("[x [y [inner](gone.crv)](guide.crv)][missing]\n", []),
        ("[y [inner](gone.crv)][r]\n\n[r]: guide.crv\n", []),
        ("[y [inner](gone.crv)]()\n", []),
        ("# Head\n\n[y [inner](gone.crv)][Head]\n", []),
        (
            ':::: tabs\n::: tab "A"\n[y [a](gone.crv)][r] [y [b](gone.crv)][missing]\n:::\n::::\n\n'
            "[r]: guide.crv\n",
            ["3:25"],
        ),
    ],
)
def test_only_a_resolved_reference_hides_the_links_in_its_text(tmp_path, source, reported, raw):
    options = {"extensions": ["tabs"], "allow_raw_html": True}
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": f"{source}\nx{raw}\n"}, **options)
    assert [finding.partition("index.crv:")[2].partition(": ")[0] for finding in outcome.findings] == reported
    assert _hrefs(tmp_path).count("gone.crv") == len(reported)


@pytest.mark.parametrize("raw", ["", RAW])
@pytest.mark.parametrize(
    "use,reported",
    [
        ("[a {{ $s }}](guide.crv)", []),
        ("[a {{ $s }}][missing]", ["1:7"]),
        ("[a {{ $s }}](guide.crv) {{ $s }}", ["1:7"]),
        ("[a {{ $t }}](guide.crv)", []),
        ("[a {{ $t }}](guide.crv) {{ $t }}", ["1:7"]),
        ("[a {{ $n }}](guide.crv)", ["5:10"]),
        ("[a ^[{{ $s }}]](guide.crv)", ["1:7"]),
        ("[a ^[{{ $t }}]](guide.crv) {{ $n }}", ["1:7", "5:10"]),
    ],
)
def test_a_snippet_in_the_text_of_a_link_has_no_links(tmp_path, use, reported, raw):
    if "{{" in render("{$v}: x\n\n{{ $v }}\n"):
        pytest.skip("this engine has no snippets")
    source = f"{{$s}}: [x](gone.crv)\n\n{{$t}}: t {{{{ $s }}}}\n\n{{$n}}: n^[[x](gone.crv)]\n\n{use}{raw}\n"
    files = {**OTHERS, "docs/index.crv": source}
    options = {"include_root": str(tmp_path / "docs"), "allow_raw_html": True}
    outcome = _prepare(tmp_path, files, **options)
    assert [finding.partition("index.crv:")[2].partition(": ")[0] for finding in outcome.findings] == reported
    assert _hrefs(tmp_path).count("gone.crv") == len(reported)


@pytest.mark.parametrize("raw", ["", RAW])
@pytest.mark.parametrize(
    "source,hrefs,reported",
    [
        (":index[[x](gone.crv) [y](guide.crv)] [z](gone2.crv)\n", ["gone2.crv"], ["1:38"]),
        (
            "[a :index[[x](gone.crv) [y](guide.crv)]](guide.crv)\n\n::: index\n:::\n",
            ["guide.md", "gone.crv", "guide.md"],
            ["1:11"],
        ),
    ],
)
def test_a_link_in_an_index_term_counts_where_the_page_shows_it(tmp_path, source, hrefs, reported, raw):
    options = {"extensions": ["carve.index", "carve.indexTerm"], "allow_raw_html": True}
    outcome = _prepare(tmp_path, {**OTHERS, "docs/index.crv": f"{source}\nx{raw}\n"}, **options)
    assert [href for href in _hrefs(tmp_path) if not href.startswith("#")] == hrefs
    assert [finding.partition("index.crv:")[2].partition(": ")[0] for finding in outcome.findings] == reported


@pytest.mark.parametrize("command", ["prepare", "build"])
@pytest.mark.parametrize(
    "parents",
    [
        {"mkdocs.yml": "mkdocs.yml"},
        {"mkdocs.yml": "sub/../mkdocs.yml"},
        {"mkdocs.yml": "sub/base.yml", "sub/base.yml": "../mkdocs.yml"},
    ],
)
def test_a_yaml_site_that_inherits_from_itself_is_named(tmp_path, command, parents):
    (tmp_path / "sub").mkdir()
    for name, parent in parents.items():
        _yaml_site(tmp_path, name, f"INHERIT: {parent}\n")
    result = subprocess.run(
        [sys.executable, "-m", "zensical_carve.preprocess", command],
        cwd=tmp_path, capture_output=True, text=True,
    )
    assert result.returncode == 2
    assert re.fullmatch(r"zensical-carve: site config: INHERIT leads back to \S*mkdocs\.yml\n", result.stderr)


def test_a_yaml_site_may_inherit_over_two_steps(tmp_path):
    _yaml_site(tmp_path, "mkdocs.yml", "INHERIT: a.yml\n")
    _yaml_site(tmp_path, "a.yml", "INHERIT: base.yml\n")
    _yaml_site(tmp_path, "base.yml", "validation: false\n")
    assert _build(tmp_path, "--strict").returncode == 0


def test_a_page_written_by_hand_during_the_run_is_kept(tmp_path, monkeypatch):
    real = preprocess.built

    def built(pages):
        (tmp_path / "docs/b.md").write_text("# By hand\n", encoding="utf-8")
        return real(pages)

    monkeypatch.setattr(preprocess, "built", built)
    _prepare(tmp_path, {"docs/a.crv": "# A\n", "docs/b.crv": "# B\n"})
    assert (tmp_path / "docs/b.md").read_text(encoding="utf-8") == "# By hand\n"
