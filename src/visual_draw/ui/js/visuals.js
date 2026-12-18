// The Visuals tab: a summary of the run's figures, filters, and one row per figure (textbook | production | web | device).
import { $, el, file } from './dom.js';
import { figureFlow } from './flow.js';
import { routePanel } from './route.js';
import { openViewer } from './viewer.js';

const drawn = (f) => Boolean(f.results?.web && f.results?.device);
const failing = (f) => (drawn(f) && !f.ok) || Boolean(f.selected !== false && f.decision_why && !f.kind);

export const FILTERS = [
  ['all', 'All', () => true],
  ['redrawn', 'Redrawn', (f) => f.kind && !['crop', 'cutout'].includes(f.kind)],
  ['cutout', 'Cut out', (f) => f.kind === 'cutout'],
  ['kept', 'Kept picture', (f) => f.kind === 'crop'],
  ['passing', 'Passing', (f) => drawn(f) && f.ok],
  ['failing', 'Failing', failing],
  ['webonly', 'Web only', (f) => drawn(f) && f.ok && f.device_status === 'web only'],
  ['skipped', 'Not selected', (f) => f.selected === false],
];

let filter = 'all';
let current = null;

function summary(figures) {
  const chosen = figures.filter((f) => f.selected !== false);
  const failedChecks = {};
  for (const f of chosen) {
    // the web picture decides; a device that cannot show a figure is counted apart (web only), not as a failure
    for (const c of f.results?.web?.checks ?? []) if (!c.ok) failedChecks[c.name] = (failedChecks[c.name] ?? 0) + 1;
  }
  const stat = (n, label, cls = '') => el('div', { class: `stat ${cls}`.trim() }, el('b', {}, String(n)), label);
  return el('div', { class: 'summary-strip' },
    stat(chosen.length, 'selected'),
    stat(chosen.filter((f) => f.kind && !['crop', 'cutout'].includes(f.kind)).length, 'redrawn'),
    stat(chosen.filter((f) => f.kind === 'cutout').length, 'cut out'),
    stat(chosen.filter((f) => f.kind === 'crop').length, 'kept picture'),
    stat(chosen.filter((f) => drawn(f) && f.ok).length, 'ready for the portal', 'good'),
    stat(chosen.filter((f) => drawn(f) && f.ok && f.device_status === 'ready').length, 'on the device'),
    stat(chosen.filter((f) => drawn(f) && f.ok && f.device_status === 'pages').length, 'device, over pages'),
    stat(chosen.filter((f) => drawn(f) && f.ok && f.device_status === 'web only').length, 'web only'),
    stat(chosen.filter(failing).length, 'failing', chosen.some(failing) ? 'bad' : ''),
    Object.keys(failedChecks).length
      ? el('div', { class: 'stat wide' }, 'failed checks: ',
        ...Object.entries(failedChecks).map(([name, n]) => el('span', { class: 'chip bad' }, `${name} ×${n}`)))
      : '');
}

function filters(figures) {
  return el('div', { class: 'filters', role: 'group', 'aria-label': 'Show' },
    ...FILTERS.map(([id, label, test]) => el('button', {
      type: 'button', class: `chip ${filter === id ? 'on' : ''}`.trim(), 'aria-pressed': String(filter === id),
      onclick: () => { filter = id; drawVisuals(current); },
    }, `${label} (${figures.filter(test).length})`)));
}

function image(path, alt, group, cls = '') {
  if (!path) return null;
  return el('img', { src: file(path), alt, class: cls, loading: 'lazy', tabindex: '0', title: 'Open full size',
    onclick: () => openViewer(group, group.findIndex((g) => g.path === path)),
    onkeydown: (e) => { if (e.key === 'Enter') openViewer(group, group.findIndex((g) => g.path === path)); } });
}

const secs = (s) => `${(s ?? 0).toFixed(s >= 10 ? 0 : 1)} s`;
const kTokens = (n) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : `${n ?? 0}`);

// Where the figure's time went: the model call (repairs included), building its picture, and the routes tried.
function timingLine(f) {
  const t = f.timings;
  if (!t || !Object.keys(t).length) return '';
  const m = f.model ?? {};
  const model = m.cached ? 'model: cached answer, no call'
    : `model ${secs(t.model)} (${m.calls ?? 0} call${m.calls === 1 ? '' : 's'}` +
      (m.repairs ? `, ${m.repairs} repair${m.repairs === 1 ? '' : 's'}` : '') +
      (m.retries ? `, ${m.retries} retr${m.retries === 1 ? 'y' : 'ies'}` : '') +
      (m.output_tokens != null ? `, ${kTokens(m.input_tokens)} in / ${kTokens(m.output_tokens)} out / ${kTokens(m.thinking_tokens)} thinking` : '') + ')';
  const parts = [model];
  if (t.picture != null) parts.push(`picture ${secs(t.picture)}`);
  if (t.routes != null) parts.push(`routes ${secs(t.routes)}`);
  if (t.total != null) parts.push(`total ${secs(t.total)}`);
  return el('div', { class: 'timing' }, el('b', {}, 'Time: '), parts.join(' · '));
}

