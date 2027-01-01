# Report: review findings on links to .crv pages

Base: `origin/cloud/b16-zen~1` (23fdbd4). Branch: `cloud/b19-zen`.

## What changed

All six findings reproduced on the base and are fixed, one commit each, in the
order of the list. Each commit has a test that failed before the fix.

| # | Finding | Now |
|---|---|---|
| 1 | Unused definition with the same destination was reported | A reference takes the definition the engine uses: first of its key in its own file, then outward (C2-B-085, C2-N-054) |
| 2 | A link below a symbolic link to a folder was rewritten | Links are checked against the list of sources that `convert_tree` walks |
| 3 | `validation` in a YAML config was ignored | `mkdocs.yml`, `mkdocs.yaml` and any file given with `-f` are read, with `INHERIT` and `!ENV` |
| 4 | Links in unused footnotes were reported | Only rendered links count: footnotes and snippets that are used, and no link inside the text of another link |
| 5 | An image changed with the reference it shares | The link gets a definition of its own in the tree, the shared one stays |
| 6 | `guide.%63rv` was missed | The first check accepts every spelling the resolver decodes |

Two more cases of the same class, found on the way and fixed:

- A link in a snippet from an included file started at the wrong file or was
  missed (in the commits for 4 and 5).
- A reference link in a tab kept its `.crv` ending when raw HTML was on. The
  generated pages found this after the change for 5 (commit of its own).

Design: one walk over the parsed tree (`_links`) lists the rendered links for the
rewrite, for the report and for the slow path. The page is rendered from that
tree instead of the engine's transform hook, so the code that declared extensions
for the engine is gone. The HTML alone still decides on a page that has no
include, no raw HTML, no symbol with a link and no broken link. Dropping that
shortcut would add a parse (about 95 ms for 128 KB) to each page with such a link.

## Changelog lines

- An unused link definition no longer makes a link to a `.crv` page a broken link.
- A link to a `.crv` file below a symbolic link to a folder stays as written and is reported.
- The `validation`, `strict` and `markdown_extensions` settings of a YAML site config apply.
- Links in unused footnotes and snippets are no longer reported as broken.
- An image that shares a reference with a link to a `.crv` page keeps its destination.
- A link with a percent-encoded `.crv` ending is rewritten and reported.
- A reference link to a `.crv` page in a tab is rewritten when raw HTML is on.

## Repro

`bash repro.sh <src folder>` with carve-lang 0.2.4 and zensical 0.1.8:

```bash
src=$1; R=$(mktemp -d); export PYTHONPATH=$src
P(){ python -m zensical_carve.preprocess "$@" 2>&1 | grep -v "^wrote\|comes from the\|^Build\|No issues\|settings from"; }
new(){ rm -rf $R/p; mkdir -p $R/p/docs/sub; cd $R/p; printf '[project]\nsite_name="T"\n' > zensical.toml; echo '# G' > docs/guide.crv; }
body(){ awk 'n>1 && NF; /^---$/{n++}' docs/index.md; }
echo "1 unused definition"; new; printf '[x][r]\n\n{{ sub/part.crv }}\n\n[r]: guide.crv\n' > docs/index.crv; printf '[unused]: guide.crv\n' > docs/sub/part.crv; P prepare --includes; body
echo "2 symlinked folder"; new; mkdir o; echo x > o/target.crv; ln -s ../o docs/pages; printf '[x](pages/target.crv)\n' > docs/index.crv; P prepare; body
echo "3 YAML setting"; new; rm zensical.toml; printf 'site_name: T\nvalidation:\n  links:\n    not_found: ignore\n' > mkdocs.yml; printf '[x](missing.crv)\n' > docs/index.crv; P build -- --strict; python -m zensical_carve.preprocess build -- --strict >/dev/null 2>&1; echo "exit $?"
echo "4 unused footnote"; new; printf '[a](guide.crv)\n\n{{ part.txt }}\n\n[^a]: [x](gone.crv)\n' > docs/index.crv; echo t > docs/part.txt; P prepare --includes; body
echo "5 shared image"; new; printf '[link][r] ![img][r] `<b>`{=html}\n\n[r]: guide.crv\n' > docs/index.crv; P prepare --allow-raw-html; body
echo "6 encoded extension"; new; printf '[x](guide.%%63rv)\n' > docs/index.crv; P prepare; body
rm -rf $R
```

Base:

