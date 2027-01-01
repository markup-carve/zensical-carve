"""Carve support for Zensical.

Two entry points, because Zensical offers two seams today and neither is the
module API - that one is not public yet, and its own documentation says so.

``fence``
    A `pymdownx.superfences` custom-fence renderer, so a ```` ```carve ````
    block inside an ordinary Markdown page renders as Carve. This is the
    supported path: Zensical builds pages with Python-Markdown and reads
    ``markdown_extensions`` from ``zensical.toml``.

``render``
    The thin wrapper both seams call, kept public because a project with its
    own macro or template hook may want it directly.

The whole-page path lives in :mod:`zensical_carve.preprocess`: Zensical copies
a non-``.md`` file into the output verbatim, so a ``.crv`` page has to become a
``.md`` page before the build sees it.
"""

from __future__ import annotations

import bisect
import functools
import html
import itertools
import re
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence
from urllib.parse import unquote

__all__ = ["__version__", "CarveError", "fence", "lint", "render"]

__version__ = "0.2.4"


class CarveError(RuntimeError):
    """Raised when Carve source cannot be rendered."""


#: The 0.2 standard extensions each 0.1 extension name stands for. A name
#: missing here and not starting with ``carve.`` reaches the engine as written.
LEGACY_EXTENSIONS: dict[str, list[str]] = {
    "autolink": ["carve.autolink"],
    "citations": ["carve.references"],
    "code-callouts": ["carve.codeCallouts"],
    "code-group": ["carve.codeGroup"],
    "color-swatch": ["carve.colorSwatch"],
    "details": ["carve.details"],
    "external-links": ["carve.externalLinks"],
    "fenced-render": ["carve.fencedRender.mermaid"],
    "fenced-render-abc": ["carve.fencedRender.abc"],
    "fenced-render-chart": ["carve.fencedRender.chart"],
    "fenced-render-d2": ["carve.fencedRender.d2"],
    "fenced-render-graphviz": ["carve.fencedRender.graphviz", "carve.fencedRender.dot"],
    "fenced-render-plantuml": ["carve.fencedRender.plantuml", "carve.fencedRender.puml"],
    "fenced-render-vega-lite": ["carve.fencedRender.vega-lite"],
    "fenced-render-wavedrom": ["carve.fencedRender.wavedrom"],
    "glossary": ["carve.glossary"],
    "heading-numbers": ["carve.headingNumbers"],
    "heading-permalinks": ["carve.headingPermalinks"],
    "heading-reference": ["carve.headingReference"],
    "img-fence": ["carve.imgFence.img", "carve.imgFence.image"],
    "index": ["carve.index"],
    "link-policy": ["carve.linkPolicy"],
    "list-table": ["carve.listTable"],
    "math-block": ["carve.mathBlock"],
    "semantic-span": ["carve.semanticSpan"],
    "smart-quotes": ["carve.smartQuotes"],
    "spoiler": ["carve.spoiler", "carve.spoilerBlock"],
    "tab-normalize": ["carve.tabNormalize"],
    "table-of-contents": ["carve.toc"],
    "tabs": ["carve.tabs"],
    "toc": ["carve.tocPlacement"],
    "wikilinks": ["carve.wiki"],
}

#: Carve 0.2 replaced this extension with the render option ``headingShift``.
REMOVED_HEADING_SHIFT = (
    "heading-level-shift",
    "heading_level_shift",
    "carve.headingLevelShift",
)

#: Standard extensions without a standard renderer in the engine.
_NO_RENDERER = frozenset({"carve.cite"})


def _targets(name: str) -> list[str]:
    """The 0.2 standard extension names one configured ``name`` stands for."""
    if name in REMOVED_HEADING_SHIFT:
        raise CarveError(
            f"{name} is no extension in Carve 0.2; set heading-shift = 1 instead"
        )
    if name.startswith("carve."):
        return [name]
    return LEGACY_EXTENSIONS.get(name.replace("_", "-"), [name])


def engine_extensions(names: Sequence[str] | None) -> list[str]:
    """The 0.2 standard extension names for the configured ``names``.

    0.1 names are accepted in either spelling (``math-block``, ``math_block``).
    """
    resolved: list[str] = []
    for name in names or ():
        resolved.extend(t for t in _targets(name) if t not in resolved)
    return resolved


