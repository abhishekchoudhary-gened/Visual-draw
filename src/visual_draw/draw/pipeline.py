"""One figure on one target: compile → SVG → PNG (→ JPEG for the device) → checks; drawn twice to prove it repeats when
``verify`` (tests, examples and the showcase do; a chapter run draws once, since the code is proven to repeat).
A figure is usually one picture; panels that do not fit a screen readably are several (pages), each checked."""

from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass, field
from typing import Literal

from visual_draw.draw.checks import Check, check
from visual_draw.draw.compile import compile_scenes
from visual_draw.draw.node import WorkerError
from visual_draw.draw.render import to_jpeg, to_png, to_svgs
from visual_draw.draw.sequence import DoesNotFit
from visual_draw.draw.spec import SceneSpec
from visual_draw.theme import Theme

TargetName = Literal["web", "device"]


@dataclass
class Page:
    svg: str
    png: bytes
    jpeg: bytes
    checks: list[Check]


@dataclass
class Drawn:
    target: TargetName
    pages: list[Page] = field(default_factory=list)
    engine: str = ""
    rows: int = 0
    solver_ms: float = 0
    error: str = ""
    repeatable: Check | None = None
    look: dict[str, str | int | float] | None = None
    """What its colour and outline came to (``Scene.look``)."""
    seconds: float = 0.0
    """Wall-clock time to lay it out, render and check it (both draws when verified)."""

    @property
    def svg(self) -> str:
        return self.pages[0].svg if self.pages else ""

    @property
    def png(self) -> bytes:
        return self.pages[0].png if self.pages else b""

    @property
    def jpeg(self) -> bytes:
        return self.pages[0].jpeg if self.pages else b""

    @property
    def checks(self) -> list[Check]:
        """Each check once, across every page: it passes only if it passes on all of them."""
        merged: dict[str, Check] = {}
        for page in self.pages:
            for c in page.checks:
                if c.name not in merged or (merged[c.name].ok and not c.ok):
                    prefix = f"page {self.pages.index(page) + 1}: " if len(self.pages) > 1 and not c.ok else ""
                    merged[c.name] = Check(c.name, c.ok, prefix + c.detail)
        return [*merged.values(), *([self.repeatable] if self.repeatable else [])]

    @property
    def ok(self) -> bool:
        return not self.error and all(c.ok for c in self.checks)

    @property
    def problems(self) -> list[str]:
        return ([f"layout: {self.error}"] if self.error else []) + [c.name for c in self.checks if not c.ok]


def _once(spec: SceneSpec, name: TargetName, theme: Theme) -> Drawn:
    target = theme.targets[name]
    try:
        scenes = compile_scenes(spec, target, theme)
        rendered = [(scene, *to_svgs(scene, target, theme)) for scene in scenes]
    except (DoesNotFit, WorkerError) as exc:
        return Drawn(name, error=str(exc)[:500])
    pages = []
    for scene, svg, bare in rendered:
        png = to_png(svg, theme)
        jpeg = to_jpeg(png, target) if "jpeg" in target.formats else b""
        pages.append(Page(svg, png, jpeg, check(scene, target, to_png(bare, theme))))
    first = scenes[0]
    engine = first.engine if len(scenes) == 1 else f"{len(scenes)} pages, {first.engine.split(', ', 1)[1]}"
    return Drawn(name, pages, engine, first.rows, sum(s.solver_ms for s in scenes), look=first.look)


def draw(spec: SceneSpec, name: TargetName, theme: Theme, verify: bool = True) -> Drawn:
    started = time.perf_counter()
    first = _once(spec, name, theme)
    first.seconds = round(time.perf_counter() - started, 3)
    if first.error or not verify:
        return first
    again = _once(spec, name, theme)
    digest = lambda d: hashlib.sha256(b"".join(p.png + p.jpeg for p in d.pages)).hexdigest()  # noqa: E731
    same = digest(first) == digest(again)
    first.repeatable = Check("repeatable", same, "drawn twice, same bytes" if same else "drawn twice, the bytes differ")
    first.seconds = round(time.perf_counter() - started, 3)
    return first
