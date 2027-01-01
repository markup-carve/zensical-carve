# zensical-carve reference

Write [Carve][carve] in a [Zensical][zensical] site - a whole page, or a block
inside a Markdown page.

Zensical is the successor to MkDocs and Material for MkDocs, from the same team.

```bash
pip install zensical-carve
```

## A Carve block inside a Markdown page

Zensical renders pages with Python-Markdown and reads `markdown_extensions` from
`zensical.toml`, so a Carve block is a `pymdownx.superfences` custom fence:

```toml
[project.markdown_extensions]
pymdownx.superfences.custom_fences = [
  { name = "mermaid", class = "mermaid", format = "pymdownx.superfences.fence_code_format" },
  { name = "carve", class = "carve", format = "zensical_carve.fence" },
]
```

The `[project.markdown_extensions]` table replaces Zensical's default Markdown
extensions, so list every extension the site uses in it. The `zensical.toml`
that `zensical new` writes already has the full table; add the `carve` line to
its `custom_fences`.

Then anywhere in a `.md` page:

````markdown
Ordinary Markdown here.

```carve
## Rendered by Carve

A *bold* and /italic/ line, {=highlighted=} text, and a `code` span.
```
````

Note the **dot** in `zensical_carve.fence`. Zensical resolves these symbols with
`rsplit(".", 1)`, so the `module:function` spelling that other tools accept
fails during config parsing with `ValueError: not enough values to unpack`.

Each block is a document of its own. When one uses an id that an earlier block
on the page already has, such as `fn1` for its first footnote, its ids and the
links to them get a prefix such as `carve-2-`. A block Carve refuses, because an
extension name is wrong for example, is shown as its source, and the build
prints `zensical-carve: a carve fence is shown as source: ...` with the reason.

## A whole `.crv` page

Zensical discovers pages by extension, and a `.crv` file is not a page - it is
copied into the output as a static file. So a whole Carve page is rendered
before the build:

```bash
zensical-carve prepare      # docs/**/*.crv  ->  docs/**/*.md
zensical build
```

or in one step:

```bash
zensical-carve build
```

`prepare` writes a Markdown page beside each `.crv`. Most of the body is the
rendered HTML - Python-Markdown passes a block-level raw HTML through untouched
- but **headings and code blocks are handed back to Zensical as Markdown**, and
that part is not cosmetic. A page whose body is HTML all the way down builds
fine and then behaves wrong:

If you set a custom `markdown_extensions` list in `zensical.toml`, include
`attr_list`. Prepared headings use its `{#id}` syntax. Without it, the id is
shown as text in the heading. `zensical-carve prepare` warns when a custom list
omits `attr_list`.

| | body is all HTML | headings and code handed back |
| --- | --- | --- |
| table of contents | empty | complete |
| heading permalinks | none | on every heading |
| code syntax colors, copy button | none | the theme's own |
| code block title | invisible `title=` attribute | the theme's filename bar |
| task lists | bullet *and* checkbox | the theme's checkbox |

Everything else stays as Carve's HTML, deliberately. Carve can render a whole
page to Markdown, but lossily - an admonition comes out as a bold paragraph
with the container gone - so converting the whole page would trade this set of
flaws for a worse one. Admonitions, definition lists, tables with captions and
every inline mark keep their fidelity.

A heading inside a list item, a quote, an admonition or another container also
stays HTML, because Python-Markdown reads no Markdown there. It is a heading on
the page, but not an entry in the table of contents.

A `{.diff}` code block is the one exception among code blocks. Its per-line
`+`/`-`/space markers cannot survive a Markdown fence, so it stays HTML: each
line becomes a `<span class="line diff add|remove">` with a
`<span class="diff-marker">`, on a `<pre class="... has-diff">`, matching the
`markup-carve/carve-grammars` class contract. That forfeits the theme's syntax
colors for the block, and - like Carve's `tabs` - the classes are Carve's own,
so add a rule for them (Material has no diff styling of its own):

``` css
.md-typeset pre.has-diff .line { display: block; }
.md-typeset pre.has-diff .line.diff.add { background: rgb(46 160 67 / 15%); }
.md-typeset pre.has-diff .line.diff.remove { background: rgb(248 81 73 / 15%); }
.md-typeset pre.has-diff .diff-marker { display: inline-block; width: 1ch; font-weight: 700; }
.md-typeset pre.has-diff .line.diff.add .diff-marker { color: #1a7f37; }
.md-typeset pre.has-diff .line.diff.remove .diff-marker { color: #cf222e; }
```

