"""The `lint-rules` setting and `--lint-rule` flag reach the engine's `rules` option."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from zensical_carve import config
from zensical_carve.preprocess import main

MIXED = "= A\n\n# B\n"


def _docs(tmp_path: Path, page: str, table: str = "") -> Path:
    docs = tmp_path / "docs"
    docs.mkdir()
    (docs / "page.crv").write_text(page, encoding="utf-8")
    (tmp_path / "zensical.toml").write_text(
        f'site_name = "t"\n[tool.zensical-carve]\n{table}', encoding="utf-8"
    )
    return docs


@pytest.mark.parametrize("value", ["true", '"on"'])
def test_the_setting_turns_a_style_rule_on(tmp_path, monkeypatch, capsys, value):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED, f"lint-rules = {{ heading-marker-mixed = {value} }}\n")
    assert main(["lint"]) == 1
    assert "heading-marker-mixed" in capsys.readouterr().err


def test_the_setting_turns_a_default_rule_off(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, "{#a}\n", 'lint-rules = { unattached-block-attribute = "off" }\n')
    assert main(["lint"]) == 0


def test_the_flag_turns_a_rule_on_and_beats_the_file(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED, "lint-rules = { heading-marker-mixed = true }\n")
    assert main(["lint", "--lint-rule", "heading-marker-mixed=off"]) == 0
    capsys.readouterr()
    (tmp_path / "zensical.toml").write_text('site_name = "t"\n', encoding="utf-8")
    assert main(["lint", "--lint-rule", "heading-marker-mixed"]) == 1
    assert "heading-marker-mixed" in capsys.readouterr().err


def test_prepare_lint_reports_an_enabled_rule(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED, "lint = true\nlint-rules = { heading-marker-mixed = true }\n")
    assert main(["prepare"]) == 0
    assert "WARNING: docs/page.crv:1:1: heading-marker-mixed" in capsys.readouterr().err


def test_an_unknown_rule_stops_before_any_page(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    docs = _docs(tmp_path, MIXED, "lint-rules = { no-such-rule = true }\n")
    assert main(["prepare"]) == 2
    # carve-lang 0.2.4 says "invalid", older versions say "unknown".
    assert re.search(r"option rules: (invalid|unknown) rule no-such-rule", capsys.readouterr().err)
    assert not (docs / "page.md").exists()


@pytest.mark.parametrize(
    "table",
    ['lint-rules = ["heading-marker-mixed"]\n', "lint-rules = { heading-marker-mixed = 1 }\n"],
)
def test_a_malformed_setting_is_refused(tmp_path, monkeypatch, table):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED, table)
    with pytest.raises(config.ConfigError, match="lint-rules"):
        config.load()


@pytest.mark.parametrize(
    "flags",
    [["heading-marker-mixed="], ["heading-marker-mixed=oops", "heading-marker-mixed=off"]],
)
def test_a_malformed_flag_is_refused(tmp_path, monkeypatch, capsys, flags):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED)
    argv = ["lint"]
    for flag in flags:
        argv += ["--lint-rule", flag]
    assert main(argv) == 2
    assert "--lint-rule" in capsys.readouterr().err


def test_an_include_rule_turned_off_is_not_a_finding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, "{{ missing.txt }}\n")
    assert main(["lint", "--includes"]) == 1
    assert main(["lint", "--includes", "--lint-rule", "include-not-found=off"]) == 0


@pytest.mark.parametrize("command", ["lint", "prepare"])
def test_a_name_the_engine_cannot_turn_off_is_named(tmp_path, monkeypatch, capsys, command):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, "# T\n", 'lint-rules = { no-such-rule = "off", plus-attach = "off" }\n')
    assert main([command]) == 0
    err = capsys.readouterr().err
    assert "no-such-rule is no lint rule of the engine" in err
    assert "plus-attach" not in err


def test_a_hidden_code_leaves_the_other_rules_in_place(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    _docs(tmp_path, MIXED + "\n{{ missing.txt }}\n")
    flags = ["--lint-rule", "include-not-found=off", "--lint-rule", "heading-marker-mixed"]
    assert main(["lint", "--includes", *flags]) == 1
    err = capsys.readouterr().err
    assert "heading-marker-mixed" in err
    assert ": include-not-found:" not in err
