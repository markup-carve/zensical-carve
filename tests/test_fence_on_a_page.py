"""The carve fence inside a Markdown page, through superfences."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import zensical_carve

markdown = pytest.importorskip("markdown")
ROOT = Path(__file__).parent.parent


def _markdown():
    return markdown.Markdown(
        extensions=["pymdownx.superfences"],
        extension_configs={
            "pymdownx.superfences": {
                "custom_fences": [{"name": "carve", "class": "carve", "format": zensical_carve.fence}]
            }
        },
    )


@pytest.fixture(autouse=True)
def _site(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    zensical_carve._runtime.cache_clear()
    yield
    zensical_carve._runtime.cache_clear()


def _ids(html: str) -> list[str]:
    return re.findall(r'\sid="([^"]*)"', html)


TWO_NOTES = """\
```carve
A[^a]

[^a]: first
```

```carve
# Setup

B[^b] [setup](#Setup)

[^b]: second
```

```carve
# Other
```
"""


def test_every_footnote_on_the_page_has_its_own_target():
    out = _markdown().convert(TWO_NOTES)

    ids = _ids(out)
    assert len(ids) == len(set(ids))
    assert ids[:2] == ["fnref1", "fn1"]
    links = re.findall(r'href="#([^"]*)"', out)
    assert set(links) <= set(ids)
    assert "carve-2-fn1" in links and "carve-2-Setup" in links
    # An id that is unique on the page keeps its name.
    assert "Other" in ids


def test_a_link_out_of_a_prefixed_block_keeps_its_target():
    out = _markdown().convert(
        "```carve\n# Intro\n\n# Setup\n```\n\n"
        "```carve\n# Setup\n\n# Größe & [x](#Intro)\n\n[back](#Intro) [here](#Setup) [md](#md)"
        " [g](#Größe-x)\n```\n"
    )

    assert out.count('href="#Intro"') == 2
    assert 'href="#carve-2-Setup"' in out
    assert 'href="#md"' in out
    assert 'href="#carve-2-Größe-x"' in out


def test_links_inside_a_prefixed_block_follow_its_names(tmp_path):
    settings = "[tool.zensical-carve]\nallow-raw-html = true\n"
    (tmp_path / "zensical.toml").write_text(settings, encoding="utf-8")
    out = _markdown().convert(
        "```carve\n# Setup\n\n# carve-2-Intro\n```\n\n"
        "````carve\n# Setup\n\n[jump](#spot) [target](page){name=spot} [t](#Setup:~:text=Hello)\n\n"
        '```=html\n<a href="#carve-2-Intro">back</a>\n```\n````\n'
    )

    assert 'href="#carve-3-spot"' in out
    assert 'name="carve-3-spot"' in out
    assert 'href="#carve-3-Setup:~:text=Hello"' in out
    assert '<a href="#carve-2-Intro">back</a>' in out


def test_a_link_is_not_moved_to_a_target_that_does_not_exist(tmp_path):
    settings = "[tool.zensical-carve]\nallow-raw-html = true\n"
    (tmp_path / "zensical.toml").write_text(settings, encoding="utf-8")
    out = _markdown().convert(
        "```carve\n# Setup\n\n{#spot}\nText\n```\n\n"
        "````carve\n# Setup\n\n[code](#spot) `<div id=\"spot\">` [raw](#mine)\n\n"
        '```=html\n<a id="mine">x</a>\n```\n````\n'
    )

    assert '<a href="#spot">code</a>' in out
    assert '<a href="#mine">raw</a>' in out


@pytest.mark.parametrize(
    "before,inside,after",
    [
        ("", '```=html\n<a id="carve-2-Intro">x</a>\n```\n', ""),
        ("", '```=html\n<a name="carve-2-Intro">x</a>\n```\n', ""),
        ('<a id="carve-2-Intro">x</a>\n\n', "", ""),
        ("", "", "\n<a name='carve-2-Setup'>x</a>\n"),
        ("", "", "\n# Later {#carve-2-Setup}\n"),
        ("", "", "\n## Carve 2 Setup\n"),
        ("", "", "\n#Carve 2 Setup\n"),
        ("", "", "\n## **Carve** _2_ Setup\n"),
        ("", "", "\nCarve 2 Setup\n-------------\n"),
    ],
)
def test_a_generated_name_skips_the_ones_on_the_page(tmp_path, before, inside, after):
    settings = "[tool.zensical-carve]\nallow-raw-html = true\n"
    (tmp_path / "zensical.toml").write_text(settings, encoding="utf-8")
    out = _markdown().convert(
        f"{before}```carve\n# Intro\n\n# Setup\n```\n\n"
        f"````carve\n# Setup\n\n[back](#Intro) [here](#Setup)\n\n{inside}````\n{after}"
    )

    assert '<a href="#Intro">back</a>' in out
    assert '<a href="#carve-3-Setup">here</a>' in out
    assert 'id="carve-3-Setup"' in out


@pytest.mark.parametrize(
    "link",
    [
        "[x](#carve-2-Setup)",
        "[x][r]\n\n[r]: #carve-2-Setup",
        '<a href="#carve-2-Setup">x</a>',
        "[x](a.md#carve-2-Setup)",
    ],
)
def test_a_link_to_a_generated_name_does_not_change_it(link):
    out = _markdown().convert(f"{link}\n\n```carve\n# Setup\n```\n\n```carve\n# Setup\n```\n")

    assert 'id="carve-2-Setup"' in out


def test_a_prefix_that_is_taken_is_not_used():
    block = "```carve\n# Setup\n```\n\n"
    ids = _ids(_markdown().convert("```carve\n# Setup\n\n# carve-2-Setup\n```\n\n" + block * 3))

    assert len(ids) == len(set(ids)) == 5


def test_the_ids_start_over_on_the_next_page():
    md = _markdown()
    first = md.convert(TWO_NOTES)
    md.reset()

    assert md.convert(TWO_NOTES) == first


@pytest.mark.parametrize(
    "table, reason",
    [('extensions = ["bogus"]', "bogus"), ("nonsense = 1", "unknown key 'nonsense'")],
)
def test_a_block_carve_refuses_is_shown_as_source_and_reported(tmp_path, capsys, table, reason):
    (tmp_path / "zensical.toml").write_text(f"[tool.zensical-carve]\n{table}\n", encoding="utf-8")

    out = _markdown().convert("```carve\n# Hello <b>\n```\n")

    assert out == '<pre class="carve"><code># Hello &lt;b&gt;</code></pre>'
    err = capsys.readouterr().err
    assert err.startswith("zensical-carve: a carve fence is shown as source: ")
    assert reason in err


@pytest.mark.parametrize("page", ["docs/guide.md", "docs/reference.md"])
def test_the_documented_registration_activates_the_fence(tmp_path, page):
    zensical_config = pytest.importorskip("zensical.config")
    text = (ROOT / page).read_text(encoding="utf-8")
    example = next(
        block for block in re.findall(r"```toml\n(.*?)```", text, re.DOTALL) if "custom_fences" in block
    )
    (tmp_path / "docs").mkdir()
    config = tmp_path / "zensical.toml"
    config.write_text('[project]\nsite_name = "Test"\n' + example, encoding="utf-8")

    options = zensical_config.parse_config(str(config))["mdx_configs"]["pymdownx.superfences"]

    assert zensical_carve.fence in [entry["format"] for entry in options["custom_fences"]]


def test_a_repeated_id_with_extension_options_still_renders():
    # carve-lang before 0.2.4 refuses an id prefix once an extension has options.
    Path("zensical.toml").write_text(
        '[tool.zensical-carve]\nextensions = [{ heading-permalinks = { symbol = "#" } }]\n',
        encoding="utf-8",
    )
    html = _markdown().convert(TWO_NOTES)
    assert '<pre class="carve">' not in html
    assert html.count('role="doc-endnotes"') == 2


def test_an_engine_without_the_prefix_keeps_the_block_and_says_so(monkeypatch, capsys):
    engine = zensical_carve.render

    def refuse(source, *, id_prefix="", **options):
        if id_prefix:
            raise zensical_carve.CarveError("no prefix here")
        return engine(source, **options)

    monkeypatch.setattr(zensical_carve, "render", refuse)
    zensical_carve._note_repeated_ids.cache_clear()
    html = _markdown().convert(TWO_NOTES + "\n```carve\nC[^c]\n\n[^c]: third\n```\n")
    zensical_carve._note_repeated_ids.cache_clear()
    assert '<pre class="carve">' not in html
    assert _ids(html).count("fn1") == 3
    assert capsys.readouterr().err.count("no prefix here") == 1