A code block a Markdown fence cannot carry is highlighted while the page is
prepared instead: one with a tab, a blank line at its start or end or a line of
spaces, which Python-Markdown would change, and one with an attribute or title
the fence line does not take. It has the same colors, but its lines and line
numbers carry no anchors. A diagram language such as `mermaid`, and any language
without a highlighter, always stays a fence, so a custom fence can draw it; there
Python-Markdown still turns tabs into spaces.

A ` ```carve ` example in a `.crv` page is highlighted under the alias `crv`, so
a site that registers the `carve` fence shows its source.

Pass `--raw-html` if you want the unadapted HTML anyway.

Carve front matter is lifted rather than rendered:

```
---
title: A whole Carve page
---

# Whole page mode
```

becomes a page whose `title` Zensical reads, exactly as if you had written the
front matter in Markdown. Front matter written as `{title: T}`,
indented, or closed by `...` is rewritten as plain `key: value` lines. The opener
may name its format (`--- yaml`), and the closer is a bare `---`. Zensical reads
YAML only, so front matter in another format (`--- toml`) is left out of the page
with a warning. A first line of
`---` with no closer makes the whole page front matter, so the page renders
empty and the build warns; write a thematic break as `***`.

### Configuration

Every setting can live in a `[tool.zensical-carve]` table instead of on the
command line, so a site renders the same way on every build and in CI:

``` toml
[tool.zensical-carve]
extensions = ["details", "tabs", "fenced-render", "math-block", "semantic-span"]
emoji = "twemoji"
docs-dir = "docs"
```

> `extensions` takes the Carve 0.2 standard extension names (`carve.details`,
> `carve.mathBlock`, ...), each with its standard renderer. A 0.1 name such as
> `details` or `math-block` is read as its 0.2 counterpart; see
> [Which Carve features work](#which-carve-features-work).
> An entry `{ name = { option = value } }` passes that extension's options to
> the engine as written, including navigation extension options.

`zensical.toml` is read first - Zensical ignores a table it does not know, so
the Carve settings sit next to the rest of the site's configuration - and
`pyproject.toml` is read when `zensical.toml` has no table. A flag beats the
file, so `--extension` on the command line replaces the configured list for
that one run. `--config FILE` points at a file directly.

| key | what it takes |
| --- | --- |
| `extensions` | list of Carve extension names; an entry `{ name = { option = value } }` also sets that extension's options |
| `lint` | `true` to report lint findings on every page while preparing, default `false` |
| `lint-rules` | table turning lint rules on or off, each `true`/`false` or `"on"`/`"off"`; the style rules are off unless listed here |
| `caption-hints` | kept for 0.1 configurations; `caption-looking-paragraph` is on by default in Carve 0.2 |
| `emoji` | `none` (default), `unicode`, or `twemoji` |
| `symbols` | inline table, or a path to a JSON object, mapping a name to what `:name:` renders as |
| `docs-dir` | the directory to walk, default `docs` |
| `raw-html` | `true` to skip the theme adaptation |
| `allow-raw-html` | `true` to emit `=html` blocks and spans verbatim; Carve 0.2 escapes them by default |
| `heading-shift` | move every heading down by this many levels, `0` (default) to `5`; replaces the 0.1 `heading-level-shift` extension |
| `prerender` | list of diagram languages to draw at build time |
| `prerender-url` | a Kroki instance, default `https://kroki.io` |
| `prerender-command` | per-language command line, for a local binary |
| `prerender-timeout` | seconds one diagram may take, default 60 |
| `includes` | `true` to expand `{{ path }}` includes on whole pages, default `false` |
| `include-root` | an absolute containment root, default the docs directory |

Options go to the engine as written, and an unknown option fails the page that
uses it with a message naming the options the extension accepts:

``` toml
[tool.zensical-carve]
extensions = [
  "details",
  { wikilinks = { css_class = "wiki", new_window = true } },
  { heading-permalinks = { symbol = "#" } },
]
```

`--extension` on the command line replaces the list, options included.

**Changing a setting cleans Zensical's cache.** A rendered page is cached by
Zensical's own inputs, and a Carve setting is not one of them - switching
`emoji` and rebuilding served the old page again, measured on 0.0.56. So
`zensical-carve build` records what it rendered with and passes `--clean` when
that changes. Running `zensical build` yourself does not: clean it by hand
after changing the table, or use `zensical-carve build`.

