// ELK layout task. Takes one ELK graph ({ "graph": {...} }), every node and label already sized, and answers with
// the laid-out graph: { "ok": true, "graph": {...} } with x/y on every node, label and edge section. Layered layout is
// deterministic for the same input (elk.randomSeed is fixed by the caller).

import ELK from "elkjs/lib/elk.bundled.js";

export const run = async ({ graph }) => ({ ok: true, graph: await new ELK().layout(graph) });
