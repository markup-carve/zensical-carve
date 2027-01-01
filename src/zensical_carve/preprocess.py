"""Render whole ``.crv`` pages into ``.md`` pages Zensical can build.

Zensical discovers pages by extension. A ``.crv`` file in the docs directory is
not parsed - it is copied into the output as a static file, which was measured
against Zensical 0.0.56 rather than assumed. So a whole Carve page has to exist
as ``.md`` by the time the build runs.

What this writes is a Markdown file whose body is the rendered HTML. That is
not a workaround for Markdown's benefit - Python-Markdown passes a block-level
raw HTML through untouched, nested indentation and tables included - it is how
the page reaches Zensical's own pipeline (front matter, navigation, search
indexing, the table of contents) without Carve having to reimplement any of it.

Front matter is lifted rather than rendered. Carve strips its own front matter
from the HTML, so the block is parsed out here and re-emitted at the top of the
generated file, where Zensical reads ``title`` and the rest.

Every generated page also records the file it came from. Zensical validates
links and reports them against the file it read, which is the GENERATED page -
measured on 0.0.56, where a broken link written in ``page.crv`` is reported at
``page.md:7:15``, pointing at a line of HTML the author never wrote. The key
is what turns that back into an answerable question, and the warning printed
after a build says so.
"""

from __future__ import annotations

import argparse
import functools
import hashlib
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Sequence

import yaml

from . import CarveError, config, hidden_rules, lint, parse, render
from . import prerender as prerender_module, symbols as symbol_module
from .config import ConfigError, Settings
from .links import PageLinks, built, sources
from .theme import adapt

__all__ = [
    "GENERATED_MARKER",
    "SOURCE_KEY",
    "Outcome",
    "convert",
    "convert_tree",
    "clean_tree",
    "lint_tree",
    "main",
]

GENERATED_MARKER = "zensical_carve: generated"
"""Written into every generated file, and required before one is deleted.

It is a real YAML KEY rather than a comment on purpose. Zensical only strips a
front matter block when it parses to a dict (`zensical/markdown/render.py`), so
a block holding nothing but a comment parses to None, is left in the body, and
renders as a thematic break followed by a heading.
"""

SOURCE_KEY = "zensical_carve_source"
"""Records the ``.crv`` a generated page came from.

Zensical attributes every warning to the file it read, and for a Carve page
that file is the generated one. A reader who lands on ``page.md:7:15`` needs
one hop back to the source, and this key is it.
"""

DIGEST_KEY = "zensical_carve_digest"
"""The SHA-256 of the page without this line.

``clean`` deletes a page only while it still matches and its source is there, so
nothing written into a generated page by hand is lost.
"""


@dataclass
class Outcome:
    """What one pass over the tree did.

    A failing page does not stop the others: a site is usually built from many
    pages, and reporting all of the broken ones costs one pass while reporting
    the first one costs as many passes as there are mistakes.
    """

    written: list[Path] = field(default_factory=list)
    skipped: list[Path] = field(default_factory=list)
    failed: list[tuple[Path, str]] = field(default_factory=list)
    findings: list[str] = field(default_factory=list)
    """Lint findings and broken links, one ``path:line:column: rule: message`` line each."""
    unprinted: int = 0
    """Include findings left unprinted because the render already warned."""

    def __bool__(self) -> bool:  # pragma: no cover - convenience only
        return bool(self.written)


# The engine's frontmatter shape (spec PART 2 `frontmatter`): an optional
# format token after at most one space, and a bare `---` closer at column 0.
_FRONT_MATTER = re.compile(
    r"\A---(?: ?(?P<format>[A-Za-z0-9]+))?[ \t]*\r?\n"
    r"(?P<body>.*?)^---[ \t]*(?:\r?\n|\Z)",
    re.DOTALL | re.MULTILINE,
)
_FRONT_MATTER_OPENER = re.compile(r"\A---(?: ?[A-Za-z0-9]+)?[ \t]*(?:\r?\n|\Z)")


def _split_front_matter(source: str) -> tuple[str, str, str]:
    """Return ``(front_matter_body, format, rest)``.

    ``format`` is the opener's token, ``""`` for a bare ``---``; body and
    format are empty when the source has no front matter.
    """
    match = _FRONT_MATTER.match(source)
    if not match:
        return "", "", source
    body = match.group("body")
    # Only the closer's own line break: a `|+` scalar keeps blank lines.
    body = body[:-2] if body.endswith("\r\n") else body.removesuffix("\n")
    return body, match.group("format") or "", source[match.end() :]


