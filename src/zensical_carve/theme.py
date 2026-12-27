"""Hand a few constructs back to Zensical instead of rendering them ourselves.

A whole Carve page rendered straight to HTML looks right and behaves wrong,
which was measured on a real build rather than guessed:

- **the table of contents was empty.** Zensical builds it from Python-Markdown's
  ``toc`` extension, which only sees Markdown headings. Ours were HTML, so the
  sidebar had nothing in it.
- **headings had no permalink.** Same cause: ``toc.permalink`` adds the anchor.
- **code blocks had no syntax colors, no copy button, and an invisible title.**
  Those come from the theme's highlighting pipeline, which only runs on a
  Markdown fenced block.

So this module emits a HYBRID page: headings and code blocks go out as Markdown,
everything else stays as Carve's HTML. Python-Markdown reads a block-level raw
HTML chunk verbatim as long as blank lines separate it, so the two forms coexist
in one file and each construct is handled by whoever handles it best.

What deliberately stays HTML: admonitions, definition lists, tables with
captions, and every inline mark. Carve's ``to_markdown`` renders those too, but
lossily - an admonition becomes a bold paragraph and the container is gone - so
converting the whole page would trade one set of flaws for a worse set.
"""

from __future__ import annotations

import functools
import html
import re

from markdown.util import BLOCK_LEVEL_ELEMENTS
from pygments.lexers import get_lexer_by_name
from pygments.util import ClassNotFound

from .prerender import KROKI_LANGUAGES

__all__ = ["adapt"]

_HEADING_NEXT = re.compile(r"\s*<h[1-6]\b")
_HEADING = re.compile(
    r"[ \t]*<h(?P<level>[1-6])(?P<attrs>[^>]*)>(?P<text>.*?)</h(?P=level)>[ \t]*",
    re.DOTALL,
)
_CODE = re.compile(
    r"[ \t]*<pre(?P<pre_attrs>[^>]*)>"
    r"<code(?P<code_attrs>[^>]*)>(?P<body>.*?)</code></pre>[ \t]*",
    re.DOTALL,
)
_ATTR = re.compile(r"""(?P<name>[-\w:.]+)\s*=\s*"(?P<value>[^"]*)\"""")
_TASK_ITEM = re.compile(r'<li(?P<attrs>[^>]*)>(?P<space>\s*)<input type="checkbox"')
_INJECTED_MARKUP = re.compile(r"<[a-zA-Z/]")
_FIGURE_OPEN = re.compile(r"<figure(?P<attrs>[^>]*)>\s*")
#: Elements whose whitespace is content.
_RAW_TEXT = re.compile(r"(<(?P<tag>pre|textarea)\b[^>]*>)(?P<body>.*?)(</(?P=tag)\s*>)", re.DOTALL)
_BLANK_RUN = re.compile(r"\n{3,}")
#: ``pre`` attributes that become options of the highlighted block.
_CODE_OPTIONS = frozenset({"title", "class", "id", "data-line-start", "data-highlight"})
_FENCE_LANGUAGE = re.compile(r"[\w#.+-]*")
_FENCE_NAME = re.compile(r"[^\s={}\"'&<>]+")
_TAG = re.compile(
    r"<!--.*?-->|<(?P<raw>script|style)\b.*?</(?P=raw)\s*>"
    r"|<(?P<end>/?)(?P<tag>[a-zA-Z][-\w]*)(?:\"[^\"]*\"|'[^']*'|[^'\">])*>",
    re.DOTALL,
)
_VOID = frozenset(
    (
        "area", "base", "br", "col", "embed", "hr", "img",
        "input", "link", "meta", "param", "source", "track", "wbr",
    )
)
#: Heading text in pieces: math, which the theme's own extension wraps, a tag, or text.
_HEADING_PART = re.compile(
    r"(?P<math><span class=\"math\b[^>]*>.*?</span>)|(?P<markup><[^>]*>)|[^<]+", re.DOTALL
)
#: What the inline parsers of the default Markdown extensions react to.
_INLINE = re.compile(
    r"[\\`*{}\[\]$^~]|(?<!\w)_+|_+(?!\w)|={2,}|\+{2,}|:(?=//|[-+\w]+:)|(?<=\bwww)\.|@(?=[-\w]+\.)"
)
#: The same for text, where Markdown also has closing hashes, mentions and symbols.
_TEXT = re.compile(
    r"&#(?:x[0-9a-f]+|[0-9]+);|" + _INLINE.pattern + r"|[#@]|=(?=/=)|\+(?=/-)|\((?=(?:c|r|tm)\))|(?<=\d)/(?=\d)|(?<=\bc)/(?=o\b)"
    r"|(?<=\d)(?:st|nd|rd|th)\b",
    re.IGNORECASE,
)
_IN_TAG = re.compile(r"[\\`$\[\]]|\+{2,}")
_ATTR_NAME = re.compile(r"[^ \t\n={}\"&]+")
_BLANK_EDGE = re.compile(r"\A\n|^[ ]+$|\n\n\Z", re.MULTILINE)
#: Carve's heading permalink; Zensical's ``toc.permalink`` adds its own.
_PERMALINK = re.compile(r'\s*<a\b[^>]*\bclass="(?:[^"]*\s)?permalink(?:\s[^"]*)?"[^>]*>.*?</a>', re.DOTALL)


