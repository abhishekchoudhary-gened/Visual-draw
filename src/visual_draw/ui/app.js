// Visual-draw UI: two tabs over the JSON API. No build step, no framework.

const $ = (sel) => document.querySelector(sel);

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  for (const c of children) node.append(c);
  return node;
}

// ---------- tabs ----------
function showTab(id) {
  for (const tab of document.querySelectorAll('[role="tab"]')) {
    const on = tab.id === id;
    tab.setAttribute('aria-selected', String(on));
    document.getElementById(tab.getAttribute('aria-controls')).hidden = !on;
  }
}
for (const tab of document.querySelectorAll('[role="tab"]')) tab.addEventListener('click', () => showTab(tab.id));

// ---------- pipeline flow ----------
// Stages before the run's current one are done; the current one is active (with its progress), failed, or done when
// the run has finished there. Stages a person did by hand are marked so.
const PROGRESS_WORDS = { render: 'rendering page', read_pages: 'reading page', select: 'section', spec: 'spec for figure', draw: 'drawing figure' };

function drawFlow(stages, run = null) {
  const at = run ? stages.findIndex((s) => s.id === run.stage) : -1;
  $('#flow').replaceChildren(
    ...stages.map((s, i) => {
      let state = at < 0 ? '' : i < at ? 'done' : i === at ? (run.error ? 'failed' : run.finished ? 'done' : 'active') : '';
      if (state === 'done' && run.by_hand.includes(s.id)) state = 'by-hand';
      const p = state === 'active' && run.progress;
      return el(
        'li',
        { class: `${s.by} ${state}`.trim(), title: `${s.summary} (by ${s.by})` },
        el('span', { class: 'scope' }, s.scope === 'run' ? 'per chapter' : 'per figure'),
        el('span', { class: 'label' }, s.label),
        p ? el('span', { class: 'progress' }, `${PROGRESS_WORDS[p.stage] ?? p.stage} ${p.done} of ${p.total}`)
          : el('span', { class: 'summary' }, state === 'by-hand' ? 'done by hand in this run' : s.summary),
      );
    }),
  );
}

// ---------- visuals ----------
const file = (path) => `/files/${path}`;

function cellImage(path, alt, real = false) {
  return path ? el('img', { src: file(path), alt, class: real ? 'real' : '', loading: 'lazy' }) : null;
}

function cellResult(result, screen, waiting) {
  if (!result) return el('div', { class: 'cell' }, el('div', { class: 'none' }, waiting));
  const pages = result.pages?.length ? result.pages : [result.files];
  const imgs = pages.map((files, i) => screen === 'device'
    ? cellImage(files.jpeg ?? files.png, `${screen} picture, page ${i + 1}`, true)
    : cellImage(files.png, `${screen} picture, page ${i + 1}`)).filter(Boolean);
  const img = imgs.length ? el('div', { class: 'pages' },
    ...(imgs.length > 1 ? [el('div', { class: 'meta' }, `${imgs.length} pages: the panels do not fit one picture readably`)] : []),
    ...imgs) : null;
  const checks = el('ul', { class: 'checks' },
    ...result.checks.map((c) => el('li', { class: c.ok ? 'pass' : 'fail', title: c.detail }, c.name)));
  const meta = el('div', { class: 'meta' },
    `${result.engine}${result.rows ? ` · ${result.rows} row${result.rows === 1 ? '' : 's'}` : ''}` +
    (result.solver_ms ? ` · solver ${result.solver_ms} ms` : '') + (result.files.jpeg ? ' · baseline JPEG' : ''));
  return el('div', { class: 'cell' }, img ?? el('div', { class: 'none' }, result.problems.join(', ')), checks, meta);
}

function figureHeading(f) {
  const drawn = f.results.web && f.results.device;
  const ok = drawn && f.results.web.ok && f.results.device.ok;
  return el('h3', {}, f.title,
    f.role ? el('span', { class: `role ${f.role}`, title: f.reason ?? '' }, f.role) : '',
    f.kind ? el('span', { class: 'kind' }, f.kind) : '',
    drawn ? el('span', { class: `verdict ${ok ? 'ok' : 'bad'}` }, ok ? '✓ passes on both screens' : '✗ fails a check')
      : f.selected === false ? el('span', { class: 'verdict' }, 'not redrawn') : '');
}

function drawVisuals(run) {
  const figures = run?.figures ?? [];
  $('#visuals-empty').hidden = figures.length > 0;
  const selected = figures.filter((f) => f.selected !== false).length;
  $('#visuals-run').textContent = run ? `${run.chapter} · ${figures.length} figures, ${selected} selected` : '';
  $('#figures').replaceChildren(
    ...figures.map((f) => {
      const waiting = f.selected === false ? 'not redrawn: decorative' : f.decision_why ? 'no spec: see above' : 'not drawn yet';
      const crops = f.crops.length ? f.crops : f.textbook ? [f.textbook] : [];
      return el('article', { class: `figure ${f.selected === false ? 'skipped' : ''}`.trim() },
        figureHeading(f),
        el('div', { class: 'source' }, f.source),
        f.reason ? el('div', { class: 'reason' }, `Why ${f.role}: ${f.reason}`) : '',
        f.decision_why ? el('div', { class: 'reason' }, `${f.decision === 'crop' ? 'Kept the textbook picture' : f.decision === 'draw' ? 'Drawn from a spec' : 'No spec'}: ${f.decision_why}`) : '',
        f.kind ? el('details', { class: 'spec' }, el('summary', {}, 'scene spec'), el('pre', {}, JSON.stringify(f.spec, null, 2))) : '',
        el('div', { class: 'compare' },
          el('div', { class: 'cell crops' }, ...(crops.length ? crops.map((c) => cellImage(c, 'textbook figure')) : [el('div', { class: 'none' }, 'no crop')])),
          el('div', { class: 'cell' }, cellImage(f.production, 'production picture') ?? el('div', { class: 'none' }, 'not exported yet (Stage 6)')),
          cellResult(f.results.web, 'web', waiting),
          cellResult(f.results.device, 'device', waiting),
        ),
      );
    }),
  );
}