def _zensical_front_matter(source: str, source_path: Path | None) -> str:
    """The front matter Zensical can read: YAML, which a bare ``---`` means."""
    where = f"{source_path}: " if source_path is not None else ""
    if not _FRONT_MATTER.match(source):
        if _FRONT_MATTER_OPENER.match(source):
            # markup-carve/carve#5016: an opener without a closer runs to the end.
            print(
                f"zensical-carve: {where}the first line opens front matter and no"
                " `---` closes it, so the whole page is front matter; close it,"
                " or write a thematic break as `***`",
                file=sys.stderr,
            )
        return ""
    body, format_token, _ = _split_front_matter(source)
    if format_token.lower() in ("", "yaml"):
        return _block_mapping(body)
    print(
        f"zensical-carve: {where}front matter in format '{format_token}' is not"
        " passed to Zensical, which reads YAML only",
        file=sys.stderr,
    )
    return ""


def _block_mapping(front_matter: str) -> str:
    """The front matter in a shape that takes another key on a line of its own.

    An ordinary block mapping is returned as written. ``{title: T}``, an
    indented mapping and one closed by ``...`` are valid YAML too, but a key
    appended to them is not, and Zensical refuses to build such a page. Those
    are written out again as a block mapping. The rewrite works on the node
    tree, so scalars and tags stay as the author spelled them.
    """
    try:
        if isinstance(yaml.compose(f"{front_matter}\n{GENERATED_MARKER}"), yaml.MappingNode):
            return front_matter
    except yaml.YAMLError:
        pass
    try:
        node = yaml.compose(f"{front_matter}\n")
    except yaml.YAMLError:
        return front_matter
    if not isinstance(node, yaml.MappingNode):
        return front_matter
    if not node.value:
        return ""
    node.flow_style = False
    text = yaml.serialize(node, allow_unicode=True, width=sys.maxsize)
    if text.endswith("\n...\n"):
        text = text.removesuffix("...\n")
    return text.removesuffix("\n")


def convert(
    source: str,
    *,
    extensions: Sequence[str] | None = None,
    extension_options: Mapping[str, Mapping[str, object]] | None = None,
    theme: bool = True,
    symbols: Mapping[str, str] | None = None,
    source_path: Path | None = None,
    include_root: str | None = None,
    prerender: "prerender_module.Options | None" = None,
    allow_raw_html: bool = False,
    heading_shift: int = 0,
    links: PageLinks | None = None,
) -> str:
    """Render one Carve document into the text of a Markdown page.

    With ``theme`` (the default), headings and code blocks are handed back to
    Zensical as Markdown so the table of contents, the permalinks and the
    highlighting pipeline work - see :mod:`zensical_carve.theme`. Pass
    ``theme=False`` for the raw HTML, which is higher fidelity and less
    integrated. ``links`` points the links to other Carve pages at the generated
    ones and collects those that lead to none.
    """
    front_matter = _zensical_front_matter(source.removeprefix("\ufeff"), source_path)
    render_with = functools.partial(
        render,
        source,
        extensions=extensions,
        extension_options=extension_options,
        symbols=symbols,
        include_root=include_root,
        source_path=_identity(source_path, include_root),
        allow_raw_html=allow_raw_html,
        heading_shift=heading_shift,
    )
    html = render_with(warn=_include_warner(source_path))
    if links is not None and links.present(html):
        # Anchors in the HTML that no link of the page made.
        foreign = (allow_raw_html and ("=html" in source or "{{" in source)) or any(
            "href" in value for value in (symbols or {}).values()
        )
        changed = None
        try:
            if not foreign and (include_root is None or "{{" not in source):
                changed = links.rewrite_html(html)
            if not foreign and changed is None:
                tree = parse(
                    source,
                    extensions=extensions,
                    extension_options=extension_options,
                    include_root=include_root,
                    source_path=_identity(source_path, include_root),
                )
                changed = links.rewrite_parsed(html, tree)
            if changed is None:
                changed = render_with(transform=functools.partial(links.rewrite, markup=html))
            html = changed
        except CarveError as error:
            # An older carve-lang takes no transform on a deeply nested page.
            print(
                f"zensical-carve: {source_path}: links to .crv pages stay as written: {error}",
                file=sys.stderr,
            )
    if prerender is not None:
        html = prerender_module.apply(
            html,
            languages=prerender.languages,
            url=prerender.url,
            commands=prerender.commands,
            cache=prerender.cache,
            timeout=prerender.timeout,
            warn=_warner(source_path),
        )
    if theme:
        html = adapt(html)

    head = ["---"]
    if front_matter:
        head.append(front_matter)
    head.append(GENERATED_MARKER)
    if source_path is not None:
        # A quoted scalar, because a file name may hold a colon or a `#` and
        # an unquoted one would then parse as a mapping or lose its tail. YAML
        # is a superset of JSON, so a JSON string is a valid YAML scalar.
        head.append(f"{SOURCE_KEY}: {json.dumps(source_path.as_posix())}")
    body = "---\n\n" + html.rstrip("\n") + "\n"
    page = "\n".join([*head, body])
    if source_path is None:
        return page
    return "\n".join([*head, f'{DIGEST_KEY}: "{_digest(page)}"', body])


