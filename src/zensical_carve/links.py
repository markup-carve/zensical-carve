"""Point links to ``.crv`` pages at the ``.md`` pages :mod:`.preprocess` writes.

Zensical resolves a relative link to a ``.md`` page and leaves any other one as
written, so a link to ``guide.crv`` would lead nowhere in the built site.

The HTML is changed where it says enough. Only the engine's tree says where a
link stands and which file it is in, which an included file and the report of a
broken link need. Rendering from a changed tree takes about twenty times as long
as rendering the source, so that is left to pages where the HTML is ambiguous.
"""

from __future__ import annotations

import html
import os
import re
from collections import ChainMap
from itertools import count
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import quote, unquote

__all__ = ["PageLinks", "built", "sources"]

_ABSOLUTE = re.compile(r"/|[a-zA-Z][a-zA-Z0-9+.-]*:")
_URL = re.compile(r"(?P<path>[^?#]*)(?P<rest>.*)", re.DOTALL)
_CARVE_HREF = re.compile(r'href="[^"]*(?:\.|%2[eE])(?:c|%63)(?:r|%72)(?:v|%76)')
_ANCHOR = re.compile(r'(?P<before><a(?: [^\s=>"]+(?:="[^"]*")?)*? href=")(?P<href>[^"]*)(?=")')

_NO_NODES = frozenset({"attrs", "data", "pos", "props"})
"""The fields of a node that hold no other nodes."""

_Holder = tuple[int, dict[str, Any], "str | None"]
"""What holds a destination: its place in source order, the node, and its included file."""

_Scope = ChainMap[tuple[str, str], _Holder]
"""The definitions of a file, then those of the files that include it."""

_DEFINITIONS = frozenset({"link_reference_definition", "footnote", "snippet_definition"})


def sources(docs_dir: Path) -> list[Path]:
    """The ``.crv`` files a page is built from, in order."""
    return sorted(docs_dir.rglob("*.crv"))


def built(paths: Iterable[Path]) -> frozenset[str]:
    """The pages among :func:`sources` a link can lead to, as absolute paths."""
    return frozenset(os.path.abspath(path) for path in paths if path.is_file())


class PageLinks:
    """The links of one page, and the ones among them that lead to no page."""

    def __init__(
        self,
        page: Path,
        docs_dir: Path,
        include_root: str | None = None,
        pages: frozenset[str] | None = None,
    ) -> None:
        """``pages`` is what :func:`built` says of ``docs_dir``, for a caller that has it."""
        self._page = page
        self._docs = os.path.abspath(docs_dir)
        self._folder = os.path.dirname(os.path.abspath(page))
        self._root = include_root
        self._pages = built(sources(docs_dir)) if pages is None else pages
        self.broken: list[str] = []
        """One ``path:line:column: broken-link: message`` line each."""

    @staticmethod
    def present(markup: str) -> bool:
        """Whether rendered ``markup`` may hold a link to a ``.crv`` file."""
        return _CARVE_HREF.search(markup) is not None

    def rewrite_html(self, markup: str) -> str | None:
        """``markup`` with its links changed, or ``None`` if one leads to no page.

        Every ``<a>`` has to come from a link written in the page itself.
        """
        found = {href: self._resolve(href, None) for href in _hrefs(markup)}
        if None in found.values():
            return None
        return _replace(markup, {href: target for href, target in found.items() if target})

    def rewrite_parsed(self, markup: str, tree: dict[str, Any]) -> str | None:
        """The same with the parsed ``tree`` of the page, which finds broken links.

        ``None`` if one destination leads to two pages, from two files.
        """
        found: dict[str, str] = {}
        shown = _hrefs(markup)
        for _, holder, target in self._targets(tree, shown):
            if holder["href"] in shown and found.setdefault(holder["href"], target) != target:
                return None
        return _replace(markup, found)

    def rewrite(self, tree: dict[str, Any], markup: str | None = None) -> dict[str, Any]:
        """Change the parsed ``tree`` in place and return it.

        With the rendered ``markup`` of the page, only what it links is reported.

        A reference gets a definition of its own, because an image may share the
        one it has. Its key holds a line break, so no author can have written it.
        """
        keys: dict[int, str] = {}
        for link, holder, target in self._targets(tree, None if markup is None else _hrefs(markup)):
            if target == holder["href"]:
                continue
            link["href"] = target
            if holder is not link:
                if id(holder) not in keys:
                    keys[id(holder)] = f"{holder['key']}\n{len(keys)}"
                    tree["children"].append({**holder, "href": target, "key": keys[id(holder)]})
                link["key"] = keys[id(holder)]
        return tree

    def _resolve(self, href: str, origin: str | None) -> str | None:
        """What ``href`` becomes: itself when it names no ``.crv`` file, and
        ``None`` when that file is no page."""
        match = _URL.match(href)
        if match is None or _ABSOLUTE.match(href):
            return href
        path = unquote(match["path"])
        if not path.endswith(".crv"):
            return href
        target = os.path.normpath(os.path.join(self._base(origin), path))
        if target not in self._pages:
            return None
        page = Path(os.path.relpath(target, self._folder)).with_suffix(".md")
        return quote(page.as_posix()) + match["rest"]

    def _targets(
        self, tree: dict[str, Any], shown: set[str] | None
    ) -> list[tuple[dict[str, Any], dict[str, Any], str]]:
        """Each link, what holds its destination, and the new destination.

        A broken link keeps its own and is reported once where that stands, if it
        is rendered. An extension may leave out its content or show it elsewhere,
        as an index term does, which only the hrefs ``shown`` in the page say.
        """
        links = _links(tree)
        rendered = {holder["href"] for _, (_, holder, _), visible in links if visible}
        targets = []
        broken: dict[str, None] = {}
        for link, (_, holder, origin), visible in links:
            href: str = holder["href"]
            target = self._resolve(href, origin)
            if shown is not None:
                visible = href in shown and (visible or href not in rendered)
            if target is None and visible:
                pos = holder.get("pos")
                where = f"{origin}:" if origin else ""
                where += f"{pos['startLine']}:{pos['startColumn']}:" if pos else ""
                message = f"broken-link: '{href}' is no Carve page of the docs folder"
                broken.setdefault(f"{self._page}:{' ' if origin else ''}{where} {message}")
            targets.append((link, holder, href if target is None else target))
        self.broken[:] = broken
        return targets

    def _base(self, origin: str | None) -> str:
        """The folder a path in the file ``origin`` starts at."""
        if origin is None or self._root is None:
            return self._folder
        # The engine names an included file below the resolved root, which may
        # be spelled another way than the docs folder.
        included = os.path.join(os.path.realpath(self._root), os.path.dirname(origin))
        return os.path.join(self._docs, os.path.relpath(included, os.path.realpath(self._docs)))


