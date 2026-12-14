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
function drawFlow(stages, current = null, failed = false) {
  const at = stages.findIndex((s) => s.id === current);
  $('#flow').replaceChildren(
    ...stages.map((s, i) => {
      const state = at < 0 ? '' : i < at ? 'done' : i === at ? (failed ? 'failed' : 'active') : '';
      return el(
        'li',
        { class: `${s.by} ${state}`.trim(), title: `${s.summary} (by ${s.by})` },
        el('span', { class: 'scope' }, s.scope === 'run' ? 'per chapter' : 'per figure'),
        el('span', { class: 'label' }, s.label),
        el('span', { class: 'summary' }, s.summary),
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
    return;
  }
  picker.replaceChildren(...runs.map((r) => el('option', { value: r.id }, `${r.chapter} · ${new Date(r.created_at).toLocaleString()}`)));
  const show = () => {
    const run = runs.find((r) => r.id === picker.value) ?? runs[0];
    drawCounts(run.counts);
    drawFlow(stages, run.stage);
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