def _digest(page: str) -> str:
    return hashlib.sha256(page.encode("utf-8")).hexdigest()


def _identity(source_path: Path | None, include_root: str | None) -> str | None:
    """The page's identity relative to the root, or ``None`` with no root.

    Relative rather than absolute because the engine echoes back whatever it is
    given for a document outside the root, and an absolute path there reaches a
    build log. Inside the root the two are the same.
    """
    if source_path is None or include_root is None:
        return None
    return os.path.relpath(source_path, include_root)


def _include_warner(source_path: Path | None):
    """An include that did not expand says which page asked for it."""

    def warn(message: str) -> None:
        where = f"{source_path}: " if source_path is not None else ""
        print(f"zensical-carve: {where}{message}", file=sys.stderr)

    return warn


def _warner(source_path: Path | None):
    """A diagram that will not render says which page it is on."""

    def warn(message: str) -> None:
        where = f"{source_path}: " if source_path is not None else ""
        print(f"zensical-carve: {where}could not prerender {message}", file=sys.stderr)

    return warn


@dataclass(frozen=True)
class _Record:
    """What the front matter of a page says about where the page came from."""

    #: The recorded source, or ``None`` in a page that names none.
    source: str | None
    #: Whether the page is still, character for character, what was written.
    intact: bool