def _hrefs(markup: str) -> set[str]:
    return {html.unescape(match["href"]) for match in _ANCHOR.finditer(markup)}


def _replace(markup: str, targets: dict[str, str]) -> str:
    def change(match: re.Match[str]) -> str:
        href = html.unescape(match["href"])
        target = targets.get(href, href)
        return match["before"] + (match["href"] if target == href else html.escape(target))

    return _ANCHOR.sub(change, markup)


def _links(tree: dict[str, Any]) -> list[tuple[dict[str, Any], _Holder, bool]]:
    """The links of ``tree``, in the order of what holds their destination.

    Each comes with that and with whether it is rendered as an anchor.

    For a reference that is its definition: the first one of its key in its own
    file, then in each file further out (C2-B-085 and C2-N-054 of the Carve
    spec). The path starts at the file the definition is in. A reference without
    a destination is text. A footnote or a snippet is rendered where something
    rendered uses it, and a link in the text of another link is not (C2-H-081),
    nor in a snippet used there. A note stands outside the link that refers to it.
    """
    found: list[tuple[int, int, _Scope, _Holder]] = []
    uses: dict[int, list[tuple[int, _Scope, tuple[str, str]]]] = {}
    snippets: _Scope = ChainMap()
    # ``body`` is the id of the note or snippet a node stands in, or 0, and
    # ``outer`` the number in ``found`` of the closest link around it there, or 0.
    stack: list[tuple[Any, str | None, _Scope, int, int]] = [(tree, None, ChainMap(), 0, 0)]
    for index in count():
        if not stack:
            break
        node, origin, scope, body, outer = stack.pop()
        if isinstance(node, list):
            stack.extend((child, origin, scope, body, outer) for child in reversed(node))
        if not isinstance(node, dict):
            continue
        if node.get("pos"):
            origin = node["pos"].get("file")
        kind = node.get("type")
        if kind == "include":
            scope = scope.new_child()
        elif kind in _DEFINITIONS:
            names = snippets if kind == "snippet_definition" else scope.maps[0]
            names.setdefault(_name(node), (index, node, origin))
            body, outer = id(node), 0
        elif kind == "footnote_ref":
            uses.setdefault(body, []).append((outer, scope, _name(node)))
        elif kind == "snippet_use":
            uses.setdefault(body, []).append((outer, snippets, _name(node)))
        elif kind == "inline_footnote":
            # A note of its own, used where it stands.
            key = (kind, str(index))
            scope.maps[0][key] = (index, node, origin)
            uses.setdefault(body, []).append((outer, scope, key))
            body, outer = id(node), 0
        elif kind == "link":
            found.append((body, outer, scope, (index, node, origin)))
            outer = len(found)
        for name, value in reversed(node.items()):
            if name not in _NO_NODES:
                stack.append((value, origin, scope, body, outer))
    links = []
    # Whether each link, or one around it, is an anchor.
    hides = [False]
    for body, outer, scope, link in found:
        # Only the definition is sure to have the destination: a reference in the
        # slot of an extension is not resolved yet.
        holder = scope.get(_name(link[1]), link)
        anchor = "href" in holder[1]
        if anchor:
            links.append((link[1], holder, (body, hides[outer])))
        hides.append(anchor or hides[outer])
    # Each body that is rendered, and whether that is in the text of a link.
    waiting = [(0, False)]
    seen = {*waiting}
    while waiting:
        body, linked = waiting.pop()
        for outer, scope, key in uses.get(body, ()):
            if key in scope:
                used = scope[key][1]
                inside = (linked or hides[outer]) and used["type"] == "snippet_definition"
                if (state := (id(used), inside)) not in seen:
                    seen.add(state)
                    waiting.append(state)
    return sorted(
        ((link, holder, not state[1] and state in seen) for link, holder, state in links),
        key=lambda link: link[1][0],
    )


def _name(node: dict[str, Any]) -> tuple[str, str]:
    """What a definition and its uses share."""
    return node.get("namespace", ""), node.get("key", node.get("name", ""))
