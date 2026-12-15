// The Showcase tab: every kind of visual, each beside the textbook's original, on the web and on the device. Built
// for showing the team; the content comes from /api/showcase (`vd showcase`).
import { $, api, el, file } from './dom.js';
import { openViewer } from './viewer.js';

const ROUTE = { draw: 'Redrawn from a spec', cutout: 'Cut out and repainted', crop: 'Textbook picture kept' };
let loaded = false;

function pages(result) {
  return result?.pages?.length ? result.pages : result ? [result.files] : [];
}

function card(item) {
  const web = pages(item.results.web).map((f) => f.png).filter(Boolean);
  const device = pages(item.results.device).map((f) => f.jpeg ?? f.png).filter(Boolean);
  const group = [
    ...(item.textbook ? [{ path: item.textbook, label: `${item.title}: textbook` }] : []),
    ...web.map((p, i) => ({ path: p, label: `${item.title}: web${web.length > 1 ? `, page ${i + 1} of ${web.length}` : ''}` })),
    ...device.map((p, i) => ({ path: p, label: `${item.title}: device${device.length > 1 ? `, page ${i + 1} of ${device.length}` : ''}`, real: true })),
  ];
  const img = (path, cls = '') => el('img', {
    src: file(path), alt: item.title, class: cls, loading: 'lazy', tabindex: '0', title: 'Open full size',
    onclick: () => openViewer(group, group.findIndex((g) => g.path === path)),
    onkeydown: (e) => { if (e.key === 'Enter') openViewer(group, group.findIndex((g) => g.path === path)); },
  });
  const column = (label, imgs, note) => el('div', { class: 'sc-col' },
    el('div', { class: 'sc-label' }, label, note ? el('span', { class: 'muted' }, ` · ${note}`) : ''),
    ...imgs);
  return el('article', { class: 'sc-card' },
    el('div', { class: 'sc-head' },
      el('h4', {}, item.title),
      el('span', { class: `chip subject ${item.subject.toLowerCase()}` }, item.subject),
      el('span', { class: `verdict ${item.ok ? 'ok' : 'bad'}` }, item.ok ? '✓ passes every check on both screens' : '✗ fails a check')),
    el('div', { class: 'source' }, item.source),
    el('div', { class: 'reason' }, item.why),
    el('div', { class: 'sc-row' },
      column('Textbook', item.textbook ? [img(item.textbook)] : [el('div', { class: 'none' }, 'no picture')]),
      column('Web', web.map((p) => img(p)), `${item.ms.web} ms`),
      column('Device, real size', device.map((p) => img(p, 'real')), `${item.ms.device} ms${device.length > 1 ? `, ${device.length} pages` : ''}`)));
}

function section(kind, items) {
  const mine = items.filter((i) => i.kind === kind.kind);
  if (!mine.length) return '';
  return el('section', { class: 'sc-section', id: `sc-${kind.kind}` },
    el('div', { class: 'sc-intro' },
      el('h3', {}, kind.name, el('span', { class: `chip route ${kind.route}` }, ROUTE[kind.route])),
      el('dl', {},
        el('dt', {}, 'How'), el('dd', {}, kind.how),
        el('dt', {}, 'When'), el('dd', {}, kind.when),
        el('dt', {}, 'Cost'), el('dd', {}, kind.cost))),
    ...mine.map(card));
}

function overview(data) {
  const subjects = [...new Set(data.items.map((i) => i.subject))];
  const passing = data.items.filter((i) => i.ok).length;
  const step = (name, text) => el('li', {}, el('b', {}, name), el('span', {}, text));
  return el('div', { class: 'sc-overview' },
    el('p', { class: 'sc-lede' },
      'Every textbook figure takes one of three routes. A model looks once at each figure during ingestion and picks a ',
      'route; code checks it can work and falls back if it cannot. Everything after that choice is code: no browser, ',
      'and the same figure always gives the same picture.'),
    el('ol', { class: 'sc-ladder' },
      step('Draw', 'shapes, dot patterns, flowcharts and simple labelled drawings, redrawn exactly from a short description'),
      step('Cutout', 'illustrations on a plain page, cut out and repainted in our colours'),
      step('Crop', 'photos and busy scenes: the textbook picture, fitted to each screen')),
    el('div', { class: 'summary-strip' },
      el('div', { class: 'stat' }, el('b', {}, String(data.items.length)), 'figures'),
      el('div', { class: 'stat' }, el('b', {}, String(subjects.length)), `subjects (${subjects.join(', ')})`),
      el('div', { class: `stat ${passing === data.items.length ? 'good' : 'bad'}` }, el('b', {}, `${passing}/${data.items.length}`), 'pass every check on both screens')),
    el('nav', { class: 'filters sc-nav' },
      ...data.kinds.filter((k) => data.items.some((i) => i.kind === k.kind)).map((k) =>
        el('a', { class: 'chip', href: `#sc-${k.kind}` }, `${k.name} (${data.items.filter((i) => i.kind === k.kind).length})`))));
}

export async function showShowcase() {
  if (loaded) return;
  try {
    const data = await api('/api/showcase');
    $('#showcase').replaceChildren(overview(data), ...data.kinds.map((k) => section(k, data.items)));
    loaded = true;
  } catch (err) {
    $('#showcase').replaceChildren(el('p', { class: 'empty' }, err.message));
  }
}