// ---------- runs ----------
let stagesCache = [];
let runsCache = [];
let poller = null;

function drawCounts(counts = {}) {
  for (const n of document.querySelectorAll('[data-count]')) n.textContent = counts[n.dataset.count] ?? 0;
}

function drawRunInfo(run) {
  const box = $('#run-info');
  const usage = run?.models?.usage;
  const parts = [];
  if (run?.models?.model) {
    parts.push(el('div', {}, `Model ${run.models.model}` + (run.models.fallback_model ? ` (hard pages: ${run.models.fallback_model})` : '') +
      ` · prompts ${Object.values(run.models.prompts ?? {}).join(', ')} · ${run.models.pages} pages`));
  }
  if (usage) parts.push(el('div', { class: 'muted' }, `${usage.calls} model calls · ${usage.input_tokens} tokens in, ${usage.output_tokens} out (pages already read are cached and cost nothing)`));
  for (const note of run?.notes ?? []) parts.push(el('div', {}, note));
  if (run?.models?.spec_model) {
    const u = run.models.spec_usage ?? {};
    parts.push(el('div', {}, `Specs by ${run.models.spec_model} · prompt ${run.models.spec_prompt} · ${u.calls ?? 0} calls, ${u.input_tokens ?? 0} tokens in`));
  }
  if (run?.error) parts.push(el('div', { class: 'error' }, `Stopped: ${run.error}`));
  if (run?.finished && run.stage === 'select' && run.counts.selected) {
    const button = el('button', { type: 'button', class: 'draw' }, `Draw the ${run.counts.selected} selected figures`);
    button.onclick = async () => {
      button.disabled = true;
      const res = await fetch(`/api/runs/${run.id}/draw`, { method: 'POST' });
      if (!res.ok) { button.textContent = `Refused: ${(await res.json()).detail}`; return; }
      await refresh(run.id);
    };
    parts.push(el('div', { class: 'row' }, button));
  }
  box.hidden = parts.length === 0;
  box.replaceChildren(...parts);
}

function showRun() {
  const picker = $('#run-picker');
  const run = runsCache.find((r) => r.id === picker.value) ?? runsCache[0] ?? null;
  drawCounts(run?.counts);
  drawFlow(stagesCache, run);
  drawRunInfo(run);
  drawVisuals(run);
}

function drawRuns(runs, keep = null) {
  runsCache = runs;
  const picker = $('#run-picker');
  const chosen = keep ?? picker.value;
  if (runs.length) {
    picker.replaceChildren(...runs.map((r) => el('option', { value: r.id },
      `${r.finished ? '' : '⏳ '}${r.chapter} · ${new Date(r.created_at).toLocaleString()}`)));
    if (runs.some((r) => r.id === chosen)) picker.value = chosen;
  }
  picker.onchange = showRun;
  showRun();
  const busy = runs.some((r) => !r.finished);
  if (busy && !poller) poller = setInterval(refresh, 2000);
  if (!busy && poller) { clearInterval(poller); poller = null; }
}

async function refresh(keep = null) {
  drawRuns(await api('/api/runs'), keep);
}

$('#upload-form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const form = event.target;
  const body = new FormData(form);
  for (const [k, v] of [...body.entries()]) if (v === '') body.delete(k);
  const button = form.querySelector('button');
  button.disabled = true;
  $('#upload-status').textContent = 'Uploading…';
  try {
    const res = await fetch('/api/runs', { method: 'POST', body });
    const answer = await res.json();
    if (!res.ok) throw new Error(typeof answer.detail === 'string' ? answer.detail : JSON.stringify(answer.detail));
    $('#upload-status').textContent = `Started: ${answer.chapter}`;
    form.reset();
    await refresh(answer.id);
  } catch (err) {
    $('#upload-status').textContent = `Refused: ${err.message}`;
  } finally {
    button.disabled = false;
  }
});

// ---------- theme ----------
function drawTheme(theme) {
  $('#theme-version').textContent = `${theme.version} · ${theme.font.family} · seed ${theme.seed}`;
  $('#swatches').replaceChildren(
    ...Object.entries(theme.colours).map(([role, hex]) =>
      el('div', { class: 'swatch', title: hex }, el('i', { style: `background:${hex}` }), role),
    ),
  );
  $('#targets tbody').replaceChildren(
    ...Object.entries(theme.targets).map(([name, t]) =>
      el(
        'tr',
        {},
        el('td', {}, name),
        el('td', {}, `${t.width}×${t.height}`),
        el('td', {}, `${t.text_px.label} px`),
        el('td', {}, `${t.min_text_px} px`),
        el('td', {}, t.formats.join(', ')),
      ),
    ),
  );
}

// ---------- start ----------
(async () => {
  try {
    const [health, stages, runs, theme] = await Promise.all([
      api('/api/health'), api('/api/stages'), api('/api/runs'), api('/api/theme'),
    ]);
    $('#health').textContent = `API ${health.status}`;
    stagesCache = stages;
    drawTheme(theme);
    drawRuns(runs);
  } catch (err) {
    $('#health').textContent = `API unreachable: ${err.message}`;
  }
})();