def _entries(
    names: Sequence[str] | None, options: Mapping[str, Mapping[str, Any]] | None
) -> list[Any]:
    """The engine ``extensions`` list: a name, or a configured entry with options.

    Options for a name not in ``names`` are dropped.
    """
    configured: dict[str, dict[str, Any]] = {}
    for name, values in (options or {}).items():
        if values and names and name in names:
            for target in _targets(name):
                configured[target] = dict(values)
    return [
        {"name": n, "options": configured[n]} if n in configured else n
        for n in engine_extensions(names)
    ]


def render(
    source: str,
    *,
    extensions: Sequence[str] | None = None,
    extension_options: Mapping[str, Mapping[str, Any]] | None = None,
    symbols: Mapping[str, str] | None = None,
    include_root: str | None = None,
    source_path: str | None = None,
    warn: "Any | None" = None,
    allow_raw_html: bool = False,
    heading_shift: int = 0,
    id_prefix: str = "",
    transform: "Any | None" = None,
) -> str:
    """Render Carve source to HTML through the Carve 0.2 engine.

    Args:
        source: Carve markup.
        extensions: Optional Carve 0.2 standard extension names, each enabled
            with its standard renderer. A 0.1 name is read as its 0.2
            counterpart (``LEGACY_EXTENSIONS``).
        extension_options: Options per extension name, passed to the engine
            as written. Options for a name not in ``extensions`` are dropped.
        symbols: Optional map from a `:name:` symbol to what it renders as.
            The engine substitutes the value RAW, so a value carrying markup
            reaches the page as markup - which is what the twemoji mode in
            :mod:`zensical_carve.symbols` relies on.
        include_root: The containment root for `{{ path }}` includes, passed to
            the engine as given. Without it, and without ``source_path``, a
            directive stays literal.
        source_path: The document's identity relative to ``include_root``.
        warn: Called with one message per include the engine could not use, and
            per heading that ``heading_shift`` moves past level 6.
        allow_raw_html: Emit `=html` blocks and spans verbatim. Carve 0.2
            escapes them by default.
        heading_shift: Move every heading down by this many levels, 0 to 5.
        id_prefix: Put before every id and every link to one, for a document
            that shares its page with another one.
        transform: Called with the tree of :func:`parse`; returns the tree to
            render.

    Returns:
        The rendered HTML.

    Raises:
        CarveError: if the engine is missing, or refuses the document or the
            transform.
    """
    try:
        import carve
    except ImportError as error:  # pragma: no cover - exercised by hand
        raise CarveError(
            "the carve-lang package is required to render Carve; "
            "install zensical-carve with its dependencies"
        ) from error

    entries = _entries(extensions, extension_options)
    names = [e if isinstance(e, str) else e["name"] for e in entries]
    options: dict[str, Any] = {}
    if names:
        options["extensions"] = entries
        options["renderers"] = {n: "standard" for n in names if n not in _NO_RENDERER}
    if symbols:
        options["symbols"] = dict(symbols)
    if allow_raw_html:
        options["rawHtml"] = True
    if heading_shift:
        options["headingShift"] = heading_shift
    if id_prefix:
        options["idPrefix"] = id_prefix

    includes = include_root is not None and source_path is not None
    if includes:
        options["includes"] = {"root": include_root, "file": source_path}
    if transform is not None:
        # Not the engine's own transform: that one gets copies of the snippets,
        # which do not say which file they are from.
        tree = parse(
            source,
            extensions=extensions,
            extension_options=extension_options,
            include_root=include_root,
            source_path=source_path,
        )
        try:
            return carve.render_with_host("", options, tree=transform(tree))["html"]
        except Exception as error:
            raise CarveError(f"Carve refused the document: {error}") from error

    if not includes:
        try:
            result = carve.render(source, options, diagnostics=bool(heading_shift))
        except Exception as error:
            raise CarveError(f"Carve refused the document: {error}") from error
        if warn is not None:
            _report_shift(result, warn)
        return result["html"]

    try:
        result = carve.render(source, options, diagnostics=True)
    except Exception as error:
        raise CarveError(f"Carve refused the document: {error}") from error
    if warn is not None:
        _report_includes(result, warn)
        _report_shift(result, warn)
    return result["html"]


