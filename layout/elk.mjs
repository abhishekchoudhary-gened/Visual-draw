// ELK layout worker. Reads one ELK graph on stdin ({ "graph": {...} }), every node and label already sized, and writes
// the laid-out graph: { "ok": true, "graph": {...} } with x/y on every node, label and edge section. Layered layout is
// deterministic for the same input (elk.randomSeed is fixed by the caller).

import ELK from "elkjs/lib/elk.bundled.js";

const read = async () => {
  let data = "";
  for await (const chunk of process.stdin) data += chunk;
  return JSON.parse(data);
};

const main = async () => {
  const { graph } = await read();
  const laid = await new ELK().layout(graph);
  process.stdout.write(JSON.stringify({ ok: true, graph: laid }));
};

main().catch((err) => process.stdout.write(JSON.stringify({ ok: false, error: String(err?.stack ?? err) })));
