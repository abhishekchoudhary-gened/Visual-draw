"""The compiler: a scene spec and a target in, a laid-out scene out. The frame (title, caption) is shared; the figure's
kind picks its layout engine. No kind or figure is special-cased beyond this dispatch.
"""

from __future__ import annotations

from visual_draw.draw.crop import compile_crop
from visual_draw.draw.diagram import compile_diagram
from visual_draw.draw.scene import Scene, frame
from visual_draw.draw.sequence import compile_sequence
from visual_draw.draw.spec import Crop, Diagram, SceneSpec, Sequence, Structure
from visual_draw.draw.structure import compile_structure
from visual_draw.theme import Target, Theme


def compile_scene(spec: SceneSpec, target: Target, theme: Theme) -> Scene:
    fr = frame(spec.title, spec.caption, target)
    scene = Scene(target.width, target.height, texts=list(fr.texts))
    match spec.figure:
        case Sequence() as fig:
            compile_sequence(fig, fr, target, theme, scene)
        case Structure() as fig:
            compile_structure(fig, fr, target, theme, scene)
        case Diagram() as fig:
            compile_diagram(fig, fr, target, theme, scene)
        case Crop() as fig:
            compile_crop(fig, fr, target, theme, scene)
    return scene