// What the figure's colour and outline came to on the web picture.
function lookLine(f) {
  const look = f.results?.web?.look;
  if (!look || !look.colour) return '';
  const colour = { theme: 'redrawn in theme colours', repainted: look.flatten ? `repainted in theme colours (${Math.round(look.flatten * 100)}% flattened)` : 'repainted in theme hues, shading kept', 'as printed': 'textbook colours, unchanged' }[look.colour] ?? look.colour;
  const outline = { crayon: 'crayon outlines', ink: `ink outlines (${look.outlined ?? 0} objects, ${look.edges ?? 0} inner edges)`, none: 'no outline drawn' }[look.outline] ?? look.outline;
  const parts = [colour, outline];
  if (look.shapes != null) parts.push(`${look.shapes} shapes`);
  if (look.roles) parts.push(`colours ${look.roles}`);
  if (look.shift != null) parts.push(`colour shift ${look.shift}` + (look.shift < 10 ? ' (close to the printed picture)' : ''));
  if (look.callouts) parts.push(`${look.callouts} callouts`);
  return el('div', { class: 'look' }, el('b', {}, 'Colour & outline: '), parts.join(' · '));
}

function screenCell(result, screen, waiting, group) {
  if (!result) return el('div', { class: 'cell' }, el('div', { class: 'none' }, waiting));
  const pages = result.pages?.length ? result.pages : [result.files];
  const imgs = pages.map((files, i) => image(screen === 'device' ? files.jpeg ?? files.png : files.png,
    `${screen} picture, page ${i + 1}`, group, screen === 'device' ? 'real' : '')).filter(Boolean);
  const failed = result.checks.filter((c) => !c.ok);
  return el('div', { class: 'cell' },
    imgs.length > 1 ? el('div', { class: 'meta' }, `${imgs.length} pages: the panels do not fit one picture readably`) : '',
    imgs.length ? el('div', { class: 'pages' }, ...imgs) : el('div', { class: 'none' }, result.problems.join(', ')),
    el('ul', { class: 'checks' }, ...result.checks.map((c) => el('li', { class: c.ok ? 'pass' : 'fail', title: c.detail }, c.name))),
    failed.length ? el('div', { class: 'why-failed' }, ...failed.map((c) => el('div', {}, el('b', {}, `${c.name}: `), c.detail))) : '',
    el('div', { class: 'meta' }, `${result.engine}` + (result.solver_ms ? ` · solver ${result.solver_ms} ms` : '') +
      (result.seconds ? ` · drawn in ${result.seconds.toFixed(2)} s` : '') +
      (result.files.jpeg ? ' · baseline JPEG' : '')));
}

function productionCell(f, group) {
  const info = f.production_info;
  if (!info) return el('div', { class: 'cell' }, el('div', { class: 'none' }, 'not compared with production yet'));
  if (!info.target_key) return el('div', { class: 'cell' }, el('div', { class: 'none' }, 'production has no figure here'));
  const device = info.device ?? { state: 'none' };
  const review = info.decision ? `${info.decision === 'accept' ? 'accepted' : 'rejected'}${info.reasons?.length ? ` (${info.reasons.join(', ')})` : ''}` : 'not reviewed';
  return el('div', { class: 'cell' },
    image(f.production, 'production picture', group) ?? el('div', { class: 'none' }, info.origin ? 'picture not in the export' : `nothing drawn (${info.target_state})`),
    el('ul', { class: 'checks' },
      el('li', { class: info.decision === 'accept' ? 'pass' : info.decision ? 'fail' : '' }, `review: ${review}`),
      el('li', { class: device.state === 'ready' ? 'pass' : 'fail' },
        device.state === 'ready' ? 'device image ready' : device.state === 'refused' ? `device: refused (${device.problems.join(', ')})` : 'no device image')),
    device.file ? image(device.file, 'production device picture', group, 'real') : '',
    el('div', { class: 'meta' }, `${info.target_key} · ${info.origin ?? 'no picture'}${info.model ? ` · ${info.model}` : ''} · ${info.candidates} attempt${info.candidates === 1 ? '' : 's'}`));
}