**The fence reads this table too.** A ` ```carve ` block inside a Markdown page
had no way to enable an extension before - superfences hands a fence its own
options, and a Carve fence line carries none. Now a block and a whole page
render alike.

### Commands

| command | what it does |
| --- | --- |
| `zensical-carve prepare` | render every `.crv` under `docs/` to a sibling `.md` |
| `zensical-carve build` | `prepare`, then run `zensical build`; extra arguments pass through |
| `zensical-carve clean` | delete the generated pages that `prepare` can write again |
| `zensical-carve lint` | report lint findings on every `.crv` page; exit 1 when there are any |

Options: `--docs-dir` (default `docs`), `--config FILE`, `--extension NAME`
(repeatable, enables a Carve extension), `--emoji none|unicode|twemoji`,
`--symbols FILE.json`, `--prerender LANGUAGE` (repeatable), `--prerender-url
URL`, `--includes`, `--include-root DIR`, `--lint`, `--lint-rule
RULE[=on|off]` (repeatable), `--caption-hints`, `--force`, `--raw-html`,
`--allow-raw-html`. Each has a key in the configuration table above, except
`--config` and `--force`. `lint` takes `--docs-dir`,
`--config`, `--extension`, `--includes`, `--include-root`, `--lint-rule` and
`--caption-hints`.

With `lint` on, `prepare` and `build` print each finding as
`zensical-carve: WARNING: docs/page.crv:3:1: unattached-block-attribute: ...`
and carry on. Zensical's strict mode cannot see those lines, because they are
printed before it starts, so `zensical-carve build -- --strict` (or `-s`)
checks them itself and exits 1 before running `zensical build`. A ` ```carve `
block inside a Markdown page is not linted.

Every finding counts, hints included. Silence one line with a comment above it:

```text
%% carve-lint-disable-next-line unattached-block-attribute
{#a}
```

### Lint rules

Since Carve 0.2.3 eight style rules are off unless a site turns them on:
`block-opener-overindented`, `fence-closer-indented`,
`figure-group-single-panel`, `heading-marker-mixed`,
`list-item-block-overindented`, `plus-attach`, `slash-emphasis-across-lines`
and `table-column-arity`. `lint-rules` turns any rule on or off for every
page; the other rules stay at their defaults:

```toml
[tool.zensical-carve]
lint = true
lint-rules = { heading-marker-mixed = true, unattached-block-attribute = "off" }
```

Two more rules help when a page moves from Carve 0.1 and are off as well:
`thematic-break-spelling` finds a `---` that was a thematic break there and is
text in 0.2 (write `***`), and `deprecated-cell-alignment` finds a glued cell
alignment such as `|=>` (write `|={>}`).

`--lint-rule heading-marker-mixed` turns one on for a single run, and
`--lint-rule heading-marker-mixed=off` turns it off; a flag beats the file for
the rule it names. Turning on a rule the engine does not know stops the run with
exit 2 before any page is read:

```
zensical-carve: lint-rules: Carve refused the document: option rules: unknown rule heading-markers
```

Turning one off leaves out the findings with that code. That also hides a parser
message such as `include-not-found`. When the installed engine does not take the
name as a lint rule, the run prints a line with it, so a misspelled name is
visible.

`caption-looking-paragraph` flags a paragraph beside an image or table that
reads like a caption and should be a `^` caption line. It is on by default in
Carve 0.2, so `caption-hints` no longer changes anything.

With includes on, the linter follows them and checks every included Carve file
too. A finding inside one names the page and the included file. The Carve 0.2
diagnostic carries no include chain, so the 0.1 "(included at ...)" suffix is
gone:

```
zensical-carve: WARNING: docs/page.crv: parts/frag.crv:3:1: unattached-block-attribute: ...
```

During `prepare` and `build` an include that cannot be expanded is reported
once, by the include warning, and not again by the linter. `zensical-carve
lint` renders nothing, so there it reports such an include (`include-not-found`,
`include-non-text`) as a finding and exits 1. Without includes, each directive is
reported as `include-no-resolver`.

A generated page carries `zensical_carve: generated` in its front matter, the
`.crv` it came from in `zensical_carve_source` and a checksum of itself in
`zensical_carve_digest`. `clean` deletes a page only while it still matches that
checksum and its `.crv` is beside it. A generated page you edited or renamed, and
one whose `.crv` is gone, stays and is named. So is a page from release 0.2.3 or
earlier, which has no checksum; run `prepare` first to have those cleaned.

`prepare` writes a generated page again, edits included. A page without these
keys, or an edited one under another name than its recorded source, counts as
written by hand: `prepare` reports and skips it, unless you pass `--force`.

