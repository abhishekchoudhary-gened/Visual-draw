"""Which route a figure takes: ``draw`` (redrawn from its scene spec), ``cutout`` (cut out of its page and repainted) or
``crop`` (the textbook's own picture).

The model chooses first. Code then tries that route and falls down the ladder, draw → cutout → crop, **for each screen
on its own**: the web picture (what the portal shows and partners review) and the device picture each take the first
route that passes every check on that screen. The device never holds the portal back: a figure with a web picture is
done, and its device picture is ``ready`` (one page), ``pages`` (readable over a few), or ``web only`` (no route gives
the small screen a readable picture, so the device skips the figure rather than show unreadable words). A cutout is tried only when the picture can be cut out cleanly (``feasible``), and
crop, last, always gives a picture. Falling back never calls the model again: a cutout reached by falling back has no
callouts, since only a ``cutout`` answer names them.

A reviewer can choose the route instead. Then that route alone is tried, with no fallback and no feasibility gate, and
the figure shows how it fares, failing checks included.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from visual_draw.boxes import move_point, move_region, reference_box, tight_box
from visual_draw.draw.cutout import feasible
from visual_draw.draw.pipeline import Drawn, draw
from visual_draw.draw.spec import NEEDS_PICTURE, Cards, Crop, Cutout, CutoutCallout, MindMap, Panels, SceneSpec, SpecReply
from visual_draw.results import save_drawn
from visual_draw.runs import Attempt, TargetResult
from visual_draw.theme import Theme

Route = Literal["draw", "cutout", "crop"]
ROUTES: tuple[Route, ...] = ("draw", "cutout", "crop")
TARGETS = ("web", "device")


DeviceStatus = Literal["ready", "pages", "web only"]


@dataclass
class Chosen:
    route: Route | None
    """The web picture's route; None when the only route asked for could not even be tried."""
    spec: SceneSpec | None
    results: dict[str, TargetResult]
    attempts: list[Attempt]
    device_route: Route | None = None
    """The device picture's route, which may be further down the ladder than the web's."""
    device_spec: SceneSpec | None = None
    device_status: DeviceStatus = "web only"


def device_status(result: TargetResult | None) -> DeviceStatus:
    if result is None or not result.ok:
        return "web only"
    return "pages" if len(result.pages) > 1 else "ready"


def ladder(decision: Route, forced: Route | None = None) -> tuple[Route, ...]:
    """The routes to try, in order: the reviewer's alone, else the model's and every one below it."""
    return (forced,) if forced else ROUTES[ROUTES.index(decision):]


def with_picture(figure, crops: list[dict], picture: Path):
    """A drawn figure that cuts parts out of the picture, given its path and its regions moved from the picture the
    model saw (the padded reference crop) to the one cut from (the tight crop); None when it has more than one crop,
    whose regions cannot be placed in one picture. Any other figure as it is."""
    if isinstance(figure, Panels):
        panels = [p.model_copy(update={"figure": with_picture(p.figure, crops, picture)}) for p in figure.panels]
        return None if any(p.figure is None for p in panels) else figure.model_copy(update={"panels": tuple(panels)})
    if not isinstance(figure, NEEDS_PICTURE):
        return figure
    if len(crops) != 1:
        return None
    box = tuple(crops[0]["box"])
    move = lambda region: move_region(region, reference_box(box), tight_box(box))  # noqa: E731
    if isinstance(figure, MindMap):
        return figure.model_copy(update={"image": str(picture),
                                         "picture": move(figure.picture) if figure.picture else None})
    assert isinstance(figure, Cards)
    cards = tuple(card.model_copy(update={"picture": move(card.picture)}) for card in figure.cards)
    return figure.model_copy(update={"image": str(picture), "cards": cards})


def callouts_for(reply: SpecReply, crops: list[dict]) -> tuple[list[CutoutCallout], int]:
    """The model's callouts moved from the picture it saw (the padded reference crop) to the one cut out (the tight
    crop), and how many fell outside it. Only a cutout answer for a single crop has any."""
    if reply.decision != "cutout" or len(crops) != 1:
        return [], len(reply.callouts)
    box = tuple(crops[0]["box"])
    kept = []
    for co in reply.callouts:
        at = move_point(co.at, reference_box(box), tight_box(box))
        if at is not None:
            kept.append(CutoutCallout(text=co.text, at=at))
    return kept, len(reply.callouts) - len(kept)


def choose(
    reply: SpecReply, crops: list[dict], picture: Path, base: dict, fig_dir: Path, data_dir: Path, theme: Theme,
    forced: Route | None = None, sharp: Path | None = None,
) -> Chosen:
    """Try each route of the ladder on both screens; keep the first that passes every check, else the last tried.
    ``base`` holds the spec's id, title, caption and source; ``picture`` is the textbook's picture (the tight crop, or
    the group's crops side by side); ``sharp``, the same picture rendered again from the PDF at a higher resolution,
    which a cutout traces when there is one."""
    routes = ladder(reply.decision, forced)
    attempts: list[Attempt] = []
    kept: dict[str, tuple[Route, SceneSpec, Drawn]] = {}  # screen -> the first route that passed there
    tried: dict[str, tuple[Route, SceneSpec, Drawn]] = {}  # screen -> the last route tried there
    for route in routes:
        screens = [t for t in TARGETS if t not in kept]
        if not screens:
            break
        note = ""
        started = time.perf_counter()
        took = lambda: round(time.perf_counter() - started, 3)  # noqa: E731, B023  # read inside this iteration
        if route == "draw":
            if reply.figure is None:
                attempts.append(Attempt(route=route, ok=False, why="the model wrote no figure to draw", seconds=took()))
                continue
            figure = with_picture(reply.figure, crops, picture)
            if figure is None:
                attempts.append(Attempt(route=route, ok=False, seconds=took(),
                                        why="its parts are in more than one picture: it cannot be cut from one"))
                continue
        elif route == "cutout":
            cut = sharp or picture
            check = feasible(cut.read_bytes())
            if not check.ok and not forced:
                attempts.append(Attempt(route=route, ok=False, why=f"cannot be cut out: {check.reason}", seconds=took()))
                continue
            callouts, dropped = callouts_for(reply, crops)
            note = f" ({dropped} callout{'s' if dropped != 1 else ''} fell outside the picture)" if dropped else ""
            figure = Cutout(image=str(cut), callouts=tuple(callouts))
        else:
            figure = Crop(image=str(picture), has_text=reply.has_text)
        spec = SceneSpec(**base, figure=figure)
        drawn = {t: draw(spec, t, theme, verify=False) for t in screens}
        for t, d in drawn.items():
            tried[t] = (route, spec, d)
            if d.ok:
                kept[t] = (route, spec, d)
        ok = all(d.ok for d in drawn.values())
        why = "; ".join(f"{t}: {'passed' if d.ok else ', '.join(d.problems)}" for t, d in drawn.items())
        attempts.append(Attempt(route=route, ok=ok, why=why + note, seconds=took()))
    shown = {t: kept.get(t) or tried.get(t) for t in TARGETS}
    if shown["web"] is None:
        return Chosen(None, None, {}, attempts)
    results = {t: save_drawn(v[2], fig_dir, data_dir) for t, v in shown.items() if v is not None}
    device = shown["device"]
    return Chosen(
        route=shown["web"][0], spec=shown["web"][1], results=results, attempts=attempts,
        device_route=device[0] if device else None, device_spec=device[1] if device else None,
        device_status=device_status(results.get("device")),
    )
