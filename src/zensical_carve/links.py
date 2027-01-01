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
from pathlib import Path
from typing import Any, Iterator
from urllib.parse import quote, unquote

__all__ = ["PageLinks"]

_ABSOLUTE = re.compile(r"/|[a-zA-Z][a-zA-Z0-9+.-]*:")
_URL = re.compile(r"(?P<path>[^?#]*)(?P<rest>.*)", re.DOTALL)
_CARVE_HREF = re.compile(r'href="[^"]*(?:\.|%2[eE])crv')
_ANCHOR = re.compile(r'(?P<before><a(?: [^\s=>"]+(?:="[^"]*")?)*? href=")(?P<href>[^"]*)(?=")')


class PageLinks:
    """The links of one page, and the ones among them that lead to no page."""

    def __init__(self, page: Path, docs_dir: Path, include_root: str | None = None) -> None:
        self._page = page
        self._docs = os.path.abspath(docs_dir)
        self._folder = os.path.dirname(os.path.abspath(page))
        self._root = include_root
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
        found = {
            href: self._resolve(href, None)
            for href in {html.unescape(match["href"]) for match in _ANCHOR.finditer(markup)}
        }
        if None in found.values():
            return None
        return _replace(markup, {href: target for href, target in found.items() if target})

    def rewrite_parsed(self, markup: str, tree: dict[str, Any]) -> str | None:
        """The same with the parsed ``tree`` of the page, which finds broken links.

        ``None`` if one destination leads to two pages, from two files.
        """
        self.broken.clear()
        found: dict[str, str] = {}
        for node, origin in _destinations(tree):
            href = node.get("href") or ""
            target = self._target(node, origin)
            if found.setdefault(href, target) != target:
                return None
        return _replace(markup, found)

    def rewrite(self, tree: dict[str, Any]) -> dict[str, Any]:
        """Change ``tree`` in place; the signature is the engine's document transform."""
        self.broken.clear()
        for node, origin in _destinations(tree):
            if node.get("href"):
                node["href"] = self._target(node, origin)
        _declare(tree)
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
        if not target.startswith(os.path.join(self._docs, "")) or not os.path.isfile(target):
            return None
        page = Path(os.path.relpath(target, self._folder)).with_suffix(".md")
        return quote(page.as_posix()) + match["rest"]

    def _target(self, node: dict[str, Any], origin: str | None) -> str:
        """The new destination of ``node``; a broken one stays and is reported."""
        href: str = node.get("href") or ""
        target = self._resolve(href, origin)
        if target is not None:
            return target
        pos = node.get("pos")
        where = f"{origin}:" if origin else ""
        where += f"{pos['startLine']}:{pos['startColumn']}:" if pos else ""
        self.broken.append(
            f"{self._page}:{' ' if origin else ''}{where}"
            f" broken-link: '{href}' is no Carve page of the docs folder"
        )
        return href

    def _base(self, origin: str | None) -> str:
        """The folder a path in the file ``origin`` starts at."""
        if origin is None or self._root is None:
            return self._folder
        # The engine names an included file below the resolved root, which may
        # be spelled another way than the docs folder.
        included = os.path.join(os.path.realpath(self._root), os.path.dirname(origin))
        return os.path.join(self._docs, os.path.relpath(included, os.path.realpath(self._docs)))


def _replace(markup: str, targets: dict[str, str]) -> str:
    def change(match: re.Match[str]) -> str:
        href = html.unescape(match["href"])
        target = targets.get(href, href)
        return match["before"] + (match["href"] if target == href else html.escape(target))

    return _ANCHOR.sub(change, markup)


def _destinations(tree: dict[str, Any]) -> list[tuple[dict[str, Any], str | None]]:
    """What holds the destination of a link, in source order, with its included file.

    For a reference that is its definition: the engine reads the destination
    there, and the path starts at the file the definition is in.
    """
    nodes = list(_nodes(tree))
    links = [(node, origin) for node, origin in nodes if node["type"] == "link"]
    used = {node.get("href") for node, _ in links if "key" in node}
    return [
        (node, origin)
        for node, origin in nodes
        if (node["type"] == "link" and "key" not in node)
        or (node["type"] == "link_reference_definition" and node.get("href") in used)
    ]


def _declare(tree: dict[str, Any]) -> None:
    """Declare the extensions the tree uses.

    The engine hands a transform the tree without them and then refuses it
    (C2-A-029 of the Carve spec).
    """
    declared = {item["name"] for item in tree.get("extensions", ())}
    missing: dict[str, dict[str, Any]] = {}
    for node, _ in _nodes(tree):
        names: dict[str, tuple[str, Any]] = {name: ("1", []) for name in node.get("data", ())}
        if "." in node.get("name", "") and "version" in node:
            names[node["name"]] = (node["version"], node.get("slots", ()))
        for name, (version, slots) in names.items():
            if name not in declared:
                entry = missing.setdefault(
                    name, {"name": name, "required": False, "version": version, "slots": []}
                )
                entry["version"] = version
                entry["slots"] += [slot for slot in slots if slot not in entry["slots"]]
    if missing:
        tree["extensions"] = [*tree.get("extensions", ()), *missing.values()]


def _nodes(tree: dict[str, Any]) -> Iterator[tuple[dict[str, Any], str | None]]:
    """Every node in source order, with its included file."""
    stack: list[tuple[Any, str | None]] = [(tree, None)]
    while stack:
        node, origin = stack.pop()
        if isinstance(node, list):
            stack.extend((child, origin) for child in reversed(node))
        if not isinstance(node, dict):
            continue
        if node.get("pos"):
            origin = node["pos"].get("file")
        if "type" in node:
            yield node, origin
        for name, value in reversed(node.items()):
            if name not in ("attrs", "data", "pos", "props"):
                stack.append((value, origin))
