"""The compiler: a scene spec and a target in, laid-out scenes out. The frame (title, caption) is shared; the figure's
kind picks its layout engine. Panels that cannot all be shown readably on a screen become one scene per panel (pages).
"""

from __future__ import annotations

from visual_draw.draw.cards import compile_cards
from visual_draw.draw.crop import compile_crop, zoomed_pages
from visual_draw.draw.cutout_layout import compile_cutout
from visual_draw.draw.diagram import compile_diagram
from visual_draw.draw.mindmap import compile_mind_map
from visual_draw.draw.panels import compile_panels
from visual_draw.draw.scene import Frame, Scene, frame
from visual_draw.draw.sequence import DoesNotFit, compile_sequence
from visual_draw.draw.spec import Cards, Crop, Cutout, Diagram, MindMap, Panels, SceneSpec, Sequence, Structure, TextBlock
from visual_draw.draw.structure import compile_structure
from visual_draw.draw.words import compile_text_box
from visual_draw.theme import Target, Theme


def _compile_one(fig, fr: Frame, target: Target, theme: Theme, scene: Scene) -> None:
    match fig:
        case Sequence():
            compile_sequence(fig, fr, target, theme, scene)
        case Structure():
            compile_structure(fig, fr, target, theme, scene)
        case Diagram():
            compile_diagram(fig, fr, target, theme, scene)
        case Panels():
            compile_panels(fig, fr, target, theme, scene, _compile_one)
        case TextBlock():
            compile_text_box(fig, fr, target, theme, scene)
        case MindMap():
            compile_mind_map(fig, fr, target, theme, scene)
        case Cards():
            compile_cards(fig, fr, target, theme, scene)
        case Cutout():
            compile_cutout(fig, fr, target, theme, scene)
        case Crop():
            compile_crop(fig, fr, target, theme, scene)


def _scene(title: str, caption: str | None, fig, target: Target, theme: Theme) -> Scene:
    fr = frame(title, caption, target)
    scene = Scene(target.width, target.height, texts=list(fr.texts))
    _compile_one(fig, fr, target, theme, scene)
    return scene


def _readable(scene: Scene, target: Target) -> bool:
    small = (scene.smallest_shape_px or target.min_shape_px) < target.min_shape_px or (
        scene.smallest_unit_px or target.min_unit_px) < target.min_unit_px
    tiny_text = any(t.text.size_px < target.min_font_px for t in scene.texts)
    return not small and not tiny_text


def _mind_map_pages(spec: SceneSpec, target: Target, theme: Theme) -> list[Scene]:
    """A mind map whose words do not fit one screen readably, over two or three pages: each the same centre with its
    share of the boxes, in order, titled with its place ("1 of 2"). Every word is still shown."""
    fig = spec.figure
    for pages in (2, 3):
        per = -(-len(fig.branches) // pages)
        parts = [fig.branches[i:i + per] for i in range(0, len(fig.branches), per)]
        try:
            scenes = [_scene(spec.title, f"{spec.title}, {i} of {len(parts)}",
                             fig.model_copy(update={"branches": part}), target, theme)
                      for i, part in enumerate(parts, start=1)]
        except DoesNotFit:
            continue
        for i, page in enumerate(scenes, start=1):
            page.engine = f"mind map: page {i} of {len(scenes)}, {page.engine.removeprefix('mind map (')}".rstrip(")")
        return scenes
    raise DoesNotFit("the mind map's words cannot be set at a readable size on this screen, even over three pages")


def compile_scenes(spec: SceneSpec, target: Target, theme: Theme) -> list[Scene]:
    """One scene, or for panels that do not fit readably, one per panel, titled with its place ("2 of 5"); a mind map
    that does not fit, over a few pages (``_mind_map_pages``); a crop whose printed words would be too small, zoomed
    over a few pages (``crop.zoomed_pages``)."""
    if isinstance(spec.figure, MindMap):
        try:
            return [_scene(spec.title, spec.caption, spec.figure, target, theme)]
        except DoesNotFit:
            return _mind_map_pages(spec, target, theme)
    if isinstance(spec.figure, Crop):
        whole = _scene(spec.title, spec.caption, spec.figure, target, theme)
        too_small = whole.picture_text_px is not None and whole.picture_text_px < target.picture_text_px
        if too_small and target.zoom_pages:
            return zoomed_pages(spec.figure, spec.title, target) or [whole]  # no readable pages: it fails its check
        return [whole]
    if not isinstance(spec.figure, Panels):
        return [_scene(spec.title, spec.caption, spec.figure, target, theme)]
    try:
        whole = _scene(spec.title, spec.caption, spec.figure, target, theme)
        if _readable(whole, target):
            return [whole]
    except DoesNotFit:
        pass
    n = len(spec.figure.panels)
    pages = []
    for i, panel in enumerate(spec.figure.panels, start=1):
        title = panel.label or spec.title
        page = _scene(title, f"{spec.title}, {i} of {n}", panel.figure, target, theme)
        page.engine = f"panels: page {i} of {n}, {page.engine}"
        pages.append(page)
    return pages