function productionStrip(report) {
  if (!report) return '';
  const stat = (n, label, cls = '') => el('div', { class: `stat ${cls}`.trim() }, el('b', {}, String(n)), label);
  return el('div', { class: 'summary-strip production' },
    el('div', { class: 'stat wide' }, `Production (${report.source_id}${report.same_pdf ? '' : ', a different PDF file'}):`),
    stat(report.production_selected, 'selected there'),
    stat(report.matched, 'matched to ours'),
    stat(report.production_device_ready, 'with a device image there', 'good'),
    stat(report.ours_device_pass, 'pass on the device here', 'good'),
    report.only_production.length ? stat(report.only_production.length, 'only in production') : '',
    report.only_ours.length ? stat(report.only_ours.length, 'only here') : '');
}

// What the device shows: its own route may be further down the ladder than the web's.
function deviceChip(f) {
  const pages = f.results?.device?.pages?.length ?? 1;
  const route = f.device_route && f.device_route !== f.route ? ` (${f.device_route})` : '';
  const text = { ready: `device ✓${route}`, pages: `device: ${pages} pages${route}`,
    'web only': 'device: web only (nothing readable fits the small screen)' }[f.device_status];
  if (!text) return '';
  return el('span', { class: `verdict ${f.device_status === 'web only' ? 'warn' : 'ok'}` }, text);
}

function figureRow(f) {
  const ok = drawn(f) && f.ok;
  const crops = f.crops.length ? f.crops : f.textbook ? [f.textbook] : [];
  const group = [
    ...crops.map((p) => ({ path: p, label: `${f.title}: textbook` })),
    ...['web', 'device'].flatMap((screen) => {
      const r = f.results?.[screen];
      const pages = r ? (r.pages?.length ? r.pages : [r.files]) : [];
      return pages.map((files, i) => ({
        path: screen === 'device' ? files.jpeg ?? files.png : files.png,
        label: `${f.title}: ${screen}${pages.length > 1 ? `, page ${i + 1} of ${pages.length}` : ''}`,
        real: screen === 'device',
      }));
    }),
  ].filter((g) => g.path);
  const waiting = f.selected === false ? 'not redrawn: decorative' : f.decision_why ? 'no spec: see above' : 'not drawn yet';
  return el('article', { class: `figure ${f.selected === false ? 'skipped' : ''}`.trim(), id: `fig-${f.id}` },
    el('h3', {}, f.title,
      f.role ? el('span', { class: `role ${f.role}`, title: f.reason ?? '' }, f.role) : '',
      f.kind ? el('span', { class: 'kind' }, f.kind) : '',
      drawn(f) ? el('span', { class: `verdict ${ok ? 'ok' : 'bad'}` }, ok ? '✓ ready for the portal' : '✗ web picture fails a check')
        : f.selected === false ? el('span', { class: 'verdict' }, 'not redrawn') : '',
      ok ? deviceChip(f) : ''),
    el('div', { class: 'source' }, f.source),
    figureFlow(f),
    f.reason ? el('div', { class: 'reason' }, `Why ${f.role}: ${f.reason}`) : '',
    f.decision_why ? el('div', { class: 'reason' }, `${{ crop: 'Keep the textbook picture', draw: 'Draw from a spec', cutout: 'Cut it out' }[f.decision] ?? 'No answer'}: ${f.decision_why}`) : '',
    timingLine(f),
    lookLine(f),
    routePanel(f, current.id, (figure) => {
      current.figures = current.figures.map((g) => (g.id === figure.id ? figure : g));
      drawVisuals(current);
    }),
    f.kind && f.kind !== 'crop' ? el('details', { class: 'spec' }, el('summary', {}, 'scene spec'), el('pre', {}, JSON.stringify(f.spec, null, 2))) : '',
    el('div', { class: 'compare' },
      el('div', { class: 'cell crops' }, ...(crops.length ? crops.map((c) => image(c, 'textbook figure', group)) : [el('div', { class: 'none' }, 'no crop')])),
      productionCell(f, group),
      screenCell(f.results?.web, 'web', waiting, group),
      screenCell(f.results?.device, 'device', waiting, group)));
}

export function drawVisuals(run) {
  current = run;
  const figures = run?.figures ?? [];
  const test = FILTERS.find(([id]) => id === filter)[2];
  const shown = figures.filter(test);
  $('#visuals-empty').hidden = figures.length > 0;
  $('#visuals-run').textContent = run ? run.chapter : '';
  $('#visuals-head').replaceChildren(...(figures.length ? [summary(figures), productionStrip(run.production), filters(figures)] : []));
  $('#figures').replaceChildren(...(shown.length || !figures.length ? shown.map(figureRow)
    : [el('p', { class: 'empty' }, 'No figure matches this filter.')]));
}