### Includes

A Carve page can pull another file in with `{{ path }}`. It stays literal until
a site asks:

``` toml
[tool.zensical-carve]
includes = true
```

Paths resolve relative to the file that wrote them, and nothing resolves outside
the containment root. The root is the docs directory unless `include-root` names
another one, and an include that would leave it is not expanded.

`include-root` must be an **absolute** path. A relative one is refused rather
than resolved, because resolving it lands on whatever directory the build ran
from, which is not a root anyone chose.

A target that cannot be read is reported against the page that asked for it, and
the directive is left as written. The code names the cause: `include-not-found`,
`include-outside-root`, `include-cycle` and the other codes of Carve 0.2
(C2-N-061). A directive inside a sentence is text in 0.2 and is never expanded
(C2-N-002).

With `includes = true`, a whole Carve page can select a named region:

```text
{{ src/example.py @region:demo @code:python }}
{{ parts/intro.crv @region:summary }}
```

Use whole-line `#region demo` and `#endregion` markers in the Python file,
and `%% #region summary` and `%% #endregion` in the Carve file. The markers
and text outside the region do not render. A missing or malformed region
prints `include-region-invalid`; invalid UTF-8 in an included file prints
`include-non-text` in the build log. The `include-root` setting above also
applies to region includes. Zensical Carve renders HTML and does not write
Carve source, so `align_tables` does not apply.

A CSV or TSV include under a `{table}` line renders as a table, and can select
records and columns:

```text
{table}
{{ data/plans.csv @code:csv @rows:3-4 @cols:"Plan,Seats" }}
```

Record 1 is the header row, which the table keeps. `@cols` picks columns by
header name, in the order given.

**A fence does not expand, and says so.** A ` ```carve ` block has no file of its
own for a relative path to resolve against. The block keeps its directive
literal, and the build prints one line saying it did, so the two paths cannot
diverge without a reader hearing about it.

**Fragments under `docs/` become pages.** `prepare` walks every `.crv` it finds,
so a fragment meant only to be included gets a `.md` of its own. Keep fragments
outside the docs directory and point `include-root` at the tree above both.

### Links between pages

Link to another Carve page by its source file: `[the guide](guide.crv)`.
`prepare` writes the link as `guide.md`, the page it generates, and Zensical
turns that into the URL of the built page. A `#fragment` and a `?query` stay. A
link to the `.md` name works as well. Write a space or a `#` in a file name as
`%20` or `%23`.

- The path starts at the file the link is written in. In an included file that
  is the included file, for a reference link the file with its definition, and
  for a link in a snippet the file that defines the snippet.
  This holds for links to `.crv` pages only: any other relative link, and every
  image, in an included file still starts at the page that includes it.
- A link to a `.crv` file that is no page of the docs directory, such as one
  below a symbolic link to a folder or is skipped for a hand-written `.md`, stays as written and is reported as `broken-link` with the file, line and column of the source.
  `zensical-carve build -- --strict` stops on it. Zensical's `validation`
  setting for links (`invalid_links`, or `not_found = "ignore"`) turns the
  report off, in `zensical.toml` and in a YAML config. Unused footnotes and
  snippets are not checked.
- External links, links that start with `/`, links to a folder, code, and URLs
  in raw HTML and in `symbols` stay as written.
- A Carve block in a Markdown page is not changed. Link to the `.md` name there.

### Two things to know

**Add generated pages to `nav`.** They are ordinary pages, so an explicit `nav`
in `zensical.toml` needs an entry for each one, pointing at the `.md`.

**A build warning names the generated page, not your source.** Zensical
validates links against the file it read, so a broken link to a `.md` page written in
`page.crv` is reported at `page.md:7:15` - a line of HTML you never wrote.
Every generated page carries `zensical_carve_source` in its front matter, which
is the one hop back. This is Zensical's [backlog#109][backlog-109], and it goes
away when errors are attributed to input files.

**The `.crv` file is copied into the built site too.** Zensical treats any
non-page file in `docs/` as a static asset and has no `exclude` setting as of
0.0.56. It is harmless, and shipping the source next to the page is arguably a
feature; if you would rather not, keep your `.crv` files outside `docs/` and
point `--docs-dir` at a staging copy.

## Which Carve features work

Core Carve works out of the box: rendering goes through [`carve-lang`][carve-lang],
the PyO3 binding over the Rust engine, so a page here renders exactly as `carve`
on the command line renders it.