def parse(
    source: str,
    *,
    extensions: Sequence[str] | None = None,
    extension_options: Mapping[str, Mapping[str, Any]] | None = None,
    include_root: str | None = None,
    source_path: str | None = None,
) -> dict[str, Any]:
    """The resolved Carve tree; the arguments are those of :func:`render`."""
    import carve

    options: dict[str, Any] = {}
    if entries := _entries(extensions, extension_options):
        options["extensions"] = entries
    if include_root is not None and source_path is not None:
        options["includes"] = {"root": include_root, "file": source_path}
    try:
        return carve.parse(source, options)["tree"]
    except Exception as error:
        raise CarveError(f"Carve refused the document: {error}") from error


def lint(
    source: str,
    *,
    extensions: Sequence[str] | None = None,
    include_root: str | None = None,
    source_path: str | None = None,
    caption_hints: bool = False,
    rules: Mapping[str, str] | None = None,
) -> list[dict[str, Any]]:
    """The engine's lint findings for one Carve document.

    Each finding is a dict with ``line``, ``column``, ``rule`` and ``message``.
    With ``include_root`` and ``source_path`` the pass also lints every
    included file; such a finding carries the root-relative ``file``. The 0.2
    record has no include chain. ``caption_hints`` is kept for 0.1 callers:
    ``caption-looking-paragraph`` is on by default in Carve 0.2. ``rules`` maps
    a rule name to ``"on"`` or ``"off"``; Carve 0.2.3 keeps its style rules off
    unless one is turned on here.
    """
    try:
        import carve
    except ImportError as error:  # pragma: no cover - exercised by hand
        raise CarveError("the carve-lang package is required to lint Carve") from error
    options: dict[str, Any] = {}
    names = engine_extensions(extensions)
    if names:
        options["extensions"] = names
    hidden = hidden_rules(rules)
    if known := {rule: state for rule, state in (rules or {}).items() if rule not in hidden}:
        options["rules"] = known
    included = include_root is not None and source_path is not None
    if included:
        options["includes"] = {"root": include_root, "file": source_path}
    try:
        diagnostics = carve.lint(source, options)["diagnostics"]
    except Exception as error:
        raise CarveError(f"Carve refused the document: {error}") from error
    # The engine reports a parse-channel code such as include-not-found
    # whatever the rules say, so drop it here.
    disabled = {rule for rule, state in (rules or {}).items() if state == "off"}
    positions = {source_path: _Positions(source.encode("utf-8"))}
    findings = []
    for item in diagnostics:
        if item["code"] in disabled:
            continue
        origin = item.get("file")
        name = origin if included and origin else source_path
        if name not in positions:
            positions[name] = _Positions(Path(str(include_root), str(name)).read_bytes())
        line, column = positions[name].at(item.get("range", {}).get("startOffset", 0))
        finding = {"line": line, "column": column, "rule": item["code"], "message": item["message"]}
        if origin:
            finding["file"] = origin
        findings.append(finding)
    return findings


def hidden_rules(rules: Mapping[str, str] | None) -> list[str]:
    """The codes turned ``off`` that the engine takes as no rule.

    Since 0.2.4 the engine takes lint codes only, so a parse code such as
    ``include-not-found`` can be hidden here but not turned off there. It
    names no code list, so a misspelled rule ends up here too.
    """
    return [rule for rule, state in (rules or {}).items() if state == "off" and not _is_rule(rule)]


@functools.lru_cache(maxsize=None)
def _is_rule(name: str) -> bool:
    import carve

    try:
        carve.lint("", {"rules": {name: "off"}})
    except carve.CarveError:
        return False
    return True


class _Positions:
    """1-based lines and character columns for the UTF-8 byte offsets of one file."""

    def __init__(self, data: bytes) -> None:
        self._data = data
        self._lines = [0, *(match.end() for match in re.finditer(b"\n", data))]
        self._continuations = [match.start() for match in re.finditer(rb"[\x80-\xbf]", data)]

    def at(self, offset: int) -> tuple[int, int]:
        offset = min(max(offset, 0), len(self._data))
        line = bisect.bisect_right(self._lines, offset)
        start = self._lines[line - 1]
        continued = bisect.bisect_left(self._continuations, offset) - bisect.bisect_left(
            self._continuations, start
        )
        return line, offset - start - continued + 1


