// One long-lived worker for every layout and paint task, so Node, ELK, rough.js and Penrose start once per run, not
// once per call. Reads one job per line on stdin, { "task": "paint" | "elk" | "penrose", "job": {...} }, and writes
// one answer per line on stdout, in order: the task's answer, or { "ok": false, "error": "..." }. A task's module is
// loaded the first time it is asked for (Penrose and its in-memory DOM only when a figure has callouts).

import { createInterface } from "node:readline";

const TASKS = { paint: "./paint.mjs", elk: "./elk.mjs", penrose: "./penrose.mjs" };
const loaded = {};

for await (const line of createInterface({ input: process.stdin, crlfDelay: Infinity })) {
  if (!line.trim()) continue;
  let answer;
  try {
    const { task, job } = JSON.parse(line);
    if (!TASKS[task]) throw new Error(`unknown task ${task}`);
    loaded[task] ??= await import(TASKS[task]);
    answer = await loaded[task].run(job);
  } catch (err) {
    answer = { ok: false, error: String(err?.stack ?? err) };
  }
  process.stdout.write(JSON.stringify(answer) + "\n");
}