Carve's Tier-2 and Tier-3 extensions are **off unless you enable them**, which is
the spec's own default and not a choice this plugin makes. Which ones you want is
a project question, so nothing is turned on for you:

```bash
zensical-carve prepare --extension fenced-render --extension details
```

The names below are the 0.1 spellings; each is read as its Carve 0.2 standard
extension, and the 0.2 name works as well:

| 0.1 name | 0.2 extension |
| --- | --- |
| `details` | `carve.details` |
| `spoiler` | `carve.spoiler`, `carve.spoilerBlock` |
| `tabs` | `carve.tabs` |
| `code-group` | `carve.codeGroup` |
| `code-callouts` | `carve.codeCallouts` |
| `list-table` | `carve.listTable` |
| `math-block` | `carve.mathBlock` |
| `fenced-render` | `carve.fencedRender.mermaid` |
| `fenced-render-<word>` | `carve.fencedRender.<word>` (`graphviz` also claims `dot`, `plantuml` also `puml`, as in 0.1) |
| `semantic-span` | `carve.semanticSpan` |
| `smart-quotes` | `carve.smartQuotes` |
| `color-swatch` | `carve.colorSwatch` |
| `wikilinks` | `carve.wiki` |
| `citations` | `carve.references` |
| `glossary` | `carve.glossary` |
| `index` | `carve.index` |
| `img-fence` | `carve.imgFence.img`, `carve.imgFence.image` |
| `tab-normalize` | `carve.tabNormalize` |
| `heading-permalinks` | `carve.headingPermalinks` |
| `heading-numbers` | `carve.headingNumbers` |
| `heading-reference` | `carve.headingReference` |
| `table-of-contents` | `carve.toc` (a table at the top of the page) |
| `toc` | `carve.tocPlacement` (a table where a `::: toc` block stands) |
| `external-links` | `carve.externalLinks` |
| `autolink` | `carve.autolink` |
| `link-policy` | `carve.linkPolicy` |

