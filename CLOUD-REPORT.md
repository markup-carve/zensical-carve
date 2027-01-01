# Report: second review of links to .crv pages

Base: `origin/cloud/b19-zen~1` (4d7df73). Branch: `cloud/b21-zen`.

## What changed

All four findings reproduced on the base and are fixed, each with tests that failed
before the fix.

| # | Finding | Now |
|---|---|---|
| 1 | A link to a page skipped for a hand-written `.md` was rewritten | `convert_tree` decides first which sources are skipped and leaves them out of the link targets. With `force` nothing is skipped |
| 2 | A link in a snippet used only inside another link was reported | The text around the use decides, through snippets in snippets too. A note in a link stands outside it |
| 3 | A link in an unresolved reference was not reported | Only a link with a destination hides the links in its text (C2-H-081, C2-H-085, C2-A-111) |
| 4 | A circle in `INHERIT` ended in a `RecursionError` | `prepare` and `build` stop with exit code 2 and `site config: INHERIT leads back to mkdocs.yml` |

Findings 2 and 3 are one cause and one commit. `_links` used to pass a flag for
"inside a link node" down the tree. It now takes the destination from the resolved
node or its definition and decides from that, after the walk, which links are
anchors. The rendered HTML has the last word: a destination that is not in an
anchor of the page is not reported, and one that is there is never left out.
That was needed for extensions, whose tree does not say what they show.

The generated documents also found this case on the base; it is fixed in the same
commit: a link in an index term inside a link kept `.crv` in the printed index.
One line of `docs/reference.md` now names skipped pages.

## Changelog lines

- A link to a `.crv` page that is skipped for a hand-written `.md` stays as written and is reported.
- A link in a snippet is no longer reported as broken when the snippet stands in the text of another link.
- A broken link in the text of an unresolved reference is reported.
- A link in an index term is rewritten and reported only where the page shows it.
- A YAML site config that inherits from itself ends with a message instead of a traceback.

## Repro

`bash repro.sh <src folder>` with carve-lang 0.2.4 and zensical 0.1.8:

```bash
src=$1; R=$(mktemp -d); export PYTHONPATH=$src
P(){ python -m zensical_carve.preprocess "$@" 2>&1 | grep -v "^wrote\|comes from the\|^Build\|No issues\|settings from" | tail -2; }
new(){ rm -rf $R/p; mkdir -p $R/p/docs; cd $R/p; printf '[project]\nsite_name="T"\n' > zensical.toml; echo '# G' > docs/guide.crv; }
body(){ awk 'n>1 && NF; /^---$/{n++}' docs/index.md; }
strict(){ python -m zensical_carve.preprocess build $1 -- --strict >/dev/null 2>&1; echo "strict build: exit $?"; }
echo "1 skipped page"; new; echo '# By hand' > docs/guide.md; printf '[x](guide.crv)\n' > docs/index.crv; P prepare; body; strict
echo "2 snippet in a link"; new; printf '{$s}: [x](gone.crv)\n\n[a {{ $s }}](guide.crv)\n' > docs/index.crv; P prepare --includes; body; strict --includes
echo "3 unresolved reference"; new; printf '[y [inner](gone.crv)][missing]\n' > docs/index.crv; P prepare; body; strict
echo "4 INHERIT circle"; new; rm zensical.toml; printf 'site_name: T\nINHERIT: mkdocs.yml\n' > mkdocs.yml; echo x > docs/index.crv; P prepare; python -m zensical_carve.preprocess prepare >/dev/null 2>&1; echo "exit $?"
rm -rf $R
```

Base:

```text
1 skipped page
zensical-carve: docs/guide.md exists and was not generated here - skipping. Rename it, or pass --force.
<p><a href="guide.md">x</a></p>
strict build: exit 0
2 snippet in a link
zensical-carve: WARNING: docs/index.crv:1:7: broken-link: 'gone.crv' is no Carve page of the docs folder
<p><a href="guide.md">a x</a></p>
strict build: exit 1
3 unresolved reference
<p>[y <a href="gone.crv">inner</a>][missing]</p>
strict build: exit 0
4 INHERIT circle
    ~~~~~~~~~~~^^^^^^^^
RecursionError: maximum recursion depth exceeded
exit 1
```

Now:

```text
1 skipped page
zensical-carve: docs/guide.md exists and was not generated here - skipping. Rename it, or pass --force.
zensical-carve: WARNING: docs/index.crv:1:1: broken-link: 'guide.crv' is no Carve page of the docs folder
<p><a href="guide.crv">x</a></p>
strict build: exit 1
2 snippet in a link
<p><a href="guide.md">a x</a></p>
strict build: exit 0
3 unresolved reference
zensical-carve: WARNING: docs/index.crv:1:4: broken-link: 'gone.crv' is no Carve page of the docs folder
<p>[y <a href="gone.crv">inner</a>][missing]</p>
strict build: exit 1
4 INHERIT circle
zensical-carve: site config: INHERIT leads back to mkdocs.yml
exit 2
```