def _attrs(raw: str) -> dict[str, str]:
    return {m.group("name"): m.group("value") for m in _ATTR.finditer(raw)}


def _figure_attrs(before: str) -> dict[str, str]:
    """The attributes of the ``<figure>`` that opens right before a code block."""
    start = before.rfind("<figure")
    figure = _FIGURE_OPEN.fullmatch(before, start) if start >= 0 else None
    return _attrs(figure.group("attrs")) if figure else {}


def _is_diff(pre_attrs: dict[str, str], figure: dict[str, str]) -> bool:
    """A `{.diff}` class on the `<pre>`, or on the `<figure>` a caption wraps it in."""
    return any("diff" in attrs.get("class", "").split() for attrs in (pre_attrs, figure))


def _code_attrs(pre_attrs: dict[str, str], figure: dict[str, str]) -> dict[str, str]:
    """Include options placed on the figure around a captioned block."""
    merged = dict(pre_attrs)
    for key in ("data-line-start", "data-highlight"):
        if key not in merged and key in figure:
            merged[key] = figure[key]
    if "line-numbers" in figure.get("class", "").split():
        merged["class"] = (merged.get("class", "") + " line-numbers").strip()
    return merged


class _Containers:
    """The HTML elements open at a point of the page, counted as Python-Markdown does.

    Inside one, Python-Markdown passes everything through as text.
    """

    def __init__(self) -> None:
        self._open: list[str] = []

    def feed(self, chunk: str) -> None:
        for match in _TAG.finditer(chunk):
            tag = (match.group("tag") or "").lower()
            if not tag or tag in _VOID or match.group(0).endswith("/>"):
                continue
            if not match.group("end"):
                if self._open or tag in BLOCK_LEVEL_ELEMENTS:
                    self._open.append(tag)
            elif tag in self._open:
                while self._open.pop() != tag:
                    pass

    def __bool__(self) -> bool:
        return bool(self._open)


def _references(match: re.Match[str]) -> str:
    if match.group(0).startswith("&#"):
        return match.group(0)
    return "".join(f"&#{ord(character)};" for character in match.group(0))


def _heading_text(text: str) -> str:
    """The heading's inline HTML, with no character left that Markdown would read."""
    parts = []
    for match in _HEADING_PART.finditer(text):
        if match.group("math"):
            parts.append(match.group(0))
        else:
            sensitive = _IN_TAG if match.group("markup") else _TEXT
            parts.append(sensitive.sub(_references, match.group(0)))
    return "".join(parts)


def _markdown_heading(level: int, text: str, attrs: dict[str, str]) -> str | None:
    """A Markdown heading line, with attr_list carrying the attributes.

    ``None`` when a Markdown line cannot carry the heading.
    """
    text = " ".join(_PERMALINK.sub("", text).split())
    names = [f"#{attrs['id']}"] if attrs.get("id") else []
    names += [f".{name}" for name in attrs.get("class", "").split()]
    if not text or not all(map(_ATTR_NAME.fullmatch, names)):
        return None
    # An underscore at the edge of a name is harmless, unless one that opens
    # emphasis meets another.
    joined = " ".join(["", *names, *attrs])
    read = [match.group(0) for match in _INLINE.finditer(joined)]
    if any(part.strip("_") for part in read) or (len(read) > 1 and re.search(r"\W_", joined)):
        return None
    if any("\n" in value for value in attrs.values()):
        return None
    others = {
        name: _INLINE.sub(_references, value)
        for name, value in attrs.items()
        if name not in ("id", "class")
    }
    inner = (" ".join(names) + _attr_text(others)).strip()
    suffix = f" {{{inner}}}" if inner else ""
    return f"{'#' * level} {_heading_text(text)}{suffix}"


