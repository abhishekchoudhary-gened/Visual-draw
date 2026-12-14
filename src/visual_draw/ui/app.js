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
// state: the stage a run is in now. Earlier stages show as done; none is active when there is no run.
function drawFlow(stages, run = null) {
  const at = run ? stages.findIndex((s) => s.id === run.stage) : -1;
  $('#flow').replaceChildren(
    ...stages.map((s, i) => {
      let state = at < 0 ? '' : i < at || (i === at && run.finished) ? 'done' : i === at ? 'active' : '';
      if (state === 'done' && run.by_hand.includes(s.id)) state = 'by-hand';
      return el(
        'li',
        { class: `${s.by} ${state}`.trim(), title: `${s.summary} (by ${s.by})` },
        el('span', { class: 'scope' }, s.scope === 'run' ? 'per chapter' : 'per figure'),
        el('span', { class: 'label' }, s.label),
        el('span', { class: 'summary' }, state === 'by-hand' ? 'done by hand in this run' : s.summary),
      );
    }),
  );
}

// ---------- visuals ----------
const file = (path) => `/files/${path}`;

function cellImage(path, alt, real = false) {
  return path ? el('img', { src: file(path), alt, class: real ? 'real' : '', loading: 'lazy' }) : null;
}

function cellResult(result, screen) {
  if (!result) return el('div', { class: 'cell' }, el('div', { class: 'none' }, 'not drawn'));
  const img = screen === 'device'
    ? cellImage(result.files.jpeg ?? result.files.png, `${screen} picture`, true)
    : cellImage(result.files.png, `${screen} picture`);
  const checks = el('ul', { class: 'checks' },
    ...result.checks.map((c) => el('li', { class: c.ok ? 'pass' : 'fail', title: c.detail }, c.name)));
  const meta = el('div', { class: 'meta' },
    `${result.engine}${result.rows ? ` · ${result.rows} row${result.rows === 1 ? '' : 's'}` : ''}` +
    (result.solver_ms ? ` · solver ${result.solver_ms} ms` : '') + (result.files.jpeg ? ' · baseline JPEG' : ''));
  return el('div', { class: 'cell' }, img ?? el('div', { class: 'none' }, result.problems.join(', ')), checks, meta);
}

function drawVisuals(run) {
  const figures = run?.figures ?? [];
  $('#visuals-empty').hidden = figures.length > 0;
  $('#visuals-run').textContent = run ? `${run.chapter} · ${figures.length} figures` : '';
  $('#figures').replaceChildren(
    ...figures.map((f) => {
      const by = f.results;
      const ok = by.web?.ok && by.device?.ok;
      return el('article', { class: 'figure' },
        el('h3', {}, f.title, el('span', { class: 'kind' }, f.kind),
          el('span', { class: `verdict ${ok ? 'ok' : 'bad'}` }, ok ? '✓ passes on both screens' : '✗ fails a check')),
        el('div', { class: 'source' }, f.source),
        el('details', { class: 'spec' }, el('summary', {}, 'scene spec'), el('pre', {}, JSON.stringify(f.spec, null, 2))),
        el('div', { class: 'compare' },
          el('div', { class: 'cell' }, cellImage(f.textbook, 'textbook figure') ?? el('div', { class: 'none' }, 'no crop')),
          el('div', { class: 'cell' }, cellImage(f.production, 'production picture') ?? el('div', { class: 'none' }, 'not exported yet (Stage 6)')),
          cellResult(by.web, 'web'),
          cellResult(by.device, 'device'),
        ),
      );
    }),
  );
}

// ---------- runs ----------
function drawCounts(counts = {}) {
  for (const n of document.querySelectorAll('[data-count]')) n.textContent = counts[n.dataset.count] ?? 0;
}

function drawRuns(runs, stages) {
  const picker = $('#run-picker');
  if (!runs.length) {
    drawCounts();
    drawFlow(stages);
    drawVisuals(null);
    return;
  }
  picker.replaceChildren(...runs.map((r) => el('option', { value: r.id }, `${r.chapter} · ${new Date(r.created_at).toLocaleString()}`)));
  const show = () => {
    const run = runs.find((r) => r.id === picker.value) ?? runs[0];
    drawCounts(run.counts);
    drawFlow(stages, run);
    drawVisuals(run);
  };
  picker.onchange = show;
  show();
}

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
    drawTheme(theme);
    drawRuns(runs, stages);
  } catch (err) {
    $('#health').textContent = `API unreachable: ${err.message}`;
  }
})();
