# Report: links to .crv pages

Base: `origin/main` at 0d27740. Branch: `cloud/b16-zen`.

## What changed

`prepare` (and `build`) writes a relative link to a `.crv` page of the docs
folder as the generated `.md` page and keeps `?query` and `#fragment`. Zensical
then resolves it and also checks the fragment. A link to a `.crv` file that is no
page is reported as `broken-link` with path, line and column of the source, and
stops `build -- --strict`.

- `src/zensical_carve/links.py` (new): finds and resolves the links.
- `src/zensical_carve/preprocess.py`: calls it for each page, prints the findings.
- `src/zensical_carve/__init__.py`: `parse()`, and a `transform` argument of `render()`.
- `docs/reference.md` (section "Links between pages"), `docs/guide.md`.
- `tests/test_page_links.py` (new): 48 tests.

Changelog line:

- Links to `.crv` pages lead to the built page, and a link to a missing `.crv` page is reported.

## Repro

`docs/index.crv` is `[the guide](guide.crv) [gone](gone.crv)`, `docs/guide.crv` is
`# Guide`. Command: `zensical-carve build` (carve-lang 0.2.4, zensical 0.1.8).

Before:

```text
No issues found                              (exit 0, with --strict also 0)
<a href="guide.crv">the guide</a>
<a href="gone.crv">gone</a>
```

After:

```text
zensical-carve: WARNING: docs/index.crv:1:24: broken-link: 'gone.crv' is no Carve page of the docs folder
No issues found                              (exit 0, with --strict 1)
<a href="guide/">the guide</a>
<a href="gone.crv">gone</a>
```

## Points checked

| Point | Before | Now |
|---|---|---|
| Link in an included file | dead | starts at the included file |
| Reference link | dead | starts at the file with the definition |
| Image that links to a page | dead | leads to the page |
| Table cell, heading, footnote, nested list | dead | leads to the page |
| Encoded name, `%20`, `%23`, umlaut | dead | leads to the page |
| Link to a folder | already worked in Zensical | unchanged |
| Link that leaves the docs folder | dead, no report | stays as written, reported |
| Absolute and external links | unchanged | unchanged |
| Code, raw HTML, symbols | unchanged | unchanged |

A destination with a plain space, `[x](a b.crv)` or `[x](<a b.crv>)`, is no link
in Carve, so a space has to be written as `%20`. The docs say so.

One test builds a site with the real Zensical, with `use_directory_urls` on and
off, follows every link in the page content and finds a file for each.

## Tests and checks

- `pytest -q`: 412 passed, 1 skipped on Python 3.10, 3.11, 3.12 and 3.13 (base on
  3.13: 364 passed, 1 skipped). 28 of the 44 tests first written failed before the
  fix; the others guard what must not change. After the 3.10 to 3.12 runs one
  `.lower()` was removed; only 3.13 ran again after that.
- `python tests/e2e_build.py`: passed.
- Lowest supported engine (carve-lang 0.2.1, zensical 0.0.56): 411 passed, 1
  skipped, 1 failed. `test_style_rules_are_off_by_default` fails on the base too.
- The repository configures no lint or type check. `mypy src`: 9 errors before and
  after, none in the new code. `ruff check src` with its
  defaults: 22 findings before, 24 after. The two new ones are the import style
  the other modules use too.
- All 1322 `.crv` and `.md` files of the spec repository, converted as pages
  before and after: no difference in the pages, failures, findings or messages,
  apart from the recorded source path and digest, which name the output folder.
- Three ways to change a page (HTML, HTML with the parsed tree, changed tree) gave
  the same HTML in 254 renders of spec files whose links were turned into `.crv`
  links. Five files above 150 KB were left out of this comparison.

Time of `convert_tree`, best of 5 (include rows best of 3):

| Input | Before | After |
|---|---|---|
| 128 KB ordinary | 82 ms | 83 ms |
| 128 KB ordinary with one `.crv` link | 81 ms | 82 ms |
| Input of the issue repeated to 128 KB | 34 ms | 40 ms |
| Broken link repeated to 128 KB | 35 ms | 142 ms |
| 128 KB with an include and a `.crv` link | 88 ms | 456 ms |
| 8 KB with an include and a `.crv` link | 7 ms | 25 ms |

The last three need a second parse, for the position or the file of a link. A
page needs a full second render, about 2 s for 128 KB, in three cases, each only
with a `.crv` link on the page: one destination leads to two pages from two files,
`allow-raw-html` is on and the page has raw HTML or an include, or a symbol holds
a link.

## What did not match

- **Included files.** mkdocs-carve resolves an included link from the page that
  includes it, and has a test for that. The task says the path starts at the
  included file, so that is what this does. A fragment shared by both tools can
  need two spellings. The spec does not decide it.
- Only `.crv` links start at the included file. Links to `.md` pages and images in
  it still start at the page, because changing that would break working sites.
- The change is larger than the 150 line limit: about 280 added lines in `src`,
  comments and docstrings included. It was not left open, because it is the only
  point of the task.
- Each broken link counts in the existing strict message, which still says "lint
  warnings": existing tests check that wording.

## Still open

- mkdocs-carve resolves `/guide.crv` when `absolute_links = "relative_to_docs"` is
  set, and Zensical knows that setting. The task says absolute links stay
  unchanged, so this is not done.
- A `.crv` link in a Carve block of a Markdown page, or in plain Markdown, still
  leads nowhere. `prepare` does not touch those pages. The docs say to use `.md`.
- carve-lang 0.2.1 refuses the full second render on deeply nested pages (100
  quotes). Such a page keeps its links and prints a message.
- carve-lang hands a transform a tree without the declarations of its extensions
  and then refuses that tree (C2-A-029). `links.py` adds them. This belongs in the
  engine.

DONE