def _record(path: Path) -> _Record | None:
    """The record :func:`convert` left in ``path``, or ``None`` without one.

    The front matter has to end in the marker and the keys after it, so a page
    that only mentions the marker has no record.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    lines = text.split("\n")
    if lines[0].rstrip() != "---":
        return None
    end = next((i for i, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), 0)
    if not end:
        return None
    digest = lines[end - 1] if lines[end - 1].startswith(f"{DIGEST_KEY}: ") else ""
    last = end - 1 if digest else end
    if lines[1:last][-1:] == [GENERATED_MARKER]:
        return None if digest else _Record(None, False)
    prefix = f"{SOURCE_KEY}: "
    if lines[1:last][-2:-1] != [GENERATED_MARKER] or not lines[last - 1].startswith(prefix):
        return None
    try:
        source = json.loads(lines[last - 1].removeprefix(prefix))
    except ValueError:
        return None
    if not isinstance(source, str):
        return None
    written = "\n".join(lines[:last] + lines[end:])
    return _Record(source, digest == f'{DIGEST_KEY}: "{_digest(written)}"')


def _is_generated(path: Path) -> bool:
    """Whether ``path``, which stands beside a ``.crv``, may be written again.

    A page that was edited or comes from an earlier release has to carry the
    name of its recorded source, so an edited copy under a new name is safe.
    """
    record = _record(path)
    return record is not None and (record.intact or record.source is None or _is_named(record, path))


def _is_kept(path: Path) -> bool:
    """Whether ``path`` is a page this tool did not write."""
    return path.exists() and not _is_generated(path)


def _is_named(record: _Record, path: Path) -> bool:
    """Whether the recorded source has the name of ``path``.

    Only the name: the folder is written the way the run spelled it.
    """
    name = Path(record.source or "").name
    return name[-4:].lower() == ".crv" and Path(name).with_suffix(".md").name == path.name


def convert_tree(
    docs_dir: Path,
    *,
    extensions: Sequence[str] | None = None,
    extension_options: Mapping[str, Mapping[str, object]] | None = None,
    force: bool = False,
    theme: bool = True,
    symbols: Mapping[str, str] | None = None,
    include_root: str | None = None,
    prerender: "prerender_module.Options | None" = None,
    lint_pages: bool = False,
    caption_hints: bool = False,
    lint_rules: Mapping[str, str] | None = None,
    allow_raw_html: bool = False,
    heading_shift: int = 0,
    report_links: bool = True,
) -> Outcome:
    """Render every ``.crv`` under ``docs_dir`` to a sibling ``.md``.

    An existing ``.md`` that this tool did not write is left alone and reported,
    rather than overwritten: a hand-written page and a generated one can share a
    stem by accident, and silently replacing the author's file is the worse
    failure. ``force`` overrides that.

    A page the engine refuses is recorded against ITS OWN path and the walk
    continues. Before this, one bad page produced one message with no file name
    in it, on a tree of any size.

    A link to a ``.crv`` file that is no page under ``docs_dir``, or one that is
    left out for such an ``.md``, is a finding, unless ``report_links`` is off.
    """
    outcome = Outcome()
    found = sources(docs_dir)
    kept = set() if force else {source for source in found if _is_kept(source.with_suffix(".md"))}
    pages = built(source for source in found if source not in kept)
    for source_path in found:
        target = source_path.with_suffix(".md")
        # Asked again, as a page may be written by hand while the others render.
        if source_path in kept or (not force and _is_kept(target)):
            print(
                f"zensical-carve: {target} exists and was not generated here - skipping."
                " Rename it, or pass --force.",
                file=sys.stderr,
            )
            outcome.skipped.append(target)
            continue
        try:
            source = source_path.read_text(encoding="utf-8")
            if lint_pages:
                # With includes on, the render below already warns about one
                # it could not expand, so the linter's line for it is not
                # printed. It still counts for strict mode.
                shown, skipped = _findings(
                    source_path,
                    source,
                    extensions,
                    include_root,
                    include_rules=include_root is None,
                    caption_hints=caption_hints,
                    lint_rules=lint_rules,
                )
                outcome.findings.extend(shown)
                outcome.unprinted += skipped
            links = PageLinks(source_path, docs_dir, include_root, pages)
            text = convert(
                source,
                extensions=extensions,
                extension_options=extension_options,
                theme=theme,
                symbols=symbols,
                allow_raw_html=allow_raw_html,
                heading_shift=heading_shift,
                source_path=source_path,
                include_root=include_root,
                prerender=prerender,
                links=links,
            )
            if report_links:
                outcome.findings.extend(links.broken)
        except CarveError as error:
            outcome.failed.append((source_path, str(error)))
            continue
        except UnicodeDecodeError as error:
            # A page in another encoding reaches here rather than as an OSError,
            # and the default message names a codec and a byte offset without
            # ever naming the file.
            outcome.failed.append(
                (source_path, f"not valid UTF-8 ({error.reason} at byte {error.start})")
            )
            continue
        except OSError as error:
            outcome.failed.append((source_path, str(error)))
            continue
        try:
            target.write_text(text, encoding="utf-8")
        except OSError as error:
            # A read-only directory or a full disk stops this page, not the walk.
            outcome.failed.append((source_path, f"could not write {target}: {error}"))
            continue
        outcome.written.append(target)
    return outcome


def _findings(
    path: Path,
    source: str,
    extensions: Sequence[str] | None,
    include_root: str | None = None,
    *,
    include_rules: bool = True,
    caption_hints: bool = False,
    lint_rules: Mapping[str, str] | None = None,
) -> tuple[list[str], int]:
    """One line per finding, and how many include findings were left out.

    A finding in an included file names that file.
    """
    identity = _identity(path, include_root)
    lines = []
    skipped = 0
    for item in lint(
        source,
        extensions=extensions,
        include_root=include_root,
        source_path=identity,
        caption_hints=caption_hints,
        rules=lint_rules,
    ):
        if not include_rules and item["rule"].startswith("include-"):
            skipped += 1
            continue
        finding = f"{item['line']}:{item['column']}: {item['rule']}: {item['message']}"
        origin = item.get("file")
        if origin and origin != identity:
            lines.append(f"{path}: {origin}:{finding}")
        else:
            lines.append(f"{path}:{finding}")
    return lines, skipped


def lint_tree(
    docs_dir: Path,
    *,
    extensions: Sequence[str] | None = None,
    include_root: str | None = None,
    caption_hints: bool = False,
    lint_rules: Mapping[str, str] | None = None,
) -> Outcome:
    """Lint every ``.crv`` under ``docs_dir`` without writing anything.

    With ``include_root`` the linter follows includes, and an include that
    cannot be expanded is a finding of its own.
    """
    outcome = Outcome()
    for source_path in sources(docs_dir):
        try:
            source = source_path.read_text(encoding="utf-8")
            outcome.findings.extend(
                _findings(
                    source_path,
                    source,
                    extensions,
                    include_root,
                    caption_hints=caption_hints,
                    lint_rules=lint_rules,
                )[0]
            )
        except (CarveError, OSError) as error:
            outcome.failed.append((source_path, str(error)))
        except UnicodeDecodeError as error:
            outcome.failed.append(
                (source_path, f"not valid UTF-8 ({error.reason} at byte {error.start})")
            )
    return outcome


def clean_tree(docs_dir: Path) -> list[Path]:
    """Delete the generated pages, and only those.

    A page goes only while ``prepare`` would write it again as it is: it has not
    changed, and its source stands beside it. Every other page with a record
    stays and is named.
    """
    prepared = {source.with_suffix(".md") for source in sources(docs_dir) if source.is_file()}
    removed: list[Path] = []
    for target in sorted(docs_dir.rglob("*.md")):
        record = _record(target)
        if record is None:
            continue
        if record.intact and target in prepared and _is_named(record, target):
            target.unlink()
            removed.append(target)
        else:
            print(
                f"zensical-carve: {target} was changed, has lost its source or comes from an"
                " earlier release - keeping it. Delete it by hand if you do not need it.",
                file=sys.stderr,
            )
    return removed


def _add_common(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--docs-dir",
        default=None,
        type=Path,
        help="the documentation directory to walk (default: docs)",
    )
    parser.add_argument(
        "--config",
        default=None,
        type=Path,
        metavar="FILE",
        help="read [tool.zensical-carve] from FILE instead of searching for it",
    )


def _add_render_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--extension",
        action="append",
        dest="extensions",
        metavar="NAME",
        help="enable a Carve extension; repeat for several",
    )
    parser.add_argument(
        "--emoji",
        choices=config.EMOJI_MODES,
        default=None,
        help="how a `:name:` symbol renders (default: none)",
    )
    parser.add_argument(
        "--symbols",
        default=None,
        type=Path,
        metavar="FILE",
        help="a JSON object mapping a symbol name to what it renders as",
    )
    parser.add_argument(
        "--prerender",
        action="append",
        dest="prerender",
        metavar="LANGUAGE",
        help="render this diagram language at build time; repeat for several",
    )
    parser.add_argument(
        "--prerender-url",
        default=None,
        metavar="URL",
        help=f"the Kroki instance to render with (default: {prerender_module.KROKI_URL})",
    )
    parser.add_argument(
        "--includes",
        action="store_true",
        help="expand `{{ path }}` includes, contained to the include root",
    )
    parser.add_argument(
        "--include-root",
        default=None,
        metavar="DIR",
        help="an absolute containment root for includes (default: the docs directory)",
    )
    parser.add_argument(
        "--lint",
        action="store_true",
        help="report lint findings on every .crv page as warnings",
    )
    _add_caption_hints(parser)
    parser.add_argument(
        "--force",
        action="store_true",
        help="overwrite a .md this tool did not generate",
    )
    parser.add_argument(
        "--raw-html",
        action="store_true",
        help="emit Carve's HTML verbatim, without handing headings and code"
        " blocks back to the theme",
    )
    parser.add_argument(
        "--allow-raw-html",
        action="store_true",
        help="emit =html blocks and spans verbatim; Carve 0.2 escapes them by default",
    )


def _add_caption_hints(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--caption-hints",
        action="store_true",
        help="also report a paragraph beside an image or table that reads like a caption",
    )
    parser.add_argument(
        "--lint-rule",
        action="append",
        dest="lint_rules",
        metavar="RULE[=on|off]",
        help="turn a lint rule on (or off with =off); repeat for several",
    )


def _resolve(args: argparse.Namespace) -> Settings:
    """File first, then the flags that were actually passed."""
    settings = config.load(args.config)
    extra: dict[str, object] = {}
    if getattr(args, "extensions", None):
        # The flag replaces the configured list, options included.
        extra["extension_options"] = {}
    if getattr(args, "lint_rules", None):
        flags: dict[str, str] = {}
        for item in args.lint_rules:
            rule, equals, value = item.partition("=")
            flags.update(config.lint_rules({rule: value if equals else "on"}, "--lint-rule"))
        extra["lint_rules"] = {**settings.lint_rules, **flags}
    if getattr(args, "symbols", None) is not None:
        extra["symbols"] = {
            **settings.symbols,
            **config.read_symbols(args.symbols),
        }
    return config.merge(
        settings,
        docs_dir=args.docs_dir,
        extensions=tuple(args.extensions) if args.extensions else None,
        lint=getattr(args, "lint", False),
        caption_hints=getattr(args, "caption_hints", False),
        emoji=getattr(args, "emoji", None),
        includes=getattr(args, "includes", False),
        include_root=getattr(args, "include_root", None),
        force=getattr(args, "force", False),
        raw_html=getattr(args, "raw_html", False),
        allow_raw_html=getattr(args, "allow_raw_html", False),
        prerender=tuple(args.prerender) if getattr(args, "prerender", None) else None,
        prerender_url=getattr(args, "prerender_url", None),
        **extra,
    )


class _SiteLoader(yaml.SafeLoader):
    """Reads what a YAML site config may hold, without importing anything it names."""


def _environment(loader: yaml.SafeLoader, node: yaml.Node) -> object:
    """``!ENV NAME`` or ``!ENV [NAME, ..., default]``, typed as if written in the file."""
    names = node.value if isinstance(node, yaml.SequenceNode) else [node]
    default = names.pop() if len(names) > 1 else None
    for name in names:
        value = os.environ.get(str(name.value))
        if value is not None:
            tag = loader.resolve(yaml.ScalarNode, value, (True, False))
            return loader.construct_object(yaml.ScalarNode(tag, value))
    return None if default is None else loader.construct_object(default)


_SiteLoader.add_constructor("!ENV", _environment)
# Any other tag, such as `!!python/name:`, which none of the settings read here has.
_SiteLoader.add_constructor(None, lambda loader, node: None)


def _yaml_site(path: Path, heirs: tuple[str, ...] = ()) -> dict[str, object]:
    """A YAML site config over the one it names in ``INHERIT``.

    ``heirs`` are the real paths of the configs that led here.
    """
    real = os.path.realpath(path)
    if real in heirs:
        raise ConfigError(f"INHERIT leads back to {path}")
    with path.open("rb") as handle:
        site = yaml.load(handle, Loader=_SiteLoader)
    if not isinstance(site, dict):
        return {}
    parent = site.pop("INHERIT", None)
    if parent is None:
        return site
    return _merged(_yaml_site(path.parent / str(parent), (*heirs, real)), site)


def _merged(parent: dict[str, object], child: dict[str, object]) -> dict[str, object]:
    """Mappings are merged; any other value of ``child`` replaces the one of ``parent``."""
    merged = dict(parent)
    for key, value in child.items():
        below = merged.get(key)
        if isinstance(below, dict) and isinstance(value, dict):
            value = _merged(below, value)
        merged[key] = value
    return merged


def _site_project(args: argparse.Namespace) -> dict[str, object]:
    """Read the settings of the active site, from the file Zensical selects."""
    rest = [item for item in getattr(args, "rest", []) if item != "--"]
    names = ("zensical.toml", "mkdocs.yml", "mkdocs.yaml")
    site_config = next((path for path in map(Path, names) if path.exists()), Path(names[0]))
    for index, item in enumerate(rest):
        if item in ("-f", "--config-file") and index + 1 < len(rest):
            site_config = Path(rest[index + 1])
        elif item.startswith("--config-file="):
            site_config = Path(item.split("=", 1)[1])
        elif item.startswith("-f") and len(item) > 2:
            site_config = Path(item[2:])
    if not site_config.is_file():
        return {}
    if site_config.suffix.lower() != ".toml":
        return _yaml_site(site_config)
    with site_config.open("rb") as handle:
        site = config.tomllib.load(handle)
    project = site.get("project", site)
    return project if isinstance(project, dict) else {}


def _missing_attr_list(args: argparse.Namespace) -> bool:
    """Whether the active Zensical site config replaces Markdown extensions."""
    extensions = _site_project(args).get("markdown_extensions")
    attr_readers = {"attr_list", "markdown.extensions.attr_list", "extra", "markdown.extensions.extra"}
    if isinstance(extensions, dict):
        return not any(name in extensions for name in attr_readers)
    if isinstance(extensions, list):
        return not any(
            item in attr_readers if isinstance(item, str)
            else isinstance(item, dict) and any(name in item for name in attr_readers)
            for item in extensions
        )
    return False


def _reports_links(args: argparse.Namespace) -> bool:
    """Whether the site has Zensical report a link that leads to no page."""
    validation = _site_project(args).get("validation", True)
    if not isinstance(validation, dict):
        return validation is not False
    nested = validation.get("links")
    merged = {**validation, **(nested if isinstance(nested, dict) else {})}
    return bool(merged.get("invalid_links", merged.get("not_found") != "ignore"))


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for the ``zensical-carve`` command."""
    parser = argparse.ArgumentParser(
        prog="zensical-carve",
        description="Render .crv pages so Zensical can build them.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    prepare = sub.add_parser("prepare", help="render every .crv page to .md")
    _add_common(prepare)
    _add_render_options(prepare)

    clean = sub.add_parser("clean", help="delete the generated .md pages")
    _add_common(clean)

    lint_parser = sub.add_parser(
        "lint", help="report lint findings on every .crv page; exit 1 on any"
    )
    _add_common(lint_parser)
    lint_parser.add_argument(
        "--extension",
        action="append",
        dest="extensions",
        metavar="NAME",
        help="enable a Carve extension; repeat for several",
    )
    lint_parser.add_argument(
        "--includes",
        action="store_true",
        help="follow `{{ path }}` includes and lint the included files too",
    )
    lint_parser.add_argument(
        "--include-root",
        default=None,
        metavar="DIR",
        help="an absolute containment root for includes (default: the docs directory)",
    )
    _add_caption_hints(lint_parser)

    build = sub.add_parser("build", help="prepare, then run `zensical build`")
    _add_common(build)
    _add_render_options(build)
    build.add_argument(
        "rest", nargs=argparse.REMAINDER, help="arguments passed to `zensical build`"
    )

    args = parser.parse_args(argv)

    if args.command == "clean":
        docs_dir = _clean_docs_dir(args)
        if docs_dir is None:
            return 2
        for path in clean_tree(docs_dir):
            print(f"removed {path}")
        return 0

    try:
        settings = _resolve(args)
    except ConfigError as error:
        print(f"zensical-carve: {error}", file=sys.stderr)
        return 2

    docs_dir = settings.docs_dir
    if not docs_dir.is_dir():
        print(f"zensical-carve: {docs_dir} is not a directory", file=sys.stderr)
        return 2

    if settings.source is not None:
        print(f"zensical-carve: settings from {settings.source}")

    if settings.lint_rules:
        # The engine knows the rule names; one probe beats the same error on
        # every page.
        try:
            lint("", rules=settings.lint_rules)
        except CarveError as error:
            print(f"zensical-carve: lint-rules: {error}", file=sys.stderr)
            return 2
        for rule in hidden_rules(settings.lint_rules):
            print(
                f"zensical-carve: lint-rules: {rule} is no lint rule of the engine;"
                " only findings with exactly this code are left out",
                file=sys.stderr,
            )

    missing_attr_list = False
    site_strict = False
    report_links = True
    if args.command in ("prepare", "build"):
        try:
            site_strict = _site_project(args).get("strict") is True
            report_links = _reports_links(args)
            if not settings.raw_html and any(docs_dir.rglob("*.crv")):
                missing_attr_list = _missing_attr_list(args)
        except (ConfigError, OSError, config.tomllib.TOMLDecodeError, yaml.YAMLError) as error:
            print(f"zensical-carve: site config: {error}", file=sys.stderr)
            return 2
        if missing_attr_list:
            print(
                "zensical-carve: WARNING: markdown_extensions omits attr_list;"
                " prepared heading ids will show as text",
                file=sys.stderr,
            )

    if args.command == "lint":
        checked = lint_tree(
            docs_dir,
            extensions=settings.extensions,
            include_root=config.containment_root(settings),
            caption_hints=settings.caption_hints,
            lint_rules=settings.lint_rules,
        )
        for line in checked.findings:
            print(f"zensical-carve: {line}", file=sys.stderr)
        for path, message in checked.failed:
            print(f"zensical-carve: {path}: {message}", file=sys.stderr)
        return 1 if checked.findings or checked.failed else 0

    try:
        symbols = symbol_module.build(settings.emoji, settings.symbols)
    except ValueError as error:  # pragma: no cover - choices() guards the CLI
        print(f"zensical-carve: {error}", file=sys.stderr)
        return 2

    prerender = prerender_module.Options.from_settings(settings)
    if prerender is not None:
        unknown = prerender_module.unsupported(prerender)
        if unknown:
            known = ", ".join(sorted(prerender_module.KROKI_LANGUAGES))
            print(
                f"zensical-carve: nothing renders {', '.join(unknown)}"
                f" - give it a prerender-command, or pick from: {known}",
                file=sys.stderr,
            )
            return 2

    include_root = config.containment_root(settings)

    outcome = convert_tree(
        docs_dir,
        extensions=settings.extensions,
        extension_options=settings.extension_options,
        lint_pages=settings.lint,
        caption_hints=settings.caption_hints,
        lint_rules=settings.lint_rules,
        force=settings.force,
        theme=not settings.raw_html,
        symbols=symbols,
        include_root=include_root,
        prerender=prerender,
        allow_raw_html=settings.allow_raw_html,
        heading_shift=settings.heading_shift,
        report_links=report_links,
    )

    for path in outcome.written:
        print(f"wrote {path}")
    for path, message in outcome.failed:
        print(f"zensical-carve: {path}: {message}", file=sys.stderr)
    for line in outcome.findings:
        print(f"zensical-carve: WARNING: {line}", file=sys.stderr)

    if outcome.failed:
        return 1

    if outcome.written:
        print(
            "zensical-carve: a build warning about one of these .md pages"
            f" comes from the .crv named in its {SOURCE_KEY}.",
        )

    if args.command == "prepare":
        return 0

    rest = [item for item in args.rest if item != "--"]
    # Zensical's strict mode cannot see these warnings, because they are
    # printed before it starts, so honor its flag here.
    found = len(outcome.findings) + outcome.unprinted + int(missing_attr_list)
    if found and ("--strict" in rest or "-s" in rest or site_strict):
        print(
            f"zensical-carve: aborted with {found} lint warnings"
            " in strict mode",
            file=sys.stderr,
        )
        return 1
    # The fence runs inside `zensical build`, in another process, and would
    # otherwise re-read the file and lose every flag passed here - so a block
    # and a page in one build could render differently.
    environment = dict(os.environ)
    resolved = config.encode(settings)
    environment[config.SETTINGS_ENV] = resolved

    # Zensical caches a rendered page by its own inputs, and a Carve setting is
    # not one of them: measured on 0.0.56, where switching `emoji` from twemoji
    # to unicode and rebuilding served the twemoji page again. A whole `.crv`
    # page escapes this because its `.md` was just rewritten, so it is the
    # fenced blocks that would go stale.
    if _settings_changed(resolved) and "--clean" not in rest and "-c" not in rest:
        rest = ["--clean", *rest]

    code = subprocess.call(
        [os.environ.get("ZENSICAL", "zensical"), "build", *rest], env=environment
    )
    if code == 0:
        _record_settings(resolved)
    return code


CACHE_STAMP = Path(".cache") / "zensical-carve.json"
"""What the last successful build rendered with, beside Zensical's own cache.

It lives in the cache directory on purpose: `zensical build --clean` empties
that directory, so a hand-cleaned cache also forgets this and the next build
starts from nothing rather than from a claim about a cache that is gone.
"""


def _settings_changed(resolved: str) -> bool:
    try:
        return CACHE_STAMP.read_text(encoding="utf-8") != resolved
    except OSError:
        # No stamp is not "unchanged": either this is the first build, or the
        # cache was cleaned, and both are cheap to be wrong about only once.
        return CACHE_STAMP.parent.exists()


def _record_settings(resolved: str) -> None:
    try:
        CACHE_STAMP.parent.mkdir(parents=True, exist_ok=True)
        CACHE_STAMP.write_text(resolved, encoding="utf-8")
    except OSError:  # pragma: no cover - a read-only project directory
        pass


def _clean_docs_dir(args: argparse.Namespace) -> Path | None:
    """`clean` reads the configuration too, but only for the directory.

    A directory named on the command line is still checked: deleting nothing
    and reporting success is the failure mode that hides a typo.
    """
    if args.docs_dir is not None:
        docs_dir = args.docs_dir
    else:
        try:
            docs_dir = config.load(args.config).docs_dir
        except ConfigError as error:
            print(f"zensical-carve: {error}", file=sys.stderr)
            return None
    if not docs_dir.is_dir():
        print(f"zensical-carve: {docs_dir} is not a directory", file=sys.stderr)
        return None
    return docs_dir


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