def _attr_text(attrs: dict[str, str]) -> str:
    """Attributes for a tag; the values are still escaped from the engine."""
    return "".join(f' {name}="{value}"' for name, value in attrs.items())


def _is_code(language: str) -> bool:
    """Whether the block is code to highlight rather than input for a fence of the site.

    A diagram such as ``mermaid`` is drawn by a custom fence, which sees the
    block only while it is one.
    """
    if not language or not _FENCE_LANGUAGE.fullmatch(language):
        return True
    return language not in KROKI_LANGUAGES and _has_lexer(language)


@functools.lru_cache(maxsize=256)
def _has_lexer(language: str) -> bool:
    try:
        get_lexer_by_name(language)
    except ClassNotFound:
        return False
    return True


def _markdown_code(pre_attrs: dict[str, str], code_attrs: dict[str, str], body: str) -> str:
    """A fenced block, so the theme highlights it and offers a copy button."""
    language = ""
    for name in code_attrs.get("class", "").split():
        if name.startswith("language-"):
            language = name[len("language-") :]
            break
    if language == "carve":
        # A site that registers the `carve` fence would render the example.
        language = "crv"

    ident = html.unescape(pre_attrs.get("id", ""))
    classes = html.unescape(pre_attrs.get("class", "")).split()
    title = html.unescape(pre_attrs.get("title", ""))
    others = {name: value for name, value in pre_attrs.items() if name not in _CODE_OPTIONS}
    start = pre_attrs.get("data-line-start", "1")
    if not re.fullmatch(r"[1-9][0-9]*", start):
        start = "1"
    numbered = "line-numbers" in classes
    classes = [name for name in classes if name != "line-numbers"]
    highlight = pre_attrs.get("data-highlight", "")
    if not re.fullmatch(r"[1-9][0-9]*(?:-[1-9][0-9]*)?(?:,[1-9][0-9]*(?:-[1-9][0-9]*)?)*", highlight):
        highlight = ""

    source = html.unescape(body).removesuffix("\n")
    is_code = _is_code(language)
    fit_title = "" if re.search(r'["\n\t]', title) else title
    # Zensical draws `mermaid` and highlights any other fence it does not know. The
    # highlighter numbers its line anchors, so a number as id would clash there.
    drawn = language == "mermaid"
    fit_ident = ident if _FENCE_NAME.fullmatch(ident) and (drawn or not ident.isdigit()) else ""
    fit_classes = [name for name in classes if _FENCE_NAME.fullmatch(name)]
    fit_others = {name: value for name, value in others.items() if not re.search(r"[\n\t]", value)}
    if not is_code:
        title, ident, classes, others = fit_title, fit_ident, fit_classes, fit_others
    elif (
        "\t" in source
        or (source and _BLANK_EDGE.search(source + "\n"))
        or not _FENCE_LANGUAGE.fullmatch(language)
        or not all(name.startswith("data-") for name in others)
        or (title, ident, classes, others) != (fit_title, fit_ident, fit_classes, fit_others)
    ):
        extra = {**({"id": pre_attrs["id"]} if ident else {}), **others}
        first = int(start) if numbered else -1
        return _highlighted(source, language, title, first, highlight, classes, extra)

    options = []
    if title:
        # The highlighter escapes a title itself, the diagram does not.
        options.append(f'title="{html.escape(title) if drawn else title}"')
    if numbered:
        options.append(f'linenums="{start}"')
    if highlight:
        options.append(f'hl_lines="{highlight.replace(",", " ")}"')
    # A fence must be longer than any backtick run inside the payload.
    longest = max((len(run) for run in re.findall(r"`+", source)), default=0)
    fence = "`" * max(3, longest + 1)

    head = fence + language
    if ident or classes or others or (options and not is_code):
        names = [f"#{ident}"] if ident else []
        names += [f".{name}" for name in classes]
        inner = " ".join([*names, *options]) + _attr_text(others)
        head = f"{fence}{language or 'text'} {{{inner.strip()}}}"
    elif options:
        head += " " + " ".join(options)
    return f"{head}\n{source}\n{fence}"


