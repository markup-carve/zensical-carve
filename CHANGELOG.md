# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## 0.2.4 - 2026-12-31

Whole Carve pages keep their code blocks and headings as written, and handwritten pages are safe from `prepare` and `clean`.

### Fixes

- `prepare` and `clean` no longer replace or delete a handwritten page that only mentions the marker of a generated page. `clean` keeps a generated page that was edited or renamed or has lost its `.crv`, and names it. Pages from 0.2.3 or earlier stay until `prepare` has written them again (#82).
- Front matter written as `{title: T}`, indented, or closed by `...` no longer breaks the build, and a byte order mark no longer hides it. A page that is not UTF-8 no longer stops the run (#82).
- An empty `prerender-command` is a configuration error. It used to send the diagram to the configured Kroki service (#83).
- Vega-Lite and Chart blocks listed in `prerender` are drawn, and a picture keeps the id, classes and label of its block. A malformed `prerender-url` gives a warning instead of a traceback (#83).
- Code blocks on a whole page keep their tabs, blank lines, id, classes and other attributes. A `carve` example shows its source also when the site registers the `carve` fence; its class is now `language-crv` (#84).
- Headings in list items, quotes and admonitions are headings instead of literal Markdown, but no entries in the table of contents. Heading text such as `C#` or a literal asterisk stays as written, and the footnote section keeps its role and label (#85).
- A Carve block that repeats an id of its Markdown page gets a prefix such as `carve-2-` on its ids and links, so footnotes lead to the right note. A link from another page to such a repeated id needs the prefix (#86).
- With carve-lang 0.2.3 or earlier, a block that repeats an id renders without the prefix when an extension has options, and the build says so (#89).
- A block Carve refuses is shown as its source, and the build prints the reason (#86).
- `prepare --lint` reports include directives again when includes are off, and emoji aliases such as `:email:` work (#86).
- PyYAML is a declared dependency (#87).

### Improvements

- With carve-lang 0.2.4, lint reports a Markdown `|---|` line in a table, which stops a `--strict` build. Mark the header cells with `|=` and delete the line (#90).
- `lint-rules` can hide a parser code such as `include-not-found` also on an engine that takes lint rules only. A misspelled rule that is turned off prints a line instead of stopping the run (#89).
- Pages with many code blocks and lint runs on large files take linear time (#84, #86).

## 0.2.3 - 2026-12-19

Zensical pages render through carve-lang 0.2.3, and fences highlight with pygments-carve 0.2.2.

### Improvements

- Carve 0.2.3 turns eight style lint rules off by default, so `heading-marker-mixed`, `plus-attach`, `table-column-arity` and the other style rules no longer report unless enabled (#79).
- New `lint-rules` setting and repeatable `--lint-rule RULE[=on|off]` flag turn a lint rule on or off for `lint`, `prepare` and `build`; an unknown rule name stops the run before any page is read (#80).

## 0.2.2 - 2026-12-14

### Fixes

- Requires carve-lang 0.2.1. carve-lang 0.3.0 was withdrawn from PyPI and republished as 0.2.1 with the same contents, so installs that asked for 0.3.0 could not resolve. (#77)

## 0.2.1 - 2026-12-12

Zensical pages render through the carve-lang 0.3.0 Python binding (republished as 0.2.1), which
embeds Carve 0.2.1 and reads AST 3.0 (#73).

### Fixes

- `<=>` stays text, and the six new long-arrow spellings render as arrows (#73).
- Zensical fences highlight the final twelve arrow spellings with pygments-carve 0.2.1 (#75).
- Warn when custom Zensical extensions omit `attr_list` (#70).


## [0.2.0] - 2026-12-04

### Breaking

- Requires carve-lang 0.2 and pygments-carve 0.2. Pages and fences follow the
  Carve 0.2 syntax and HTML rules. Use `carve upgrade` on 0.1 documents (#50,
  #51).
- Raw HTML is escaped by default; set `allow-raw-html` to emit it verbatim
  (#50).
- Include warnings name their cause instead of `include-unresolved`; update
  filters that use the old code (#50).

### Improvements

- Port to Carve 0.2: pages, fences and lint go through the carve-lang 0.2
  binding. HTML follows 0.2 (see the spec's `UPGRADING.md`) (#50, #51).
- `extensions` takes the 0.2 standard extension names (`carve.details`,
  `carve.fencedRender.graphviz`, `carve.toc`, ...) and maps the 0.1 names to
  them, with `toc` as the `::: toc` placement. Extensions reach the page render,
  included pages and lint, and extension options such as the permalink `symbol`
  apply (#54, #55, #56).
- The published pygments-carve 0.2 lexer highlights `carve` and `crv` fences.
- New `heading-shift` setting (0 to 5) moves every heading down. It replaces the
  `heading-level-shift` extension, which Carve 0.2 removed; listing that name is a
  configuration error; a shift past level 6 warns because Zensical cannot index
  that heading (#64, #66).
- Lint lines for included files drop the "(included at ...)" suffix; without
  includes, lint reports each directive as `include-no-resolver`.
  `caption-looking-paragraph` is on by default.
- Code line options (`.line-numbers`, `data-line-start`, `data-highlight`) reach
  the Pymdown highlighter, captioned blocks included (#61).

**Full Changelog**: https://github.com/markup-carve/zensical-carve/compare/0.1.7...0.2.0

## [0.1.7] - 2026-11-12

Zensical sites move to carve-lang 0.1.13, gain the `caption-hints` option, and lift front matter the way the engine reads it.

### Breaking

- Requires carve-lang 0.1.13 or later, up from 0.1.11 (#48). With it, a `---` break reports `thematic-break-spelling` (write `***`) and a glued `|=>` reports `deprecated-cell-alignment` (write `|={>}`), so `build -- --strict` can start failing.

### Fixes

- A captioned `{.diff}` fence renders as a diff: the class on its enclosing `<figure>` now counts (#46).
- Front matter with a format token (`--- yaml`) or a closer at end of file is lifted, and a `...` line no longer closes it, matching the engine (#47).

### Improvements

- New `caption-hints` config key and `--caption-hints` flag add the engine's `caption-looking-paragraph` lint hint (#48).
- A first-line `---` that is never closed makes the whole page front matter; the build now warns that the page renders empty (#48).

**Full Changelog**: https://github.com/markup-carve/zensical-carve/compare/0.1.6...0.1.7

## [0.1.6] - 2026-10-26

Zensical sites now style the new Carve task states as task lists.

### Fixes

- Progress, blocked, and open alias tasks retain the theme's checkbox layout (#42).
- Region includes and `include-non-text` are available in every install: the minimum carve-lang is now 0.1.11 (#41).

**Full Changelog**: https://github.com/markup-carve/zensical-carve/compare/0.1.5...0.1.6

## [0.1.5] - 2026-10-24

CSV and TSV fences now receive distinct field and separator highlighting in Zensical sites.

### Improvements

- CSV and TSV fence separators receive their own highlight color, and TSV tabs survive Markdown processing (#36).

**Full Changelog**: https://github.com/markup-carve/zensical-carve/compare/0.1.4...0.1.5

## [0.1.4] - 2026-10-23

### Improvements

- With includes on, lint follows them and checks every included Carve file. A
  finding there names the page, the included file and the include site. The
  `lint` command takes `--includes` and `--include-root`, and reports an
  include it cannot expand as a finding. markup-carve/zensical-carve#33
- The declared engine floor rises from `carve-lang` 0.1.1 to 0.1.10, the first
  release whose linter follows includes. CI measures 0.1.10.
  markup-carve/zensical-carve#33

## [0.1.3] - 2026-10-23

### Improvements

- New `zensical-carve lint` command reports lint findings on every `.crv` page
  and exits 1 when there are any. With `lint = true` or `--lint`, `prepare` and
  `build` print the findings as warnings, and `build -- --strict` stops before
  Zensical runs. markup-carve/zensical-carve#31
- `extensions` entries can carry options, written as
  `{ name = { option = value } }`. They reach whole pages and ` ```carve `
  fences alike. markup-carve/zensical-carve#31
- The engine CI measures moves from `carve-lang` 0.1.7 to 0.1.9.
  markup-carve/zensical-carve#31

## [0.1.2] - 2026-10-08

### Fixes

- Diagrams are drawn at build time again. The block matcher wanted the diagram
  `<pre>` to carry a class attribute and nothing else, so the `role` and
  `aria-label` the engine has written since carve-lang 0.1.2 matched nothing,
  every diagram fell back to the reader's browser, and the build still reported
  success. The tag is now read as a tag, so an attribute added later is just
  another attribute. markup-carve/zensical-carve#21

### Improvements

- The engine CI measures moves from `carve-lang` 0.1.4 to 0.1.7, so a run
  measures what PyPI serves rather than an engine three releases behind it. Four
  renderings change with it, each visible on a built page: a cross-reference
  whose target differs only in case stays literal text rather than resolving; a
  named container whose metadata slot is not separated by a space opens the
  container rather than rendering its opener as prose; explicit table body
  counts are consumed into one `<tbody>` per count instead of leaking into the
  page as a `body-rows` attribute on `<table>`; and a fence that is a
  description body's own block gives an empty payload no content. The prerender
  path is unaffected - a mermaid block comes out byte-identical across the four
  releases. markup-carve/zensical-carve#25
- `tests/test_rendering_rulings.py` holds the engine to those four by direction
  rather than by a golden, and keeps the mermaid block's class-bearing `<pre>`
  under measurement rather than memory. Nothing in the suite could see an
  ordinary document construct change, so the daily unconstrained run stayed
  green through three engine releases. markup-carve/zensical-carve#25
- A block that names a prerender language on a tag other than `<pre>` is
  reported instead of passed over, which is the next shape change of this kind
  and the one nothing could see. markup-carve/zensical-carve#21

## [0.1.1] - 2026-09-21

### Added

- Expand `{{ path }}` includes on whole pages, contained to a root, through new
  `includes` and `include-root` settings (and `--includes` / `--include-root`).
  Off by default, and needs `carve-lang` 0.1.4 or newer, above the declared
  floor. A ` ```carve ` fence has no file of its own, so it keeps the directive
  literal and says so once per build. markup-carve/zensical-carve#13

### Fixed

- A `{.diff}` code block keeps its diff overlay. The theme adapter handed every
  block back as a Markdown fence, which cannot carry the per-line markers, so
  the block rendered as plain highlighted code. Such a block is presented as
  HTML instead, which forfeits the theme's highlighting for it.
  markup-carve/zensical-carve#12

## [0.1.0] - 2026-08-27

### Changed

- The Carve engine dependency remains bounded at `carve-lang>=0.1.1,<0.2.0`;
  release gates are pinned to current 0.1.2 while 0.1.1 remains a valid
  supported floor. On the
  engine's own 0.x scheme `0.1` is the major, so the previous open range admitted
  breaking releases by the engine's own rules.
  markup-carve/zensical-carve#5

### Added

- The engine floor is a checked claim rather than a number:
  `tests/test_engine_floor.py` asserts the resolved engine sanitizes a
  list-valued URL attribute, which is the defect `>=0.1.1` exists for.
  markup-carve/zensical-carve#5

- Diagrams can be drawn at build time instead of in the reader's browser:
  `prerender = ["graphviz", "d2"]` replaces the client-side block with its SVG.
  Rendering goes through a Kroki instance (`prerender-url`) or a local command
  (`prerender-command`), results are cached under `.zensical-carve/diagrams`, and a diagram that
  will not render keeps its block so the page works as before.
- Settings are read from a `[tool.zensical-carve]` table in `zensical.toml`, or
  in `pyproject.toml` when `zensical.toml` has none: `extensions`, `emoji`,
  `symbols`, `docs-dir` and `raw-html`. Flags still win over the file. The
  ` ```carve ` fence reads the same table, so a Carve block and a whole Carve
  page render with the same extensions - the fence had no way to enable one
  before.
- `emoji = "twemoji"` (or `--emoji twemoji`) renders `:smile:` as the same
  `<img class="twemoji">` element a Markdown page on the same site gets, from
  Zensical's own emoji index. `unicode` emits the character instead, `none`
  stays the default. `symbols` adds or overrides individual names.
- `zensical-carve build` passes `--clean` when the Carve settings changed since
  the last build. A rendered page is cached by Zensical's own inputs, and a
  Carve setting is not one of them, so a fenced block kept its old rendering
  after the table changed.
- A generated page records the `.crv` it came from in `zensical_carve_source`,
  because Zensical attributes a warning to the file it read - the generated
  `.md` - and points at a line of HTML the author never wrote.

### Changed

- `convert_tree` returns an `Outcome` (`written`, `skipped`, `failed`) instead
  of a list of paths, so a caller can tell the three apart. The package has not
  been released, so nothing depends on the old shape.

### Fixed

- One page the engine refuses no longer stops the walk, and the message names
  the file. A tree of any size previously reported one message with no path in
  it. A page that is not valid UTF-8 is reported the same way instead of
  raising a decode error with a byte offset and no file name.
- A code block an extension has put markup into stays HTML instead of being
  handed back as a Markdown fence. Code callouts emit `<b class="callout">`
  inside the block, and fencing printed those tags as text.
- Every line of an HTML chunk is left-aligned, not just chunks with a common
  indent. A `<dl>` two sections deep sat at four spaces, which Python-Markdown
  reads as a code block - the glossary rendered as its own open tag in a code
  box. Whitespace inside `<pre>` and `<textarea>` is preserved.

### Added

- Documented which Carve extensions to enable, as three starting-point sets
  (Material parity, diagrams, reference documents), plus the three that collide
  with something Zensical already does. Nothing is enabled for you: which
  extensions a project wants is a project decision, and off-by-default is the
  spec's own rule for Tier-2 and Tier-3.

### Fixed

- Whole `.crv` pages now take part in the theme: the table of contents is
  populated, headings carry permalinks, code blocks get the theme's
  highlighting, copy button and filename bar, and task lists no longer render a
  bullet beside the checkbox. Headings and code blocks are emitted as Markdown
  for Zensical to handle; everything else stays as Carve's HTML. `--raw-html`
  restores the previous behavior.

### Added

- `zensical_carve.fence`, a `pymdownx.superfences` custom fence, so a
  ` ```carve ` block renders inside any Markdown page.
- `zensical-carve prepare` / `build` / `clean`, which render whole `.crv` pages
  to Markdown pages Zensical can build, lifting Carve front matter so `title`
  and the rest reach the page.
- Carve extensions via a repeatable `--extension` flag.
