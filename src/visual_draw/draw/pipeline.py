"""One figure on one target: compile → SVG → PNG (→ JPEG for the device) → checks, drawn twice to prove it repeats."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Literal

from visual_draw.draw.checks import Check, check
from visual_draw.draw.compile import compile_scene
from visual_draw.draw.node import WorkerError
from visual_draw.draw.render import to_jpeg, to_png, to_svgs
from visual_draw.draw.sequence import DoesNotFit
from visual_draw.draw.spec import SceneSpec
from visual_draw.theme import Theme

TargetName = Literal["web", "device"]


@dataclass
class Drawn:
    target: TargetName
    svg: str = ""
    png: bytes = b""
    jpeg: bytes = b""
    checks: list[Check] = field(default_factory=list)
    engine: str = ""
    rows: int = 0
    solver_ms: float = 0
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error and all(c.ok for c in self.checks)

    @property
    def problems(self) -> list[str]:
        return ([f"layout: {self.error}"] if self.error else []) + [c.name for c in self.checks if not c.ok]


def _once(spec: SceneSpec, name: TargetName, theme: Theme) -> Drawn:
    target = theme.targets[name]
    try:
        scene = compile_scene(spec, target, theme)
        svg, bare = to_svgs(scene, target, theme)
    except (DoesNotFit, WorkerError) as exc:
        return Drawn(name, error=str(exc)[:500])
    png = to_png(svg, theme)
    jpeg = to_jpeg(png, target) if "jpeg" in target.formats else b""
    checks = check(scene, target, to_png(bare, theme))
    return Drawn(name, svg, png, jpeg, checks, scene.engine, scene.rows, scene.solver_ms)


def draw(spec: SceneSpec, name: TargetName, theme: Theme) -> Drawn:
    first = _once(spec, name, theme)
    if first.error:
        return first
    again = _once(spec, name, theme)
    digest = lambda d: hashlib.sha256(d.png + d.jpeg).hexdigest()  # noqa: E731
    same = digest(first) == digest(again)
    first.checks.append(Check("repeatable", same, "drawn twice, same bytes" if same else "drawn twice, the bytes differ"))
    return first