def _highlighted(
    source: str,
    language: str,
    title: str,
    first_line: int,
    highlight: str,
    classes: list[str],
    extra: dict[str, str],
) -> str:
    """The HTML the theme's highlighter makes, for a block a fence cannot carry.

    Python-Markdown expands the tabs of a fence before its highlighter sees
    them and drops the blank lines at its edges, and a fence line takes neither
    every attribute nor every title.
    """
    from pymdownx.highlight import Highlight

    lines: list[int] = []
    count = source.count("\n") + 1
    for part in highlight.split(",") if highlight else ():
        ends = [int(value) for value in part.split("-")]
        lines.extend(range(ends[0], min(ends[-1], count) + 1))
    language = language if language and _has_lexer(language) else "text"
    # The way to keep blank edges that every supported release of the package has.
    keep = [{"name": language, "lang": language, "options": {"stripnl": False}}]
    block = Highlight(None, pygments_lang_class=True, extend_pygments_lang=keep).highlight(
        source + "\n",
        language,
        title=title or None,
        linestart=first_line,
        hl_lines=lines,
        classes=[html.escape(name) for name in classes],
    )
    return _shield(block.replace("<div", f"<div{_attr_text(extra)}", 1))


def _shield(text: str) -> str:
    """Character references for what Python-Markdown rewrites even in raw HTML.

    It turns a tab into spaces, empties a line of spaces, and reads a line of
    backticks or tildes as a fence.
    """
    text = text.replace("\t", "&#9;").replace("```", "&#96;" * 3).replace("~~~", "&#126;" * 3)
    return re.sub(r"^ (?= *$)", "&#32;", text, flags=re.MULTILINE)


_DIFF_LINE_CLASS = {"+": "line diff add", "-": "line diff remove", " ": "line"}


def _html_diff(pre_attrs: dict[str, str], code_attrs: dict[str, str], body: str) -> str:
    """Present a `{.diff}` fence as HTML with the carve-grammars class contract.

    Carve leaves each line's leading ``+``/``-``/space as text; here it becomes a
    ``diff-marker`` span plus an add/remove line class, so the theme's own CSS (or
    the user's - see the README) can render the diff. Highlighting is forfeited,
    like the injected-markup branch: the theme's Pygments pipeline runs only on a
    Markdown fence, which cannot carry the per-line markers.
    """
    pre_class = (pre_attrs.get("class", "") + " has-diff").strip()
    others = {name: value for name, value in pre_attrs.items() if name != "class"}
    pre_open = f'<pre class="{pre_class}"{_attr_text(others)}>'
    code_class = code_attrs.get("class", "")
    code = body[:-1] if body.endswith("\n") else body
    lines = []
    for line in code.split("\n"):
        marker = line[0] if line and line[0] in "+- " else ""
        rest = line[1:] if marker else line
        line_class = _DIFF_LINE_CLASS.get(marker, "line")
        marker_span = f'<span class="diff-marker">{html.escape(marker)}</span>' if marker else ""
        lines.append(f'<span class="{line_class}">{marker_span}{rest}</span>')
    code_attr = f' class="{code_class}"' if code_class else ""
    return f"\n\n{pre_open}<code{code_attr}>" + "\n".join(lines) + "</code></pre>\n\n"


def _dedent(chunk: str) -> str:
    """Left-align an HTML chunk that used to sit inside a `<section>`.

    Carve indents by container depth, and Python-Markdown reads a four-space
    indent as a code block - so a `<dl>` nested two sections deep becomes a code
    block showing its own open tag. Whitespace between HTML tags is
    insignificant, so every line is left-aligned rather than shifted by a common
    amount: a chunk can open at column 0 and still hold deeper lines, which is
    exactly the case a common-prefix dedent misses.

    `<pre>` and `<textarea>` are the exceptions, because in a raw-text element
    the whitespace IS the content. Carve emits neither from its own constructs,
    but a ```=html raw block can carry either straight through.
    """
    out: list[str] = []
    depth = 0
    for line in chunk.split("\n"):
        out.append(line if depth else line.lstrip(" "))
        for tag in ("pre", "textarea"):
            depth += len(re.findall(rf"<{tag}\b", line))
            depth -= len(re.findall(rf"</{tag}\s*>", line))
        depth = max(0, depth)
    return "\n".join(out)


def _style_task_item(match: re.Match[str]) -> str:
    attrs = match.group("attrs")
    if 'class="' in attrs:
        attrs = attrs.replace('class="', 'class="task-list-item ', 1)
    else:
        attrs = f' class="task-list-item"{attrs}'
    return f'<li{attrs}>{match.group("space")}<input type="checkbox"'