def _report_shift(result: Mapping[str, Any], warn: Any) -> None:
    """A heading past level 6 is no `<h1>`-`<h6>`, so the theme lists it nowhere."""
    for item in result.get("diagnostics", []):
        if item["code"] == "heading-shift-above-6":
            warn(f"{item['code']}: {item['message']}")


def _report_includes(result: Mapping[str, Any], warn: Any) -> None:
    """Hand every degraded include to ``warn``.

    Carve 0.2 reports one code per cause (C2-N-061), so the code already says
    whether the file was missing or refused by containment.
    """
    for warning in result.get("diagnostics", []):
        if not warning["code"].startswith("include-") or warning.get("channel") != "parse":
            continue
        where = warning.get("file")
        location = f"{where}: " if where else ""
        warn(f"{location}{warning['code']}: {warning['message']}")
    suppressed = result.get("suppressedDiagnostics", 0)
    if suppressed:
        warn(f"{suppressed} further include warnings suppressed")


def fence(
    source: str,
    language: str,
    css_class: str,
    options: dict[str, Any],
    md: Any,
    **kwargs: Any,
) -> str:
    """Render a ```` ```carve ```` block, as a superfences custom fence.

    The signature is the one `pymdownx.superfences` calls with; every argument
    but ``source`` is accepted and ignored, because a Carve document decides
    its own structure and has nothing to take from the fence line.

    Register it in ``zensical.toml``::

        pymdownx.superfences.custom_fences = [
          { name = "carve", class = "carve", format = "zensical_carve.fence" },
        ]

    Note the DOT before ``fence``. Zensical resolves these symbols with
    ``rsplit(".", 1)``, so the ``module:function`` spelling that works in some
    other tools raises a ``ValueError`` during config parsing here.

    Extensions and symbols come from the ``[tool.zensical-carve]`` table, the
    same one the whole-page path reads, so a block and a page render alike.
    There is nowhere else they could come from: superfences hands a fence its
    own options, and the fence line of a Carve block carries none.

    Includes are read from that table too, and then not applied: a fence has no
    file of its own for a relative path to resolve against. The one thing that
    must not happen is applying them silently under some other identity, so the
    block keeps its directive literal and the build says once that it did.

    A block Carve refuses is shown as its source, with a message: superfences
    swallows an exception and reads the block as Markdown instead.
    """
    try:
        return _render_fence(source, md)
    except CarveError as error:
        print(f"zensical-carve: a carve fence is shown as source: {error}", file=sys.stderr)
        return f'<pre class="carve"><code>{html.escape(source)}</code></pre>'


def _render_fence(source: str, md: Any) -> str:
    settings, symbol_map, prerender_options = _runtime()
    if settings.includes:
        _note_fence_includes()
    render_with = functools.partial(
        render,
        source,
        extensions=settings.extensions,
        extension_options=settings.extension_options,
        symbols=symbol_map,
        allow_raw_html=settings.allow_raw_html,
        heading_shift=settings.heading_shift,
    )
    markup = render_with()
    page = _PageIds.of(md)
    if page is not None:
        if prefix := page.prefix(markup, getattr(md, "lines", ())):
            try:
                markup = page.restore_links(render_with(id_prefix=prefix), markup)
            except CarveError as error:
                # carve-lang before 0.2.4 takes no prefix while an extension has options.
                _note_repeated_ids(str(error))
        page.claim(markup)
    if prerender_options is not None:
        from . import prerender

        markup = prerender.apply(
            markup,
            languages=prerender_options.languages,
            url=prerender_options.url,
            commands=prerender_options.commands,
            cache=prerender_options.cache,
            timeout=prerender_options.timeout,
        )
    return markup