## Tests and checks

- `pytest -q` with the engine from `constraints-ci.txt`: 494 passed, 1 skipped on
  Python 3.10, 3.11, 3.12 and 3.13 (base: 447 passed, 1 skipped). 47 test cases are
  new. No existing test was changed.
- `python tests/e2e_build.py` (Python 3.12): passed.
- Lowest supported engine (carve-lang 0.2.1, zensical 0.0.56, Python 3.12): 493
  passed, 1 skipped, 1 failed. `test_style_rules_are_off_by_default` is the failure
  that the report of the base branch already names.
- The repository configures no lint or type check. `ruff check src`: 24 findings
  before and after. `mypy src`: the same errors before and after.
- All 1322 `.crv` and `.md` files of the spec repository (1699cd0), converted before
  and after, once plain and once with all extensions, includes, lint and a symbol:
  no difference in pages, failures, findings or messages.

### Generated documents

20,000 documents out of links, references, images, snippets, footnotes, tabs,
spoilers, list tables, index terms, raw HTML, symbols and includes over four files;
75,875 anchors to `.crv` files, 40,123 of them broken. The expected result came from
the engine: each link got a marker attribute of its own in the tree, and the anchors
that carry one in the rendered HTML were compared with the links that the tool finds,
with every `href` of the page and with the reported destinations. The script is not
in the repository.

- 19,873 documents matched in everything, 127 did not. In 23 of these an `href`
  differed from the expected one, in 9 the set of reported destinations. So the
  goal of an exact match is not fully met.
- On a sample of 2,600 documents the base fails for 908 and this branch for 12.
- I reduced 12 failures, from these and from earlier runs, to a small input. Five are
  the engine resolving a reference in a snippet in the wrong file, one more is such a
  reference in an index term that is printed in another file, three are extensions
  that hide content, two are snippet cycles. All of these are under "Still open". The
  last one is a page where rendering the tree differs from rendering the source, so
  the expected result itself was off; I did not find its cause. The rest of the 127
  was not looked at one by one.
- Without index, wiki and citation terms and without the extensions that transform
  the whole document, 5,200 documents gave 2 failures, both snippet cycles.

Time of `convert_tree`, best of 5 (raw HTML row best of 2), two runs each, 128 KB:

| Input | Before | After |
|---|---|---|
| Ordinary | 44 / 44 ms | 43 / 45 ms |
| Ordinary with one `.crv` link | 42 / 43 ms | 43 / 43 ms |
| Ordinary with one broken link | 78 / 79 ms | 79 / 79 ms |
| Ordinary with an include and a `.crv` link | 93 / 96 ms | 95 / 92 ms |
| Ordinary with raw HTML and a `.crv` link | 315 / 314 ms | 309 / 309 ms |
| Finding 1 repeated | 85 / 86 ms | 306 / 312 ms |
| Finding 2 repeated | 341 / 344 ms | 347 / 336 ms |
| Finding 3 repeated | 187 / 194 ms | 231 / 220 ms |
| Only references, with an include | 604 / 605 ms | 628 / 614 ms |

Finding 1 repeated has 8738 broken links now and had none before. A page with a
broken link is parsed once to find its place (113 ms here); the rest is the walk over
the tree and the 8738 reports. So this one input grows by more than the parse alone.

## What did not match

- The task asks for one commit per point. Findings 2 and 3 share one, as they are one
  cause in one function.
- "A marker per link" in the rendered HTML was measured and not used in the tool. It
  needs a render from the tree, which took about 230 ms for 128 KB of ordinary text
  against 27 ms for a parse. It served as the check instead.
- A hidden link and an anchor with the same destination in two files that lead to two
  pages now take the slow render, to be right also when an extension shows the
  hidden one.

## Still open

- Engine: with `external-links` and `table-of-contents` on and a heading in the page,
  a reference in a snippet takes the definition of the file that uses the snippet,
  not of the file that defines it (against C2-N-092). Such a link can stay `.crv` or
  go unreported. Input: `a.crv` with `{$b}: [w][c]` and `[c]: https://e.com/own`; page
  with `x {{ $b }}`, `{{ a.crv }}`, `[c]: top.crv` and `# H`. The output links `top.crv`.
- A reference in a snippet in an index term, where `::: index` stands in another file
  that defines the same key, takes the definition of that other file. Seen in one
  generated document; the link stayed `.crv`.
- An index, wiki or citation term may hide a link whose destination is also an anchor
  elsewhere in the page. If that destination is broken, the hidden place is reported
  as well. The tree does not say what an extension shows.
- A snippet that uses itself from a note, inside the text of a link: the engine stops
  the cycle and shows no link there. If its destination is also an anchor elsewhere
  and broken, the place in the snippet is reported as well.
- The message for a skipped page is the general one, "is no Carve page of the docs
  folder". The line about the skip stands beside it.
- A page with raw HTML and a `.crv` link still needs the slow render.

DONE
