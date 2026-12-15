// Paint worker: the crayon look. Reads one job on stdin:
//   { "style": { "roughness": 1, "fillStyle": "hachure", "hachureGap": 8, "seed": 7 },
//     "prims": [{ "kind": "polygon" | "path" | "curve" | "circle" | "rect", "points"?, "centre"?, "r"?, "x"?, "y"?,
//                 "w"?, "h"?, "stroke": "#hex" | null, "fill": "#hex" | null, "width": 2, "rough": true }] }
// and writes, for each prim in order, the SVG paths rough.js made for it:
//   { "ok": true, "paths": [[{ "d": "...", "stroke": "#hex", "strokeWidth": 2, "fill": "#hex" | "none" }], ...] }
// rough.js's generator needs no DOM. Every prim gets its own seed (style.seed + its index): the same job always
// gives the same paths.

import rough from "roughjs";

const read = async () => {
  let data = "";
  for await (const chunk of process.stdin) data += chunk;
  return JSON.parse(data);
};

const main = async () => {
  const { style, prims } = await read();
  const gen = rough.generator();
  const paths = prims.map((p, i) => {
    const opts = {
      seed: style.seed + i,
      roughness: p.rough === false ? 0 : style.roughness,
      bowing: p.rough === false ? 0 : 1,
      stroke: p.stroke ?? "none",
      strokeWidth: p.width,
      fill: p.fill ?? undefined,
      fillStyle: p.fillStyle ?? style.fillStyle,
      hachureGap: style.hachureGap,
      fillWeight: p.width * 0.6,
      preserveVertices: true,
      disableMultiStroke: style.roughness < 0.6,
    };
    let drawable;
    switch (p.kind) {
      case "polygon": drawable = gen.polygon(p.points, opts); break;
      case "path": drawable = gen.linearPath(p.points, opts); break;
      case "curve": drawable = gen.curve(p.points, opts); break;
      case "circle": drawable = gen.circle(p.centre[0], p.centre[1], p.r * 2, opts); break;
      case "rect": drawable = gen.rectangle(p.x, p.y, p.w, p.h, opts); break;
      default: throw new Error(`unknown prim kind ${p.kind}`);
    }
    return gen.toPaths(drawable);
  });
  process.stdout.write(JSON.stringify({ ok: true, paths }));
};

main().catch((err) => process.stdout.write(JSON.stringify({ ok: false, error: String(err?.stack ?? err) })));