class _PageIds:
    """The ids the Carve blocks of one page have used so far.

    Each block is a document of its own, so its footnotes start at `fn1` again.
    Registered with the page's Markdown instance, which resets it between pages.
    """

    _ID = re.compile(r'<[a-zA-Z][^>]*?\sid="([^"]*)"')
    _NAME = re.compile(r'<a\b[^>]*?\sname="([^"]*)"')
    _NUMBER = re.compile(r"carve-(\d+)-")
    #: Whatever can give the page such a name: an attribute, or a heading that says
    #: "Carve 2". Reserving too many is harmless. A link to the name does not count.
    _WRITTEN = re.compile(
        r"""(?<![(<"'\w/]#)(?<!\]: #)(?<![a-z0-9])carve[^a-z0-9\n]*(\d+)""", re.IGNORECASE
    )
    _LINK = re.compile(r'(?<=\shref="#)[^"]*')

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self._blocks = 0
        self._used: set[str] = set()
        self._numbers: set[str] = set()
        self._scanned: Any = None

    @classmethod
    def of(cls, md: Any) -> _PageIds | None:
        if md is None:
            return None
        for extension in md.registeredExtensions:
            if isinstance(extension, cls):
                return extension
        ids = cls()
        md.registerExtension(ids)
        return ids

    def prefix(self, markup: str, page: Sequence[str]) -> str:
        """The prefix a block needs because one of its ids is taken, or ``""``.

        Only then, so an id that is unique on the page keeps its name. A number is
        skipped when ``page``, the lines around the block, or the block itself has
        a name that starts with it.
        """
        self._blocks += 1
        ids = set(self._ID.findall(markup))
        if ids.isdisjoint(self._used):
            return ""
        if self._scanned is not page:
            self._scanned = page
            self._numbers.update(self._WRITTEN.findall("\n".join(page)))
        self._reserve([*ids, *self._NAME.findall(markup)])
        numbers = map(str, itertools.count(self._blocks))
        return f"carve-{next(n for n in numbers if n not in self._numbers)}-"

    def _reserve(self, names: Sequence[str]) -> None:
        self._numbers.update(m[1] for m in map(self._NUMBER.match, names) if m)

    def restore_links(self, prefixed: str, markup: str) -> str:
        """The prefixed block with every link that leads out of it as in ``markup``.

        Both hold the same links in the same order, so a link the engine did not
        touch, in raw HTML for instance, is equal in both.
        """
        links = self._LINK.findall(markup)
        if len(links) != len(self._LINK.findall(prefixed)):
            return prefixed
        found = [*self._ID.findall(prefixed), *self._NAME.findall(prefixed)]
        targets = {html.unescape(name) for name in found}
        originals = iter(links)

        def restore(match: re.Match[str]) -> str:
            original = next(originals)
            target = html.unescape(match.group(0)).partition(":~:")[0]
            return match.group(0) if targets & {target, unquote(target)} else original

        return self._LINK.sub(restore, prefixed)

    def claim(self, markup: str) -> None:
        ids = self._ID.findall(markup)
        self._used.update(ids)
        self._reserve([*ids, *self._NAME.findall(markup)])


@functools.lru_cache(maxsize=1)
def _note_fence_includes() -> None:
    """Said once per process, not once per block."""
    print(
        "zensical-carve: a carve fence has no source file, so `{{ path }}`"
        " stays literal inside one; whole pages still expand",
        file=sys.stderr,
    )


@functools.lru_cache(maxsize=1)
def _note_repeated_ids(reason: str) -> None:
    """Said once per process, not once per block."""
    print(
        "zensical-carve: a carve fence repeats an id of its page, so links to that"
        f" id lead to the first one; the engine took no prefix: {reason}",
        file=sys.stderr,
    )


@functools.lru_cache(maxsize=1)
def _runtime() -> tuple[
    "config.Settings", Mapping[str, str] | None, "prerender.Options | None"
]:
    """The configuration table and its symbol map, built once per process.

    A build calls the fence for every Carve block on every page, and the emoji
    map is twenty thousand entries, so neither is rebuilt per call. The file
    cannot change underneath a build - Zensical has already parsed the same
    file to know the fence exists.
    """
    from . import config, prerender, symbols as symbol_module

    try:
        settings = config.load()
    except config.ConfigError as error:
        raise CarveError(str(error)) from error
    options = prerender.Options.from_settings(settings)
    if options is not None:
        # A warning rather than a refusal: this runs inside `zensical build`,
        # where raising would take the whole site down over a spelling.
        unknown = prerender.unsupported(options)
        if unknown:
            print(
                f"zensical-carve: nothing renders {', '.join(unknown)} -"
                " those blocks stay client-side",
                file=sys.stderr,
            )
    return settings, symbol_module.build(settings.emoji, settings.symbols), options