def _html_chunk(chunk: str) -> str:
    """Carve's own HTML, ready to stand between Markdown lines."""
    chunk = _dedent(chunk)
    # The theme styles a task list by class; without them the bullet marker
    # shows next to the checkbox.
    if _TASK_ITEM.search(chunk):
        chunk = _TASK_ITEM.sub(_style_task_item, chunk)
        chunk = re.sub(
            r"<ul>(\s*<li class=\"task-list-item\")", r'<ul class="task-list">\1', chunk
        )
    pieces: list[str] = []
    position = 0
    for match in _RAW_TEXT.finditer(chunk):
        pieces.append(_BLANK_RUN.sub("\n\n", chunk[position : match.start("body")]))
        pieces.append(_shield(match.group("body")))
        position = match.end("body")
    pieces.append(_BLANK_RUN.sub("\n\n", chunk[position:]))
    return "".join(pieces).strip("\n")


def adapt(carve_html: str) -> str:
    """Rewrite Carve's HTML into the hybrid page body."""
    out = carve_html
    containers = _Containers()
    # Whether each open section gave its id to a Markdown heading and was dropped.
    dropped: list[bool] = []
    heading_id = ""

    # The section around a heading is dropped rather than kept: it carries the
    # heading's id, which moves onto the heading itself, and a Markdown heading
    # cannot live inside a raw HTML block anyway - Python-Markdown would pass it
    # through as text. Any other section stays, and so does a heading inside a
    # list item, a quote or an admonition.
    blocks: list[str] = []
    pending: list[str] = []

    def add_markdown(text: str) -> None:
        """Blank lines on both sides, so Python-Markdown sees a new block."""
        blocks.extend((_html_chunk("".join(pending)), text.strip("\n")))
        pending.clear()

    position = 0
    pattern = re.compile(
        "|".join(
            (
                r"(?P<opaque><!--.*?-->|(?i:<(?P<opaque_tag>script|style)(?=[\s>]).*?</(?P=opaque_tag)\s*>))",
                r"(?P<section><section\b[^>]*>)",
                r"(?P<section_end></section>)",
                _HEADING.pattern,
                _CODE.pattern,
                # Any other tag is one step, so nothing inside its quotes is read.
                r"""(?P<other></?[a-zA-Z](?:[^>"']|"[^"]*"|'[^']*')*>)""",
            )
        ),
        re.DOTALL,
    )
    for match in pattern.finditer(out):
        if match.group("other"):
            continue
        before = out[position : match.start()]
        pending.append(before)
        position = match.end()
        containers.feed(before)
        if match.group("opaque"):
            pending.append(match.group(0))
        elif match.group("section"):
            attrs = _attrs(match.group("section"))
            dropped.append(
                not containers and set(attrs) == {"id"} and bool(_HEADING_NEXT.match(out, position))
            )
            if dropped[-1]:
                heading_id = attrs["id"]
            else:
                containers.feed(match.group(0))
                pending.append(match.group(0))
        elif match.group("section_end"):
            if not dropped or not dropped.pop():
                containers.feed(match.group(0))
                pending.append(match.group(0))
        elif match.group("level"):
            if containers:
                pending.append(match.group(0))
                continue
            attrs = _attrs(match.group("attrs"))
            if heading_id:
                attrs = {"id": heading_id, **attrs}
                heading_id = ""
            level, text = match.group("level", "text")
            heading = _markdown_heading(int(level), text, attrs)
            if heading is None:
                pending.append(f"<h{level}{_attr_text(attrs)}>{text}</h{level}>")
            else:
                add_markdown(heading)
        else:
            body = match.group("body")
            figure = _figure_attrs(before)
            pre_attrs = _code_attrs(_attrs(match.group("pre_attrs")), figure)
            code_attrs = _attrs(match.group("code_attrs"))
            if _INJECTED_MARKUP.search(body):
                # An extension has already put ELEMENTS inside this code block -
                # code callouts do exactly that, emitting `<b class="callout">`
                # around the marker. Carve escapes a source `<` to `&lt;`, so a
                # literal tag here can only be injected markup. Handing it to
                # Markdown as a fence would print those tags as text, so the
                # block stays HTML and forfeits the theme's highlighting, which
                # is the cheaper of the two losses.
                pending.append(match.group(0))
            elif _is_diff(pre_attrs, figure):
                # A `{.diff}` fence carries per-line +/-/space markers a Markdown
                # fence cannot express; present it as HTML instead. With a caption
                # the class sits on the enclosing figure (markup-carve/carve#2370).
                pending.append(_html_diff(pre_attrs, code_attrs, body))
            else:
                add_markdown(_markdown_code(pre_attrs, code_attrs, body))
    pending.append(out[position:])
    blocks.append(_html_chunk("".join(pending)))
    return "\n\n".join(filter(None, blocks)) + "\n"