In an included file an extension claims its construct only when
the including page uses that extension too
([carve-rs#4481](https://github.com/markup-carve/carve-rs/issues/4481)).
`carve.extensions()` lists every name the installed engine has. The sets below
are starting points.

### The Material-parity set

What a project migrating from Material for MkDocs will expect to keep working,
because Material has the equivalent on by default:

```bash
--extension fenced-render --extension details --extension tabs \
--extension math-block --extension semantic-span
```

| you had | enable | note |
| --- | --- | --- |
| `pymdownx.superfences` mermaid | `fenced-render` | see the collision table |
| `pymdownx.details` | `details` | renders `<details><summary>` |
| `pymdownx.tabbed` | `tabs` | see the collision table |
| `pymdownx.arithmatex` | `math-block` | |
| `pymdownx.keys` | *nothing yet* | markup-carve/carve#1441 |

Everything else Material gives you is already core Carve and needs no flag:
admonitions, task lists, footnotes, definition lists, abbreviations, attributes,
highlight, strikethrough, superscript and subscript, and includes.

### The diagrams set

Carve draws eight diagram languages, each a `FencedRender` preset. `d2` is
included - the language Zensical tracks as a change request in
zensical/backlog#29:

```bash
--extension fenced-render --extension fenced-render-d2 \
--extension fenced-render-graphviz --extension fenced-render-plantuml \
--extension fenced-render-vega-lite --extension fenced-render-wavedrom \
--extension fenced-render-chart --extension fenced-render-abc
```

`fenced-render` alone covers ` ```mermaid `. The others each claim their own
fence word.

### Diagrams at build time

Carve's diagram fences emit the block a client-side library picks up, so the
reader downloads Mermaid, sees the source for a moment, and watches the page
shift when the picture replaces it. Listing a language draws it during the
build instead:

``` toml
[tool.zensical-carve]
extensions = ["fenced-render", "fenced-render-graphviz", "fenced-render-d2"]
prerender = ["graphviz", "d2"]
```

`<pre class="graphviz">` becomes `<div class="carve-diagram carve-diagram-graphviz">`
with the SVG inside it, and the id, the other classes and the accessible label
of the block stay on it. Nothing else on the page changes, and a language you do
not list is left for the browser exactly as before.

Two backends. By default the source is POSTed to [Kroki][kroki], which speaks
`mermaid`, `d2`, `graphviz`, `plantuml`, `wavedrom` and `vega-lite`. **That
sends the diagram off the machine**, so point `prerender-url` at your own
instance for anything not public. Or render locally, and nothing leaves at all:

``` toml
[tool.zensical-carve.prerender-command]
mermaid = "mmdc -i {input} -o {output}"
graphviz = "dot -Tsvg {input}"
```

`{input}` is the diagram source in a temporary file, `{output}` is where the
picture should go; a command without `{output}` is read from its standard
output. A command beats Kroki for that language, and an empty one is an error.

Rendered pictures are cached under `.zensical-carve/diagrams`, keyed by the
source and the backend, so a second build draws nothing again. Add that
directory to `.gitignore`, and delete it to force a redraw. It sits outside
Zensical's own `.cache` on purpose: diagrams are drawn while the pages are
prepared, and `zensical build --clean` empties `.cache` after that, which threw
away every picture that had just been drawn.

**A diagram that will not render leaves its block alone**, warns, and names the
page - the client-side library then picks it up the way it did before. Two
things worth knowing before you turn this on: the public Kroki instance renders
graphviz in under a second but runs a headless browser for mermaid, which timed
out at 30 seconds during this work (hence the 60 second default and
`prerender-timeout`); and a graphviz SVG carries `fill="white"`, so it wants a
CSS rule of yours in dark mode.

`chart` and `abc` have no Kroki service. Give them a command or leave them
client-side - listing one without a command is an error rather than a silent
skip.

### The reference-document set

For handbooks and specifications rather than product docs:

```bash
--extension citations --extension glossary --extension index \
--extension heading-numbers --extension list-table --extension wikilinks \
--extension heading-reference --extension code-callouts
```

### Collisions with Zensical, measured

Three extensions do something Zensical already does:

| extension | what happens | verdict |
| --- | --- | --- |
| `heading-permalinks` | on a whole page Carve's `¶` anchor gives way to the one of Zensical's `toc.permalink`; a Carve block has only Carve's | needed only for Carve blocks and `raw-html` |
| `toc` / `table-of-contents` | renders a `<nav>` into the page body; the theme's sidebar table of contents is separate and already populated | enable only if you want a second, in-body one |
| `tabs` | emits `<div class="tabs">` with radio inputs and Carve's own class names, which Material's tab CSS does not style | works, needs your own CSS |

And one that lines up better than expected: ` ```mermaid ` under `fenced-render`
emits `<pre class="mermaid">`, which is what Zensical's own mermaid fence emits
too (one element shallower - Zensical wraps the payload in `<code>`). So a site
that already has mermaid running picks up Carve's mermaid blocks with no extra
configuration.

### Emoji is not an extension

`:smile:` parsing is core and on by default, but the map from a name to a glyph
is a render option rather than an extension, so a document that reaches the
engine without one renders `:smile:` as its own source text. Set `emoji`:

``` toml
[tool.zensical-carve]
emoji = "twemoji"
```

Every name and alias Zensical knows works, `:email:` as well as `:e-mail:`.
`twemoji` emits the same `<img class="twemoji">` element Zensical emits for a
Markdown page, from Zensical's own emoji index and pointing at the same CDN, so
the two page types look identical and the theme's sizing applies. `unicode`
emits the character itself - no network, no images, and it inherits the page's
font, which on Linux is often no color emoji font at all.

Names that resolve to an icon rather than an emoji (`:material-home:` and its
ten thousand siblings) are not in the map: they are SVG files on disk, and
reading them all to build one map costs more than the feature is worth. Add the
ones you use through `symbols`, which takes anything - the engine substitutes a
symbol raw, markup included:

``` toml
[tool.zensical-carve.symbols]
crab = "🦀"
shipped = "<span class=\"badge\">shipped</span>"
```

## Why there is no Zensical module

Zensical's module system is the eventual home for this, and its API is not
public yet - the project [says so][zensical-plugins]: *"we are currently holding
back on releasing a public API"*. Both seams used here are the supported public
ones today, and the package is shaped so the module can replace the plumbing
without changing how you write a page.

## Related

- [carve][carve] - the language
- [carve-lang][carve-lang] - the Python binding this package renders with
- [mkdocs-carve](https://github.com/markup-carve/mkdocs-carve) - the same idea for MkDocs

[carve]: https://markup-carve.github.io/carve/
[carve-lang]: https://pypi.org/project/carve-lang/
[zensical]: https://zensical.org/
[kroki]: https://kroki.io/
[zensical-plugins]: https://zensical.org/compatibility/plugins/
[backlog-109]: https://github.com/zensical/backlog/issues/109

## Development

Contributor setup, testing, and maintenance notes are in the [development guide](development.md).
