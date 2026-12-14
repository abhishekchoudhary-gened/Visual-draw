"""One figure on one target: layout → SVG → PNG (→ JPEG for the device) → checks, drawn twice to prove it repeats."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from visual_draw.draw.checks import Check, check
from visual_draw.draw.layout import Engine, LayoutError, layout
from visual_draw.draw.render import to_jpeg, to_png, to_svg
from visual_draw.draw.spec import FigureSpec
from visual_draw.theme import Theme

TargetName = Literal["web", "device"]


@dataclass
class Drawn:
    target: TargetName
    svg: str = ""
    png: bytes = b""
    jpeg: bytes = b""
    checks: list[Check] = field(default_factory=list)
    rows: int = 0
    solver_ms: float = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and all(c.ok for c in self.checks)

    @property
    def problems(self) -> list[str]:
        return ([f"layout: {self.error}"] if self.error else []) + [c.name for c in self.checks if not c.ok]


def _once(spec: FigureSpec, name: TargetName, theme: Theme, engine: Engine) -> Drawn:
    target = theme.targets[name]
    try:
        lay = layout(spec, target, theme, engine)
    except LayoutError as exc:
        return Drawn(name, error=str(exc)[:500])
    svg = to_svg(lay, target, theme)
    png = to_png(svg, theme)
    jpeg = to_jpeg(png, target) if "jpeg" in target.formats else b""
    return Drawn(name, svg, png, jpeg, check(lay, target), lay.rows, lay.solver_ms)


def draw(spec: FigureSpec, name: TargetName, theme: Theme, engine: Engine = "grid") -> Drawn:
    first = _once(spec, name, theme, engine)
    if first.error:
        return first
    again = _once(spec, name, theme, engine)
    digest = lambda d: hashlib.sha256(d.png + d.jpeg).hexdigest()  # noqa: E731
    same = digest(first) == digest(again)
    first.checks.append(
        Check("repeatable", same, "drawn twice, same bytes" if same else "drawn twice, the bytes differ")
    )
    return first
