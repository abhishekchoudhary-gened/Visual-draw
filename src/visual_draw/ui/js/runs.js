// Runs: the picker, the run panel (models, usage, errors, the draw button), the upload form, and polling while a run
// is working.
import { $, api, el } from './dom.js';
import { drawFlow } from './flow.js';
import { drawVisuals } from './visuals.js';

let stages = [];
let runs = [];
let poller = null;

function drawCounts(counts = {}) {
  for (const n of document.querySelectorAll('[data-count]')) n.textContent = counts[n.dataset.count] ?? 0;
}

function runInfo(run) {
  const parts = [];
  const m = run?.models ?? {};
  if (m.model) {
    parts.push(el('div', {}, `Model ${m.model}` + (m.fallback_model ? ` (hard pages: ${m.fallback_model})` : '') +
      ` · prompts ${Object.values(m.prompts ?? {}).join(', ')} · ${m.pages} pages`));
  }
  if (m.usage) parts.push(el('div', { class: 'muted' }, `${m.usage.calls} calls · ${m.usage.input_tokens} tokens in, ${m.usage.output_tokens} out (pages already read are cached and cost nothing)`));
  if (m.spec_model) {
    const u = m.spec_usage ?? {};
    parts.push(el('div', {}, `Specs by ${m.spec_model} · prompt ${m.spec_prompt} · ${u.calls ?? 0} calls, ${u.input_tokens ?? 0} tokens in`));
  }
  for (const note of run?.notes ?? []) parts.push(el('div', {}, note));
  if (run?.error) parts.push(el('div', { class: 'error' }, `Stopped: ${run.error}`));
  if (run?.finished && run.stage === 'select' && run.counts.selected) {
    const button = el('button', { type: 'button', class: 'draw' }, `Draw the ${run.counts.selected} selected figures`);
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        await api(`/api/runs/${run.id}/draw`, { method: 'POST' });
        await refresh(run.id);
      } catch (err) {
        button.textContent = `Refused: ${err.message}`;
      }
    });
    parts.push(el('div', { class: 'row' }, button));
  }
  $('#run-info').hidden = parts.length === 0;
  $('#run-info').replaceChildren(...parts);
}

function showRun() {
  const run = runs.find((r) => r.id === $('#run-picker').value) ?? runs[0] ?? null;
  drawCounts(run?.counts);
  drawFlow(stages, run);
  runInfo(run);
  drawVisuals(run);
}

function drawRuns(list, keep = null) {
  runs = list;
  const picker = $('#run-picker');
  const chosen = keep ?? picker.value;
  if (runs.length) {
    picker.replaceChildren(...runs.map((r) => el('option', { value: r.id },
      `${r.error ? '✗ ' : r.finished ? '' : '⏳ '}${r.chapter} · ${new Date(r.created_at).toLocaleString()}`)));
    if (runs.some((r) => r.id === chosen)) picker.value = chosen;
  }
  showRun();
  const busy = runs.some((r) => !r.finished);
  if (busy && !poller) poller = setInterval(() => refresh(), 2000);
  if (!busy && poller) { clearInterval(poller); poller = null; }
}

export async function refresh(keep = null) {
  drawRuns(await api('/api/runs'), keep);
}

async function upload(event) {
  event.preventDefault();
  const form = event.target;
  const body = new FormData(form);
  for (const [k, v] of [...body.entries()]) if (v === '') body.delete(k);
  const button = form.querySelector('button');
  button.disabled = true;
  $('#upload-status').textContent = 'Uploading…';
  try {
    const run = await api('/api/runs', { method: 'POST', body });
    $('#upload-status').textContent = `Started: ${run.chapter}`;
    form.reset();
    await refresh(run.id);
  } catch (err) {
    $('#upload-status').textContent = `Refused: ${err.message}`;
  } finally {
    button.disabled = false;
  }
}

export function setUpRuns(stageList, list) {
  stages = stageList;
  $('#run-picker').addEventListener('change', showRun);
  $('#upload-form').addEventListener('submit', upload);
  drawRuns(list);
}