```text
1 unused definition
zensical-carve: WARNING: docs/index.crv: sub/part.crv:1:1: broken-link: 'guide.crv' is no Carve page of the docs folder
<p><a href="guide.md">x</a></p>
2 symlinked folder
<p><a href="pages/target.md">x</a></p>
3 YAML setting
zensical-carve: WARNING: docs/index.crv:1:1: broken-link: 'missing.crv' is no Carve page of the docs folder
zensical-carve: aborted with 1 lint warnings in strict mode
exit 1
4 unused footnote
zensical-carve: WARNING: docs/index.crv:5:7: broken-link: 'gone.crv' is no Carve page of the docs folder
<p><a href="guide.md">a</a></p>
<p>t</p>
5 shared image
<p><a href="guide.md">link</a> <img src="guide.md" alt="img"> <b></p>
6 encoded extension
<p><a href="guide.%63rv">x</a></p>
```

Now:

```text
1 unused definition
<p><a href="guide.md">x</a></p>
2 symlinked folder
zensical-carve: WARNING: docs/index.crv:1:1: broken-link: 'pages/target.crv' is no Carve page of the docs folder
<p><a href="pages/target.crv">x</a></p>
3 YAML setting
exit 0
4 unused footnote
<p><a href="guide.md">a</a></p>
<p>t</p>
5 shared image
<p><a href="guide.md">link</a> <img src="guide.crv" alt="img"> <b></p>
6 encoded extension
<p><a href="guide.md">x</a></p>
```

## Tests and checks

- `pytest -q`, engine from `constraints-ci.txt`: 447 passed, 1 skipped on Python
  3.10, 3.11, 3.12 and 3.13 (base on 3.13: 412 passed, 1 skipped). 35 test cases
  are new. No existing test was changed.
- `python tests/e2e_build.py` (Python 3.12): passed.
- Lowest supported engine (carve-lang 0.2.1, zensical 0.0.56, Python 3.12): 446
  passed, 1 skipped, 1 failed. `test_style_rules_are_off_by_default` fails on the
  base too.
- The repository configures no lint or type check. `mypy src`: 8 errors, none in
  `links.py` or `preprocess.py`. `ruff check src` with its
  defaults: 24 findings before and after.
- Generated pages: 10,359 pages with 48,469 links (direct and reference links,
  images, tables, notes, tabs, spoilers, list tables, includes, raw HTML and
  symbols on and off). Each link had the destination that its own text and file
  decide, and the reports were the expected ones: 0 differences. This was a
  scratch script and is not in the repository.
- All 1322 `.crv` and `.md` files of the spec repository, converted before and
  after with two sets of options: no difference in pages, failures, findings or
  messages.
- Rendering from the tree gives the same HTML as rendering the source for 1317 of
  these files. The other five are above 150 KB and were left out.

Time of `convert_tree`, best of 4 (raw HTML row best of 2), 128 KB each:

| Input | Before | After |
|---|---|---|
| Ordinary | 110 ms | 107 ms |
| Ordinary with one `.crv` link | 112 ms | 107 ms |
| Input of the issue repeated | 48 ms | 48 ms |
| Broken link repeated | 252 ms | 238 ms |
| Ordinary with an include and a `.crv` link | 332 ms | 307 ms |
| Ordinary with raw HTML and a `.crv` link | 1282 ms | 1154 ms |
| Only reference links, with an include | 499 ms | 601 ms |

## What did not match

- Finding 3 names only the link setting. The fix reads the whole YAML config, as
  for TOML, so `strict: true` and a `markdown_extensions` list without `attr_list`
  now count there too. Zensical 0.1.8 was checked to apply both. A YAML site with
  `strict: true` and existing lint findings can therefore stop where it built before.
- A YAML config that cannot be parsed now ends `prepare` and `build` with exit code
  2 and a message, as a broken TOML config does.
- The HTML shortcut stays, for speed, so there are still two places that look at
  links. The generated pages cover both.

## Still open

- A `.crv` source that is skipped because a hand-written `.md` stands beside it
  still counts as a page: the link leads to that `.md`, which exists.
- A page with raw HTML and a `.crv` link still needs the slow render, over 1 s for
  128 KB.
- A YAML config whose `INHERIT` forms a circle ends in a Python traceback. Zensical
  follows `INHERIT` the same way; this was read in its code, not run.
- The open points of the first report (absolute links, Carve blocks in Markdown
  pages) are unchanged.

DONE
