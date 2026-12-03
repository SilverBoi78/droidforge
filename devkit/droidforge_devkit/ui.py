"""Reading what's on screen (uiautomator's XML dump) and finding elements to tap.

Coordinates: the agent sees scaled-down screenshots, so every coordinate the dev
kit shows or accepts is in *screenshot pixels* (the last screenshot taken). The
kit converts them to real screen pixels with the screenshot's scale.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

# Android's permission dialogs ("Allow camera?") run in these packages. Our app opens them,
# so the agent may read and tap them too.
PERMISSION_PACKAGES = frozenset({"com.google.android.permissioncontroller", "com.android.permissioncontroller"})

BOUNDS_RE = re.compile(r"\[(-?\d+),(-?\d+)\]\[(-?\d+),(-?\d+)\]")
MAX_TEXT = 80


class UiError(Exception):
    """The screen's elements couldn't be read."""


@dataclass
class Element:
    cls: str
    text: str
    desc: str
    rid: str  # resource id without the "package:id/" prefix
    package: str
    bounds: tuple[int, int, int, int]  # left, top, right, bottom in screen pixels
    flags: list[str] = field(default_factory=list)

    @property
    def center(self) -> tuple[int, int]:
        left, top, right, bottom = self.bounds
        return (left + right) // 2, (top + bottom) // 2

    @property
    def size(self) -> tuple[int, int]:
        left, top, right, bottom = self.bounds
        return right - left, bottom - top

    @property
    def editable(self) -> bool:
        return "EditText" in self.cls or "AutoCompleteTextView" in self.cls

    def interesting(self) -> bool:
        """Worth showing to the agent: has a label, or can be interacted with."""
        if self.size[0] <= 0 or self.size[1] <= 0:
            return False
        return bool(self.text or self.desc or self.rid or self.editable or set(self.flags) & {
            "clickable", "long-clickable", "scrollable", "checkable"})

    def label(self) -> str:
        parts = [self.cls.rsplit(".", 1)[-1] or "View"]
        if self.text or self.editable:
            parts.append(_quote(self.text))
        if self.desc:
            parts.append(f"desc={_quote(self.desc)}")
        if self.rid:
            parts.append(f"id={self.rid}")
        return " ".join(parts)


def _quote(s: str) -> str:
    s = " ".join(s.split())
    if len(s) > MAX_TEXT:
        s = s[: MAX_TEXT - 1] + "…"
    return f'"{s}"'


def parse(xml: str) -> list[Element]:
    """All nodes of a `uiautomator dump`, in screen order (parents before children)."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise UiError(f"Couldn't read the screen's elements (bad XML: {e}).") from e
    elements: list[Element] = []
    for node in root.iter("node"):
        a = node.attrib
        m = BOUNDS_RE.fullmatch(a.get("bounds", ""))
        if not m:
            continue
        flags = [name for name in ("clickable", "long-clickable", "scrollable", "checkable", "focused", "selected")
                 if a.get(name) == "true"]
        if a.get("checkable") == "true":
            flags.append("checked" if a.get("checked") == "true" else "not checked")
        if a.get("enabled") == "false":
            flags.append("disabled")
        if a.get("password") == "true":
            flags.append("password")
        elements.append(Element(
            cls=a.get("class", ""),
            text=a.get("text", ""),
            desc=a.get("content-desc", ""),
            rid=a.get("resource-id", "").split(":id/")[-1],
            package=a.get("package", ""),
            bounds=tuple(int(v) for v in m.groups()),  # type: ignore[arg-type]
            flags=flags,
        ))
    return elements


def visible_to_agent(elements: list[Element], package: str) -> list[Element]:
    """Only our app's elements (and permission dialogs): other apps on screen stay private."""
    allowed = {package} | PERMISSION_PACKAGES
    return [e for e in elements if e.package in allowed]


def app_bounds(elements: list[Element], package: str) -> tuple[int, int, int, int] | None:
    """The area of the screen our app covers (its outermost element)."""
    for e in elements:
        if e.package == package and e.size[0] > 0 and e.size[1] > 0:
            return e.bounds
    return None


def to_image(value: int, scale: float) -> int:
    return round(value * scale)


def to_screen(value: float, scale: float) -> int:
    return round(value / scale)


def describe(elements: list[Element], scale: float, limit: int = 150) -> list[str]:
    """One line per interesting element, with its center and size in screenshot pixels."""
    lines = []
    shown = [e for e in elements if e.interesting()]
    for i, e in enumerate(shown[:limit], 1):
        x, y = (to_image(v, scale) for v in e.center)
        w, h = (to_image(v, scale) for v in e.size)
        flags = f" [{', '.join(e.flags)}]" if e.flags else ""
        lines.append(f"{i}. {e.label()} at ({x}, {y}) size {w}x{h}{flags}")
    if len(shown) > limit:
        lines.append(f"(… {len(shown) - limit} more not shown)")
    return lines


def _norm(s: str) -> str:
    return " ".join(s.split()).casefold()


def find(elements: list[Element], query: str) -> list[Element]:
    """Elements whose text, description or id matches `query` (exact first, then 'contains').

    If several match exactly but only one of them can be clicked, that one wins.
    """
    q = _norm(query)
    if not q:
        return []
    candidates = [e for e in elements if e.size[0] > 0 and e.size[1] > 0]
    exact = [e for e in candidates if q in (_norm(e.text), _norm(e.desc), _norm(e.rid))]
    matches = exact or [e for e in candidates if q in _norm(e.text) or q in _norm(e.desc)]
    if len(matches) > 1:
        clickable = [e for e in matches if "clickable" in e.flags]
        if len(clickable) == 1:
            return clickable
    return matches
